//! Offline decision checks, independent Rust implementation; no I/O or external action.
use regex::Regex;
use serde_json::{json,Value as V,Map};
use sha2::{Sha256,Digest};
use std::collections::{HashSet,BTreeMap};
use unicode_normalization::UnicodeNormalization;
type R<T>=Result<T,String>;
pub const IDS:[&str;4]=["release.asset_pack.v1","release.facts_verify.v1","social.text_weight_check.v1","social.verify_live.v1"];
const POLICY:&str="da2fec7663039fba7841823707057dcc7af8eefb62e47d8b932653778773ee7d";
const HEX:&str=r"[a-f0-9]{64}";
const COMMIT:&str=r"[a-f0-9]{40}";
const IDENT:&str=r"[A-Za-z0-9_.-]{1,80}";
const URL:&str=r"https?://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?";
const MIN:i64=946684800000;
const MAX:i64=253402300799999;
fn fail<T>()->R<T>{Err("Invalid launch phase-1 input".into())}
fn req(x:bool)->R<()>{if x{Ok(())}else{fail()}}
fn ex(v:&V,keys:&[&str])->R<()>{let o=v.as_object().ok_or("Invalid launch phase-1 input")?;req(o.len()==keys.len()&&keys.iter().all(|k|o.contains_key(*k)))}
fn rx(p:&str)->Regex{Regex::new(p).expect("static regex")}
fn full(s:&str,p:&str)->bool{rx(&format!(r"\A(?:{})\z",p)).is_match(s)}
fn text(v:&V,n:usize,empty:bool)->R<&str>{let s=v.as_str().ok_or("Invalid launch phase-1 input")?;req(s.chars().count()<=n&&(empty||!s.is_empty())&&!s.contains('\0'))?;Ok(s)}
fn pat<'a>(v:&'a V,p:&str)->R<&'a str>{let s=text(v,32768,false)?;req(full(s,p))?;Ok(s)}
fn num(v:&V,a:i64,b:i64)->R<i64>{let x=v.as_f64().ok_or("Invalid launch phase-1 input")?;req(x.is_finite()&&x>=a as f64&&x<=b as f64&&x.fract()==0.0)?;Ok(x as i64)}
fn boolean(v:&V)->R<bool>{v.as_bool().ok_or("Invalid launch phase-1 input".into())}
fn seq(v:&V,n:usize)->R<&Vec<V>>{let a=v.as_array().ok_or("Invalid launch phase-1 input")?;req(a.len()<=n)?;Ok(a)}
fn sha(s:&str)->String{format!("{:x}",Sha256::digest(s.as_bytes()))}
fn canon(v:&V)->String{match v{V::Object(o)=>{let m:BTreeMap<_,_>=o.iter().collect();format!("{{{}}}",m.into_iter().map(|(k,v)|format!("{}:{}",serde_json::to_string(k).unwrap(),canon(v))).collect::<Vec<_>>().join(","))},V::Array(a)=>format!("[{}]",a.iter().map(canon).collect::<Vec<_>>().join(",")),_=>serde_json::to_string(v).expect("JSON")}}
fn dig(v:&V)->String{sha(&canon(v))}
fn done(mut out:V)->V{out["scope"]=json!("supplied_evidence_only");out["advisory_only"]=json!(true);out["external_actions"]=json!(0);out["extra_llm_calls"]=json!(0);out["result_sha256"]=json!(dig(&out));out}
fn status(rs:&[String])->&str{if rs.iter().any(|r|r.starts_with("fail:")){"fail"}else if rs.is_empty(){"pass"}else{"hold"}}
fn add(rs:&mut Vec<String>,s:&str){rs.push(s.into())}
fn whitespace(c:char)->bool{c.is_whitespace()|| ('\u{001c}'..='\u{001f}').contains(&c)}
fn path_safe(v:&V)->R<&str>{let s=pat(v,r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+){0,20}")?;
 req(s.len()<=240&&s.split('/').all(|p|{let upper=p.to_ascii_uppercase();let stem=upper.split('.').next().unwrap();!p.starts_with('.')&&!p.ends_with('.')&&!matches!(stem,"CON"|"PRN"|"AUX"|"NUL")&&!full(stem,r"(?:COM|LPT)[1-9]")}))?;Ok(s)}
