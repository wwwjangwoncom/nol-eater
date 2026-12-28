"""Evidence-bounded offline DAG progress estimate; no wall clock or external calls."""
import math
from launch_phase2a import exact,require,arr,ident,sha
IDS={"task.eta_progress.v1":"Measured DAG progress and evidence-bounded remaining time"}
MAX=2592000000
def duration(v,minimum=0):
    require(type(v) in (int,float) and minimum<=v<=MAX and int(v)==v)
    return int(v)
def run(node_id,data):
    require(node_id in IDS);exact(data,("stages",))
    rows={}
    for s in arr(data["stages"],100):
        exact(s,("id","depends_on","status","actual_ms","elapsed_ms","history_ms"))
        k=ident(s["id"]);require(k not in rows);deps=[ident(x) for x in arr(s["depends_on"],100)]
        require(k not in deps and len(set(deps))==len(deps))
        st=s["status"];require(st in ("completed","running","pending","blocked"))
        actual=s["actual_ms"];elapsed=s["elapsed_ms"]
        if st=="completed":actual=duration(actual,1);require(elapsed is None)
        elif st=="running":elapsed=duration(elapsed);require(actual is None)
        else:require(actual is None and elapsed is None)
        history=sorted(duration(x,1) for x in arr(s["history_ms"],100))
        rows[k]={"id":k,"depends_on":sorted(deps),"status":st,"actual_ms":actual,"elapsed_ms":elapsed,"history_ms":history}
    require(bool(rows))
    for r in rows.values():
        require(all(d in rows for d in r["depends_on"]))
        if r["status"] in ("completed","running"):require(all(rows[d]["status"]=="completed" for d in r["depends_on"]))
    order=[];done=set();active=set()
    def visit(k):
        require(k not in active)
        if k in done:return
        active.add(k)
        for d in rows[k]["depends_on"]:visit(d)
        active.remove(k);done.add(k);order.append(k)
    for k in sorted(rows):visit(k)
    stage_results=[];reasons=[];finish={}
    for k in order:
        r=rows[k];st=r["status"];h=r["history_ms"];est=None;reason=None
        if st=="completed":est=0
        elif st=="blocked":reason="blocked"
        elif len(h)<3:reason="insufficient_history"
        else:
            mid=len(h)//2;median=h[mid] if len(h)%2 else (h[mid-1]+h[mid]+1)//2
            elapsed=r["elapsed_ms"] or 0
            if elapsed>=median:reason="elapsed_at_or_above_historical_median"
            else:est=median-elapsed
        if reason:reasons.append({"stage_id":k,"reason":reason})
        deps=[finish[d] for d in r["depends_on"]]
        finish[k]=None if est is None or any(x is None for x in deps) else est+max(deps,default=0)
        stage_results.append({"id":k,"status":st,"actual_ms":r["actual_ms"],"elapsed_ms":r["elapsed_ms"],"sample_count":len(h),"own_remaining_estimate_ms":est,"dependency_adjusted_finish_estimate_ms":finish[k],"reason":reason})
    c=sum(r["status"]=="completed" for r in rows.values())
    out={"status":"COMPLETE" if c==len(rows) else "HOLD" if reasons else "ESTIMATED","stage_count":len(rows),"completed_stage_count":c,"completed_stage_ids":sorted(k for k,r in rows.items() if r["status"]=="completed"),"progress_basis_points":c*10000//len(rows),"progress_basis":"completed_stage_count_not_time_weighted","measured_completed_stage_duration_sum_ms":sum(r["actual_ms"] or 0 for r in rows.values()),"measured_duration_scope":"sum_of_stage_durations_not_wall_time","remaining_estimate_ms":None if reasons else max(finish.values()),"estimate_basis":"median_of_at_least_three_caller_supplied_stage_samples; dependency_critical_path; unlimited_ready_stage_capacity; not_a_deadline","stages":sorted(stage_results,key=lambda r:r["id"]),"hold_reasons":sorted(reasons,key=lambda r:r["stage_id"]),"advisory_only":True,"external_actions":0,"extra_llm_calls":0}
    return {**out,"result_sha256":sha(out)}
def describe(node_id):
    require(node_id in IDS)
    return {"id":node_id,"description":IDS[node_id],"version":"1.0.0","backend":"python-stdlib","extra_llm_calls":0}
