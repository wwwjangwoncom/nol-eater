//! Deterministic reply candidates and caller-supplied public observations; no I/O.
use super::*;
const PLATFORMS:&[&str]=&["itch","dev","hashnode","github","peerlist","x","youtube","reddit","discord"];
fn digest(v:&V)->R<&str>{let x=s(v)?;check(x.len()==64&&x.bytes().all(|c|c.is_ascii_digit()||(b'a'..=b'f').contains(&c)),"Invalid hash")?;Ok(x)}
fn text(v:&V,n:usize,empty:bool)->R<String>{let x=s(v)?;check(x.chars().count()<=n&&(empty||!x.trim().is_empty())&&!x.contains('\0'),"Invalid text")?;Ok(x.replace("\r\n","\n").replace('\r',"\n"))}
fn nullable(v:&V)->R<Option<bool>>{if v.is_null(){Ok(None)}else{Ok(Some(b(v)?))}}
fn stamped(v:&V)->R<Option<i64>>{if v.is_null(){return Ok(None)}let x=count(v)?;check((100..=599).contains(&x),"Invalid status")?;Ok(Some(x))}
fn sealed(mut v:V)->V{v["advisory_only"]=json!(true);v["publication_authorized"]=json!(false);v["external_actions"]=json!(0);v["extra_llm_calls"]=json!(0);seal(v)}
fn sender(v:&V)->R<(Option<String>,Option<&'static str>)>{
 let x=text(v,512,false)?;let mut x=x.trim();check(!x.contains('\n'),"Invalid sender")?;
 let angle=re(r"^[^<>]*<([^<>]+)>$");if x.contains(['<','>']){if let Some(m)=angle.captures(x){x=m.get(1).unwrap().as_str()}else{return Ok((None,None))}}
 let e=re(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@([A-Za-z0-9.-]+)$");
 let Some(m)=e.captures(x) else{return Ok((None,None))};let d=m[1].to_ascii_lowercase();let platform=match d.as_str(){"itch.io"|"updates.itch.io"=>Some("itch"),"dev.to"=>Some("dev"),"hashnode.com"|"mail.hashnode.com"=>Some("hashnode"),"github.com"=>Some("github"),"peerlist.io"=>Some("peerlist"),"x.com"|"twitter.com"=>Some("x"),"youtube.com"=>Some("youtube"),"reddit.com"|"redditmail.com"=>Some("reddit"),"discord.com"|"discordapp.com"=>Some("discord"),_=>None};Ok((Some(d),platform))
}
struct Url{h:String,p:String,q:BTreeMap<String,String>,f:String}
fn spliturl(v:&str)->Option<Url>{
 if v.len()>2048||v.contains(['%','\\']){return None}
 let rx=re(r"^https://([A-Za-z0-9.-]+)(/[A-Za-z0-9_./~-]*)?(?:\?([A-Za-z0-9_.=&-]+))?(?:#([A-Za-z0-9_.:-]+))?$");let m=rx.captures(v)?;
 let h=m[1].to_ascii_lowercase();let p=m.get(2).map_or("/",|x|x.as_str());if p.contains("//")||p.split('/').any(|s|s=="."||s==".."){return None}
 let p=p.trim_end_matches('/');let p=if p.is_empty(){"/"}else{p};let mut q=BTreeMap::new();
 if let Some(raw)=m.get(3){for item in raw.as_str().split('&'){let(k,val)=item.split_once('=')?;if k.is_empty()||q.insert(k.into(),val.into()).is_some(){return None}}}
 Some(Url{h,p:p.into(),q,f:m.get(4).map_or("",|x|x.as_str()).into()})
}
fn direct(platform:Option<&str>,url:&str)->Option<V>{
 let u=spliturl(url)?;let h=u.h.as_str();let p=u.p.as_str();let f=u.f.as_str();let mut tid=None;
 let (rid,canonical)=match platform?{
 "itch" if h=="itch.io"&&f.is_empty()=>{let rx=re(r"^/post/([0-9]{1,20})$");let m=rx.captures(p)?;(m[1].to_string(),format!("https://itch.io{p}"))},
 "dev" if h=="dev.to"&&f.is_empty()=>{let rx=re(r"^/([A-Za-z0-9_-]{1,64})/comment/([A-Za-z0-9]{1,32})$");let m=rx.captures(p)?;(m[2].to_string(),format!("https://dev.to{p}"))},
 "github" if h=="github.com"=>{let rx=re(r"^/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})/(issues|pull|discussions)/([0-9]{1,20})$");let a=re(r"^(?:issuecomment-|discussion_r|discussioncomment-)([0-9]{1,20})$");let m=rx.captures(p)?;let n=a.captures(f)?;let t=format!("{}/{}/{}/{}",m[1].to_ascii_lowercase(),m[2].to_ascii_lowercase(),&m[3],&m[4]);let c=format!("https://github.com/{t}#{f}");tid=Some(t);(n[1].to_string(),c)},
 "hashnode" if pattern(r"^[A-Za-z0-9-]+\.hashnode\.dev$",h)&&pattern(r"^/[A-Za-z0-9_-]{1,200}$",p)=>{let a=re(r"^comment-([A-Za-z0-9_-]{1,100})$");let n=a.captures(f)?;tid=Some(format!("{h}{p}"));(n[1].to_string(),format!("https://{h}{p}#{f}"))},
 "peerlist" if h=="peerlist.io"&&pattern(r"^/[A-Za-z0-9_-]{1,80}/project/[A-Za-z0-9_-]{1,200}$",p)=>{let a=re(r"^comment-([A-Za-z0-9_-]{1,100})$");let n=a.captures(f)?;tid=Some(p.into());(n[1].to_string(),format!("https://peerlist.io{p}#{f}"))},
 "x" if ["x.com","twitter.com"].contains(&h)&&f.is_empty()=>{let rx=re(r"^/([A-Za-z0-9_]{1,64})/status/([0-9]{1,20})$");let n=rx.captures(p)?;(n[2].to_string(),format!("https://x.com{p}"))},
 "youtube" if ["youtube.com","www.youtube.com"].contains(&h)&&p=="/watch"&&f.is_empty()=>{let t=u.q.get("v")?;let r=u.q.get("lc")?;if !pattern(r"^[A-Za-z0-9_-]{11}$",t)||!pattern(r"^[A-Za-z0-9_.-]{1,160}$",r){return None}tid=Some(t.clone());(r.clone(),format!("https://www.youtube.com/watch?v={t}&lc={r}"))},
 "reddit" if ["reddit.com","www.reddit.com","old.reddit.com"].contains(&h)&&f.is_empty()=>{let rx=re(r"^/r/([A-Za-z0-9_]{1,50})/comments/([A-Za-z0-9]{1,20})/([A-Za-z0-9_-]{1,200})/([A-Za-z0-9]{1,20})$");let n=rx.captures(p)?;tid=Some(n[2].to_string());(n[4].to_string(),format!("https://www.reddit.com{p}/"))},
 "discord" if ["discord.com","discordapp.com"].contains(&h)&&f.is_empty()=>{let rx=re(r"^/channels/([0-9]{1,20})/([0-9]{1,20})/([0-9]{1,20})$");let n=rx.captures(p)?;tid=Some(format!("{}/{}",&n[1],&n[2]));(n[3].to_string(),format!("https://discord.com{p}"))},
 _=>return None
 };
 Some(json!({"reply_url":canonical,"thread_id":tid,"reply_id":rid}))
}
fn hash(v:&V)->String{sha(&canonical(v))}
pub fn extract(v:&V)->R<V>{
 fields(v,&["mailbox","sender","subject","text","html","sender_authenticated","prior_dedup_sha256"],&[])?;check(v["mailbox"]=="gmail"||v["mailbox"]=="naver","Invalid mailbox")?;
 let(domain,platform)=sender(&v["sender"])?;let title=text(&v["subject"],512,false)?;let title=title.trim();check(!title.contains('\n'),"Invalid subject")?;
 let a=text(&v["text"],65536,true)?;let btxt=text(&v["html"],131072,true)?;let auth=nullable(&v["sender_authenticated"])?;
 let mut prior=HashSet::new();for x in arr(&v["prior_dedup_sha256"],1000)?{check(prior.insert(digest(x)?),"Duplicate prior")?}
 let mut found:BTreeMap<String,V>=BTreeMap::new();let mut threads=BTreeSet::new();let mut tracking=false;
 let all=format!("{a}\n{btxt}");let rx=re(r#"https://[^\s<>"'()]+"#);let tr=re(r"^https://(?:url[0-9]+\.dev\.to|cio\.dev\.to)/");let th=re(r"^https://itch\.io/t/([0-9]{1,20})/[A-Za-z0-9_-]{1,200}/?$");
 for m in rx.find_iter(&all){let x=m.as_str().replace("&amp;","&").replace("&#38;","&");let u=x.trim_end_matches(['.',',',';','!','?']);if platform==Some("dev")&&tr.is_match(u){tracking=true}if platform==Some("itch"){if let Some(t)=th.captures(u){threads.insert(t[1].to_string());}}
 if let Some(row)=direct(platform,u){found.insert(s(&row["reply_url"])?.into(),row);check(found.len()<=100,"Too many candidates")?;}}
 let mut explicit=BTreeSet::new();
 if platform==Some("itch"){
 let rx=re(r#"(?i)<a\b[^>]{0,2048}href\s*=\s*["'](https://itch\.io/post/[0-9]{1,20})["'][^>]{0,2048}>([\s\S]{0,1024}?)</a>"#);
 let tags=re(r"<[^>]*>");let label=re(r"(?i)^Reply by\s+\S");
 for m in rx.captures_iter(&btxt){if label.is_match(tags.replace_all(&m[2],"").trim()){explicit.insert(m[1].to_string());}}
 }
 let grouped=platform==Some("itch")&&found.len()>1&&found.len()==explicit.len()&&found.keys().all(|x|explicit.contains(x))&&threads.len()==1;
 let mut candidates=if found.len()==1||grouped{found.values().cloned().collect::<Vec<_>>()}else{vec![]};
 for x in &mut candidates{if platform==Some("itch")&&threads.len()==1{x["thread_id"]=json!(threads.iter().next().unwrap())}let h=hash(&json!({"platform":platform,"reply_url":x["reply_url"]}));x["duplicate"]=json!(prior.contains(h.as_str()));x["dedup_sha256"]=json!(h);}
 let candidate=if candidates.len()==1{let mut x=candidates[0].clone();x.as_object_mut().unwrap().remove("dedup_sha256");x.as_object_mut().unwrap().remove("duplicate");x}else{V::Null};
 let key=if !candidate.is_null(){hash(&json!({"platform":platform,"reply_url":candidate["reply_url"]}))}else if grouped{hash(&json!({"platform":platform,"reply_urls":candidates.iter().map(|x|x["reply_url"].clone()).collect::<Vec<_>>() }))}else{hash(&json!({"platform":platform,"sender_domain":domain,"title":title,"content_sha256":hash(&json!([a,btxt]))}))};
 let mut reasons=vec![];if platform.is_none(){reasons.push("unknown_sender_domain")}if auth!=Some(true){reasons.push("sender_authentication_unconfirmed")}if found.len()>1&&!grouped{reasons.push("ambiguous_direct_reply_links")}else if candidates.is_empty(){reasons.push(if tracking{"opaque_tracking_link"}else{"no_direct_reply_url"})}if threads.len()>1&&platform==Some("itch"){reasons.push("ambiguous_thread_links")}if prior.contains(key.as_str())||(!candidates.is_empty()&&candidates.iter().all(|x|x["duplicate"]==true)){reasons.push("duplicate_notification")}
 Ok(sealed(json!({"mailbox":v["mailbox"],"sender_domain":domain,"platform":platform,"title":title,"candidate":candidate,"candidates":candidates,"candidate_count":found.len(),"dedup_sha256":key,"status":if reasons.is_empty(){"LINK_CANDIDATE"}else{"HOLD"},"reasons":reasons,"reply_identity_verified":false})))
}
pub fn fetch(v:&V)->R<V>{
 fields(v,&["platform","reply_url","source_url","source_kind","http_status","public_observation","reply"],&[])?;
 let platform=s(&v["platform"])?;check(PLATFORMS.contains(&platform),"Invalid platform")?;
 let req=direct(Some(platform),&text(&v["reply_url"],2048,false)?);let src=text(&v["source_url"],2048,false)?;let kind=s(&v["source_kind"])?;check(["public_api","public_html"].contains(&kind),"Invalid source kind")?;
 let status=stamped(&v["http_status"])?;let public=nullable(&v["public_observation"])?;let mut reasons=vec![];
 if !["github","dev"].contains(&platform){reasons.push("unverified_public_read_path")}if req.is_none(){reasons.push("invalid_direct_reply_url")}if public!=Some(true){reasons.push("public_observation_unconfirmed")}if status!=Some(200){reasons.push("http_read_unconfirmed")}
 let mut verified=false;
 if let Some(r)=&req{
  if kind=="public_html"{verified=direct(Some(platform),&src).map_or(false,|x|x["reply_url"]==r["reply_url"]);}
  else if platform=="github"{
   let m=re(r"^https://api\.github\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/comments/([0-9]{1,20})$");
   let t=r["thread_id"].as_str().unwrap_or("");if let Some(m)=m.captures(&src){verified=t.starts_with(&format!("{}/{}/",m[1].to_ascii_lowercase(),m[2].to_ascii_lowercase()))&&r["reply_id"]==m[3]&&!t.contains("/discussions/")}
   let c=re(r"^https://api\.github\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([0-9]{1,20})/comments$");
   if let Some(m)=c.captures(&src){verified|=t==format!("{}/{}/issues/{}",m[1].to_ascii_lowercase(),m[2].to_ascii_lowercase(),&m[3]);}
  }else if platform=="dev"{verified=src==format!("https://dev.to/api/comments/{}",s(&r["reply_id"])?);}
 }
 if !verified{reasons.push("source_reply_link_mismatch")}
 let mut out=V::Null;let r=&v["reply"];
 if r.is_null(){reasons.push("reply_content_unavailable")}else{
  fields(r,&["reply_id","author","content","created_at","parent_title","parent_url"],&[])?;
  let rid=text(&r["reply_id"],160,false)?;let author=text(&r["author"],128,false)?;let content=text(&r["content"],32768,false)?;let pt=text(&r["parent_title"],512,false)?;let pu=text(&r["parent_url"],2048,false)?;
  if req.as_ref().map_or(true,|x|x["reply_id"]!=rid){reasons.push("reply_id_mismatch")}
  let po=spliturl(&pu).map_or(false,|p|p.q.is_empty()&&p.f.is_empty()&&((platform=="github"&&req.as_ref().map_or(false,|x|p.h=="github.com"&&p.p.to_ascii_lowercase()==format!("/{}",x["thread_id"].as_str().unwrap_or(""))))||(platform=="dev"&&p.h=="dev.to"&&pattern(r"^/[A-Za-z0-9_-]{1,64}/[A-Za-z0-9_-]{1,200}$",&p.p))));
  if !po{reasons.push("parent_context_unconfirmed")}
  let at=&r["created_at"];if at.is_null(){reasons.push("exact_timestamp_unavailable")}else{let t=s(at)?;check(t>="1900-01-01"&&pattern(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,3})?Z$",t)&&DateTime::parse_from_rfc3339(t).is_ok(),"Invalid timestamp")?;}
  if reasons.iter().all(|x|["exact_timestamp_unavailable","http_read_unconfirmed"].contains(x))&&(status.is_none()||status==Some(200)){out=json!({"reply_id":rid,"author":author,"content":content,"created_at":at,"parent_title":pt,"parent_url":pu});}
 }
 Ok(sealed(json!({"platform":platform,"status":if reasons.is_empty(){"OBSERVATION_READY"}else{"HOLD"},"reasons":reasons,"reply":out,"reply_url":req.map(|r|r["reply_url"].clone()),"source_scope":"caller_supplied_public_observation_only","network_fetch_performed":false})))
}
