//! T11 isolated deterministic review planners. No transport.
use super::*;
const RELEASE:&str="release.github_publish.v1";
const PACK:&str="promo.publish_pack.v1";
const CHANNELS:[&str;7]=["github_release","github_discussions","youtube","x","peerlist","dev","hashnode"];
fn req(c:bool)->R<()>{check(c,"Invalid launch planner input")}
fn key(v:&V,k:&str)->R<()>{let ks:Vec<&str>=k.split(' ').collect();fields(v,&ks,&[])}
fn bounded(v:&V,n:usize)->R<&str>{let x=txt(v,n,true)?;req(!x.contains('\u{7f}'))?;Ok(x)}
fn mat<'a>(v:&'a V,p:&str)->R<&'a str>{let x=s(v)?;req(pattern(&format!(r"\A(?:{})\z",p),x))?;Ok(x)}
fn dig(v:&V,n:usize)->R<&str>{mat(v,&format!("[a-f0-9]{{{}}}",n))}
fn int(v:&V,lo:i64,hi:i64)->R<i64>{let n=count(v)?;req(n>=lo&&n<=hi)?;Ok(n)}
fn day(v:&V)->R<NaiveDate>{let x=mat(v,r"[0-9]{4}-[0-9]{2}-[0-9]{2}")?;req(x>="1900-01-01")?;NaiveDate::parse_from_str(x,"%Y-%m-%d").map_err(|_|"Invalid launch planner input".into())}
fn url(v:&V)->R<&str>{mat(v,r"https://[a-z0-9]+(?:[.-][a-z0-9]+)+/[A-Za-z0-9_./~%-]*")}
fn hash(v:&V)->String{sha(&canonical(v))}
fn whitespace(c:char)->bool{matches!(c,'\u{9}'..='\u{d}'|'\u{1c}'..='\u{20}'|'\u{85}'|'\u{a0}'|'\u{1680}'|'\u{2000}'..='\u{200a}'|'\u{2028}'|'\u{2029}'|'\u{202f}'|'\u{205f}'|'\u{3000}')}
fn asset(v:&V)->R<V>{key(v,"name sha256 size_bytes")?;Ok(json!({"name":mat(&v["name"],r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")?,"sha256":dig(&v["sha256"],64)?,"size_bytes":int(&v["size_bytes"],1,2147483647)?}))}
fn result(mut v:V)->V{v["publication_authorized"]=json!(false);v["execution_mode"]=json!("plan_only");v["runtime_llm_calls"]=json!(0);v["external_calls"]=json!(0);seal(v)}
fn optdig(v:&V,n:usize)->R<V>{if v.is_null(){Ok(V::Null)}else{Ok(json!(dig(v,n)?))}}
fn optint(v:&V,lo:i64,hi:i64)->R<V>{if v.is_null(){Ok(V::Null)}else{Ok(json!(int(v,lo,hi)?))}}
fn release(d:&V)->R<V>{
 key(d,"repo tag commit title body discussion assets source_sha256 source_approved observed")?;
 let repo=mat(&d["repo"],r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}")?;req(repo.split('/').all(|x|x!="."&&x!=".."))?;
 let tag=mat(&d["tag"],r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?")?;let commit=dig(&d["commit"],40)?;
 let title=bounded(&d["title"],256)?;let body=bounded(&d["body"],125000)?;let discussion=bounded(&d["discussion"],65000)?;
 req(!title.trim_matches(whitespace).is_empty()&&!body.trim_matches(whitespace).is_empty())?;
 let assets:Vec<V>=arr(&d["assets"],20)?.iter().map(asset).collect::<R<_>>()?;
 req(assets.iter().map(|a|a["name"].as_str().unwrap().to_ascii_lowercase()).collect::<HashSet<_>>().len()==assets.len())?;
 let spec=json!({"repo":repo,"tag":tag,"commit":commit,"title":title,"body":body,"discussion":discussion,"assets":assets});
 let approved=b(&d["source_approved"])? & (dig(&d["source_sha256"],64)?==hash(&spec));
 let origin=format!("https://github.com/{repo}");
 let mut targets:Vec<(String,String,String,V)>=vec![("release".into(),format!("{origin}/releases/tag/{tag}"),hash(&json!({"title":title,"body":body})),V::Null)];
 for a in &assets{targets.push((format!("asset:{}",s(&a["name"])?),format!("{origin}/releases/download/{tag}/{}",s(&a["name"])?),s(&a["sha256"])?.into(),a["size_bytes"].clone()));}
 if !discussion.is_empty(){targets.push(("discussion".into(),format!("{origin}/discussions/"),sha(discussion),V::Null));}
 let mut obs=BTreeMap::new();
 for x in arr(&d["observed"],100)?{
  key(x,"target url http_status anonymous observed_sha256 observed_size_bytes observed_commit attempts rate_limited retry_after_seconds receipt_sha256")?;
  let k=bounded(&x["target"],140)?;req(!obs.contains_key(k)&&targets.iter().any(|t|t.0==k))?;
  let o=json!({"target":k,"url":url(&x["url"])?,"http_status":int(&x["http_status"],100,599)?,"anonymous":b(&x["anonymous"])?,"observed_sha256":optdig(&x["observed_sha256"],64)?,"observed_size_bytes":optint(&x["observed_size_bytes"],0,2147483647)?,"observed_commit":optdig(&x["observed_commit"],40)?,"attempts":int(&x["attempts"],1,100)?,"rate_limited":b(&x["rate_limited"])?,"retry_after_seconds":optint(&x["retry_after_seconds"],1,3600)?});
  let valid=dig(&x["receipt_sha256"],64)?==hash(&o);obs.insert(k.to_owned(),(o,valid));
 }
 let mut items=vec![];
 for (k,u,h,n) in targets{
  let mut st="HOLD";let mut reason="source_not_approved_or_hash_mismatch";
  if approved{
   if let Some((o,valid))=obs.get(&k){
    let observed=s(&o["url"])?;
    let url_ok=if k=="discussion"{observed.strip_prefix(&u).map_or(false,|x|pattern(r"\A[1-9][0-9]*\z",x))}else{observed==u};
    if !valid||!url_ok{reason="receipt_or_target_mismatch"}
    else if o["anonymous"]!=true{reason="anonymous_readback_required"}
    else if o["http_status"]==200&&o["observed_sha256"]==h&&o["observed_size_bytes"]==n&&(k!="release"||o["observed_commit"]==commit){st="SUPPLIED_READBACK_MATCH";reason="caller_receipt_only_not_fetched"}
    else if o["http_status"]==403{if o["attempts"]==1&&o["rate_limited"]==true&&!o["retry_after_seconds"].is_null(){st="MANUAL_RETRY_REVIEW";reason="single_rate_limit_retry_may_be_reviewed_after_wait"}else{reason="403_manual_review_no_automatic_retry"}}
    else if o["http_status"]==404{reason="not_found_check_visibility_and_permissions_manually"}
    else{reason="readback_mismatch_or_http_error"}
   }else{reason="no_anonymous_readback_receipt"}
  }
  items.push(json!({"target":k,"expected_url":u,"expected_sha256":h,"expected_size_bytes":n,"status":st,"reason":reason,"remaining_manual_retry_budget":if st=="MANUAL_RETRY_REVIEW"{1}else{0}}));
 }
 let all=items.iter().all(|x|x["status"]=="SUPPLIED_READBACK_MATCH");
 Ok(result(json!({"node":RELEASE,"source_approved":approved,"repo":repo,"tag":tag,"commit":commit,"items":items,"all_supplied_readbacks_match":all,"verification_scope":"caller supplied receipt; no independent network verification"})))
}
fn pack(d:&V)->R<V>{
 key(d,"as_of drafts previous_content_sha256")?;let as_of=day(&d["as_of"])?;
 let mut seen=HashSet::<String>::new();for x in arr(&d["previous_content_sha256"],1000)?{seen.insert(dig(x,64)?.into());}
 let mut by=BTreeMap::new();
 for x in arr(&d["drafts"],7)?{
  key(x,"channel title body links images author source_sha256 source_approved rules")?;
  let c=s(&x["channel"])?;req(CHANNELS.contains(&c)&&!by.contains_key(c))?;
  let title=bounded(&x["title"],125000)?;let body=bounded(&x["body"],125000)?;
  let links:Vec<&str>=arr(&x["links"],40)?.iter().map(|v|Ok(url(v)?.trim_end_matches('/'))).collect::<R<_>>()?;
  let images:Vec<V>=arr(&x["images"],20)?.iter().map(asset).collect::<R<_>>()?;
  let author=mat(&x["author"],"human|ai_assisted|ai_generated")?;
  let source=json!({"channel":c,"title":title,"body":body,"links":links,"images":images,"author":author});
  let approved=b(&x["source_approved"])? & (dig(&x["source_sha256"],64)?==hash(&source));
  let r=&x["rules"];key(r,"checked_on rules_sha256 source_url promotion_allowed author_allowed source_verified")?;
  let checked=day(&r["checked_on"])?;dig(&r["rules_sha256"],64)?;
  let host=url(&r["source_url"])?.split('/').nth(2).unwrap();let perm=b(&r["promotion_allowed"])?;let auth=b(&r["author_allowed"])?;
  let (lt,lb,ll,li,hosts):(usize,usize,usize,usize,&[&str])=match c{
   "github_release"=>(256,125000,20,0,&["docs.github.com","github.com"]),"github_discussions"=>(256,65000,20,10,&["docs.github.com","github.com"]),
   "youtube"=>(100,5000,5,1,&["support.google.com","www.youtube.com"]),"x"=>(0,140,1,4,&["help.x.com"]),
   "peerlist"=>(100,2000,3,4,&["help.peerlist.io","peerlist.io"]),"dev"=>(128,50000,10,4,&["dev.to"]),_=>(120,50000,10,4,&["hashnode.com"])};
  let verified=b(&r["source_verified"])?&&hosts.contains(&host);let fresh=(0..=7).contains(&(as_of-checked).num_days());
  let content_hash=hash(&json!({"title":title,"body":body,"links":links,"images":images}));
  let mut reasons=vec![];
  if !approved{reasons.push("source_not_approved_or_hash_mismatch")}
  if !fresh||!perm||!auth||!verified{reasons.push("rules_unknown_stale_or_not_permitted")}
  if super::launch_phase1::draft_residue(title)||super::launch_phase1::draft_residue(body){reasons.push("forbidden_draft_residue")}
  if c=="dev"&&author!="human"{reasons.push("dev_promotion_human_written_only")}
  if body.trim_matches(whitespace).is_empty()||title.chars().count()>lt||body.chars().count()>lb{reasons.push("text_limit_or_empty")}
  if c=="x"&&body.chars().count()*2>280{reasons.push("conservative_x_weight_limit")}
  let all=format!("{title} {body}");
  let scanner=re(r#"https?://[^\x09-\x0d\x1c-\x20\u{85}\u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}<>"']+"#);
  if all.contains('\u{85}')||all.contains('\u{feff}')||links.len()>ll||links.iter().copied().collect::<HashSet<_>>().len()!=links.len()||scanner.find_iter(&all).any(|v|!links.contains(&v.as_str().trim_end_matches(&['/','.',',',')',';',']'][..])))||pattern(r"(?i-u:javascript:|data:|file:|www\.)",&all){reasons.push("link_limit_or_duplicate")}
  if images.len()>li||images.iter().map(|a|a["sha256"].as_str().unwrap()).collect::<HashSet<_>>().len()!=images.len()||images.iter().any(|a|a["size_bytes"].as_i64().unwrap()>3000000||!pattern(r"(?i-u:\.(?:png|jpe?g|webp))\z",a["name"].as_str().unwrap())){reasons.push("image_limit_type_or_duplicate")}
  if seen.contains(&content_hash){reasons.push("duplicate_content")}
  if reasons.is_empty(){seen.insert(content_hash.clone());}
  by.insert(c.to_owned(),json!({"channel":c,"status":if reasons.is_empty(){"REVIEW_ONLY"}else{"HOLD"},"reasons":reasons,"content_sha256":content_hash,"source_sha256":hash(&source),"title_length":title.chars().count(),"body_length":body.chars().count(),"link_count":links.len(),"image_count":images.len(),"draft":if reasons.is_empty(){source}else{V::Null}}));
 }
 let channels:Vec<V>=CHANNELS.iter().map(|c|by.remove(*c).unwrap_or(json!({"channel":c,"status":"HOLD","reasons":["missing_draft"]}))).collect();
 Ok(result(json!({"node":PACK,"as_of":d["as_of"],"channels":channels,"policy_scope":"caller supplied rules attestation; conservative planner limits, not official platform maxima"})))
}
pub fn run(node:&str,v:&V)->R<V>{match node{RELEASE=>release(v),PACK=>pack(v),_=>fail("Unknown launch planner")}}
