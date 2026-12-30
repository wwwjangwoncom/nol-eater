use std::ptr;
use std::slice;
use std::str;

const MAX_TEXT_CHARS: usize = 4096;
const HOLD: &[u8] = b"HOLD";

#[inline]
fn is_py_whitespace(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{001C}'..='\u{001F}')
}

#[inline]
fn trim_py(s: &str) -> &str {
    s.trim_matches(is_py_whitespace)
}

#[inline]
unsafe fn write_out(out: *mut u8, cap: usize, label: &[u8]) -> usize {
    if out.is_null() || label.len() > cap {
        return 0;
    }
    ptr::copy_nonoverlapping(label.as_ptr(), out, label.len());
    label.len()
}

fn parse_fields<'a>(text: &'a str, keys: [&str; 3]) -> Option<[&'a str; 3]> {
    let mut values: [Option<&'a str>; 3] = [None, None, None];
    for seg in text.split(';') {
        let mut parts = seg.split('=');
        let raw_key = parts.next()?;
        let raw_val = parts.next()?;
        if parts.next().is_some() {
            return None;
        }
        let key = trim_py(raw_key);
        let val = trim_py(raw_val);
        let idx = if key.eq_ignore_ascii_case(keys[0]) {
            0
        } else if key.eq_ignore_ascii_case(keys[1]) {
            1
        } else if key.eq_ignore_ascii_case(keys[2]) {
            2
        } else {
            return None;
        };
        if values[idx].is_some() {
            return None;
        }
        values[idx] = Some(val);
    }
    Some([values[0]?, values[1]?, values[2]?])
}

fn eval_lead(text: &str) -> &'static [u8] {
    let [intent, machine, verified] = match parse_fields(text, ["intent", "machine", "verified"]) {
        Some(v) => v,
        None => return HOLD,
    };
    if !matches!(intent, "buy" | "sell")
        || !matches!(machine, "rolling_mill" | "press" | "slitter")
        || !matches!(verified, "0" | "1")
    {
        return HOLD;
    }
    if intent == "buy" && machine == "rolling_mill" && verified == "1" {
        b"qualified"
    } else {
        b"other"
    }
}

fn eval_notice(text: &str) -> &'static [u8] {
    let [action, state, machine] = match parse_fields(text, ["action", "state", "machine"]) {
        Some(v) => v,
        None => return HOLD,
    };
    if !matches!(action, "buy" | "sell" | "award")
        || !matches!(state, "open" | "closed")
        || !matches!(machine, "rolling_mill" | "press")
    {
        return HOLD;
    }
    if state == "open" && machine == "rolling_mill" && (action == "buy" || action == "sell") {
        if action == "buy" { b"buy" } else { b"sell" }
    } else {
        b"other"
    }
}

fn eval_mail(text: &str) -> &'static [u8] {
    let [purpose, machine, attachment] =
        match parse_fields(text, ["purpose", "machine", "attachment"]) {
            Some(v) => v,
            None => return HOLD,
        };
    if !matches!(purpose, "rfq" | "followup" | "spam" | "receipt")
        || !matches!(machine, "rolling_mill" | "press")
        || !matches!(attachment, "0" | "1")
    {
        return HOLD;
    }
    if (purpose == "rfq" || purpose == "followup") && machine == "rolling_mill" {
        b"opportunity"
    } else {
        b"other"
    }
}

fn eval_quote(text: &str, buf: &mut [u8; 16]) -> usize {
    let [currency, qty_s, unit_s] = match parse_fields(text, ["currency", "qty", "unit"]) {
        Some(v) => v,
        None => return 0,
    };
    if !matches!(currency, "USD" | "EUR") {
        return 0;
    }
    let qb = qty_s.as_bytes();
    if qb.len() != 1 || !(b'1'..=b'9').contains(&qb[0]) {
        return 0;
    }
    let qty = (qb[0] - b'0') as u32;

    let ub = unit_s.as_bytes();
    if ub.len() != 4 || !ub.iter().all(|b| b.is_ascii_digit()) {
        return 0;
    }
    let unit = ((ub[0] - b'0') as u32) * 1000
        + ((ub[1] - b'0') as u32) * 100
        + ((ub[2] - b'0') as u32) * 10
        + ((ub[3] - b'0') as u32);
    if unit < 1000 || unit > 9900 || unit % 100 != 0 {
        return 0;
    }

    let mut total = qty * unit;
    let mut len = 0usize;
    for &b in currency.as_bytes() {
        buf[len] = b;
        len += 1;
    }
    buf[len] = b':';
    len += 1;

    let mut digits = [0u8; 10];
    let mut dlen = 0usize;
    while total > 0 {
        digits[dlen] = b'0' + (total % 10) as u8;
        total /= 10;
        dlen += 1;
    }
    while dlen > 0 {
        dlen -= 1;
        buf[len] = digits[dlen];
        len += 1;
    }
    len
}

/// Extracts a synthetic ASCII classification or formatted quote label from `task` and `text`
/// and writes it into `out`. Returns the number of bytes written, or `0` if any buffer pointer
/// is null, any length exceeds `isize::MAX`, or `cap` is smaller than the output label length.
/// Invalid UTF-8, text exceeding 4096 Unicode scalar values, unknown tasks, or malformed fields
/// produce the ASCII label `HOLD`.
///
/// # Safety
///
/// - `task` must be non-null and valid for reads of `tn` bytes for the duration of this call.
/// - `text` must be non-null and valid for reads of `n` bytes for the duration of this call.
/// - `out` must be non-null and valid for writes of `cap` bytes for the duration of this call.
/// - The output buffer `[out, out + cap)` must not overlap with `[task, task + tn)` or
///   `[text, text + n)`.
/// - None of the memory ranges may be concurrently mutated during this call.
#[no_mangle]
pub unsafe extern "C" fn patec_extract(
    task: *const u8,
    tn: usize,
    text: *const u8,
    n: usize,
    out: *mut u8,
    cap: usize,
) -> usize {
    if task.is_null()
        || text.is_null()
        || out.is_null()
        || tn > isize::MAX as usize
        || n > isize::MAX as usize
        || cap > isize::MAX as usize
    {
        return 0;
    }

    let task_bytes = slice::from_raw_parts(task, tn);
    let text_bytes = slice::from_raw_parts(text, n);

    let task_str = match str::from_utf8(task_bytes) {
        Ok(s) => s,
        Err(_) => return write_out(out, cap, HOLD),
    };
    let text_str = match str::from_utf8(text_bytes) {
        Ok(s) => s,
        Err(_) => return write_out(out, cap, HOLD),
    };
    if text_str.len() > MAX_TEXT_CHARS && text_str.chars().count() > MAX_TEXT_CHARS {
        return write_out(out, cap, HOLD);
    }

    match task_str {
        "lead" => write_out(out, cap, eval_lead(text_str)),
        "notice" => write_out(out, cap, eval_notice(text_str)),
        "mail" => write_out(out, cap, eval_mail(text_str)),
        "quote" => {
            let mut buf = [0u8; 16];
            let len = eval_quote(text_str, &mut buf);
            if len == 0 {
                write_out(out, cap, HOLD)
            } else {
                write_out(out, cap, &buf[..len])
            }
        }
        _ => write_out(out, cap, HOLD),
    }
}
