//! Offline chat-room planning node: no access to Notion, no messages sent.
use super::*;
const TYPES:[&str;5]=["보고","지시","대화","결정","기억"];
const STATUSES:[&str;4]=["대기","진행","완료","참고"];
fn string(v:&V,n:usize,empty:bool)->R<&str>{let a=s(v)?;check(a.chars().count()<=n&&(empty||!a.trim().is_empty()),"Invalid bounded chat-room text")?;Ok(a)}
fn ident(v:&V)->R<&str>{let a=s(v)?;check(pattern(r"^[A-Za-z0-9_-]{1,128}$",a),"Invalid chat-room ID")?;Ok(a)}
fn room_time(v:&V)->R<String>{let a=s(v)?;check(pattern(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?(?:Z|[+-]\d\d:\d\d)$",a),"Invalid room timestamp")?;let d=stamp(v)?;check(d.offset().local_minus_utc().abs()<=14*3600,"Invalid room timezone")?;let u=d.with_timezone(&Utc);check(u.year()>=1&&u.year()<=9999,"Invalid timestamp")?;Ok(u.to_rfc3339_opts(SecondsFormat::Millis,true))}
fn speakers(v:&V)->R<HashSet<&str>>{
 let mut a=HashSet::new();for x in arr(v,100)?{check(a.insert(string(x,128,false)?),"Duplicate speaker")?;}check(!a.is_empty(),"Missing speakers")?;Ok(a)
}
fn link(v:&V)->R<V>{
 if v.is_null(){return Ok(V::Null)}let a=string(v,2048,false)?;check(a.starts_with("https://"),"Unsafe room link")?;let u=url_parts(a)?;check(u.scheme=="https"&&!u.host.is_empty(),"Unsafe room link")?;Ok(v.clone())
}
fn normalize(v:&V,allowed:&HashSet<&str>,posted:bool)->R<V>{
 let mut req=vec!["speaker","type","status","timestamp","message","detail","link"];if !posted{req.extend(["page_id","last_edited_time"]);}fields(v,&req,&["assignee"])?;
 check(allowed.contains(s(&v["speaker"])?)&&TYPES.contains(&s(&v["type"])?)&&STATUSES.contains(&s(&v["status"])?),"Invalid room speaker/type/status")?;
 if !v["assignee"].is_null(){check(allowed.contains(s(&v["assignee"])?),"Invalid assignee")?;}
 let mut r=v.clone();r["timestamp"]=json!(room_time(&v["timestamp"])?);r["message"]=json!(string(&v["message"],2000,false)?);r["detail"]=json!(string(&v["detail"],20000,true)?);r["link"]=link(&v["link"])?;r["assignee"]=v["assignee"].clone();
 if !posted{ident(&v["page_id"])?;r["last_edited_time"]=json!(room_time(&v["last_edited_time"])?);}
 Ok(r)
}
fn key(v:&V)->(String,String){(v["last_edited_time"].as_str().unwrap().into(),v["page_id"].as_str().unwrap().into())}
fn rows(v:&V,a:&HashSet<&str>)->R<Vec<V>>{
 let mut r=vec![];let mut ids=HashSet::new();for x in arr(v,10000)?{let y=normalize(x,a,false)?;check(ids.insert(y["page_id"].as_str().unwrap().to_string()),"Duplicate page ID")?;r.push(y)}
 r.sort_by_key(key);Ok(r)
}
fn cursor(v:&V)->R<Option<(String,String)>>{if v.is_null(){return Ok(None)}fields(v,&["last_edited_time","page_id"],&[])?;Ok(Some((room_time(&v["last_edited_time"])?,ident(&v["page_id"])?.into())))}
fn as_cursor(k:&Option<(String,String)>)->V{match k{None=>V::Null,Some((t,id))=>json!({"last_edited_time":t,"page_id":id})}}
fn poll(v:&V)->R<V>{
 fields(v,&["op","rows","cursor","speakers"],&["seen"])?;let records=rows(&v["rows"],&speakers(&v["speakers"])?)?;let previous=cursor(&v["cursor"])?;let mut seen=Map::new();
 if let Some(p)=v.get("seen"){let p=obj(p)?;check(p.len()<=10000,"Invalid seen map")?;for(k,x)in p{ident(&json!(k))?;seen.insert(k.clone(),json!(room_time(x)?));}}
 let mut changes=vec![];let mut latest=previous.clone();
 for r in records{let k=key(&r);let old=seen.get(&k.1).and_then(V::as_str);
  if previous.as_ref().map_or(true,|p|k>*p)&&old.map_or(true,|o|k.0.as_str()>o){changes.push(json!({"kind":if old.is_none(){"new"}else{"edited"},"row":r}));seen.insert(k.1.clone(),json!(k.0));}
  if latest.as_ref().map_or(true,|p|k>*p){latest=Some(k)}
 }
 Ok(json!({"op":"poll","changes":changes,"count":changes.len(),"cursor":as_cursor(&latest),"seen":seen,"quiet":changes.is_empty(),"should_fire":!changes.is_empty()}))
}
fn rich(v:&str)->Vec<V>{v.chars().collect::<Vec<_>>().chunks(1000).map(|a|json!({"type":"text","text":{"content":a.iter().collect::<String>()}})).collect()}
fn post(v:&V)->R<V>{
 fields(v,&["op","speakers","data_source_id","entry","seen_hashes"],&[])?;let source=ident(&v["data_source_id"])?;let r=normalize(&v["entry"],&speakers(&v["speakers"])?,true)?;let token=sha(&canonical(&json!({"data_source_id":source,"entry":r})));
 let hashes=arr(&v["seen_hashes"],10000)?;for h in hashes{check(digest(h),"Invalid seen hash")?}if hashes.iter().any(|h|h==&json!(token)){return Ok(json!({"op":"post","duplicate":true,"dedup_sha256":token,"payload":null}))}
 let mut props=json!({"Message":{"title":rich(s(&r["message"])?)},
 "Speaker":{"select":{"name":r["speaker"]}},"Type":{"select":{"name":r["type"]}},"Status":{"select":{"name":r["status"]}},
 "Timestamp":{"date":{"start":r["timestamp"]}},"Detail":{"rich_text":rich(s(&r["detail"])?)},
 "Link":{"url":r["link"]},"Dedup":{"rich_text":rich(&token)}});
 if !r["assignee"].is_null(){props["Assignee"]=json!({"select":{"name":r["assignee"]}})}
 Ok(json!({"op":"post","duplicate":false,"dedup_sha256":token,"payload":{"parent":{"type":"data_source_id","data_source_id":source},"properties":props},"schema_scope":"Expected property names/types; caller must verify against authorized live schema before posting."}))
}
fn status(v:&V)->R<V>{
 fields(v,&["op","speakers","rows"],&["recent_limit"])?;let r=rows(&v["rows"],&speakers(&v["speakers"])?)?;let n=if let Some(n)=v.get("recent_limit"){count(n)?}else{10};check(n<=100,"Invalid recent limit")?;
 let pending:Vec<V>=r.iter().filter(|x|x["type"]=="지시"&&(x["status"]=="대기"||x["status"]=="진행")).cloned().collect();
 let mut counts=BTreeMap::new();for x in &pending{*counts.entry(x["assignee"].as_str().unwrap_or("UNASSIGNED")).or_insert(0i64)+=1;}
 let recent:Vec<V>=r.iter().rev().take(n as usize).map(|x|json!({"page_id":x["page_id"],"speaker":x["speaker"],"type":x["type"],"status":x["status"],"last_edited_time":x["last_edited_time"],"message":x["message"]})).collect();
 Ok(json!({"op":"status","pending_instructions":pending,"assignee_counts":counts,"recent_activity":recent,"row_count":r.len(),"pending_count":pending.len()}))
}
pub fn run(v:&V)->R<V>{
 let mut out=match s(&v["op"])?{"poll"=>poll(v)?,"post"=>post(v)?,"status"=>status(v)?,_=>return fail("Invalid bounded chat-room operation")};
 out["advisory_only"]=json!(true);out["external_actions"]=json!(0);out["extra_llm_calls"]=json!(0);Ok(seal(out))
}
