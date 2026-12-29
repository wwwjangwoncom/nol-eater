use serde_json::{Value as V,json};
use sha2::{Digest,Sha256};
use std::io::{self,BufRead};
type R=Result<V,&'static str>;
const MAX_SAFE_INT:i64=9007199254740991;
fn sha(s:&str)->String{format!("{:x}",Sha256::digest(s.as_bytes()))}
fn st(v:&V)->Result<&str,&'static str>{v.as_str().ok_or("INVALID")}
fn canon_v1(v:&V)->Result<String,&'static str>{
 match v{
  V::Null=>Ok("null".into()),
  V::Bool(b)=>Ok(if *b{"true"}else{"false"}.into()),
  V::Number(n)=>{
   if let Some(i)=n.as_i64(){
    if (-MAX_SAFE_INT..=MAX_SAFE_INT).contains(&i){return Ok(i.to_string())}
    return Err("INVALID")
   }
   if let Some(u)=n.as_u64(){
    if u<=MAX_SAFE_INT as u64{return Ok(u.to_string())}
    return Err("INVALID")
   }
   if let Some(f)=n.as_f64(){
    if f.is_finite()&&f.fract()==0.0&&f>=-(MAX_SAFE_INT as f64)&&f<=(MAX_SAFE_INT as f64){
     return Ok((f as i64).to_string())
    }
   }
   Err("INVALID")
  }
  V::String(s)=>serde_json::to_string(s).map_err(|_|"INVALID"),
  V::Array(a)=>{
   let mut parts=Vec::with_capacity(a.len());
   for x in a{parts.push(canon_v1(x)?);}
   Ok(format!("[{}]",parts.join(",")))
  }
  V::Object(m)=>{
   let mut keys:Vec<&String>=m.keys().collect();
   keys.sort();
   let mut parts=Vec::with_capacity(keys.len());
   for k in keys{
    let ks=serde_json::to_string(k).map_err(|_|"INVALID")?;
    parts.push(format!("{}:{}",ks,canon_v1(&m[k])?));
   }
   Ok(format!("{{{}}}",parts.join(",")))
  }
 }
}
fn eval_frame_v1(val:&str,inputs:&[&str])->String{
 let mut h=Sha256::new();
 h.update(b"NOL-EVAL-SHA-FRAME-V1:");
 h.update(format!("{}:",val.len()).as_bytes());
 h.update(val.as_bytes());
 h.update(format!("{}:",inputs.len()).as_bytes());
 for x in inputs{
  h.update(format!("{}:",x.len()).as_bytes());
  h.update(x.as_bytes());
 }
 format!("{:x}",h.finalize())
}
fn core(q:&V)->R{
 let op=st(&q["op"])?;
 if op=="init"{
 let mut rows=vec![];
 for(k,v)in q["files"].as_object().ok_or("INVALID")?{rows.push(json!({"id":format!("f{}",&sha(k)[..16]),"path":k,"op":"sha","value":v,"deps":[]}));}
 return Ok(json!(rows))
 }
 if op=="canonical.v1"{
  let v=q.get("value").ok_or("INVALID")?;
  let c=canon_v1(v)?;
  return Ok(json!({"canonical":c,"sha256":sha(&c)}))
 }
 if op=="lock"{
  if let Some(cv)=q.get("canonical_version"){
   if st(cv)?!="v1"{return Err("INVALID")}
   return Ok(json!(sha(&canon_v1(q.get("manifest").ok_or("INVALID")?)?)))
  }
  return Ok(json!(sha(&q["manifest"].to_string())))
 }
 if op=="run"{let n=&q["node"];if n["op"]!="sha"{return Err("INVALID")}return Ok(json!({"id":n["id"],"result":sha(st(&n["value"])?) }))}
 if op=="bench"{if q["before"]!=q["after"]{return Err("DIVERGED")}return Ok(json!({"same":true,"count":q["after"].as_array().ok_or("INVALID")?.len(),"digest":sha(&q["after"].to_string())}))}

 if op=="mcp"{let h=sha(st(&q["text"])?);if q.get("expected").is_some_and(|e|e!=&h){return Err("HASH_MISMATCH")}return Ok(json!({"sha256":h}))}

 if op=="plan"{
 use std::collections::{HashMap,HashSet};
 let nodes=q["nodes"].as_array().ok_or("INVALID")?;
 let mut id_to_idx:HashMap<&str,usize>=HashMap::with_capacity(nodes.len());
 let mut ids:Vec<&str>=Vec::with_capacity(nodes.len());
 let mut raw_deps:Vec<HashSet<&str>>=Vec::with_capacity(nodes.len());
 for n in nodes{
  let ds=n["deps"].as_array().ok_or("INVALID")?.iter().map(st).collect::<Result<HashSet<_>,_>>()?;
  let id=st(&n["id"])?;
  if id_to_idx.insert(id,ids.len()).is_some(){return Err("DUPLICATE")}
  ids.push(id);
  raw_deps.push(ds);
 }
 let mut adj:Vec<Vec<usize>>=vec![Vec::new();ids.len()];
 let mut indeg:Vec<usize>=Vec::with_capacity(ids.len());
 for (i,ds) in raw_deps.into_iter().enumerate(){
  indeg.push(ds.len());
  for d in ds{
   let &di=id_to_idx.get(d).ok_or("ORPHAN")?;
   adj[di].push(i);
  }
 }
 let mut ready:Vec<usize>=(0..ids.len()).filter(|&i|indeg[i]==0).collect();
 ready.sort_unstable_by(|&a,&b|ids[a].cmp(ids[b]));
 let mut layers:Vec<Vec<&str>>=Vec::new();
 let mut visited=0usize;
 while !ready.is_empty(){
  visited+=ready.len();
  layers.push(ready.iter().map(|&i|ids[i]).collect());
  let mut next_ready:Vec<usize>=Vec::new();
  for u in ready{
   for &v in &adj[u]{
    indeg[v]-=1;
    if indeg[v]==0{next_ready.push(v);}
   }
  }
  next_ready.sort_unstable_by(|&a,&b|ids[a].cmp(ids[b]));
  ready=next_ready;
 }
 if visited!=ids.len(){return Err("CYCLE")}
 return Ok(json!(layers))
 }
 if op=="eval"{
  if let Some(hv)=q.get("hash_version"){
   if st(hv)?!="framed-v1"{return Err("INVALID")}
   let val=st(q.get("value").ok_or("INVALID")?)?;
   let inp_arr=q.get("inputs").and_then(V::as_array).ok_or("INVALID")?;
   let mut inputs=Vec::with_capacity(inp_arr.len());
   for v in inp_arr{inputs.push(st(v)?);}
   let kind=st(q.get("kind").ok_or("INVALID")?)?;
   if kind=="fail"{return Err("FAULT")}
   if !matches!(kind,"sha"|"join"|"check"){return Err("INVALID")}
   if kind=="check"&&inputs.as_slice()!=[val]{return Err("FAULT")}
   if kind=="sha"{return Ok(json!(eval_frame_v1(val,&inputs)))}
   let mut s=val.to_owned();for x in inputs{s.push_str(x);}
   return Ok(json!(s))
  }
  let mut s=st(&q["value"])?.to_owned();
  for v in q["inputs"].as_array().ok_or("INVALID")?{s.push_str(st(v)?);}
  return match st(&q["kind"])?{
  "sha"=>Ok(json!(sha(&s))),"join"=>Ok(json!(s)),"check" if q["inputs"]==json!([q["value"]])=>Ok(json!(s)),"check"|"fail"=>Err("FAULT"),_=>Err("INVALID")}
 }

 if op=="trace_localize"{for r in q["steps"].as_array().ok_or("INVALID")?{if r["ok"]!=true||r["expected"]!=r["actual"]{return Ok(r["id"].clone())}}return Ok(V::Null)}
 if op=="cache_keys"{
  if let Some(cv)=q.get("canonical_version"){
   if st(cv)?!="v1"{return Err("INVALID")}
   let mut out=vec![];
   for r in q["rows"].as_array().ok_or("INVALID")?{out.push(sha(&format!("v2.1:{}",canon_v1(r)?)));}
   return Ok(json!(out))
  }
  return Ok(json!(q["rows"].as_array().ok_or("INVALID")?.iter().map(|r|sha(&format!("v2.1:{}",r))).collect::<Vec<_>>()))
 }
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
// The input has been syntax-validated by serde_json; detect duplicate decoded keys.
fn exact_integer_token(token:&str)->bool{
 let (mant,exp)=token.split_once(['e','E']).unwrap_or((token,"0"));
 let (whole,frac)=mant.trim_start_matches('-').split_once('.').unwrap_or((mant.trim_start_matches('-'),""));
 let digits=format!("{}{}",whole,frac);let mut d=digits.trim_start_matches('0').to_owned();if d.is_empty(){return true;}
 let e=match exp.parse::<i64>(){Ok(n)=>n,Err(_)=>return false};let shift=match e.checked_sub(frac.len() as i64){Some(n)=>n,None=>return false};
 if shift<0{let n=shift.unsigned_abs();if n>d.len() as u64||!d[d.len()-n as usize..].bytes().all(|c|c==b'0'){return false;}d.truncate(d.len()-n as usize);}
 else{if shift>16||d.len()+shift as usize>16{return false;}d.push_str(&"0".repeat(shift as usize));}
 d.len()<16||(d.len()==16&&d.as_str()<="9007199254740991")
}
fn unique_json(raw:&str,exact:bool)->Result<(), &'static str>{
 let b=raw.as_bytes();let mut stack:Vec<std::collections::HashSet<String>>=Vec::new();let mut i=0;
 while i<b.len(){ match b[i]{
  b'{' => {stack.push(std::collections::HashSet::new());i+=1;},
  b'}' => {stack.pop();i+=1;},
  b'"' => {let start=i;i+=1;while i<b.len(){let c=b[i];i+=1;if c==b'\\'{i+=1;continue;}if c==b'"'{break;}}
   let mut j=i;while j<b.len()&&b[j].is_ascii_whitespace(){j+=1;}
   if b.get(j)==Some(&b':'){let key=serde_json::from_slice::<String>(&b[start..i]).map_err(|_|"INVALID")?;if !stack.last_mut().ok_or("INVALID")?.insert(key){return Err("INVALID");}}
  },
  b'-'|b'0'..=b'9' if exact=>{let start=i;i+=1;while i<b.len()&&matches!(b[i],b'0'..=b'9'|b'.'|b'e'|b'E'|b'+'|b'-'){i+=1;}if !exact_integer_token(&raw[start..i]){return Err("INVALID");}},
  _=>i+=1,
 }} Ok(())
}
fn parse_unique(raw:&[u8])->Result<V,&'static str>{let q=serde_json::from_slice::<V>(raw).map_err(|_|"INVALID")?;unique_json(std::str::from_utf8(raw).map_err(|_|"INVALID")?,q["op"]=="canonical.v1"||q.get("canonical_version").is_some())?;Ok(q)}

fn main(){
 for line in io::stdin().lock().split(b'\n'){
 let result=line.ok().and_then(|s|parse_unique(&s).ok()).ok_or("INVALID").and_then(|q|core(&q));
 println!("{}",match result{Ok(v)=>json!({"ok":true,"value":v}),Err(e)=>json!({"ok":false,"error":e})});
 }
}
