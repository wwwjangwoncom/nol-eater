//! Pure approved draft transformation only; no network, files, social targeting or publication.
use super::*;
const TEXT:[&str;3]=["brand_voice_md","readme_md","profile_draft_md"];
const ART:[&str;4]=["brand_voice_md","readme_md","profile_draft_md","promo_pack"];
const MANIFEST:[&str;5]=["brand_voice_md","readme_md","profile_draft_md","promo_pack","change_log"];
fn safe(v:&V,n:usize,empty:bool)->R<&str>{let x=s(v)?;check(x.chars().count()<=n&&(empty||!x.trim().is_empty())&&!x.contains('\0'),"Invalid bounded promo text")?;Ok(x)}
fn number(v:&V)->R<i64>{let x=count(v)?;check(x<=10000,"Invalid promo version")?;Ok(x)}
fn slogan(v:&V)->R<String>{
 let x=safe(v,240,false)?.nfc().collect::<String>().trim().to_string();
 check(!pattern(r"(?i)[\x00-\x1f\x7f\u0085\u2028\u2029\u202a-\u202e\u2066-\u2069<>\\/@`\[\]]|\b(?:https?|ftp):|\b(?:api[_ -]?key|password|token|secret)\s*[:=]|\b[A-Za-z]:",&x),"Unsafe promo slogan")?;Ok(x)
}
fn idea(v:&V)->R<V>{fields(v,&["ko","en"],&[])?;Ok(json!({"ko":slogan(&v["ko"])?,"en":slogan(&v["en"])?}))}
fn digest_value(v:&V)->String{if let Some(x)=v.as_str(){sha(x)}else{sha(&canonical(v))}}
fn row(v:&V)->R<V>{let mut i=idea(v)?;i["id"]=json!(format!("idea-{}",digest_value(&i)));Ok(i)}
fn pack(v:&V)->R<(V,HashSet<String>)>{fields(v,&["schema","version","ideas"],&[])?;check(v["schema"]=="nol-promo-pack/1","Invalid promo pack schema")?;let version=number(&v["version"])?;
 let mut rows=vec![];let mut seen=HashSet::new();
 for x in arr(&v["ideas"],1000)?{fields(x,&["id","ko","en"],&[])?;let r=row(&json!({"ko":x["ko"],"en":x["en"]}))?;check(&r==x&&seen.insert(s(&r["id"])?.to_string()),"Invalid or duplicate prior idea")?;rows.push(r)}
 Ok((json!({"schema":v["schema"],"version":version,"ideas":rows}),seen))
}
fn log(v:&V,version:i64,seen:&HashSet<String>)->R<Vec<V>>{
 let a=arr(v,10000)?;check(a.len()==version as usize,"Invalid change log length")?;let mut rows=vec![];let mut ids=HashSet::new();
 for(i,r)in a.iter().enumerate(){fields(r,&["version","idea_id","changed"],&[])?;check(number(&r["version"])?==(i+1)as i64,"Invalid log version")?;let id=s(&r["idea_id"])?;check(seen.contains(id),"Unknown log idea")?;ids.insert(id.to_string());let c=arr(&r["changed"],4)?;let keys:Vec<&str>=c.iter().map(s).collect::<R<_>>()?;
  check(!keys.is_empty()&&keys.iter().all(|k|ART.contains(k))&&keys.contains(&"promo_pack")&&keys.iter().copied().collect::<HashSet<_>>().len()==keys.len()&&keys==ART.iter().copied().filter(|k|keys.contains(k)).collect::<Vec<_>>(),"Invalid changed manifest")?;
  rows.push(json!({"version":i+1,"idea_id":id,"changed":keys}));
 }
 check(&ids==seen,"Log must cover every idea")?;Ok(rows)
}
fn append(text:&str,row:&V)->R<String>{let mut parts=vec![];for k in ["ko","en"]{let x=s(&row[k])?;if !text.contains(x){parts.push(format!("- {}: {}",k.to_uppercase(),x))}}
 if parts.is_empty(){return Ok(text.into())}
 let sep=if text.is_empty()||text.ends_with("\n\n"){""}else if text.ends_with('\n'){"\n"}else{"\n\n"};
 let out=format!("{}{}## Approved promo slogan\n{}\n",text,sep,parts.join("\n"));check(out.chars().count()<=32768&&!out.contains('\0'),"Updated draft too long")?;Ok(out)
}
pub fn run(v:&V)->R<V>{
 fields(v,&["approved","idea","artifacts","change_log"],&[])?;check(v["approved"]==true,"Explicit approval required")?;let row=row(&v["idea"])?;let a=&v["artifacts"];fields(a,&ART,&[])?;
 let mut before=Map::new();let mut after=Map::new();let mut changed=vec![];
 let (mut p,seen)=pack(&a["promo_pack"])?;let version=number(&p["version"])?;let old_log=log(&v["change_log"],version,&seen)?;let mut new_log=old_log.clone();
 for k in TEXT{let x=safe(&a[k],32768,true)?;let y=append(x,&row)?;if x!=y{changed.push(k)}before.insert(k.into(),json!(x));after.insert(k.into(),json!(y));}
 before.insert("promo_pack".into(),p.clone());
 let id=s(&row["id"])?;let existing=seen.contains(id);
 if !changed.is_empty()||!existing{check(version<10000&&(existing||p["ideas"].as_array().unwrap().len()<1000),"Promo pack limit")?;p["version"]=json!(version+1);if !existing{p["ideas"].as_array_mut().unwrap().push(row.clone());}changed.push("promo_pack");new_log.push(json!({"version":version+1,"idea_id":id,"changed":changed}));}
 let final_version=p["version"].clone();after.insert("promo_pack".into(),p);let mut old=before;old.insert("change_log".into(),json!(old_log));let mut new=after.clone();new.insert("change_log".into(),json!(new_log));
 let manifest:Vec<V>=MANIFEST.iter().map(|k|json!({"artifact":k,"changed":old[*k]!=new[*k],"before_sha256":digest_value(&old[*k]),"after_sha256":digest_value(&new[*k])})).collect();
 Ok(seal(json!({"idea_id":id,"status":if changed.is_empty(){"unchanged"}else{"updated"},"version":final_version,"artifacts":after,"change_log":new_log,"change_manifest":manifest,"advisory_only":true,"external_actions":0,"written":false,"published":false,"extra_llm_calls":0})))
}
