//! Pure Rust implementation of pinned offline automation node contracts.
use chrono::{DateTime, FixedOffset, NaiveDate, SecondsFormat, Timelike, Utc, Duration};
use regex::Regex;
use serde_json::{json, Map, Value as V};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet,HashSet};
use std::io::{self, Read};
use unicode_normalization::UnicodeNormalization;
mod casefold;
mod notion_room;
mod promo_idea;
mod launch_phase1;
mod launch_publish;
mod launch_phase2b;
mod launch_phase2a;
mod launch_meta_nudge;
mod launch_eta_progress;
mod launch_qa_aggregate;
mod community_reply;
type R<T>=Result<T,String>;
fn fail<T>(s:&str)->R<T>{Err(s.into())}
fn check(c:bool,s:&str)->R<()> {if c {Ok(())}else{fail(s)}}
fn obj(v:&V)->R<&Map<String,V>>{v.as_object().ok_or("Expected object".into())}
fn fields(v:&V,required:&[&str],optional:&[&str])->R<()>{
 let o=obj(v)?;check(required.iter().all(|k|o.contains_key(*k))&&o.keys().all(|k|required.contains(&k.as_str())||optional.contains(&k.as_str())),"Unexpected or missing fields")
}
fn s(v:&V)->R<&str>{v.as_str().ok_or("Invalid text".into())}
fn txt(v:&V,max:usize,empty:bool)->R<&str>{let a=s(v)?;check(a.chars().count()<=max&&(empty||!a.trim().is_empty())&&!a.chars().any(|c|(c as u32)<32 && c!='\n'&&c!='\t'),"Invalid text")?;Ok(a)}
fn trimtxt(v:&V,max:usize)->R<String>{let a=s(v)?;check(a.chars().count()<=max&&!a.trim().is_empty()&&!a.chars().any(|c|(c as u32)<32||c as u32==127),"Invalid text")?;Ok(a.trim().into())}
fn strict_text(v:&V,max:usize,empty:bool)->R<&str>{let a=s(v)?;check(a.chars().count()<=max&&(empty||!a.trim().is_empty())&&!a.chars().any(|c|(c as u32)<32||c as u32==127),"Invalid text")?;Ok(a)}
fn arr(v:&V,max:usize)->R<&Vec<V>>{let a=v.as_array().ok_or("Invalid array")?;check(a.len()<=max,"Invalid array")?;Ok(a)}
fn b(v:&V)->R<bool>{v.as_bool().ok_or("Invalid boolean".into())}
fn num(v:&V)->R<f64>{let n=v.as_f64().ok_or("Invalid number")?;check(n.is_finite(),"Invalid number")?;Ok(n)}
fn count(v:&V)->R<i64>{let n=num(v)?;check(n>=0.0&&n<=9007199254740991.0&&n.fract()==0.0,"Invalid nonnegative metric")?;Ok(n as i64)}
fn re(p:&str)->Regex{Regex::new(p).expect("fixed regex")}
fn pattern(p:&str,x:&str)->bool{re(p).is_match(x)}
fn fold(x:&str)->String{casefold::fold(x)}
fn norm(x:&str)->String{fold(&x.nfkc().collect::<String>()).split_whitespace().collect::<Vec<_>>().join(" ")}
fn sha(x:&str)->String{format!("{:x}",Sha256::digest(x.as_bytes()))}
fn py_float(x:f64)->String{
 // Rust shortest round-trip representation followed by Python exponent spelling.
 // All generated integer metrics remain serde_json integer values.
 let t=format!("{:?}",x);
 if let Some((m,e))=t.split_once('e'){let e:i32=e.parse().unwrap();format!("{}e{}{:02}",m,if e<0{"-"}else{"+"},e.abs())}else{t}
}
fn canonical(v:&V)->String{match v {
 V::Null=>"null".into(),V::Bool(x)=>x.to_string(),V::Number(n)=>if n.is_f64(){py_float(n.as_f64().unwrap())}else{n.to_string()},
 V::String(x)=>serde_json::to_string(x).unwrap(),
 V::Array(a)=>format!("[{}]",a.iter().map(canonical).collect::<Vec<_>>().join(",")),
 V::Object(o)=>{let mut kv=o.iter().collect::<Vec<_>>();kv.sort_by_key(|x|x.0);format!("{{{}}}",kv.into_iter().map(|(k,v)|format!("{}:{}",serde_json::to_string(k).unwrap(),canonical(v))).collect::<Vec<_>>().join(","))}
}}
fn seal(mut v:V)->V{let h=sha(&canonical(&v));v["result_sha256"]=json!(h);v}
fn input_numbers(v:&mut V){match v{V::Number(n)=>{if let Some(x)=n.as_f64(){*v=json!(x)}},V::Array(a)=>for x in a{input_numbers(x)},V::Object(o)=>for x in o.values_mut(){input_numbers(x)},_=>{}}}
fn stamp(v:&V)->R<DateTime<FixedOffset>>{
 let x=s(v)?;check(pattern(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$",x),"Timezone-aware ISO timestamp required")?;
 let d=DateTime::parse_from_rfc3339(x).map_err(|_|"Invalid ISO timestamp")?;
 check(d.date_naive().year_ce().0&&d.date_naive().year_ce().1<=9999,"Invalid ISO timestamp")?;Ok(d)
}
use chrono::Datelike;
fn utc(v:&V)->R<DateTime<Utc>>{Ok(stamp(v)?.with_timezone(&Utc))}
fn utc6(v:&DateTime<Utc>)->String{v.to_rfc3339_opts(SecondsFormat::Micros,true)}
fn rest(v:&V,required:bool)->R<bool>{
 let r=if let Some(x)=v.get("rest"){b(x)?}else{false};
 if v.get("now_kst").is_none()||v["now_kst"].is_null(){check(!required&&!r,"now_kst required")?;return Ok(false)}
 let d=stamp(&v["now_kst"])?;check(d.offset().local_minus_utc()==32400,"now_kst must use +09:00")?;Ok(r&&d.hour()<5)
}
fn notion(v:&V)->R<V>{
 fields(v,&["rows","seen","speakers"],&["now_kst","rest"])?;let suppressed=rest(v,false)?;
 let mut speakers=HashSet::new();for x in arr(&v["speakers"],100)?{check(speakers.insert(txt(x,256,false)?),"Duplicate speaker")?;}
 let seen=obj(&v["seen"])?;check(seen.len()<=10000,"Invalid seen map")?;let mut prev=BTreeMap::new();for(k,t)in seen{txt(&json!(k),256,false)?;prev.insert(k.clone(),utc(t)?);}
 let mut next=seen.clone();let mut ids=HashSet::new();let mut changes=vec![];
 for row in arr(&v["rows"],1000)?{fields(row,&["id","speaker","last_edited_time","title","status","detail"],&[])?;
  let id=txt(&row["id"],256,false)?;check(ids.insert(id),"Duplicate row ID")?;let speaker=txt(&row["speaker"],256,false)?;
  txt(&row["title"],512,true)?;txt(&row["status"],256,true)?;txt(&row["detail"],32768,true)?;let updated=utc(&row["last_edited_time"])?;
  if speakers.contains(speaker)&&prev.get(id).map_or(true,|p|updated>*p){
   changes.push(json!({"kind":if prev.contains_key(id){"edited"}else{"new"},"row":row}));
   if !suppressed{next.insert(id.into(),json!(utc6(&updated)));}
  }
 }
 Ok(json!({"changes":changes,"next_seen":next,"should_fire":!changes.is_empty()&&!suppressed,"rest_suppressed":!changes.is_empty()&&suppressed}))
}
const METRICS:[&str;4]=["stars","forks","issues","watchers"];
fn counts(v:&V)->R<Vec<i64>>{fields(v,&["github","hn_karma"],&[])?;fields(&v["github"],&METRICS,&[])?;
 let mut a=vec![];for k in METRICS{a.push(count(&v["github"][k])?);}a.push(count(&v["hn_karma"])?);Ok(a)}
fn metrics(v:&V)->R<V>{
 fields(v,&["prev","curr","now_kst"],&["rest"])?;let suppressed=rest(v,true)?;let p=counts(&v["prev"])?;let c=counts(&v["curr"])?;
 let mut delta=Map::new();let mut increased=vec![];
 for(i,k)in ["stars","forks","issues","watchers","hn_karma"].iter().enumerate(){let d=c[i]-p[i];delta.insert(k.to_string(),json!(d));if d>0{increased.push(*k);}}
 Ok(json!({"deltas":delta,"increased":increased,"should_fire":!increased.is_empty()&&!suppressed,"rest_suppressed":!increased.is_empty()&&suppressed}))
}
const EMAIL:&str=r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$";
fn addr(v:&V)->R<String>{
 let mut x=txt(v,512,false)?.trim();check(!x.contains(['\r','\n','\t']),"Invalid sender")?;
 if x.contains(['<','>']){let a=re(r"^([^<>]*)<([^<>]+)>$");let c=a.captures(x).ok_or("Invalid sender address")?;check(!c.get(1).unwrap().as_str().contains(['@',',',';']),"Invalid sender address")?;x=c.get(2).unwrap().as_str().trim();}
 check(pattern(EMAIL,x),"Invalid sender address")?;let(l,d)=x.rsplit_once('@').unwrap();check(l.len()<=64&&!l.starts_with('.')&&!l.ends_with('.')&&!l.contains(".."),"Invalid sender address")?;Ok(format!("{}@{}",l,d.to_ascii_lowercase()))
}
fn triage(v:&V)->R<V>{
 fields(v,&["messages","important_senders","mute_keywords"],&[])?;let mut important=HashSet::new();for x in arr(&v["important_senders"],300)?{important.insert(addr(x)?);}
 let mut muted=vec![];for x in arr(&v["mute_keywords"],300)?{muted.push(fold(txt(x,256,false)?.trim()));}
 let mut passed=vec![];let mut blocked=vec![];let mut ids=HashSet::new();
 for m in arr(&v["messages"],1000)?{fields(m,&["id","sender","subject","labels","is_reply"],&[])?;let id=txt(&m["id"],256,false)?;check(ids.insert(id),"Duplicate message ID")?;let sender=addr(&m["sender"])?;let subject=txt(&m["subject"],2048,true)?;let mut labels=vec![];for l in arr(&m["labels"],100)?{labels.push(fold(txt(l,128,false)?.trim()));}
  let reply=b(&m["is_reply"])?;let local=sender.split('@').next().unwrap().split('+').next().unwrap().to_lowercase();let (keep,reason)=
  if important.contains(&sender){(true,"important_sender")}
  else if reply{(true,"reply")}
  else if muted.iter().any(|k|fold(&sender).contains(k)||fold(subject).contains(k)||labels.iter().any(|l|l.contains(k))){(false,"mute_keyword")}
  else if ["noreply","no-reply","no_reply","donotreply","do-not-reply","do_not_reply"].contains(&local.as_str()){(false,"no_reply_sender")}
  else if pattern(r"(?:^|[._-])(?:notification|notifications|notify)(?:$|[._-])",&local){(false,"notification_sender")}
  else if labels.iter().any(|l|["newsletter","newsletters","category_updates_newsletter"].contains(&l.as_str()))||pattern(r"(?i)\bnewsletter\b",subject){(false,"newsletter")}
  else if labels.iter().any(|l|["category_promotions","promotions","promotion","promo","promotional"].contains(&l.as_str()))||pattern(r"(?i)\b(?:promotions?|promotional|promo)\b",subject){(false,"promotion")}
  else{(false,"unimportant")};
  let row=json!({"id":id,"sender":sender,"subject":subject,"labels":m["labels"],"is_reply":reply,"reason":reason});if keep{passed.push(row)}else{blocked.push(row)}
 }
 Ok(json!({"passed":passed,"blocked":blocked,"should_fire":!passed.is_empty()}))
}
fn dec(v:&V)->R<(u128,u128)>{let x=s(v)?;check(pattern(r"^[0-9]{1,20}(?:\.[0-9]{1,18})?$",x),"Invalid Slack decimal timestamp")?;let (a,b)=x.split_once('.').unwrap_or((x,""));let i=a.parse::<u128>().map_err(|_|"Invalid decimal")?;let f=format!("{:0<18}",b).parse::<u128>().map_err(|_|"Invalid decimal")?;Ok((i,f))}
fn slack(v:&V)->R<V>{
 fields(v,&["messages","last_ts","self_user_id"],&[])?;let last=dec(&v["last_ts"])?;let mut highest=last;let mut next=v["last_ts"].clone();let me=txt(&v["self_user_id"],256,false)?;let mut seen=BTreeMap::new();let mut messages=vec![];
 for m in arr(&v["messages"],1000)?{fields(m,&["ts","user","text"],&[])?;let ts=dec(&m["ts"])?;let user=txt(&m["user"],256,false)?;txt(&m["text"],32768,true)?;
  if let Some(prev)=seen.get(&ts){check(*prev==m,"Conflicting duplicate Slack timestamp")?;continue}
  seen.insert(ts,m);if ts>highest{highest=ts;next=m["ts"].clone()}if ts>last&&user!=me{messages.push((ts,m.clone()));}
 }
 messages.sort_by_key(|a|a.0);let a:Vec<V>=messages.into_iter().map(|x|x.1).collect();Ok(json!({"new_messages":a,"next_last_ts":next,"should_fire":!a.is_empty()}))
}
fn day(v:&V)->R<NaiveDate>{let x=s(v)?;check(pattern(r"^\d{4}-\d{2}-\d{2}$",x)&&x>="1900-01-01","Invalid KST date")?;NaiveDate::parse_from_str(x,"%Y-%m-%d").map_err(|_|"Invalid calendar date".into())}
fn label(d:Option<i64>)->String{match d{None=>"No due date".into(),Some(0)=>"D-day".into(),Some(x)if x<0=>format!("D+{}",-x),Some(x)=>format!("D-{}",x)}}
fn midpoint(v:&V)->R<V>{
 fields(v,&["date","github","tests","developers_responded"],&[])?;day(&v["date"])?;let g=&v["github"];fields(g,&["repo","stars","forks","issues"],&[])?;let repo=trimtxt(&g["repo"],256)?;
 check(pattern(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",&repo),"Invalid repository")?;
 let github=json!({"repo":repo,"stars":count(&g["stars"])?,"forks":count(&g["forks"])?,"issues":count(&g["issues"])?});
 fields(&v["tests"],&["passed","failed"],&[])?;let passed=count(&v["tests"]["passed"])?;let failed=count(&v["tests"]["failed"])?;check(passed+failed<=9007199254740991,"Invalid total count")?;let tests=json!({"passed":passed,"failed":failed});
 let mut developers=BTreeSet::new();for x in arr(&v["developers_responded"],500)?{let a=trimtxt(x,128)?;let a=a.strip_prefix('@').unwrap_or(&a).to_lowercase();check(pattern(r"^[a-z0-9_.-]{1,128}$",&a),"Invalid developer handle")?;developers.insert(a);}
 let journal=format!("## {}\n- GitHub: {} | stars {} | forks {} | issues {}\n- Tests: {} passed / {} failed\n- Developers responded: {}\n",s(&v["date"])?,repo,github["stars"],github["forks"],github["issues"],passed,failed,developers.len());
 Ok(seal(json!({"date":v["date"],"stats":{"github":github,"tests":tests,"developers_responded":developers,"developers_responded_count":developers.len()},"verified":true,"github":github,"tests":tests,"developers_responded":developers,"developers_responded_count":developers.len(),"stats_verified":true,"verification_scope":"supplied fields validated; source facts not independently verified","journal_template":journal,"drip_line":""})))
}
#[derive(Clone)]struct UrlParts{scheme:String,host:String,port:Option<u16>,path:String,query:String,fragment:String}
fn url_parts(x:&str)->R<UrlParts>{
 check(!x.chars().any(char::is_whitespace)&&!x.contains('\\'),"Unsafe URL")?;
 let (scheme,tail)=x.split_once("://").ok_or("Invalid URL")?;let scheme=scheme.to_ascii_lowercase();
 check(scheme=="http"||scheme=="https","Unsafe URL scheme")?;
 let end=tail.find(['/', '?', '#']).unwrap_or(tail.len());let authority=&tail[..end];let tail=&tail[end..];check(!authority.is_empty()&&!authority.contains('@'),"Unsafe URL authority")?;
 let (host,port)=if authority.starts_with('['){let end=authority.find(']').ok_or("Invalid IPv6 host")?;let h=&authority[1..end];check(h.parse::<std::net::Ipv6Addr>().is_ok(),"Invalid IPv6 host")?;let rest=&authority[end+1..];(format!("[{}]",h.to_lowercase()),if rest.is_empty(){None}else{Some(rest.strip_prefix(':').ok_or("Invalid port")?.parse::<u16>().map_err(|_|"Invalid port")?)})}
 else if let Some((h,p))=authority.rsplit_once(':'){check(!h.is_empty()&&!h.contains(':'),"Invalid host")?;(h.to_lowercase(),Some(p.parse::<u16>().map_err(|_|"Invalid port")?))}
 else{(authority.to_lowercase(),None)};
 check(!host.is_empty(),"Invalid host")?;
 let (before,fragment)=tail.split_once('#').unwrap_or((tail,""));let(path,query)=before.split_once('?').unwrap_or((before,""));
 Ok(UrlParts{scheme,host,port,path:path.into(),query:query.into(),fragment:fragment.into()})
}
fn render_url(u:&UrlParts,default_ports:bool)->String{
 let port=u.port.filter(|p|!default_ports||!(u.scheme=="https"&&*p==443||u.scheme=="http"&&*p==80));
 format!("{}://{}{}{}{}{}",u.scheme,u.host,port.map_or("".into(),|p|format!(":{}",p)),u.path,if u.query.is_empty(){"".into()}else{format!("?{}",u.query)},if u.fragment.is_empty(){"".into()}else{format!("#{}",u.fragment)})
}
fn https(v:&V)->R<String>{let x=trimtxt(v,2048)?;let mut u=url_parts(&x)?;check(u.scheme=="https"&&pattern(r"^[A-Za-z0-9.-]+$",&u.host),"Unsafe HTTPS URL")?;if u.path.is_empty(){u.path="/".into()}Ok(render_url(&u,true))}
fn escape(x:&str)->String{x.replace('&',"&amp;").replace('<',"&lt;").replace('>',"&gt;").replace('"',"&quot;").replace('\'',"&#x27;")}
fn deal(v:&V)->R<V>{
 fields(v,&["today","deals"],&["radius_km"])?;let today=day(&v["today"])?;let radius=v.get("radius_km").cloned().unwrap_or(json!(5));let r=num(&radius)?;check(r>0.0&&r<=5.0,"Invalid radius")?;
 let mut rows=vec![];let mut seen=HashSet::new();let mut excluded=vec![];
 for d in arr(&v["deals"],500)?{fields(d,&["id","title","carrier","done","distance_km","location_tag","url"],&["starts","expires","due"])?;let id=trimtxt(&d["id"],128)?;check(seen.insert(id.clone()),"Duplicate deal ID")?;
  let title=trimtxt(&d["title"],512)?;let loc=trimtxt(&d["location_tag"],256)?;let url=https(&d["url"])?;
  check(d.get("expires").is_some()!=d.get("due").is_some(),"Exactly one expiry date required")?;let exp=d.get("expires").unwrap_or(&d["due"]);let end=day(exp)?;let start=if let Some(a)=d.get("starts"){Some(day(a)?)}else{None};check(start.map_or(true,|a|a<=end),"Invalid deal interval")?;
  let carrier=trimtxt(&d["carrier"],64)?.split_whitespace().collect::<String>().to_uppercase();check(["LGU+","ALL","NONE","SKT","KT","SKT/KT","KT/SKT"].contains(&carrier.as_str()),"Unknown carrier")?;let done=b(&d["done"])?;let distance=num(&d["distance_km"])?;check(distance>=0.0,"Invalid distance")?;
  let mut reasons=vec![];if ["SKT","KT","SKT/KT","KT/SKT"].contains(&carrier.as_str()){reasons.push("carrier_ineligible")}if distance>r{reasons.push("outside_radius")}if !done&&end<today{reasons.push("expired")}if !done&&start.map_or(false,|a|a>today){reasons.push("not_started")}
  if !reasons.is_empty(){excluded.push(json!({"id":id,"reason":reasons[0],"reasons":reasons}));continue}
  let dd=(end-today).num_days();rows.push(json!({"id":id,"title":title,"carrier":carrier,"starts":d["starts"],"expires":exp,"done":done,"distance_km":d["distance_km"],"location_tag":loc,"url":url,"dday":dd,"d_day":dd,"day_label":label(Some(dd))}));
 }
 rows.sort_by(|a,b| (a["done"].as_bool().unwrap(),a["d_day"].as_i64().unwrap(),a["id"].as_str().unwrap()).cmp(&(b["done"].as_bool().unwrap(),b["d_day"].as_i64().unwrap(),b["id"].as_str().unwrap())));
 let mut articles=String::new();for row in &rows{articles.push_str(&format!("<article class=\"item\"><h2>{}</h2><p>{} · {} km · {}</p><p>{} · {}</p><a class=\"detail-btn\" href=\"{}\">상세 보기 ↗</a></article>",escape(s(&row["title"])?),escape(s(&row["location_tag"])?),escape(&canonical(&row["distance_km"])),escape(s(&row["carrier"])?),escape(if b(&row["done"])?{"Done"}else{s(&row["day_label"])?}),escape(s(&row["expires"])?),escape(s(&row["url"])?)));}
 let page=format!("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Deals</title><style>.detail-btn{{display:inline-block;background:#187b42;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none}}.item{{padding:12px;margin:8px 0;border:1px solid #ddd}}</style><main><h1>Deals · {}</h1>{}</main></html>",escape(s(&v["today"])?),articles);
 Ok(seal(json!({"today":v["today"],"radius_km":radius,"visible_count":rows.len(),"cards":rows,"excluded":excluded,"exclusions":excluded,"html":page})))
}
fn priority(v:&V)->R<i64>{if let Some(x)=v.as_str(){match x{"high"=>Ok(0),"normal"=>Ok(1),"low"=>Ok(2),_=>fail("Invalid priority")}}else{let x=count(v)?;check(x<=100,"Invalid priority")?;Ok(x)}}
fn briefing(v:&V)->R<V>{
 fields(v,&["today","items"],&[])?;let today=day(&v["today"])?;let items=arr(&v["items"],500)?;
 let mut rows:Vec<V>=vec![];let mut index:BTreeMap<(String,String),usize>=BTreeMap::new();let mut duplicates=vec![];
 for d in items{fields(d,&["source","id","title","due","url","priority"],&[])?;let source=trimtxt(&d["source"],32)?;check(["mail","calendar","notion","todo"].contains(&source.as_str()),"Unknown source")?;let id=trimtxt(&d["id"],128)?;let p=priority(&d["priority"])?;let pv=if d["priority"].is_string(){d["priority"].clone()}else{json!(p)};
  let dd=if d["due"].is_null(){None}else{Some((day(&d["due"])?-today).num_days())};
  let row=json!({"source":source,"id":id,"title":trimtxt(&d["title"],512)?,"due":d["due"],"url":https(&d["url"])?,"priority":pv,"dday":dd,"d_day":dd,"day_label":label(dd)});
  let key=(source.clone(),id.clone());if let Some(&i)=index.get(&key){check(rows[i]==row,"Conflicting duplicate source/ID")?;duplicates.push(json!({"source":source,"id":id}));}else{index.insert(key,rows.len());rows.push(row)}
 }
 let mut ranked=rows.clone();ranked.sort_by(|a,b|{let key=|v:&V| (v["d_day"].is_null(),v["d_day"].as_i64().unwrap_or(0),priority(&v["priority"]).unwrap());key(a).cmp(&key(b)).then(a["source"].as_str().cmp(&b["source"].as_str())).then(a["id"].as_str().cmp(&b["id"].as_str()))});for(i,r)in ranked.iter_mut().enumerate(){r["rank"]=json!(i+1)}
 let deduped:Vec<V>=rows.iter().map(|r|{let mut r=r.clone();let o=r.as_object_mut().unwrap();for k in ["dday","d_day","day_label"]{o.remove(k);}r}).collect();
 Ok(seal(json!({"today":v["today"],"dedup_scope":"exact source/id only; cross-source similar titles remain distinct","input_count":items.len(),"unique_count":rows.len(),"deduped":deduped,"dropped_duplicates":duplicates,"dropped_duplicates_count":duplicates.len(),"with_dday":rows,"ranked":ranked,"cards_json":ranked,"cards":ranked})))
}
const COUNTRIES:&str="AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW";
fn country(v:&V,empty:bool)->bool{v.as_str().map_or(false,|s|empty&&s.is_empty()||COUNTRIES.split_whitespace().any(|c|c==s))}
fn digest(v:&V)->bool{v.as_str().map_or(false,|s|pattern(r"^[a-f0-9]{64}$",s))}
fn events(v:&V)->R<&Vec<V>>{let a=arr(v,100)?;for e in a{fields(e,&["source_verified","carrier_code","waybill_sha256","shipment_event_sha256","document_evidence"],&[])?;b(&e["source_verified"])?;check(pattern(r"^[A-Z0-9_-]{1,16}$",s(&e["carrier_code"])?),"Invalid carrier")?;for k in ["waybill_sha256","shipment_event_sha256"]{check(e[k].is_null()||digest(&e[k]),"Invalid evidence digest")?;}
 let d=&e["document_evidence"];if !d.is_null(){fields(d,&["kind","origin","verified","linked_waybill_sha256"],&[])?;check(["CI","CO"].contains(&s(&d["kind"])?)&&country(&d["origin"],false)&&digest(&d["linked_waybill_sha256"]),"Invalid document evidence")?;b(&d["verified"])?;}
 }Ok(a)}
fn tokens(e:&V)->BTreeSet<(String,String,String)>{let mut t=BTreeSet::new();if e["source_verified"]==true{for (kind,k)in [("w","waybill_sha256"),("e","shipment_event_sha256")]{if let Some(h)=e[k].as_str(){t.insert((kind.into(),e["carrier_code"].as_str().unwrap().into(),h.into()));}}}t}
fn customs(v:&V)->R<V>{
 let flags=["has_ci","has_pl","has_co","has_biz_cert","subject_has_waybill"];
 let mut req=vec!["tracking_events_a","tracking_events_b","dispatch_country","claimed_origin"];req.extend(flags);fields(v,&req,&[])?;for f in flags{b(&v[f])?;}check(country(&v["dispatch_country"],true)&&country(&v["claimed_origin"],true),"Invalid country")?;
 let a=events(&v["tracking_events_a"])?;let b=events(&v["tracking_events_b"])?;let aa:BTreeSet<_>=a.iter().flat_map(tokens).collect();let bb:BTreeSet<_>=b.iter().flat_map(tokens).collect();let common:BTreeSet<_>=aa.intersection(&bb).cloned().collect();
 let all:Vec<&V>=a.iter().chain(b.iter()).collect();let mut refs:BTreeMap<&str,HashSet<&str>>=BTreeMap::new();for e in &all{if e["source_verified"]==true{if let Some(w)=e["waybill_sha256"].as_str(){refs.entry(e["carrier_code"].as_str().unwrap()).or_default().insert(w);}}}
 let same=!common.is_empty()&&refs.values().all(|r|r.len()<=1);let mut origins=HashSet::new();
 if same{for e in all{let d=&e["document_evidence"];if !d.is_null()&&d["verified"]==true&&e["source_verified"]==true&&!e["waybill_sha256"].is_null()&&e["waybill_sha256"]==d["linked_waybill_sha256"]&&!tokens(e).is_disjoint(&common)&&v[if d["kind"]=="CI"{"has_ci"}else{"has_co"}]==true{origins.insert(d["origin"].as_str().unwrap());}}}
 let verified=same&&!s(&v["claimed_origin"])?.is_empty()&&origins.len()==1&&origins.contains(s(&v["claimed_origin"])?);
 let missing:Vec<&str>=flags.iter().zip(["CI","PL","CO","BIZ_CERT","SUBJECT_WAYBILL"]).filter_map(|(k,name)|if *k!="has_co"&&v[*k]==false{Some(name)}else{None}).collect();let optional=if v["has_co"]==false{vec!["CO"]}else{vec![]};
 Ok(seal(json!({"same_shipment":same,"origin_status":if verified{"verified"}else{"unconfirmed_needs_ci"},"fta_applicable":false,"fta_status":"unconfirmed_missing_eligibility_evidence","missing_docs":missing,"optional_missing_docs":optional,"ready_to_send":same&&verified&&missing.is_empty()&&!s(&v["dispatch_country"])?.is_empty(),"advisory_only":true,"independent_document_verification":false,"filing_performed":false,"extra_llm_calls":0})))
}
fn moment(v:&V)->R<DateTime<Utc>>{let a=s(v)?;check(!a.ends_with("-00:00"),"Unknown timezone offset")?;utc(v)}
fn fmt_time(v:&DateTime<Utc>)->String{v.to_rfc3339_opts(if v.timestamp_subsec_micros()==0{SecondsFormat::Secs}else{SecondsFormat::Micros},true)}
fn event(v:&V)->R<(String,DateTime<Utc>,DateTime<Utc>)>{fields(v,&["title","start","end"],&[])?;let title=norm(strict_text(&v["title"],512,false)?);let start=moment(&v["start"])?;let end=moment(&v["end"])?;check(start<end,"Event must have positive interval")?;Ok((title,start,end))}
fn calendar(v:&V)->R<V>{
 fields(v,&["candidate","existing","prep_minutes"],&[])?;let prep=count(&v["prep_minutes"])?;check(prep<=10080,"Invalid preparation minutes")?;
 let (title,start,end)=event(&v["candidate"])?;let mut duplicates=vec![];let mut conflicts=vec![];
 for(i,row)in arr(&v["existing"],1000)?.iter().enumerate(){let(t,s,e)=event(row)?;if t==title&&s==start&&e==end{duplicates.push(i)}if start<e&&s<end{conflicts.push(json!({"index":i,"overlap_start":fmt_time(&std::cmp::max(start,s)),"overlap_end":fmt_time(&std::cmp::min(end,e))}));}}
 let at=start.checked_sub_signed(Duration::minutes(prep)).ok_or("Preparation timestamp out of range")?;check(at.year()>=1&&at.year()<=9999,"Preparation timestamp out of range")?;
 Ok(seal(json!({"has_duplicate":!duplicates.is_empty(),"duplicate_indices":duplicates,"conflicts":conflicts,"prep_brief_at":fmt_time(&at),"advisory_only":true})))
}
fn decode_key(v:&str)->String{let b=v.as_bytes();let mut a=vec![];let mut i=0;while i<b.len(){if b[i]==b'+'{a.push(b' ');i+=1}else if b[i]==b'%'&&i+2<b.len(){if let Ok(n)=u8::from_str_radix(std::str::from_utf8(&b[i+1..i+3]).unwrap_or("??"),16){a.push(n);i+=3}else{a.push(b[i]);i+=1}}else{a.push(b[i]);i+=1}}String::from_utf8_lossy(&a).into_owned()}
fn lead_url(v:&V)->R<String>{let x=strict_text(v,2048,false)?.trim();let mut u=url_parts(x)?;u.path=u.path.trim_end_matches('/').into();u.fragment.clear();u.query=u.query.split('&').filter(|x|!x.is_empty()&&!fold(&decode_key(x.split('=').next().unwrap_or(""))).starts_with("utm_")).collect::<Vec<_>>().join("&");Ok(render_url(&u,true))}
fn company(v:&V)->R<String>{
 let s=norm(strict_text(v,512,false)?);let pre=re(r"^(?:(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사)\s*)+");
 let suffix=re(r"(?:\s*(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사|股份有限公司|有限责任公司|有限公司)|(?:[\s,]+)(?:co\.?\s*,?\s*ltd\.?|limited|ltd\.?|incorporated|inc\.?|llc|plc|gmbh|ag|corp\.?|corporation|s\.a\.))$");
 let mut a=pre.replace(&s,"").trim_matches([' ', ',']).to_string();loop{let next=suffix.replace(&a,"").trim_matches([' ', ',']).to_string();if next==a{break}a=next;}check(!a.is_empty(),"Invalid normalized company")?;Ok(a)
}
fn leads(v:&V)->R<V>{
 fields(v,&["candidates","seen_urls","seen_companies","mute_keywords"],&[])?;
 let mut urls=HashSet::new();let mut companies=HashSet::new();let mut keywords=vec![];
 for x in arr(&v["seen_urls"],1000)?{urls.insert(lead_url(x)?);}for x in arr(&v["seen_companies"],1000)?{companies.insert(company(x)?);}for x in arr(&v["mute_keywords"],1000)?{let k=norm(strict_text(x,256,false)?);if !keywords.contains(&k){keywords.push(k)}}
 let(mut new,mut duplicate,mut muted)=(vec![],vec![],vec![]);
 for(i,row)in arr(&v["candidates"],1000)?.iter().enumerate(){fields(row,&["company","url","title","spec"],&[])?;let cn=company(&row["company"])?;let url=lead_url(&row["url"])?;let title=strict_text(&row["title"],4096,false)?;let spec=strict_text(&row["spec"],4096,true)?;
  let mut reasons=vec![];if urls.contains(&url){reasons.push("url")}if companies.contains(&cn){reasons.push("company")}urls.insert(url);companies.insert(cn);
  if !reasons.is_empty(){duplicate.push(json!({"index":i,"reason":"duplicate","matched_on":reasons,"candidate":row}));continue}
  let texts=[norm(s(&row["company"])?),norm(title),norm(spec)];let matches:Vec<_>=keywords.iter().filter(|k|texts.iter().any(|x|x.contains(k.as_str()))).cloned().collect();
  if !matches.is_empty(){muted.push(json!({"index":i,"reason":"mute_keyword","matched_keywords":matches,"candidate":row}));continue}new.push(row.clone())
 }
 Ok(seal(json!({"new_leads":new,"skipped_duplicates":duplicate,"skipped_muted":muted,"advisory_only":true})))
}
const CONTACTS:[&str;5]=["phone","email","whatsapp","wechat","website"];
fn clean(x:&str)->String{x.nfkc().collect::<String>().replace("\r\n","\n").replace('\r',"\n").trim().into()}
fn contact_fold(x:&str)->String{clean(x).split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()}
fn phone(x:&str)->Option<String>{
 let x=clean(x);if !pattern(r"^\+?[0-9() .-]+$",&x){return None}
 let mut d:String=x.chars().filter(|x|x.is_ascii_digit()).collect();
 if d.starts_with("82"){let a=&d[2..];d=format!("82{}",a.strip_prefix('0').unwrap_or(a));}
 else if d.starts_with('0'){d=format!("82{}",&d[1..])}
 else if !x.starts_with('+'){return None}
 if pattern(r"^[1-9][0-9]{7,14}$",&d){Some(d)}else{None}
}
fn whatsapp(x:&str)->Option<String>{let c=clean(x);let a=re(r"(?i)^(?:https?://)?(?:www\.)?wa\.me/([0-9]+)/?$");if let Some(m)=a.captures(&c){phone(&format!("+{}",&m[1]))}else{phone(&c)}}
const CONTACT_EMAIL:&str=r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}";
fn email(x:&str)->Option<String>{let a=contact_fold(x);if pattern(&format!("(?i)^{}$",CONTACT_EMAIL),&a){Some(a)}else{None}}
fn website(x:&str)->Option<String>{let x=clean(x);if x.is_empty(){return None}let x=if pattern(r"^[A-Za-z]+://",&x){x}else{format!("https://{}",x)};let u=url_parts(&x).ok()?;let h=u.host.strip_prefix("www.").unwrap_or(&u.host);if !u.fragment.is_empty()||!pattern(r"^[a-z0-9.-]+\.[a-z]{2,63}$",h){return None}Some(format!("{}{}{}{}",h,u.port.map_or("".into(),|p|format!(":{}",p)),u.path.trim_end_matches('/'),if u.query.is_empty(){"".into()}else{format!("?{}",u.query)}))}
fn word(c:char)->bool{c.is_alphanumeric()||c=='_'}
fn before(x:&str,i:usize)->Option<char>{x[..i].chars().next_back()}
fn after(x:&str,i:usize)->Option<char>{x[i..].chars().next()}
fn phone_tokens(x:&str)->HashSet<String>{let mut a=HashSet::new();for m in re(r"(?:\+[1-9]|82|0)[0-9() .-]{7,30}").find_iter(x){if before(x,m.start()).map_or(false,|c|word(c)||c=='@'||c=='.')||after(x,m.end()).map_or(false,word){continue}if let Some(n)=phone(m.as_str().trim().trim_end_matches([' ','.','-'])){a.insert(n);}}a}
fn strip_wa(x:&str)->String{re(r"(?i)(?:https?://)?(?:www\.)?wa\.me/[0-9]+").replace_all(x,"").into_owned()}
fn contact_tokens(x:&str)->BTreeMap<&'static str,HashSet<String>>{
 let x=clean(x);let(mut ph,mut em,mut web,mut wa)=(HashSet::new(),HashSet::new(),HashSet::new(),HashSet::new());
 for m in re(&format!("(?i){}",CONTACT_EMAIL)).find_iter(&x){if before(&x,m.start()).map_or(false,|c|c.is_ascii_alphanumeric()||"._%+-".contains(c))||after(&x,m.end()).map_or(false,|c|c.is_ascii_alphanumeric()||".-".contains(c)){continue}if let Some(a)=email(m.as_str()){em.insert(a);}}
 let url_re=re(r#"(?i)(?:https?://)?(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?::[0-9]+)?(?:/[^\s<>"'|,;]*)?"#);
 for m in url_re.find_iter(&x){if before(&x,m.start()).map_or(false,|c|c.is_ascii_alphanumeric()||"@.-".contains(c))||after(&x,m.end()).map_or(false,|c|c.is_ascii_alphanumeric()||".-".contains(c)){continue}if let Some(a)=website(m.as_str().trim_end_matches(['.','!','?',']',')'])){web.insert(a);}}
 let wa_re=re(r"(?i)(?:https?://)?(?:www\.)?wa\.me/([0-9]+)");
 for c in wa_re.captures_iter(&x){let m=c.get(0).unwrap();if before(&x,m.start()).map_or(false,|c|c.is_ascii_alphanumeric()||".-".contains(c))||after(&x,m.end()).map_or(false,|c|c.is_ascii_alphanumeric()||"/.-".contains(c)){continue}if let Some(a)=phone(&format!("+{}",&c[1])){wa.insert(a);}}
 let wa_label=re(r"(?i)\bwhats\s*app\b|왓츠앱|와츠앱");let lines:Vec<_>=x.lines().collect();
 for(i,l)in lines.iter().enumerate(){if let Some(m)=wa_label.find(l){let tail=&l[m.end()..];wa.extend(phone_tokens(tail));if tail.trim_matches([' ',':','|','-']).is_empty(){wa.extend(phone_tokens(lines.get(i+1).copied().unwrap_or("")))}ph.extend(phone_tokens(&strip_wa(&l[..m.start()])))}
 else if !(i>0&&wa_label.is_match(lines[i-1])&&wa_label.replace_all(lines[i-1],"").trim_matches([' ',':','|','-']).is_empty()){ph.extend(phone_tokens(&strip_wa(l)));}}
 BTreeMap::from([("phone",ph),("email",em),("website",web),("whatsapp",wa)])
}
fn wechat_present(x:&str,w:&str)->bool{
 let we=re(r"(?i)\bwe\s*chat\b|위챗");let x=clean(x);
 if pattern(r"(?i)^(?:we\s*chat|위챗)$",w){return we.is_match(&x)}
 let lines:Vec<_>=x.lines().collect();let needle=contact_fold(w);
 for (i,l)in lines.iter().enumerate(){let f=contact_fold(l);for(j,m)in f.match_indices(&needle){let end=j+m.len();if before(&f,j).map_or(false,|c|word(c)||c=='-')||after(&f,end).map_or(false,|c|word(c)||c=='-'){continue}if we.is_match(&lines[i.saturating_sub(1)..std::cmp::min(i+2,lines.len())].join(" ")){return true}}}false
}
fn outro(v:&V)->R<V>{
 fields(v,&["outro_text","description_text","required_contacts"],&[])?;fields(&v["required_contacts"],&CONTACTS,&[])?;
 for k in ["outro_text","description_text"]{check(s(&v[k])?.chars().count()<=32768,"Invalid text")?;}
 let mut required:BTreeMap<&str,Vec<Option<String>>>=BTreeMap::new();
 for field in CONTACTS{let x=&v["required_contacts"][field];let items=if x.is_null()||x.is_string(){vec![x.clone()]}else{arr(x,10)?.clone()};let items=if items.is_empty(){vec![V::Null]}else{items};let mut values=vec![];
  for item in items{if item.is_null()||item.as_str().map_or(false,|x|clean(x).is_empty()){values.push(None);continue}
   let val=s(&item)?;check(val.chars().count()<=300,"Invalid required contact")?;
   let value=match field{"wechat"=>Some(contact_fold(val)),"phone"=>phone(val),"email"=>email(val),"whatsapp"=>whatsapp(val),"website"=>website(val),_=>None};
   check(value.as_ref().map_or(false,|a|!a.is_empty()),"Malformed required contact")?;values.push(value);
  }required.insert(field,values);
 }
 let missing=|text:&str|{let t=contact_tokens(text);CONTACTS.iter().filter(|f|required[**f].iter().any(|v|v.as_ref().map_or(true,|x|if **f=="wechat"{!wechat_present(text,x)}else{!t[**f].contains(x)}))).copied().collect::<Vec<_>>()};
 let a=missing(s(&v["outro_text"])?);let b=missing(s(&v["description_text"])?);
 Ok(seal(json!({"ok":a.is_empty()&&b.is_empty(),"missing_in_outro":a,"missing_in_description":b,"advisory_only":true,"independent_contact_verification":false,"extra_llm_calls":0})))
}
fn run(id:&str,v:&V)->R<V>{match id{
 "notion.poll_diff.v1"=>notion(v),"radar.metrics_diff.v1"=>metrics(v),"mail.triage_filter.v1"=>triage(v),"slack.thread_diff.v1"=>slack(v),
 "daily.midnight_stats.v1"=>midpoint(v),"deals.board_html.v1"=>deal(v),"briefing.rank_pack.v1"=>briefing(v),"customs.shipment_verify.v1"=>customs(v),"patec.outro_contact_check.v1"=>outro(v),"calendar.event_check.v1"=>calendar(v),"patec.lead_filter.v1"=>leads(v),
 "notion.chat_room.v1"=>notion_room::run(v),
 "promo.idea_capture.v1"=>promo_idea::run(v),
 "release.asset_pack.v1"|"release.facts_verify.v1"|"social.text_weight_check.v1"|"social.verify_live.v1"=>launch_phase1::run(id,v),
 "release.github_publish.v1"|"promo.publish_pack.v1"=>launch_publish::run(id,v),
 "launch.preflight_check.v1"=>launch_phase2b::preflight(v),
 "launch.channel_capability_check.v1"=>launch_phase2b::capability(v),
 "launch.post_monitor.v1"=>launch_phase2b::monitor(v),
 "profile.sync_manifest.v1"|"github.profile_readme_sync.v1"|"launch.report_bundle.v1"|"promo.draft_from_diff.v1"=>launch_phase2a::run(id,v),
 "meta.repeat_detect_nudge.v1"=>launch_meta_nudge::run(v),
 "task.eta_progress.v1"=>launch_eta_progress::run(id,v),
 "mail.reply_extract.v1"=>community_reply::extract(v),
 "community.reply_fetch.v1"=>community_reply::fetch(v),
 "qa.test_result_aggregate.v1"=>launch_qa_aggregate::run(v),
 _=>fail("Unknown Rust automation node")
}}
// serde_json parses the grammar; this bounded lexical pass additionally rejects
// duplicate decoded object keys, matching the existing Python CLI fail-closed contract.
fn no_duplicate_json_keys(raw:&str)->R<()>{
 fn skip(b:&[u8],i:&mut usize){while *i<b.len()&&b[*i].is_ascii_whitespace(){*i+=1}}
 fn string(raw:&str,i:&mut usize)->R<String>{
  let b=raw.as_bytes();let start=*i;check(b.get(*i)==Some(&b'"'),"Invalid JSON string")?;*i+=1;
  while *i<b.len(){match b[*i]{b'\\'=>{*i+=2},b'"'=>{*i+=1;return serde_json::from_str(&raw[start..*i]).map_err(|_|"Invalid JSON string".into())},_=>*i+=1}}
  fail("Invalid JSON string")
 }
 fn value(raw:&str,i:&mut usize,depth:usize)->R<()>{
  check(depth<=128,"JSON nesting limit exceeded")?;let b=raw.as_bytes();skip(b,i);
  match b.get(*i).copied(){
   Some(b'{')=>{*i+=1;skip(b,i);let mut keys=HashSet::new();if b.get(*i)==Some(&b'}'){*i+=1;return Ok(())}
    loop{skip(b,i);let k=string(raw,i)?;check(keys.insert(k),"Duplicate JSON key")?;skip(b,i);check(b.get(*i)==Some(&b':'),"Invalid JSON object")?;*i+=1;value(raw,i,depth+1)?;skip(b,i);match b.get(*i){Some(b',')=>*i+=1,Some(b'}')=>{*i+=1;break},_=>return fail("Invalid JSON object")}}}
   Some(b'[')=>{*i+=1;skip(b,i);if b.get(*i)==Some(&b']'){*i+=1;return Ok(())}
    loop{value(raw,i,depth+1)?;skip(b,i);match b.get(*i){Some(b',')=>*i+=1,Some(b']')=>{*i+=1;break},_=>return fail("Invalid JSON array")}}}
   Some(b'"')=>{string(raw,i)?;}
   Some(_)=>{while *i<b.len()&&!b[*i].is_ascii_whitespace()&&![b',',b'}',b']'].contains(&b[*i]){*i+=1}}
   None=>return fail("Invalid JSON input")
  }Ok(())
 }
 let mut i=0;value(raw,&mut i,0)?;skip(raw.as_bytes(),&mut i);check(i==raw.len(),"Trailing JSON input")
}
fn main(){
 let args:Vec<String>=std::env::args().collect();
 let result=(||->R<V>{check(args.len()==2,"Usage: nol-automation-rust <node-id> [JSON stdin]")?;let mut raw=String::new();io::stdin().take(2*1024*1024+1).read_to_string(&mut raw).map_err(|_|"Invalid JSON input")?;check(raw.len()<=2*1024*1024,"Input too large")?;
 let mut v:V=serde_json::from_str(&raw).map_err(|_|"Invalid JSON input")?;no_duplicate_json_keys(&raw)?;input_numbers(&mut v);
 let start=std::time::Instant::now();let r=run(&args[1],&v)?;let h=sha(&canonical(&r));
 Ok(json!({"node_id":args[1],"result":{"type":"object","value":r},"result_sha256":h,"duration_ms":(start.elapsed().as_secs_f64()*1000000.0).round()/1000.0,"backend":"rust-native-automation","extra_llm_calls":0}))
 })();
 let room=args.get(1).map_or(false,|x|x=="notion.chat_room.v1");
 match result{Ok(v)=>{println!("{}",canonical(&v));if room&&v["result"]["value"]["op"]=="poll"&&v["result"]["value"]["quiet"]==true{std::process::exit(1)}},Err(e)=>{println!("{}",json!({"error":{"code":"SCHEMA","message":e}}));std::process::exit(if room{2}else{1})}}
}
