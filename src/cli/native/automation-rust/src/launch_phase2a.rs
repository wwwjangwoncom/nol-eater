 //! Offline launch promotion plans. No external actions.
use super::*;
const CHANNELS:[&str;6]=["dev","github","hashnode","peerlist","x","youtube"];
const START:&str="<!-- NOL-LAUNCH:START -->";
const END:&str="<!-- NOL-LAUNCH:END -->";
fn req(c:bool)->R<()>{check(c,"Invalid bounded launch input")}
fn key(v:&V,ks:&[&str])->R<()>{fields(v,ks,&[])}
fn white(c:char)->bool{matches!(c,'\u{9}'..='\u{d}'|'\u{1c}'..='\u{20}'|'\u{85}'|'\u{a0}'|'\u{1680}'|'\u{2000}'..='\u{200a}'|'\u{2028}'|'\u{2029}'|'\u{202f}'|'\u{205f}'|'\u{3000}')}
fn text(v:&V,n:usize,empty:bool,multi:bool)->R<&str>{let x=s(v)?;req(x.chars().count()<=n&&(empty||!x.trim_matches(white).is_empty())&&!x.chars().any(|c|((c as u32)<32&&(!multi||!matches!(c,'\n'|'\r'|'\t')))||c=='\u{7f}'||matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')))?;Ok(x)}
fn plain(v:&V,n:usize,empty:bool)->R<&str>{let x=text(v,n,empty,false)?;req(!pattern(r"(?i)[<>\u{85}\u{2028}\u{2029}]|\b(?:api[_ -]?key|password|secret|token)\s*[:=]",x))?;Ok(x)}
fn mat<'a>(v:&'a V,p:&str)->R<&'a str>{let x=s(v)?;req(pattern(&format!(r"\A(?:{})\z",p),x))?;Ok(x)}
fn ident(v:&V)->R<&str>{mat(v,r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")}
fn digest(v:&V)->R<&str>{mat(v,r"[0-9a-f]{64}")}
fn tag(v:&V)->R<&str>{mat(v,r"v[0-9]{1,6}\.[0-9]{1,6}(?:\.[0-9]{1,6})?")}
fn url(v:&V)->R<&str>{text(v,2048,false,false)?;let x=mat(v,r"https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}(?:/[A-Za-z0-9._~/-]*)?")?;let h=x.split('/').nth(2).unwrap();req(!h.contains("..")&&h.split('.').all(|a|pattern(r"\A[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\z",a)))?;req(x.split('/').skip(3).all(|a|a!="."&&a!=".."))?;Ok(x)}
fn repo(v:&V)->R<&str>{let x=mat(v,r"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+")?;req(x.split('/').skip(3).all(|a|a!="."&&a!=".."))?;Ok(x)}
fn hash(v:&V)->String{sha(&canonical(v))}
fn profile(v:&V)->R<V>{key(v,&["bio","tagline","link"])?;Ok(json!({"bio":plain(&v["bio"],2400,true)?,"tagline":plain(&v["tagline"],240,true)?,"link":if v["link"].is_null(){V::Null}else{json!(url(&v["link"])?)}}))}
fn sync(v:&V)->R<V>{
 key(v,&["desired","observed"])?;key(&v["desired"],&CHANNELS)?;key(&v["observed"],&CHANNELS)?;
 let mut desired=Map::new();let mut observed=Map::new();
 for k in CHANNELS{desired.insert(k.into(),profile(&v["desired"][k])?);observed.insert(k.into(),if v["observed"][k].is_null(){V::Null}else{profile(&v["observed"][k])?});}
 let mut diff=vec![];
 for k in CHANNELS{if observed[k].is_null(){diff.push(json!({"channel":k,"status":"unobserved","changes":[]}))}else{
  let changes:Vec<V>=["bio","tagline","link"].iter().filter_map(|f|if observed[k][*f]!=desired[k][*f]{Some(json!({"field":f,"before":observed[k][*f],"after":desired[k][*f]}))}else{None}).collect();
  if !changes.is_empty(){diff.push(json!({"channel":k,"status":"different","changes":changes}));}
 }}
 let manifest=V::Object(desired);let mh=hash(&manifest);let all=diff.is_empty();
 Ok(json!({"manifest":manifest,"manifest_sha256":mh,"diff":diff,"all_match":all,"observed_scope":"caller_supplied"}))
}
fn http(e:&V)->R<V>{key(e,&["url","status","body","body_sha256"])?;let u=url(&e["url"])?;req(num(&e["status"])?==200.0)?;let body=text(&e["body"],262144,false,true)?;let h=digest(&e["body_sha256"])?;req(h==sha(body))?;Ok(json!({"url":u,"status":200,"body_sha256":h}))}
fn readme(v:&V)->R<V>{
 key(v,&["readme_url","evidence","slogan","version","link"])?;
 let u=url(&v["readme_url"])?;req(u.starts_with("https://raw.githubusercontent.com/")&&u.ends_with("/README.md")&&u.split('/').count()>=7)?;
 let e=http(&v["evidence"])?;req(e["url"]==u)?;
 let body=s(&v["evidence"]["body"])?;req(body.matches(START).count()==1&&body.matches(END).count()==1)?;
 let i=body.find(START).unwrap()+START.len();let j=body.find(END).unwrap();req(i<=j)?;
 let slogan=plain(&v["slogan"],240,false)?;req(!slogan.chars().any(|c|matches!(c,'*'|'_'|'\x60'|'['|']'|'\\')))?;
 let version=tag(&v["version"])?;req(version=="v1.0")?;let link=repo(&v["link"])?;
 let block=format!("\n{slogan}\n\nRelease: {version}\n\n{link}\n");
 let out=format!("{}{block}{}",&body[..i],&body[j..]);let after=sha(&out);
 Ok(json!({"proposed_readme":out,"changed":out!=body,"before_sha256":sha(body),"after_sha256":after,"http_evidence":e,"managed_block_only":true}))
}
fn path(v:&V)->R<&str>{text(v,512,false,false)?;let x=mat(v,r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")?;req(x.split('/').all(|a|a!="."&&a!="..")&&[".png",".jpg",".jpeg",".webp"].iter().any(|e|x.to_ascii_lowercase().ends_with(e)))?;Ok(x)}
fn md(x:&str)->String{let mut out=String::new();for c in x.chars(){if matches!(c,'\\'|'\x60'|'*'|'_'|'['|']'|'#'|'|'){out.push('\\')}out.push(c)}out}
fn report(v:&V)->R<V>{
 key(v,&["title","links","screenshots","http_evidence","notion_data_source_id"])?;let title=plain(&v["title"],240,false)?;let source=ident(&v["notion_data_source_id"])?;
 let mut evidence=BTreeMap::new();for e in arr(&v["http_evidence"],50)?{let r=http(e)?;let u=s(&r["url"])?.to_owned();req(!evidence.contains_key(&u))?;evidence.insert(u,r);}
 let mut links=BTreeMap::<String,String>::new();
 for x in arr(&v["links"],50)?{key(x,&["label","url"])?;let u=url(&x["url"])?;req(evidence.contains_key(u)&&!links.contains_key(u))?;links.insert(u.into(),plain(&x["label"],120,false)?.into());}
 req(!links.is_empty()&&evidence.len()==links.len())?;
 let mut shots=BTreeMap::<String,(String,String)>::new();for x in arr(&v["screenshots"],50)?{key(x,&["label","path","sha256"])?;let p=path(&x["path"])?;req(!shots.contains_key(p))?;shots.insert(p.into(),(plain(&x["label"],120,false)?.into(),digest(&x["sha256"])?.into()));}
 let mut lines=vec![format!("# {}",md(title)),String::new(),"## Direct links (supplied HTTP 200 evidence)".into()];
 for (u,l) in &links{lines.push(format!("- {}: {} (SHA-256 {})",md(l),u,s(&evidence[u]["body_sha256"])?))}
 lines.extend([String::new(),"## Screenshot references (caller-supplied, not opened)".into()]);
 for (p,(l,h)) in &shots{lines.push(format!("- {}: {} (SHA-256 {})",md(l),p,h))}
 lines.extend([String::new(),"Evidence integrity checked offline; live authenticity not independently verified.".into(),String::new()]);
 let body=lines.join("\n");let chars:Vec<char>=body.chars().collect();let chunks:Vec<V>=chars.chunks(1000).map(|x|json!({"type":"text","text":{"content":x.iter().collect::<String>()}})).collect();
 Ok(json!({"report_md":body,"report_sha256":sha(&body),"notion_payload":{"parent":{"type":"data_source_id","data_source_id":source},"properties":{"Message":{"title":[{"type":"text","text":{"content":title}}]},"Type":{"select":{"name":"\u{bcf4}\u{ace0}"}},"Status":{"select":{"name":"\u{b300}\u{ae30}"}},"Detail":{"rich_text":chunks}}},"link_count":links.len(),"screenshot_count":shots.len(),"evidence_scope":"caller_supplied_http_body_hash_and_screenshot_metadata"}))
}
fn draft(v:&V)->R<V>{
 key(v,&["channel","from_tag","to_tag","repository","git_log","verified_facts"])?;
 let ch=s(&v["channel"])?;req(CHANNELS.contains(&ch))?;let a=tag(&v["from_tag"])?;let z=tag(&v["to_tag"])?;req(a!=z)?;let link=repo(&v["repository"])?;
 let mut commits=HashSet::new();for r in arr(&v["git_log"],200)?{key(r,&["commit","subject"])?;let c=mat(&r["commit"],r"[0-9a-f]{40}")?;req(commits.insert(c))?;text(&r["subject"],300,false,false)?;}
 let mut facts=BTreeMap::new();for r in arr(&v["verified_facts"],100)?{key(r,&["id","commit","text","evidence_sha256","verified"])?;let c=s(&r["commit"])?;req(b(&r["verified"])?&&commits.contains(c))?;let id=ident(&r["id"])?;req(!facts.contains_key(id))?;facts.insert(id,json!({"id":id,"commit":c,"text":plain(&r["text"],300,false)?,"evidence_sha256":digest(&r["evidence_sha256"])?}));}
 req(!facts.is_empty())?;let facts:Vec<V>=facts.into_values().collect();let lines:Vec<String>=facts.iter().map(|r|format!("- {}",r["text"].as_str().unwrap())).collect();
 let body=format!("NOL-EATER {z} update\n{}\n{link}",lines.join("\n"));let limit=match ch{"x"=>280,"github"=>4000,"youtube"=>5000,"peerlist"=>3000,_=>10000};req(body.chars().count()<=limit)?;
 Ok(json!({"channel":ch,"draft":body,"from_tag":a,"to_tag":z,"fact_refs":facts,"draft_sha256":sha(&body),"requires_human_review":true,"evidence_scope":"caller_attested_verified_facts; commit membership checked"}))
}
pub fn run(id:&str,v:&V)->R<V>{let mut out=match id{"profile.sync_manifest.v1"=>sync(v),"github.profile_readme_sync.v1"=>readme(v),"launch.report_bundle.v1"=>report(v),"promo.draft_from_diff.v1"=>draft(v),_=>fail("Unknown phase2a node")}?;out["advisory_only"]=json!(true);out["external_actions"]=json!(0);out["extra_llm_calls"]=json!(0);Ok(seal(out))}