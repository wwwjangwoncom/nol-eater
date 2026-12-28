use serde_json::{json, Value as V};
use std::io::{self, BufRead};
fn core(q: V) -> V {
    let op = q["op"].as_str().unwrap();
    let (a, b) = (&q["a"], &q["b"]);
    if op == "diff" {
        let (x, y) = (
            a.as_str().unwrap().as_bytes(),
            b.as_str().unwrap().as_bytes(),
        );
        if x == y {
            return json!(-1);
        }
        return json!(x.iter().zip(y).take_while(|(a, b)| a == b).count() / 2);
    }
    if op == "limit" {
        return json!(a
            .as_array()
            .unwrap()
            .iter()
            .enumerate()
            .find(|(i, x)| x.as_i64() > b[*i].as_i64())
            .map_or(-1, |(i, _)| i as i64));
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
            return json!(out);
        }
        "etl" => {
            return json!(rows()
                .iter()
                .map(|r| keys()
                    .iter()
                    .map(|i| &r[i.as_u64().unwrap() as usize])
                    .collect::<Vec<_>>())
                .collect::<Vec<_>>())
        }
        "images" => {
            return json!(rows()
                .iter()
                .map(|r| json!([
                    r[0],
                    r[1],
                    r[2],
                    r[1].as_u64().unwrap() * r[2].as_u64().unwrap()
                ]))
                .collect::<Vec<_>>())
        }
        "qa" => {
            return hits(&|x| {
                let s = x.as_str().unwrap();
                s.ends_with([' ', '\t']) || s.starts_with("<<<<<<<") || s.starts_with(">>>>>>>")
            })
        }
        "sql" => return hits(&|x| keys().contains(x)),
        "api" => {
            return json!([
                rows()
                    .iter()
                    .filter(|x| !keys().contains(x))
                    .collect::<Vec<_>>(),
                keys()
                    .iter()
                    .filter(|x| !rows().contains(x))
                    .collect::<Vec<_>>()
            ])
        }
        "index" => {
            return json!(keys()
                .iter()
                .map(|w| json!([w, hits(&|x| x.as_array().unwrap().contains(w))]))
                .collect::<Vec<_>>())
        }
        "release" => {
            return json!(rows()
                .iter()
                .map(|x| x.as_str().unwrap())
                .filter(|s| !s.starts_with("Merge "))
                .map(|s| format!("- {}", s))
                .collect::<Vec<_>>())
        }
        "secrets" => {
            return hits(&|x| {
                keys()
                    .iter()
                    .any(|k| x.as_str().unwrap().contains(k.as_str().unwrap()))
            })
        }
        "flaky" => {
            return hits(&|x| {
                let r = x.as_array().unwrap();
                r.contains(&json!("pass")) && r.contains(&json!("fail"))
            })
        }
        _ => (),
    }
    if op == "migrate" {
        let mut i = b[0].as_i64().unwrap();
        let dst = b[1].as_i64().unwrap();
        let fields = ["", "text", "value", "payload"];
        let mut out = vec![];
        let val = &a[fields[i as usize]];
        while i != dst {
            i += (dst - i).signum();
            out.push(json!({(fields[i as usize]):val}));
        }
        return json!(out);
    }
    panic!("{}", op)
}
fn main() {
    for l in io::stdin().lock().lines() {
        println!("{}", core(serde_json::from_str(&l.unwrap()).unwrap()));
    }
}
