use base64::{engine::general_purpose::STANDARD, Engine};
use regex::Regex;
use serde_json::{json, Value as V};
use std::{
    env,
    io::{self, Read, Write},
};
type R = Result<V, &'static str>;
const BAD: &str = "INVALID_INPUT";
fn text<'a>(x: &'a V, k: &str) -> Result<&'a str, &'static str> {
    x[k].as_str().ok_or(BAD)
}
fn matches(s: &str, p: &str) -> bool {
    Regex::new(p).unwrap().is_match(s)
}
fn parity(x: &V) -> R {
    let mut hashes = vec![];
    for lang in ["python", "js", "rust", "cpp"] {
        let r = &x["languages"][lang];
        let h = r["output_sha256"].as_str().unwrap_or("");
        if r["exit_code"].as_i64() != Some(0) || h.is_empty() {
            return Err("MISSING_LANGUAGE_PARITY");
        }
        hashes.push(h);
    }
    if hashes.iter().any(|h| h != &hashes[0]) || !matches(hashes[0], r"^[a-f0-9]{64}$") {
        return Err("HASH_MISMATCH");
    }
    Ok(json!({"ok":true,"status":"PASS","verified":4,"output_sha256":hashes[0]}))
}
fn offer(x: &V) -> R {
    let flags = [
        "repeated_action",
        "manual_rule",
        "new_gate",
        "already_nol",
        "small_talk",
        "has_nol_offer_button",
    ];
    if flags
        .iter()
        .any(|k| x.get(k).is_some_and(|v| !v.is_boolean()))
    {
        return Err(BAD);
    }
    if flags[..3].iter().any(|k| x[k] == true) && !flags[3..].iter().any(|k| x[k] == true) {
        return Err("MISSING_NOL_OFFER");
    }
    Ok(json!({"ok":true,"status":"PASS"}))
}
fn raw_urls(s: &str) -> usize {
    let clean = Regex::new(r"(?i)\[([^\]\n]+)\]\(https?://[^()\s]+\)")
        .unwrap()
        .replace_all(s, "$1");
    Regex::new("(?i)https?://")
        .unwrap()
        .find_iter(&clean)
        .count()
}
fn weight(s: &str) -> Result<usize, &'static str> {
    let stripped =
        Regex::new(r"https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[A-Za-z0-9_./~%?&=+#-]*)?")
            .unwrap()
            .replace_all(s, "xxxxxxxxxxxxxxxxxxxxxxx");
    if matches(
        &stripped,
        r"https?://|www\.|[\x{200d}\x{fe0e}\x{fe0f}\x{20e3}\x{1f3fb}-\x{1f3ff}\x{1f1e6}-\x{1f1ff}]",
    ) {
        return Err("WEIGHT_REVIEW");
    }
    Ok(stripped
        .chars()
        .map(|c| match c as u32 {
            0..=4351 | 8192..=8205 | 8208..=8223 | 8242..=8247 => 1,
            _ => 2,
        })
        .sum())
}
fn media(x: &V, p: &V, pack: bool) -> R {
    let c = text(x, "channel")?;
    let limits = p["channels"][c].as_array().ok_or(BAD)?;
    let body = match x.get("body") {
        None => "",
        Some(v) => v.as_str().ok_or(BAD)?,
    };
    let fmt = text(x, "format")?;
    let target = if c == "peerlist" && fmt == "mp4" {
        "png"
    } else {
        fmt
    };
    if !limits[4].as_array().unwrap().iter().any(|v| v == target) {
        return Err("UNSUPPORTED_FORMAT");
    }
    let raw = raw_urls(body);
    if c == "hashnode" && raw != 0 {
        return Err("RAW_URL");
    }
    let warn = c == "youtube" && x["phone_verified"] != true;
    let mut out = json!({"ok":true,"status":"PASS","channel":c,"format":target,"action":if target==fmt{"KEEP"}else{"PNG_CARD"},"raw_url_count":raw,"warnings":if warn{vec!["PHONE_UNVERIFIED_LINKS_NOT_CLICKABLE"]}else{vec![]},"thumbnail":if warn{"AUTO"}else{"DEFAULT"}});
    if !pack {
        return Ok(out);
    }
    let alt = x["alt"].as_str().unwrap_or("");
    if body.trim().is_empty() || alt.trim().is_empty() {
        return Err("MISSING_TEXT");
    }
    let mut sizes = vec![];
    for k in ["width", "height", "bytes"] {
        let v = x[k].as_u64().ok_or(BAD)?;
        if !(1..=9007199254740991).contains(&v) {
            return Err(BAD);
        }
        sizes.push(v);
    }
    let count = if c == "x" {
        weight(body)?
    } else {
        body.encode_utf16().count()
    };
    let limit = limits[3].as_u64().unwrap();
    if limit != 0 && count as u64 > limit {
        return Err("TEXT_LIMIT");
    }
    if fmt == target && sizes[2] > limits[2].as_u64().unwrap() {
        return Err("SIZE_LIMIT");
    }
    if fmt == target
        && (sizes[0] > limits[0].as_u64().unwrap() || sizes[1] > limits[1].as_u64().unwrap())
    {
        out["action"] = json!("RESIZE")
    }
    let status = if out["action"] == "KEEP" {
        "READY"
    } else {
        "CONVERT"
    };
    let pack = json!({"body":body,"alt":alt,"count":count,"limit":limit,"max_width":limits[0],"max_height":limits[1],"max_bytes":limits[2],"status":status});
    out.as_object_mut()
        .unwrap()
        .extend(pack.as_object().unwrap().clone());
    Ok(out)
}
fn publish(x: &V, p: &V) -> R {
    let c = text(x, "channel")?;
    if c == "x" || x["metered"] != false {
        return Err("METERED_OR_UNKNOWN");
    }
    if !matches!(
        c,
        "github_discussions" | "github_profile_readme" | "hashnode"
    ) {
        return Err("NO_API");
    }
    if [
        "api_available",
        "authenticated",
        "token_available",
        "write_scope",
    ]
    .iter()
    .any(|k| x[k] != true)
    {
        return Err("UNVERIFIED_ACCESS");
    }
    if c == "hashnode" && x["pro"] != true {
        return Err("PRO_REQUIRED");
    }
    let body = text(x, "body")?;
    let title = text(x, "title")?;
    if body.trim().is_empty() || title.trim().is_empty() {
        return Err("MISSING_TEXT");
    }
    let (url, payload, method) = if c == "github_profile_readme" {
        let owner = text(x, "owner")?;
        let sha = text(x, "sha")?;
        if !matches(owner, "^[a-zA-Z0-9-]{1,39}$") || !matches(sha, "^[a-f0-9]{40}$") {
            return Err(BAD);
        }
        (
            format!("https://api.github.com/repos/{owner}/{owner}/contents/README.md"),
            json!({"message":title,"content":STANDARD.encode(body),"sha":sha}),
            "PUT",
        )
    } else {
        let (url, key, input) = if c == "hashnode" {
            if raw_urls(body) > 0 {
                return Err("RAW_URL");
            }
            (
                "https://gql.hashnode.com",
                "hashnode",
                json!({"publicationId":x["publication_id"],"title":title,"contentMarkdown":body}),
            )
        } else {
            (
                "https://api.github.com/graphql",
                "github",
                json!({"repositoryId":x["repository_id"],"categoryId":x["category_id"],"body":body,"title":title}),
            )
        };
        if input
            .as_object()
            .unwrap()
            .values()
            .any(|v| v.as_str().unwrap_or("").trim().is_empty())
        {
            return Err(BAD);
        }
        (
            url.to_owned(),
            json!({"query":p[key],"variables":{"input":input}}),
            "POST",
        )
    };
    Ok(
        json!({"ok":true,"status":"READY","url":url,"payload":payload,"method":method,"published":false}),
    )
}
fn run() -> R {
    let p: V = serde_json::from_str(include_str!("policy.json")).unwrap();
    let args: Vec<_> = env::args().skip(1).collect();
    if args.len() != 4 || args[0] != "run" || args[2] != "--input" {
        return Err(BAD);
    }
    let mut data = vec![];
    if args[3] == "-" {
        io::stdin()
            .take(2000001)
            .read_to_end(&mut data)
            .map_err(|_| BAD)?;
    } else {
        data = args[3].as_bytes().to_vec()
    }
    if data.len() > 2000000 {
        return Err(BAD);
    }
    let x: V = serde_json::from_slice(&data).map_err(|_| BAD)?;
    if !x.is_object() {
        return Err(BAD);
    }
    match p["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .position(|v| v == &args[1])
    {
        Some(0) => parity(&x),
        Some(1) => offer(&x),
        Some(i @ 2..=3) => media(&x, &p, i == 3),
        Some(4) => publish(&x, &p),
        _ => Err(BAD),
    }
}
fn main() {
    let result = run().unwrap_or_else(|e| json!({"ok":false,"error":e,"status":"HOLD"}));
    writeln!(io::stdout(), "{result}").unwrap();
    if result["ok"] != true {
        std::process::exit(2)
    }
}
