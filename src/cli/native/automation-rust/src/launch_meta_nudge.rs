//! Deterministic advisory repeat-work gate; no conversation interception or send.
use super::*;
fn dg(v:&V)->R<&str>{let x=s(v)?;check(x.len()==64&&x.bytes().all(|c|c.is_ascii_digit()||(b'a'..=b'f').contains(&c)),"Invalid digest")?;Ok(x)}
fn id(v:&V)->R<&str>{let x=s(v)?;check(pattern(r"^[a-z][a-z0-9_.-]{0,127}$",x),"Invalid node id")?;Ok(x)}
pub fn run(v:&V)->R<V>{
 fields(v,&["phase","workflow_signature","completed_runs","manual_steps","existing_node","decision","always_offer"],&[])?;
 check(v["phase"]=="before_reply"||v["phase"]=="work_completion","Invalid phase")?;
 let sig=dg(&v["workflow_signature"])?;let always=b(&v["always_offer"])?;
 let(mut done,mut all)=(HashSet::new(),HashSet::new());
 for r in arr(&v["completed_runs"],1000)?{fields(r,&["workflow_signature","execution_sha256"],&[])?;let w=dg(&r["workflow_signature"])?;let e=dg(&r["execution_sha256"])?;check(all.insert((w,e)),"Duplicate run")?;if w==sig{done.insert(e);}}
 let mut groups:BTreeMap<&str,HashSet<&str>>=BTreeMap::new();let mut seen=HashSet::new();
 for r in arr(&v["manual_steps"],1000)?{fields(r,&["workflow_signature","step_signature","execution_sha256"],&[])?;let w=dg(&r["workflow_signature"])?;let step=dg(&r["step_signature"])?;let e=dg(&r["execution_sha256"])?;check(seen.insert((w,step,e)),"Duplicate step")?;if w==sig{groups.entry(step).or_default().insert(e);}}
 let mm=groups.values().map(|g|g.len()).max().unwrap_or(0);let mut reuse=None;let ex=&v["existing_node"];
 if !ex.is_null(){fields(ex,&["node_id","workflow_signature","source_sha256","verified"],&[])?;let node=id(&ex["node_id"])?;let w=dg(&ex["workflow_signature"])?;dg(&ex["source_sha256"])?;let verified=b(&ex["verified"])?;if w==sig&&verified{reuse=Some(node)}}
 let d=&v["decision"];fields(d,&["workflow_signature","state"],&[])?;let w=dg(&d["workflow_signature"])?;let mut state=s(&d["state"])?;check(["none","approved","rejected","deferred","pending"].contains(&state),"Invalid decision")?;if w!=sig{state="none"}
 let mut picker=V::Null;
 let(route,why)=if reuse.is_some(){("VERIFIED_REUSE","exact_verified_node_supplied")}
 else if state=="approved"{("APPROVED_BUILD_PENDING","approval_already_recorded")}
 else if ["rejected","deferred","pending"].contains(&state){("NO_NUDGE","decision_already_recorded")}
 else if done.len()>=3||mm>=2||(always&&(!done.is_empty()||mm>0)){
 picker=json!({"question":"놀이터에 추가할까요?","options":[{"label":"놀이터에 추가","value":"add"},{"label":"이번에는 제외","value":"skip"}]});
 ("OFFER",if done.len()>=3{"repeated_completed_work"}else if mm>=2{"repeated_manual_step"}else{"always_offer_with_observation"})
 }else{("NO_NUDGE","insufficient_observed_repetition")};
 Ok(seal(json!({"phase":v["phase"],"workflow_signature":sig,"route":route,"reason":why,"verified_node_id":reuse,"completed_run_count":done.len(),"max_manual_step_repeat":mm,"always_offer":always,"current_decision":state,"picker":picker,"observation_scope":"caller_supplied_canonical_evidence_only","runtime_interception":false,"automatic_invocation":false,"external_actions":0,"extra_llm_calls":0})))
}
