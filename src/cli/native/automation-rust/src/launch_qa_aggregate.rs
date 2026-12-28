//! Pure standalone Rust QA receipt aggregator (no I/O or test execution).
use regex::Regex;
use serde_json::{json, Value as V};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet};
type R<T>=Result<T,String>;
type Key=(String,String,String);
fn req(c:bool)->R<()>{if c{Ok(())}else{Err("Invalid test result aggregate input".into())}}
fn exact(v:&V,keys:&[&str])->R<()>{let o=v.as_object().ok_or("Invalid object")?;req(o.len()==keys.len()&&keys.iter().all(|k|o.contains_key(*k)))}
fn string<'a>(v:&'a V,k:&str)->R<&'a str>{v[k].as_str().ok_or("Invalid string".into())}
fn matches(x:&str,p:&str)->bool{Regex::new(p).unwrap().is_match(x)}
fn hash(v:&V)->String{format!("{:x}",Sha256::digest(serde_json::to_string(v).expect("valid ASCII JSON").as_bytes()))}
fn key(v:&V,observed:bool)->R<Key>{
 if observed{exact(v,&["node_id","backend","case_id","status","evidence_sha256"])?;}else{exact(v,&["node_id","backend","case_id"])?;}
 let n=string(v,"node_id")?;let b=string(v,"backend")?;let c=string(v,"case_id")?;
 req(matches(n,r"\A[a-z][a-z0-9_.-]{1,120}\.v1\z")&&["python","javascript","rust","cpp"].contains(&b)&&matches(c,r"\A[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}\z"))?;
 if observed{req(["PASS","FAIL","HOLD"].contains(&string(v,"status")?)&&matches(string(v,"evidence_sha256")?,r"\A[0-9a-f]{64}\z"))?;}
 Ok((n.into(),b.into(),c.into()))
}
fn counts(rows:&[&V])->V{
 let p=rows.iter().filter(|r|r["status"]=="PASS").count();let f=rows.iter().filter(|r|r["status"]=="FAIL").count();let h=rows.iter().filter(|r|r["status"]=="HOLD").count();let m=rows.iter().filter(|r|r["observed"]==false).count();
 json!({"expected":rows.len(),"observed":rows.len()-m,"passed":p,"failed":f,"held":h,"missing":m,"status":if f>0{"FAIL"}else if h>0{"HOLD"}else{"PASS"}})
}
fn group(rows:&[V],field:&str)->Vec<V>{let keys:BTreeSet<_>=rows.iter().map(|r|r[field].as_str().unwrap()).collect();keys.into_iter().map(|k|{let subset:Vec<&V>=rows.iter().filter(|r|r[field]==k).collect();let mut row=counts(&subset);row[field]=json!(k);row}).collect()}
pub fn run(data:&V)->R<V>{
 exact(data,&["expected","observed"])?;let expected=data["expected"].as_array().ok_or("Expected cases")?;let observed=data["observed"].as_array().ok_or("Observed cases")?;
 req(!expected.is_empty()&&expected.len()<=2000&&observed.len()<=expected.len())?;
 let mut want=BTreeMap::new();let mut got=BTreeMap::new();
 for row in expected{req(want.insert(key(row,false)?,row).is_none())?;}
 for row in observed{let k=key(row,true)?;req(want.contains_key(&k)&&got.insert(k,row).is_none())?;}
 let rows:Vec<V>=want.iter().map(|(k,r)|{let mut row=(*r).clone();if let Some(receipt)=got.get(k){row["status"]=receipt["status"].clone();row["evidence_sha256"]=receipt["evidence_sha256"].clone();row["observed"]=json!(true);}else{row["status"]=json!("HOLD");row["evidence_sha256"]=V::Null;row["observed"]=json!(false);}row}).collect();
 let all:Vec<&V>=rows.iter().collect();let evidence=hash(&json!(rows));let mut result=json!({"totals":counts(&all),"by_backend":group(&rows,"backend"),"by_node":group(&rows,"node_id"),"cases":rows,"evidence_summary_sha256":evidence,"advisory_only":true,"actual_tests_performed":0,"external_actions":0,"extra_llm_calls":0,"evidence_scope":"caller-supplied receipts; hashes checked for syntax, not source authenticity"});
 result["result_sha256"]=json!(hash(&result));Ok(result)
}
