use serde_json::{json, Value as V};
use std::io::{self, BufRead};
fn core(q: V) -> Result<V, &'static str> {
    let op = q["op"].as_str().ok_or("INVALID")?;
    let (a, b) = (&q["a"], &q["b"]);
    if op == "diff" {
        let (x, y) = (
            a.as_str().unwrap().as_bytes(),
            b.as_str().unwrap().as_bytes(),
        );
        if x == y {
            return Ok(json!(-1));
        }
        return Ok(json!(x.iter().zip(y).take_while(|(a, b)| a == b).count() / 2));
    }
    if op == "limit" {
        return Ok(json!(a
            .as_array()
            .unwrap()
            .iter()
            .enumerate()
            .find(|(i, x)| x.as_i64() > b[*i].as_i64())
            .map_or(-1, |(i, _)| i as i64)));
    }
    let rows = || a.as_array().unwrap();
    let keys = || b.as_array().unwrap();
    let hits = |f: &dyn Fn(&V) -> bool| {
        json!(rows()
            .iter()
            .enumerate()
            .filter(|(_, x)| f(x))
            .map(|(i, _)| i)
            .collect::<Vec<_>>())
    };
    match op {
        "logs" => {
            let mut out: Vec<(&V, usize)> = vec![];
            for x in rows() {
                if let Some(last) = out.last_mut().filter(|r| r.0 == x) {
                    last.1 += 1
                } else {
                    out.push((x, 1))
                }
            }
            return Ok(json!(out));
        }
        "etl" => {
            return Ok(json!(rows()
                .iter()
                .map(|r| keys()
                    .iter()
                    .map(|i| &r[i.as_u64().unwrap() as usize])
                    .collect::<Vec<_>>())
                .collect::<Vec<_>>()))
        }
        "images" => {
            return Ok(json!(rows()
                .iter()
                .map(|r| json!([
                    r[0],
                    r[1],
                    r[2],
                    r[1].as_u64().unwrap() * r[2].as_u64().unwrap()
                ]))
                .collect::<Vec<_>>()))
        }
        "qa" => {
            return Ok(hits(&|x| {
                let s = x.as_str().unwrap();
                s.ends_with([' ', '\t']) || s.starts_with("<<<<<<<") || s.starts_with(">>>>>>>")
            }))
        }
        "sql" => return Ok(hits(&|x| keys().contains(x))),
        "api" => {
            return Ok(json!([
                rows()
                    .iter()
                    .filter(|x| !keys().contains(x))
                    .collect::<Vec<_>>(),
                keys()
                    .iter()
                    .filter(|x| !rows().contains(x))
                    .collect::<Vec<_>>()
            ]))
        }
        "index" => {
            return Ok(json!(keys()
                .iter()
                .map(|w| json!([w, hits(&|x| x.as_array().unwrap().contains(w))]))
                .collect::<Vec<_>>()))
        }
        "release" => {
            return Ok(json!(rows()
                .iter()
                .map(|x| x.as_str().unwrap())
                .filter(|s| !s.starts_with("Merge "))
                .map(|s| format!("- {}", s))
                .collect::<Vec<_>>()))
        }
        "secrets" => {
            return Ok(hits(&|x| {
                keys()
                    .iter()
                    .any(|k| x.as_str().unwrap().contains(k.as_str().unwrap()))
            }))
        }
        "flaky" => {
            return Ok(hits(&|x| {
                let r = x.as_array().unwrap();
                r.contains(&json!("pass")) && r.contains(&json!("fail"))
            }))
        }
        _ => (),
    }
    if op == "migrate" {
        let arr = b.as_array().ok_or("INVALID_MIGRATION")?;
        if arr.len() != 2 {
            return Err("INVALID_MIGRATION");
        }
        let major=|v:&V|->Result<i64,&str>{let n=v.as_f64().ok_or("INVALID_MIGRATION")?; if ![1.0,2.0,3.0].contains(&n){return Err("INVALID_MIGRATION")};Ok(n as i64)};
        let mut i = major(&arr[0])?;
        let dst = major(&arr[1])?;
        if !(1..=3).contains(&i) || !(1..=3).contains(&dst) {
            return Err("INVALID_MIGRATION");
        }
        let fields = ["", "text", "value", "payload"];
        let obj = a.as_object().ok_or("INVALID_MIGRATION")?;
        if obj.len() != 1 {
            return Err("INVALID_MIGRATION");
        }
        let val = obj
            .get(fields[i as usize])
            .and_then(V::as_str)
            .ok_or("INVALID_MIGRATION")?;
        let mut out = vec![];
        while i != dst {
            i += (dst - i).signum();
            out.push(json!({(fields[i as usize]):val}));
        }
        return Ok(json!(out));
    }
    Err("INVALID")
}
// The input has been syntax-validated by serde_json; detect duplicate decoded keys.
fn unique_json(raw:&str)->Result<(), &'static str>{
 let b=raw.as_bytes();let mut stack:Vec<std::collections::HashSet<String>>=Vec::new();let mut i=0;
 while i<b.len(){ match b[i]{
  b'{' => {stack.push(std::collections::HashSet::new());i+=1;},
  b'}' => {stack.pop();i+=1;},
  b'"' => {let start=i;i+=1;while i<b.len(){let c=b[i];i+=1;if c==b'\\'{i+=1;continue;}if c==b'"'{break;}}
   let mut j=i;while j<b.len()&&b[j].is_ascii_whitespace(){j+=1;}
   if b.get(j)==Some(&b':'){let key=serde_json::from_slice::<String>(&b[start..i]).map_err(|_|"INVALID")?;if !stack.last_mut().ok_or("INVALID")?.insert(key){return Err("INVALID");}}
  },
  _=>i+=1,
 }} Ok(())
}
fn parse_unique(raw:&[u8])->Result<V,&'static str>{let q=serde_json::from_slice::<V>(raw).map_err(|_|"INVALID")?;unique_json(std::str::from_utf8(raw).map_err(|_|"INVALID")?)?;Ok(q)}

fn main() {
    for l in io::stdin().lock().lines() {
        let res = l
            .ok()
            .and_then(|s| parse_unique(s.as_bytes()).ok())
            .ok_or("INVALID")
            .and_then(|q| {
                std::panic::catch_unwind(|| core(q))
                    .map_err(|_| "INVALID")
                    .and_then(|r| r)
            });
        match res {
            Ok(v) => println!("{}", v),
            Err(e) => println!("{}", json!({"ok": false, "error": e})),
        }
    }
}
