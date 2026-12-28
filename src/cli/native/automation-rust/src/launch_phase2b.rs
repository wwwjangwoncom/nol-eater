//! Pure launch preflight/capability/post monitoring, supplied observations only.
use super::*;
const CHANNELS:&[&str]=&["github","youtube","x","peerlist","dev","hashnode","show_hn","reddit_openai","reddit_claudecode","reddit_localllama"];
fn chan(v:&V)->R<&str>{let x=s(v)?;check(CHANNELS.contains(&x),"Invalid channel")?;Ok(x)}
fn text(v:&V,n:usize)->R<&str>{let x=s(v)?;check(!x.is_empty()&&x.chars().count()<=n&&!x.contains('\0'),"Invalid text")?;Ok(x)}
fn digest(v:&V)->R<&str>{let x=s(v)?;check(x.len()==64&&x.bytes().all(|c|c.is_ascii_digit()||(b'a'..=b'f').contains(&c)),"Invalid digest")?;Ok(x)}
fn nullable(v:&V)->R<Option<bool>>{if v.is_null(){Ok(None)}else{Ok(Some(b(v)?))}}
fn optional_count(v:&V)->R<Option<i64>>{if v.is_null(){Ok(None)}else{Ok(Some(count(v)?))}}
fn sealed(mut v:V)->V{v["advisory_only"]=json!(true);v["publication_authorized"]=json!(false);v["external_actions"]=json!(0);v["extra_llm_calls"]=json!(0);seal(v)}
pub fn preflight(v:&V)->R<V>{
 fields(v,&["channel","draft","logged_in","account_verified","prior_posts"],&[])?;
 let ch=chan(&v["channel"])?;let draft=text(&v["draft"],32768)?.replace("\r\n","\n").replace('\r',"\n");
 check(!draft.trim().is_empty(),"Blank draft")?;
 let login=nullable(&v["logged_in"])?;let verified=nullable(&v["account_verified"])?;let h=sha(&draft);let mut seen=HashSet::new();
 for p in arr(&v["prior_posts"],1000)?{fields(p,&["channel","post_sha256"],&[])?;check(seen.insert((chan(&p["channel"])?,digest(&p["post_sha256"])?)),"Duplicate prior post")?;}
 let mut reasons=vec![];
 if ch=="show_hn"{reasons.push("show_hn_forbidden")}
 if pattern(r"(?i)(^|[^a-z0-9_])patec[ \t\n]+co(\.|$|[^a-z0-9_])",&draft){reasons.push("forbidden_company_reference")}
 if login!=Some(true){reasons.push("login_not_confirmed")}
 if verified!=Some(true){reasons.push("account_not_confirmed")}
 if seen.contains(&(ch,h.as_str())){reasons.push("duplicate_post_hash")}
 Ok(sealed(json!({"channel":ch,"post_sha256":h,"status":if reasons.is_empty(){"REVIEW_ONLY"}else{"HOLD"},"reasons":reasons})))
}
fn item(name:&str,val:Option<bool>)->V{json!({"check":name,"status":if val==Some(true){"PASS"}else{"HOLD"},"reason":if val==Some(true){"confirmed"}else{"unconfirmed_or_unavailable"}})}
pub fn capability(v:&V)->R<V>{
 fields(v,&["channel","http_status","phone_verified","clickable_links","custom_thumbnail","account_age_days","required_age_days","link_count","max_links"],&[])?;
 let ch=chan(&v["channel"])?;let http=optional_count(&v["http_status"])?;check(http.map_or(true,|x|(100..=599).contains(&x)),"Invalid HTTP status")?;
 let obs:Vec<(&str,Option<bool>)>=["phone_verified","clickable_links","custom_thumbnail"].iter().map(|k|Ok((*k,nullable(&v[*k])?))).collect::<R<_>>()?;
 let ns:Vec<Option<i64>>=["account_age_days","required_age_days","link_count","max_links"].iter().map(|k|optional_count(&v[*k])).collect::<R<_>>()?;
 let mut checks=vec![item("http_access",http.map(|x|(200..300).contains(&x)))];
 if http==Some(403){checks[0]["reason"]=json!("http_403_access_blocked")}
 if ch=="youtube"{for(k,val)in obs{checks.push(item(k,val))}}
 if ch=="hashnode"{checks.push(item("account_age_limit",ns[0].zip(ns[1]).map(|(a,b)|a>=b)));checks.push(item("link_limit",ns[2].zip(ns[3]).map(|(a,b)|a<=b)))}
 if ch=="show_hn"{let mut row=item("channel_allowed",Some(false));row["reason"]=json!("show_hn_forbidden");checks.push(row)}
 Ok(sealed(json!({"channel":ch,"status":if checks.iter().any(|x|x["status"]=="HOLD"){"HOLD"}else{"REVIEW_ONLY"},"checks":checks,"observation_scope":"caller_supplied_only"})))
}
type Comments=BTreeMap<(String,String),String>;
struct Snapshot{t:i64,g:Option<Vec<i64>>,y:Option<bool>,c:Option<Comments>}
fn snapshot(v:&V)->R<Snapshot>{
 fields(v,&["observed_at_ms","github","youtube_oembed","comments"],&[])?;
 let t=count(&v["observed_at_ms"])?;let g=if v["github"].is_null(){None}else{fields(&v["github"],&["stars","forks","issues"],&[])?;Some(["stars","forks","issues"].iter().map(|k|count(&v["github"][*k])).collect::<R<Vec<_>>>()?)};
 let y=nullable(&v["youtube_oembed"])?;let c=if v["comments"].is_null(){None}else{
 let mut map=Comments::new();
 for x in arr(&v["comments"],1000)?{fields(x,&["channel","comment_id","content_sha256"],&[])?;let ch=s(&x["channel"])?;check(["peerlist","dev","hashnode"].contains(&ch),"Invalid comment channel")?;let cid=text(&x["comment_id"],128)?;check(pattern(r"^[A-Za-z0-9_.:-]+$",cid),"Invalid comment ID")?;let dg=digest(&x["content_sha256"])?;check(map.insert((ch.into(),cid.into()),dg.into()).is_none(),"Duplicate comment")?;}Some(map)};
 Ok(Snapshot{t,g,y,c})
}
pub fn monitor(v:&V)->R<V>{
 fields(v,&["previous","current"],&[])?;let p=snapshot(&v["previous"])?;let c=snapshot(&v["current"])?;check(c.t>=p.t,"Reversed observation")?;
 let elapsed=c.t-p.t;let ready=elapsed>=7200000;
 let delta=p.g.as_ref().zip(c.g.as_ref()).map(|(p,c)|vec![c[0]-p[0],c[1]-p[1],c[2]-p[2]]);
 let deltas=delta.as_ref().map(|a|json!({"stars":a[0],"forks":a[1],"issues":a[2]}));
 let changes=p.c.as_ref().zip(c.c.as_ref()).map(|(p,c)|c.iter().filter(|(k,v)|p.get(*k)!=Some(*v)).map(|((ch,cid),dg)|json!({"channel":ch,"comment_id":cid,"kind":if p.contains_key(&(ch.clone(),cid.clone())){"edited"}else{"new"},"content_sha256":dg})).collect::<Vec<_>>());
 let yc=p.y.is_some()&&c.y.is_some()&&p.y!=c.y;
 let report=ready&&(delta.as_ref().map_or(false,|v|v.iter().any(|n|*n!=0))||yc||changes.as_ref().map_or(false,|v|!v.is_empty()));
 let incomplete=p.g.is_none()||c.g.is_none()||p.y.is_none()||c.y.is_none()||p.c.is_none()||c.c.is_none();
 Ok(sealed(json!({"status":if ready{"READY"}else{"HOLD"},"elapsed_ms":elapsed,"interval_ms":7200000,"github_deltas":deltas,"youtube_oembed":{"previous":p.y,"current":c.y,"changed":yc},"comment_changes":changes,"should_report":report,"observations_incomplete":incomplete,"scheduled":false})))
}
