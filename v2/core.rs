use serde_json::{Value as V,json};
use sha2::{Digest,Sha256};
use std::io::{self,BufRead};
type R=Result<V,&'static str>;
fn sha(s:&str)->String{format!("{:x}",Sha256::digest(s.as_bytes()))}
fn st(v:&V)->Result<&str,&'static str>{v.as_str().ok_or("INVALID")}
fn core(q:&V)->R{
 let op=st(&q["op"])?;
 if op=="init"{
 let mut rows=vec![];
 for(k,v)in q["files"].as_object().ok_or("INVALID")?{rows.push(json!({"id":format!("f{}",&sha(k)[..16]),"path":k,"op":"sha","value":v,"deps":[]}));}
 return Ok(json!(rows))
 }
 if op=="lock"{return Ok(json!(sha(&q["manifest"].to_string())))}
 if op=="run"{let n=&q["node"];if n["op"]!="sha"{return Err("INVALID")}return Ok(json!({"id":n["id"],"result":sha(st(&n["value"])?) }))}
 if op=="bench"{if q["before"]!=q["after"]{return Err("DIVERGED")}return Ok(json!({"same":true,"count":q["after"].as_array().ok_or("INVALID")?.len(),"digest":sha(&q["after"].to_string())}))}

 if op=="mcp"{let h=sha(st(&q["text"])?);if q.get("expected").is_some_and(|e|e!=&h){return Err("HASH_MISMATCH")}return Ok(json!({"sha256":h}))}

 if op=="plan"{
 use std::collections::{BTreeMap,BTreeSet};
 let mut deps=BTreeMap::new();
 for n in q["nodes"].as_array().ok_or("INVALID")?{
 let ds=n["deps"].as_array().ok_or("INVALID")?.iter().map(st).collect::<Result<BTreeSet<_>,_>>()?;
 if deps.insert(st(&n["id"])?,ds).is_some(){return Err("DUPLICATE")}
 }
 if deps.values().flatten().any(|d|!deps.contains_key(d)){return Err("ORPHAN")}
 let mut layers=vec![];
 while !deps.is_empty(){
 let ready=deps.iter().filter(|(_,ds)|ds.is_empty()).map(|(k,_)|*k).collect::<BTreeSet<_>>();
 if ready.is_empty(){return Err("CYCLE")}
 for k in &ready{deps.remove(k);}
 for ds in deps.values_mut(){ds.retain(|k|!ready.contains(k));}
 layers.push(ready);
 }
 return Ok(json!(layers))
 }
 if op=="eval"{
 let mut s=st(&q["value"])?.to_owned();
 for v in q["inputs"].as_array().ok_or("INVALID")?{s.push_str(st(v)?);}
 return match st(&q["kind"])?{
 "sha"=>Ok(json!(sha(&s))),"join"=>Ok(json!(s)),"check" if q["inputs"]==json!([q["value"]])=>Ok(json!(s)),"check"|"fail"=>Err("FAULT"),_=>Err("INVALID")}
 }

 if op=="trace_localize"{for r in q["steps"].as_array().ok_or("INVALID")?{if r["ok"]!=true||r["expected"]!=r["actual"]{return Ok(r["id"].clone())}}return Ok(V::Null)}
 if op=="cache_keys"{return Ok(json!(q["rows"].as_array().ok_or("INVALID")?.iter().map(|r|sha(&format!("v2.1:{}",r))).collect::<Vec<_>>()))}
 if op=="prompt.codex_4lang_pack.v1"{
 let join=|k:&str,sep:&str|->Result<String,&'static str>{Ok(q[k].as_array().ok_or("INVALID")?.iter().map(st).collect::<Result<Vec<_>,_>>()?.join(sep))};
 let text=format!("BASE {}\nBRANCH {}\nPROTECT {}\n{}\nPython JS Rust C++ 4/4 SHA-256 or HOLD\nPrivate Drive + verify download + Notion {}",st(&q["base"])?,st(&q["branch"])?,join("protected",",")?,join("contracts","\n")?,st(&q["db"])?);
 return Ok(json!({"sha256":sha(&text),"text":text}))
 }
 if op=="demo.visual_gate.v1"{
 for d in ["desktop","mobile"]{for k in ["label_overlaps","clipping_count","console_errors","external_requests","missing_cta"]{if q["viewports"][d][k]!=0{return Err("VISUAL_FAILURE")}}}
 return Ok(json!("PASS"))
 }
 if op=="community.engage_checklist.v1"{
 if q["liked"]!=true||q["replied"]!=true||(q["followed"]!=true&&q["followed"]!="not_available"){return Err("INCOMPLETE_ENGAGEMENT")}
 return Ok(json!("PASS"))
 }
 if op=="deploy.pages_safe.v1"{
 let files=q["changed_files"].as_array().ok_or("INVALID")?;
 for p in files{
 let path=st(p)?;
 if !regex::Regex::new(r"^[A-Za-z0-9_./-]+$").unwrap().is_match(path)||path.split('/').any(|s|matches!(s,""|"."|".."|".git"))||!q["allowed_paths"].as_array().ok_or("INVALID")?.iter().filter_map(V::as_str).any(|s|s.ends_with('/')&&path.starts_with(s)){return Err("PROTECTED_PATH_TOUCHED")}
 }
 if files.is_empty()||q["visual_pass"]!=true{return Err("VISUAL_FAILURE")}
 let marker=st(&q["expected_marker"])?;
 if !st(&q["live_url"])?.starts_with("https://")||q["status"]!=200||marker.is_empty()||!st(&q["body"])?.contains(marker){return Err("ROLLBACK_REQUIRED")}
 return Ok(json!("PASS"))
 }

 if op=="verify_pack"{
 let msg=q["manifest"].to_string();let h=sha(&msg);
 if q["sha256"]!=h{return Err("HASH_MISMATCH")}
 fn decode(s:&str)->Result<Vec<u8>,&'static str>{
 if !s.is_ascii()||s.len()%2!=0{return Err("BAD_SIGNATURE")}
 (0..s.len()).step_by(2).map(|i|u8::from_str_radix(&s[i..i+2],16).map_err(|_|"BAD_SIGNATURE")).collect()
 }
 ring::signature::UnparsedPublicKey::new(&ring::signature::ECDSA_P256_SHA256_FIXED,decode(st(&q["public"])?)?).verify(msg.as_bytes(),&decode(st(&q["signature"])?)?).map_err(|_|"BAD_SIGNATURE")?;
 return Ok(json!(h))
 }
 if op=="registry"{
 let mut m=q["entries"].as_object().ok_or("INVALID")?.clone();let k=st(&q["name"])?;
 if q["connect"]==true{m.insert(k.into(),q["digest"].clone());}else{m.remove(k);}
 return Ok(json!(m))
 }

 if op=="guard"{
 let token=regex::Regex::new("^[A-Za-z0-9_-][A-Za-z0-9_.-]*$").unwrap();
 let dev=regex::Regex::new(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$").unwrap();
 for v in q["paths"].as_array().ok_or("INVALID")?{for t in st(v)?.split('/'){if !token.is_match(t)||t.ends_with('.')||dev.is_match(t){return Err("PATH")}}}
 if !matches!(st(&q["kind"])?,"sha"|"join"|"check"){return Err("DENIED")}
 return Ok(json!("PASS"))
 }

 Err("INVALID")
}
fn main(){
 for line in io::stdin().lock().split(b'\n'){
 let result=line.ok().and_then(|s|serde_json::from_slice::<V>(&s).ok()).ok_or("INVALID").and_then(|q|core(&q));
 println!("{}",match result{Ok(v)=>json!({"ok":true,"value":v}),Err(e)=>json!({"ok":false,"error":e})});
 }
}
