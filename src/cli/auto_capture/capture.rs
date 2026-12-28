use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    env, fs,
    io::{self, Read, Write},
    path::Path,
};
const NODE: &str = "universe.auto_capture.v1";
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
fn sha(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
fn atomic(dest: &str, data: &[u8]) -> Result<()> {
    let tmp = format!("{dest}.tmp");
    let mut file = fs::File::create_new(&tmp)?;
    let written = file.write_all(data).and_then(|_| file.sync_all());
    drop(file);
    if let Err(e) = written.and_then(|_| fs::rename(&tmp, dest)) {
        fs::remove_file(&tmp)?;
        return Err(e.into());
    }
    Ok(())
}
use serde_json::Value as V;
use std::collections::BTreeMap;
type Events = BTreeMap<String, (V, String)>;
fn check(ok: bool) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err("invalid".into())
    }
}
fn strings(a: &V) -> Result<BTreeSet<String>> {
    let mut result = BTreeSet::new();
    for v in a.as_array().ok_or("array")? {
        let s = v.as_str().ok_or("string")?;
        check(!s.is_empty())?;
        result.insert(s.to_owned());
    }
    Ok(result)
}
fn row(x: &V, source: &str, digest: &str) -> Result<V> {
    let title = x["title"].as_str().ok_or("title")?;
    check(!title.trim().is_empty())?;
    let domain = x
        .get("domain")
        .unwrap_or(&json!("other"))
        .as_str()
        .ok_or("domain")?
        .to_owned();
    let suggested = title
        .to_lowercase()
        .split(|c: char| !c.is_ascii_alphanumeric())
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join("-");
    let slug = x["slug"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or(if suggested.is_empty() {
            "task"
        } else {
            &suggested[..suggested.len().min(64)]
        });
    for token in [domain.as_str(), slug] {
        check(
            (1..=64).contains(&token.len())
                && token
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == 45 || b == 95),
        )?;
    }
    let h = match x.get("source_sha256") {
        Some(v) => v.as_str().ok_or("sha")?,
        None => digest,
    };
    check(
        h.len() == 64
            && h.bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()),
    )?;
    let sources = strings(
        x.get("sources")
            .unwrap_or(&json!([x.get("source").unwrap_or(&json!(source))])),
    )?;
    check(!sources.is_empty())?;
    let parents = strings(
        x.get("parents")
            .unwrap_or(&json!(x.get("parent_id").into_iter().collect::<Vec<_>>())),
    )?;
    Ok(
        json!({"node_id":format!("{domain}.{slug}.{}",&h[..12]),"domain":domain,"slug":slug,"title":title,"source_sha256":h,"sources":sources,"parents":parents}),
    )
}
fn scan(root: &Path, base: &Path, ledger: &Path, events: &mut Events) -> Result<()> {
    check(!root.is_symlink())?;
    for entry in fs::read_dir(root)? {
        let e = entry?;
        let p = e.path();
        let typ = e.file_type()?;
        let name = e.file_name().to_string_lossy().to_ascii_lowercase();
        if typ.is_dir() && name != ".git" {
            scan(&p, base, ledger, events)?
        } else if typ.is_file() && (name.ends_with(".md") || name.ends_with(".json")) {
            if ledger.exists() && p.canonicalize()? == ledger.canonicalize()? {
                continue;
            }
            let data = fs::read_to_string(&p)?;
            let mut x = json!({});
            if name.ends_with(".md") {
                for line in data.lines() {
                    if let Some((k, v)) = line.split_once(':') {
                        if matches!(k, "title" | "status" | "slug" | "domain" | "parent_id") {
                            x[k] = json!(v.trim());
                        }
                    }
                    if line.starts_with("# ") && x.get("title").is_none() {
                        x["title"] = json!(line[2..].trim());
                    }
                }
            } else {
                x = serde_json::from_str(&data)?
            }
            events.insert(
                p.strip_prefix(base)?
                    .to_str()
                    .ok_or("path")?
                    .replace('\\', "/"),
                (x, sha(data.as_bytes())),
            );
        }
    }
    Ok(())
}
fn run() -> Result<()> {
    let mut args = env::args().skip(1);
    let mut ledger = String::from("capture.json");
    let mut out = None;
    let mut pos = vec![];
    while let Some(a) = args.next() {
        match a.as_str() {
            "--ledger" => ledger = args.next().ok_or("ledger")?,
            "--out" => out = Some(args.next().ok_or("output")?),
            _ => pos.push(a),
        }
    }
    let cmd = pos.first().ok_or("command")?.as_str();
    let path = Path::new(&ledger);
    check(!path.is_symlink())?;
    if let Some(ref dest) = out {
        let target = Path::new(dest);
        check(
            cmd == "export-graph"
                && !target.is_symlink()
                && std::path::absolute(target)? != std::path::absolute(path)?
                && !(path.exists()
                    && target.exists()
                    && target.canonicalize()? == path.canonicalize()?),
        )?;
    }
    let old = if path.try_exists()? {
        fs::read_to_string(path)?
    } else {
        "{}\n".into()
    };
    let mut rows: V = serde_json::from_str(&old)?;
    check(format!("{rows}\n") == old)?;
    let mut by_hash = BTreeMap::new();
    for (k, v) in rows.as_object().ok_or("object")? {
        check(
            row(v, "", "")? == *v
                && v["node_id"] == *k
                && by_hash
                    .insert(v["source_sha256"].to_string(), k.clone())
                    .is_none(),
        )?;
    }
    let mut events = Events::new();
    match cmd {
        "record" if pos.len() == 2 && pos[1] == "--stdin" => {
            let mut input = vec![];
            io::stdin().read_to_end(&mut input)?;
            events.insert(
                "stdin".into(),
                (serde_json::from_slice(&input)?, sha(&input)),
            );
        }
        "scan-handoffs" if pos.len() <= 2 => {
            let root = Path::new(pos.get(1).map_or("handoffs", String::as_str));
            scan(root, root, path, &mut events)?;
        }
        "status" | "export-graph" if pos.len() == 1 => (),
        _ => return Err("arguments".into()),
    }
    let (mut completed, mut added, mut updated, mut reused) = (0, 0, 0, 0);
    for (source, (x, h)) in &events {
        check(x.is_object())?;
        if cmd == "scan-handoffs"
            && !matches!(x["status"].as_str(), Some("completed" | "done" | "완료"))
        {
            continue;
        }
        completed += 1;
        let r = row(x, source, h)?;
        let hash = r["source_sha256"].to_string();
        if let Some(key) = by_hash.get(&hash) {
            let prev = &mut rows[key]["sources"];
            let mut merged = strings(prev)?;
            merged.extend(strings(&r["sources"])?);
            if *prev == json!(merged) {
                reused += 1
            } else {
                *prev = json!(merged);
                updated += 1
            }
        } else {
            let id = r["node_id"].as_str().unwrap().to_owned();
            check(rows.get(&id).is_none())?;
            by_hash.insert(hash, id.clone());
            rows[id] = r;
            added += 1
        }
    }
    let raw = format!("{rows}\n");
    if raw != old {
        atomic(&ledger, raw.as_bytes())?
    }
    let n = by_hash.len();
    let mut result = json!({"ok":true,"node_id":NODE,"total":n,"added":added,"updated":updated,"reused":reused,"scanned":events.len(),"completed":completed,"ledger_written":raw!=old,"ledger_sha256":sha(raw.as_bytes())});
    if cmd == "export-graph" {
        let mut nodes = vec![];
        let mut edges = vec![];
        for (i, (id, r)) in rows.as_object().unwrap().iter().enumerate() {
            nodes.push(json!({"id":id,"domain":r["domain"],"title":r["title"],"ring":i%3+1,"angle_mdeg":(i/3)*360000/((n+2-i%3)/3)}));
            for parent in strings(&r["parents"])? {
                if &parent != id && rows.get(&parent).is_some() {
                    edges.push(json!({"from":parent,"kind":"PARENT","to":id}));
                }
            }
        }
        let graph = json!({"nodes":nodes,"edges":edges});
        let encoded = format!("{graph}\n");
        result["graph_sha256"] = json!(sha(encoded.as_bytes()));
        result["orphan_edges"] = json!(0);
        if let Some(dest) = out {
            atomic(&dest, encoded.as_bytes())?
        } else {
            result["graph"] = graph;
        }
    }
    println!("{result}");
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        println!("{}", json!({"ok":false}));
        std::process::exit(if e.is::<io::Error>() { 3 } else { 2 })
    }
}
