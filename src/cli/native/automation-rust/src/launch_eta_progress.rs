//! Deterministic DAG progress and evidence-bounded advisory ETA.
use super::*;
#[derive(Clone)]
struct Stage { status:String, deps:Vec<String>, actual:Option<i64>, elapsed:Option<i64>, history:Vec<i64> }
fn duration(v:&V, min:i64)->R<i64>{let x=v.as_f64().ok_or("Invalid duration")?;check(x.is_finite()&&x.fract()==0.0&&x>=min as f64&&x<=2592000000.0,"Invalid duration")?;Ok(x as i64)}
fn ident(v:&V)->R<String>{let x=s(v)?;check(pattern(r"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z",x),"Invalid identifier")?;Ok(x.into())}
fn visit(k:&str,rows:&BTreeMap<String,Stage>,active:&mut BTreeSet<String>,done:&mut BTreeSet<String>,order:&mut Vec<String>)->R<()>{
 check(!active.contains(k),"Cyclic dependency")?;if done.contains(k){return Ok(())}
 active.insert(k.into());for d in &rows[k].deps{visit(d,rows,active,done,order)?;}active.remove(k);done.insert(k.into());order.push(k.into());Ok(())
}
pub fn run(id:&str,v:&V)->R<V>{
 check(id=="task.eta_progress.v1","Invalid node")?;fields(v,&["stages"],&[])?;
 let mut rows=BTreeMap::<String,Stage>::new();
 for x in arr(&v["stages"],100)?{
  fields(x,&["id","depends_on","status","actual_ms","elapsed_ms","history_ms"],&[])?;
  let k=ident(&x["id"])?;check(!rows.contains_key(&k),"Duplicate stage")?;
  let st=s(&x["status"])?;check(["completed","running","pending","blocked"].contains(&st),"Invalid status")?;
  let mut deps=BTreeSet::new();for d in arr(&x["depends_on"],100)?{let a=ident(d)?;check(a!=k&&deps.insert(a),"Invalid dependency")?;}
  let (actual,elapsed)=match st{
   "completed"=>{check(x["elapsed_ms"].is_null(),"Invalid elapsed")?;(Some(duration(&x["actual_ms"],1)?),None)},
   "running"=>{check(x["actual_ms"].is_null(),"Invalid actual")?;(None,Some(duration(&x["elapsed_ms"],0)?))},
   _=>{check(x["actual_ms"].is_null()&&x["elapsed_ms"].is_null(),"Unexpected measurement")?;(None,None)}
  };
  let mut history=arr(&x["history_ms"],100)?.iter().map(|a|duration(a,1)).collect::<R<Vec<_>>>()?;history.sort();
  rows.insert(k,Stage{status:st.into(),deps:deps.into_iter().collect(),actual,elapsed,history});
 }
 check(!rows.is_empty(),"No stages")?;
 for r in rows.values(){for d in &r.deps{check(rows.contains_key(d),"Missing dependency")?;if r.status=="completed"||r.status=="running"{check(rows[d].status=="completed","Dependency not completed")?;}}}
 let(mut active,mut done,mut order)=(BTreeSet::new(),BTreeSet::new(),Vec::new());for k in rows.keys(){visit(k,&rows,&mut active,&mut done,&mut order)?;}
 let(mut stages,mut reasons,mut finish)=(BTreeMap::<String,V>::new(),BTreeMap::<String,V>::new(),BTreeMap::<String,Option<i64>>::new());
 for k in order{
  let r=&rows[&k];let h=&r.history;
  let (est,reason)=if r.status=="completed"{(Some(0),None)}else if r.status=="blocked"{(None,Some("blocked"))}else if h.len()<3{(None,Some("insufficient_history"))}else{let mid=h.len()/2;let median=if h.len()%2==1{h[mid]}else{(h[mid-1]+h[mid]+1)/2};let elapsed=r.elapsed.unwrap_or(0);if elapsed>=median{(None,Some("elapsed_at_or_above_historical_median"))}else{(Some(median-elapsed),None)}};
  if let Some(reason)=reason{reasons.insert(k.clone(),json!({"stage_id":k,"reason":reason}));}
  let deps=r.deps.iter().map(|d|finish[d]).collect::<Option<Vec<_>>>();
  let f=match (est,deps){(Some(a),Some(d))=>Some(a+d.into_iter().max().unwrap_or(0)),_=>None};
  finish.insert(k.clone(),f);stages.insert(k.clone(),json!({"id":k,"status":r.status,"actual_ms":r.actual,"elapsed_ms":r.elapsed,"sample_count":h.len(),"own_remaining_estimate_ms":est,"dependency_adjusted_finish_estimate_ms":f,"reason":reason}));
 }
 let ids=rows.iter().filter_map(|(k,r)|if r.status=="completed"{Some(k.clone())}else{None}).collect::<Vec<_>>();let c=ids.len();let n=rows.len();
 let sum=rows.values().map(|r|r.actual.unwrap_or(0)).sum::<i64>();let eta=if reasons.is_empty(){Some(finish.values().filter_map(|a|*a).max().unwrap_or(0))}else{None};
 Ok(seal(json!({"status":if c==n{"COMPLETE"}else if !reasons.is_empty(){"HOLD"}else{"ESTIMATED"},"stage_count":n,"completed_stage_count":c,"completed_stage_ids":ids,"progress_basis_points":c*10000/n,"progress_basis":"completed_stage_count_not_time_weighted","measured_completed_stage_duration_sum_ms":sum,"measured_duration_scope":"sum_of_stage_durations_not_wall_time","remaining_estimate_ms":eta,"estimate_basis":"median_of_at_least_three_caller_supplied_stage_samples; dependency_critical_path; unlimited_ready_stage_capacity; not_a_deadline","stages":stages.into_values().collect::<Vec<_>>(),"hold_reasons":reasons.into_values().collect::<Vec<_>>(),"advisory_only":true,"external_actions":0,"extra_llm_calls":0})))
}
#[cfg(test)]
mod tests{
 use super::*;
 fn stage(id:&str,deps:Vec<&str>,status:&str,actual:Option<i64>,elapsed:Option<i64>,history:Vec<i64>)->V{json!({"id":id,"depends_on":deps,"status":status,"actual_ms":actual,"elapsed_ms":elapsed,"history_ms":history})}
 #[test] fn parallel(){let a=stage("a",vec![],"completed",Some(120),None,vec![]);let b=stage("b",vec!["a"],"running",None,Some(50),vec![100,200,300]);let c=stage("c",vec!["a"],"pending",None,None,vec![300,400,500]);let d=stage("d",vec!["b","c"],"pending",None,None,vec![100,200,300]);let out=run("task.eta_progress.v1",&json!({"stages":[a,b,c,d]})).unwrap();assert_eq!(out["remaining_estimate_ms"],600);assert_eq!(out["progress_basis_points"],2500);}
 #[test] fn hold_cycle(){let a=stage("a",vec![],"blocked",None,None,vec![]);assert_eq!(run("task.eta_progress.v1",&json!({"stages":[a]})).unwrap()["status"],"HOLD");let a=stage("a",vec!["b"],"pending",None,None,vec![]);let b=stage("b",vec!["a"],"pending",None,None,vec![]);assert!(run("task.eta_progress.v1",&json!({"stages":[a,b]})).is_err());}
}