fn assets(d:&V)->R<V>{
 ex(d,&["items"])?;let mut rows=vec![];let mut seen=HashSet::new();let mut all=vec![];
 for a in seq(&d["items"],100)?{
  ex(a,&["path","kind","drive_id","expected_sha256","expected_size","observed"])?;
  let p=path_safe(&a["path"])?;req(seen.insert(p.to_ascii_lowercase()))?;
  let kind=text(&a["kind"],16,false)?;req(["file","image","video"].contains(&kind))?;
  let eid=pat(&a["expected_sha256"],HEX)?;let size=num(&a["expected_size"],1,1_000_000_000_000)?;
  let drive=&a["drive_id"];if !drive.is_null(){pat(drive,r"[A-Za-z0-9_-]{10,128}")?;}
  let o=&a["observed"];let mut rs=vec![];let mut probe=V::Null;let mut frames=vec![];let mut obs=V::Null;
  if o.is_null(){add(&mut rs,"hold:no_observed_bytes")}
  else{
   ex(o,&["sha256","size","probe","frames"])?;let osv=pat(&o["sha256"],HEX)?;obs=json!(osv);
   let actual=num(&o["size"],1,1_000_000_000_000)?;if osv!=eid{add(&mut rs,"fail:sha256_mismatch")}if actual!=size{add(&mut rs,"fail:size_mismatch")}
   let pr=&o["probe"];let fr=seq(&o["frames"],32)?;
   if kind=="file"{req(pr.is_null()&&fr.is_empty())?}
   else if pr.is_null(){req(fr.is_empty())?;add(&mut rs,"hold:no_media_probe")}
   else{
    ex(pr,&["source_sha256","width","height","duration_ms","video_streams","audio_streams"])?;
    let ps=pat(&pr["source_sha256"],HEX)?;let w=num(&pr["width"],1,32768)?;let h=num(&pr["height"],1,32768)?;let duration=num(&pr["duration_ms"],0,604800000)?;let v=num(&pr["video_streams"],0,128)?;let au=num(&pr["audio_streams"],0,128)?;
    probe=json!({"source_sha256":ps,"width":w,"height":h,"duration_ms":duration,"video_streams":v,"audio_streams":au});
    if ps!=osv{add(&mut rs,"fail:probe_source_mismatch")}
    if v==0||(kind=="video"&&duration==0)||(kind=="image"&&duration!=0){add(&mut rs,"fail:invalid_media")}
    if kind=="image"{req(fr.is_empty())?}
    let mut last=-1;
    for f in fr{ex(f,&["source_sha256","at_ms","sha256"])?;let fs=pat(&f["source_sha256"],HEX)?;let at=num(&f["at_ms"],0,604800000)?;let fh=pat(&f["sha256"],HEX)?;req(at>last)?;last=at;if fs!=osv||at>=duration{add(&mut rs,"fail:invalid_frame_evidence")}frames.push(json!({"source_sha256":fs,"at_ms":at,"sha256":fh}));}
    if kind=="video"&&frames.is_empty(){add(&mut rs,"hold:no_frame_evidence")}
   }
  }
  all.extend(rs.clone());
  let next=if o.is_null()&&!drive.is_null(){Some("authorized_read_only_drive_download_and_local_probe")}else if rs.iter().any(|x|x.starts_with("hold:")){Some("authorized_local_read_and_probe")}else{None};
  rows.push(json!({"path":p,"kind":kind,"expected_sha256":eid,"expected_size":size,"observed_sha256":obs,"probe":probe,"frames":frames,"status":status(&rs),"reasons":rs,"next_action":next}));
 }
 req(!rows.is_empty())?;rows.sort_by(|a,b|a["path"].as_str().cmp(&b["path"].as_str()));
 Ok(done(json!({"status":status(&all),"manifest":rows,"manifest_sha256":dig(&json!(rows)),"downloads_performed":0,"probes_performed":0})))
}
fn scalar(v:&V)->R<V>{if v.is_string(){Ok(json!(text(v,256,false)?))}else if v.is_boolean(){Ok(v.clone())}else{Ok(json!(num(v,-1_000_000_000_000,1_000_000_000_000)?))}}
fn parse_json(raw:&str)->R<V>{
 let parsed:V=serde_json::from_str(raw).map_err(|_|"Invalid launch phase-1 input")?;
 fn skip(b:&[u8],i:&mut usize){while *i<b.len()&&matches!(b[*i],b' '|b'\n'|b'\r'|b'\t'){*i+=1}}
 fn string(raw:&str,i:&mut usize)->R<String>{let b=raw.as_bytes();req(b.get(*i)==Some(&b'"'))?;let start=*i;*i+=1;while *i<b.len(){match b[*i]{b'\\'=>*i+=2,b'"'=>{*i+=1;return serde_json::from_str(&raw[start..*i]).map_err(|_|"Invalid launch phase-1 input".into())},_=>*i+=1}}fail()}
 fn scan(raw:&str,i:&mut usize,depth:usize)->R<()>{req(depth<=100)?;let b=raw.as_bytes();skip(b,i);
  match b.get(*i){Some(b'"')=>{string(raw,i)?;},Some(b'{')=>{*i+=1;skip(b,i);let mut keys=HashSet::new();if b.get(*i)==Some(&b'}'){*i+=1;return Ok(())}loop{skip(b,i);let k=string(raw,i)?;req(!["__proto__","constructor","prototype"].contains(&k.as_str())&&keys.insert(k))?;skip(b,i);req(b.get(*i)==Some(&b':'))?;*i+=1;scan(raw,i,depth+1)?;skip(b,i);match b.get(*i){Some(b',')=>*i+=1,Some(b'}')=>{*i+=1;break},_=>return fail()}}},Some(b'[')=>{*i+=1;skip(b,i);if b.get(*i)==Some(&b']'){*i+=1;return Ok(())}loop{scan(raw,i,depth+1)?;skip(b,i);match b.get(*i){Some(b',')=>*i+=1,Some(b']')=>{*i+=1;break},_=>return fail()}}},_=>{while *i<b.len()&&!matches!(b[*i],b' '|b'\t'|b'\n'|b'\r'|b','|b'}'|b']'){*i+=1}}}
  Ok(())
 }
 scan(raw,&mut 0,0)?;Ok(parsed)
}
fn facts(d:&V)->R<V>{
 ex(d,&["tag","expected_commit","observed_commit","documents","facts"])?;
 let tag=pat(&d["tag"],r"v[0-9]+(?:\.[0-9]+){1,2}")?;let expected=pat(&d["expected_commit"],COMMIT)?;let actual=&d["observed_commit"];
 let mut rs=vec![];if actual.is_null(){add(&mut rs,"hold:no_tag_readback")}else if pat(actual,COMMIT)?!=expected{add(&mut rs,"fail:tag_commit_mismatch")}
 let docs=&d["documents"];ex(docs,&["readme","status"])?;let mut hashes=Map::new();
 for name in ["readme","status"]{let x=&docs[name];ex(x,&["text","sha256"])?;let txt=text(&x["text"],32768,false)?;let h=pat(&x["sha256"],HEX)?;let got=sha(txt);if got!=h{add(&mut rs,&format!("fail:{}_sha256_mismatch",name))}hashes.insert(name.into(),json!(got));}
 let mut rows=vec![];let mut seen=HashSet::new();
 for f in seq(&d["facts"],100)?{
  ex(f,&["id","document","statement","state","value","receipt"])?;let i=pat(&f["id"],IDENT)?;req(seen.insert(i.to_string()))?;let name=text(&f["document"],32,false)?;req(["readme","status"].contains(&name))?;
  let statement=text(&f["statement"],500,false)?;req(!statement.contains('\r')&&!statement.contains('\n'))?;let state=text(&f["state"],32,false)?;req(["verified","hold","unverified"].contains(&state))?;
  let v=scalar(&f["value"])?;let receipt=&f["receipt"];let mut rr=vec![];
  if !text(&docs[name]["text"],32768,false)?.contains(statement){add(&mut rr,"fail:statement_not_in_document")}
  if state!="verified"{if !rx(r"(?i)\b(?:hold|unverified|not verified|not independently verified|reported only)\b").is_match(statement){add(&mut rr,"fail:missing_unverified_wording")}req(receipt.is_null())?;add(&mut rr,"hold:unverified_fact")}
  else{
   if receipt.is_null(){add(&mut rr,"hold:no_fact_receipt")}else{
    ex(receipt,&["body","sha256"])?;let body=text(&receipt["body"],8192,false)?;let rh=pat(&receipt["sha256"],HEX)?;if sha(body)!=rh{add(&mut rr,"fail:receipt_sha256_mismatch")}
    let ev=parse_json(body)?;ex(&ev,&["fact_id","value","source_commit","measured_at_ms"])?;let evv=scalar(&ev["value"])?;let source=pat(&ev["source_commit"],COMMIT)?;num(&ev["measured_at_ms"],MIN,MAX)?;
    if ev["fact_id"]!=i||canon(&evv)!=canon(&v)||source!=expected{add(&mut rr,"fail:receipt_fact_mismatch")}
   }
   let spelling=v.as_str().map(str::to_string).unwrap_or_else(||v.to_string());if !statement.contains(&spelling){add(&mut rr,"fail:value_not_in_statement")}
  }
  rs.extend(rr.clone());rows.push(json!({"id":i,"document":name,"state":state,"value":v,"status":status(&rr),"reasons":rr}));
 }
 req(!rows.is_empty())?;rows.sort_by(|a,b|a["id"].as_str().cmp(&b["id"].as_str()));
 Ok(done(json!({"status":status(&rs),"tag":tag,"expected_commit":expected,"observed_commit":actual,"document_sha256":hashes,"facts":rows,"reasons":rs,"independent_source_verified":false})))
}
fn isolated_url(tok:&str)->bool{
 if !full(tok,URL)||tok.chars().last().map(|c|".,)]!?;:".contains(c)).unwrap_or(true){return false}
 let host=tok.split_once("://").unwrap().1.split('/').next().unwrap().to_ascii_lowercase();let labels:Vec<_>=host.split('.').collect();
 if labels.len()<2||!["com","org","net","io","dev","co","edu","gov","kr","me","app","ai","tv"].contains(labels.last().unwrap())||!labels.iter().all(|x|full(x,r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"))||tok.chars().any(|c|"[]()".contains(c)){return false}
 let b=tok.as_bytes();for(i,x)in b.iter().enumerate(){if *x==b'%'&&!(b.get(i+1).map(|x|x.is_ascii_hexdigit()).unwrap_or(false)&&b.get(i+2).map(|x|x.is_ascii_hexdigit()).unwrap_or(false)){return false}}true
}
fn x_weight(input:&str)->(i64,i64,bool){
 let s=input.nfc().collect::<String>();let mut tokens=vec![];let mut token=String::new();let mut prev=None;
 for c in s.chars(){let w=whitespace(c);if prev.is_some()&&prev!=Some(w){tokens.push(std::mem::take(&mut token))}token.push(c);prev=Some(w)}tokens.push(token);
 let(mut weight,mut urls,mut amb)=(0,0,false);
 for tok in tokens{
  if isolated_url(&tok){weight+=23;urls+=1;continue}
  if rx(r"(?i)https?://|www\.|[A-Za-z0-9-]+\.[A-Za-z]{2,}").is_match(&tok){amb=true}
  for c in tok.chars(){let n=c as u32;if [0x200d,0x20e3,0xfe0e,0xfe0f].contains(&n)||(0x1f3fb..=0x1f3ff).contains(&n)||(0x1f1e6..=0x1f1ff).contains(&n)||(0xe0020..=0xe007f).contains(&n){amb=true}weight+=if n<=4351||(8192..=8205).contains(&n)||(8208..=8223).contains(&n)||(8242..=8247).contains(&n){1}else{2};}
 }
 (weight,urls,amb)
}
pub fn draft_residue(value:&str)->bool{
 let named=rx(r"(?i-u:&(?:nbsp|ensp|emsp);)").replace_all(value," ");
 let decoded=rx(r"&#([xX][0-9a-fA-F]{1,6}|[0-9]{1,7});").replace_all(&named,|c:&regex::Captures|{let x=&c[1];let n=if x.starts_with('x')||x.starts_with('X'){u32::from_str_radix(&x[1..],16)}else{x.parse::<u32>()};if let Ok(n)=n{if (32..=126).contains(&n)||[9,10,13,160,8194,8195,12288].contains(&n){return char::from_u32(n).unwrap().to_string()}}c[0].to_string()});
 let mut out=String::new();
 for ch in decoded.nfkc(){let n=ch as u32;
  if [0xad,0x34f,0x61c,0xfeff].contains(&n)||(0x200b..=0x200f).contains(&n)||(0x202a..=0x202e).contains(&n)||(0x2060..=0x206f).contains(&n)||(0xfe00..=0xfe0f).contains(&n)||ch=='*'||ch=='`'{continue}
  if whitespace(ch){out.push(' ')}else if ch.is_ascii_uppercase(){out.push(ch.to_ascii_lowercase())}else if (0xc0..=0x52f).contains(&n)||(0x1e00..=0x1eff).contains(&n){out.push('a')}else{out.push(ch)}
 }
 let masked=rx(r#"https?://[^\s<>"'()\[\]]+"#).replace_all(&out," ").replace('_'," ");
 rx(r"(?:^|[^a-z0-9])(?:pending +owner +review|owner +review +required|private +human +writing +brief|do +not +post|todo|tbd)(?:$|[^a-z0-9])|\[ *placeholder *\]").is_match(&masked)
}

fn social_text(d:&V)->R<V>{
 ex(d,&["platform","title","body","policy_sha256","ai_assisted","self_promotional"])?;let p=text(&d["platform"],32,false)?;req(["x","peerlist","hashnode","dev","youtube"].contains(&p))?;
 let title=text(&d["title"],1000,true)?;let body=text(&d["body"],32768,true)?;let ai=boolean(&d["ai_assisted"])?;let promo=boolean(&d["self_promotional"])?;let pin=pat(&d["policy_sha256"],HEX)?;let mut rs=vec![];let m;
 if draft_residue(title)||draft_residue(body){add(&mut rs,"hold:forbidden_draft_residue")}
 if pin!=POLICY{add(&mut rs,"hold:policy_snapshot_unrecognized")}if p!="youtube"&&body.trim_matches(whitespace).is_empty(){add(&mut rs,"fail:empty_body")}
 match p{
 "x"=>{let(w,n,amb)=x_weight(body);m=json!({"weighted_length":w,"url_count":n,"limit":280,"weight_exact":!amb});if amb{add(&mut rs,"hold:official_twitter_text_required")}else if w>280{add(&mut rs,"fail:x_weighted_length")}}
 "peerlist"=>{let n=body.encode_utf16().count();m=json!({"utf16_units":n,"limit":480});if n>480{add(&mut rs,"fail:peerlist_length")}}
 "hashnode"=>{let stripped=rx(&format!(r"\[[^\]\n]{{1,500}}\]\({}\)",URL)).replace_all(body,"");let n=rx(r"(?i)https?://").find_iter(&stripped).count();m=json!({"raw_url_count":n});if n>0{add(&mut rs,"fail:hashnode_raw_url")}}
 "dev"=>{
  let normalized=body.replace("\r\n","\n");let lines:Vec<_>=normalized.split('\n').collect();let(mut front,mut disclosed,mut badge)=(false,false,false);
  if lines.first()==Some(&"---"){if let Some(e)=lines.iter().enumerate().skip(1).find_map(|(i,l)|if *l=="---"{Some(i)}else{None}){
   let mut fields=BTreeMap::new();for line in &lines[1..e]{if let Some(c)=rx(r"\A([a-z_]+): (.{1,1000})\z").captures(line){let k=c[1].to_string();let v=c[2].to_string();if fields.insert(k,v).is_some(){fields.clear();break}}else{fields.clear();break}}
   front=fields.get("title").map(|s|!s.is_empty()).unwrap_or(false)&&fields.get("published").map(|s|s=="false").unwrap_or(false)&&fields.get("description").map(|s|!s.is_empty()).unwrap_or(false)&&fields.get("tags").map(|s|full(s,r"[a-z0-9]+(?:, ?[a-z0-9]+){0,3}")).unwrap_or(false)&&fields.keys().all(|k|["title","published","description","tags","canonical_url"].contains(&k.as_str()));
   let content=lines[e+1..].join("\n");badge=rx(r"(?im)^\[AI-assisted\](?:\s|$)|^!\[AI-assisted\]\(").is_match(&content);disclosed=badge&&!rx(r"(?i)\b(?:not|never|no)\s+AI[- ]assisted\b").is_match(&content);
  }}
  m=json!({"valid_frontmatter":front,"ai_assisted_disclosed":disclosed,"ai_assisted_badge":badge});if !front{add(&mut rs,"fail:dev_frontmatter")}if ai&&!disclosed{add(&mut rs,"fail:dev_disclosure")}if ai&&promo{add(&mut rs,"hold:dev_ai_self_promotion_prohibited")}
 }
 _=>{let t=title.encode_utf16().count();let n=body.len();m=json!({"title_utf16_units":t,"title_limit":100,"description_utf8_bytes":n,"description_limit":5000});if t==0||t>100{add(&mut rs,"fail:youtube_title_length")}if n>5000{add(&mut rs,"fail:youtube_description_length")}if title.contains(['<','>'])||body.contains(['<','>']){add(&mut rs,"fail:youtube_angle_brackets")}}
 }
 Ok(done(json!({"platform":p,"status":status(&rs),"metrics":m,"reasons":rs,"policy_sha256":pin,"publication_authorized":false})))
}
fn endpoint<'a>(p:&str,url:&'a V,target:&V)->R<&'a str>{
 let u=text(url,2048,false)?;let t=text(target,128,true)?;
 match p{
 "youtube"=>{req(full(t,r"[A-Za-z0-9_-]{11}")&&u==format!("https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D{}&format=json",t))?}
 "x_status"|"x_bio"=>{req(full(t,r"[0-9]{1,25}")&&u==format!("https://api.x.com/2/{}{}{}",if p=="x_status"{"tweets/"}else{"users/"},t,if p=="x_status"{"?expansions=attachments.media_keys&media.fields=duration_ms,type"}else{"?user.fields=description"}))?}
 "dev"=>req(full(u,r"https://dev\.to/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+"))?,
 "hashnode"=>req(full(u,r"https://[A-Za-z0-9-]+\.hashnode\.dev/[A-Za-z0-9_-]+"))?,
 "github"=>req(full(u,r"https://(?:github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/releases/tag/[A-Za-z0-9_.-]+|raw\.githubusercontent\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"))?,
 _=>return fail()
 }
 req(!u.contains("/../")&&!u.contains("/./")&&!u.ends_with("/..")&&!u.ends_with("/."))?;Ok(u)
}
fn live(d:&V)->R<V>{
 ex(d,&["platform","url","target_id","expected_marker","expected_duration_ms","now_ms","max_age_ms","receipt"])?;let p=text(&d["platform"],32,false)?;req(["youtube","x_status","x_bio","dev","hashnode","github"].contains(&p))?;
 let url=endpoint(p,&d["url"],&d["target_id"])?;let marker=text(&d["expected_marker"],1000,false)?;let du=&d["expected_duration_ms"];req(du.is_null()||p=="x_status")?;let duration=if du.is_null(){None}else{Some(num(du,1,604800000)?)};
 let now=num(&d["now_ms"],MIN,MAX)?;let max_age=num(&d["max_age_ms"],1,86400000)?;let r=&d["receipt"];let mut rs=vec![];let(mut http,mut body_hash,mut measured)=(None,None,None);
 if r.is_null(){add(&mut rs,"hold:no_readback")}
 else{
  ex(r,&["method","request_url","final_url","http_status","content_type","body","body_sha256","checked_at_ms","complete"])?;req(r["method"]=="GET")?;let code=num(&r["http_status"],100,599)?;http=Some(code);let body=text(&r["body"],32768,true)?;let bh=sha(body);body_hash=Some(bh.clone());
  if r["request_url"]!=url||r["final_url"]!=url{add(&mut rs,"fail:request_or_redirect_mismatch")}if code!=200{add(&mut rs,"fail:http_not_200")}let complete=boolean(&r["complete"])?;if !complete{add(&mut rs,"hold:incomplete_body")}if bh!=pat(&r["body_sha256"],HEX)?{add(&mut rs,"fail:body_sha256_mismatch")}
  let age=now-num(&r["checked_at_ms"],MIN,MAX)?;if age<0||age>max_age{add(&mut rs,"hold:stale_or_future_receipt")}
  let ct=text(&r["content_type"],128,false)?.split(';').next().unwrap().trim_matches(whitespace).to_lowercase();
  if ["youtube","x_status","x_bio"].contains(&p){
   if ct!="application/json"{add(&mut rs,"fail:content_type")}
   else if code==200&&complete{
    let ev=parse_json(body)?;req(ev.is_object())?;
    if p=="youtube"{
     let id=text(&d["target_id"],128,false)?;
     let matched=ev["html"].as_str().map(|x|rx(&format!(r#"\bsrc="https://www\.youtube\.com/embed/{}["?]"#,regex::escape(id))).is_match(x)).unwrap_or(false);
     if ev["provider_name"]!="YouTube"||ev["type"]!="video"||ev["title"]!=marker||!matched{add(&mut rs,"fail:youtube_identity")}
    }else{
     let v=&ev["data"];let field=if p=="x_status"{"text"}else{"description"};
     if (ev.get("errors").is_some()&&ev["errors"]!=json!([]))||!v.is_object()||v["id"]!=d["target_id"]||v[field]!=marker{add(&mut rs,"fail:x_identity")}
     else if duration.is_some(){
      if let (Some(keys),Some(media))=(v["attachments"]["media_keys"].as_array(),ev["includes"]["media"].as_array()){
       let videos:Vec<_>=media.iter().filter(|x|x.is_object()&&keys.contains(&x["media_key"])&&x["type"]=="video").collect();
       if videos.len()==1{measured=num(&videos[0]["duration_ms"],1,604800000).ok()}
      }
      if measured!=duration{add(&mut rs,"fail:x_video_duration_mismatch")}
     }
    }
   }
  }else{if !["text/html","text/plain","text/markdown","application/octet-stream"].contains(&ct.as_str()){add(&mut rs,"fail:content_type")}if complete&&!body.contains(marker){add(&mut rs,"fail:expected_marker_missing")}}
 }
 Ok(done(json!({"platform":p,"status":status(&rs),"http_status":http,"body_sha256":body_hash,"observed_duration_ms":measured,"reasons":rs,"live_fetch_performed":false,"independent_live_verified":false,"publication_authorized":false})))
}
pub fn run(id:&str,d:&V)->R<V>{match id{ "release.asset_pack.v1"=>assets(d),"release.facts_verify.v1"=>facts(d),"social.text_weight_check.v1"=>social_text(d),"social.verify_live.v1"=>live(d),_=>fail()}}

