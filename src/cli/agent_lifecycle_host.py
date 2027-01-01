"""Trusted host event boundary; no daemon, no automatic approval or paid fallback.

Callbacks are host-controlled, never loaded from JSON. A real host must deliver
actual lifecycle events and atomically persist reservations across invocations.
"""
from . import model_cli_router as router

NODE="agent.dispatch_lifecycle.v1"

def task_scope_sha(job):
    """Pin the authorized prompt/workspace independently of the routed model."""
    job=router._validate_job(job)
    return router.digest({k:job[k] for k in ("id","workspace","prompt","approval","cost_cap_usd")})

def dispatch_event(event, roles, *, authorized_session, refresh_inputs, build_job,
                   issue_receipt, reserve_dispatch, consume_receipt, providers=None,
                   private_sink=None, now=None, run=None, probe=router.probe_codex):
    """Refresh event inputs, run pinned pure planner, then existing trusted router.

    Refresh inputs uses the existing official metadata discovery in a real host.
    reserve_dispatch(attempt_key, dispatch_key) must atomically reserve the logical
    task/source/attempt across all routes and bind the exact proposal; no second
    attempt after an uncertain reservation until trusted operator recovery.
    Successful router output is a confirmed turn, not a verified code artifact.
    """
    if authorized_session is not True or not all(callable(c) for c in (refresh_inputs,build_job,issue_receipt,reserve_dispatch,consume_receipt)):
        return {"status":"HOLD","reason":"trusted_authorized_lifecycle_host_missing","model_calls":0,"results":[]}
    try:
        fresh=refresh_inputs(event)
        if type(fresh) is not dict or set(fresh)!={"dag_input","model_roster"}:raise ValueError("invalid refresh result")
        import nol
        plan=nol.run(NODE,{"dag_input":fresh["dag_input"],"event":event,"roles":roles})["result"]["value"]
    except Exception:
        return {"status":"HOLD","reason":"refresh_or_verified_planner_failed","model_calls":0,"results":[]}
    if plan.get("status")!="DISPATCH_REQUIRED":
        return {"status":plan["status"],"plan":plan,"model_calls":0,"results":[]}
    outcomes=[];jobs=[];receipts={};roster=fresh["model_roster"]
    floor_ms=max([event["observed_at"]]+[r["observed_at"] for r in fresh["dag_input"]["receipts"] if r["status"] in ("completed","failed")])
    required_epoch=(floor_ms+999)//1000
    import time
    clock=int(time.time()) if now is None else now
    for proposal in plan["ready_batch"]:
        jid=proposal["task_id"];provider=proposal["provider"];reserved=False
        def hold(reason):outcomes.append({"id":jid,"provider":provider,"status":"HOLD","reason":reason,"model_calls":0,"reservation_held":reserved})
        if len(jobs)>=router.MAX_JOBS:hold("trusted_host_batch_ceiling");continue
        # Existing router has a verified safe launch contract only for Codex.
        if provider!="codex":hold("provider_safety_contract_unverified");continue
        try:
            job=router._validate_job(build_job(proposal))
            if job["id"]!=jid or job["provider"]!=provider or job.get("model")!=proposal["model_id"] or task_scope_sha(job)!=proposal["source_sha256"]:
                hold("authorized_task_scope_mismatch");continue
            if type(roster) is not dict or type(roster.get("checked_at")) is not int or roster["checked_at"]<required_epoch:
                hold("host_roster_not_refreshed_after_event");continue
            rows=[row for row in roster.get("providers",[]) if isinstance(row,dict) and row.get("provider")==provider]
            if len(rows)!=1 or type(rows[0].get("observed_at")) is not int or rows[0]["observed_at"]<required_epoch:
                hold("host_provider_not_refreshed_after_event");continue
            reason=router.model_eligibility(roster,provider,job["model"],clock,cfg=(providers or {}).get(provider))
            if reason:hold(reason);continue
            attempt_key=router.digest({k:proposal[k] for k in ("task_id","source_sha256","attempt")})
            if reserve_dispatch(attempt_key,proposal["dispatch_key"]) is not True:hold("dispatch_key_already_reserved_or_uncertain");continue
            reserved=True
            rec=issue_receipt(job,roster)
            if not isinstance(rec,router.Receipt) or rec.job_sha256!=router.digest(job):hold("fresh_exact_approval_receipt_missing");continue
        except Exception:
            hold("trusted_prelaunch_gate_failed");continue
        jobs.append(job);receipts[jid]=rec
    if jobs:
        try:
            dispatched=router.run_jobs(jobs,providers=providers,receipts=receipts,consume_receipt=consume_receipt,
                         private_sink=private_sink,now=now,run=run,probe=probe,model_roster=roster)
            outcomes.extend({**r,"reservation_held":True} for r in dispatched["results"])
        except Exception:
            return {"status":"FAILED_OR_INDETERMINATE","reason":"router_interrupted_reservations_not_retried","plan":plan,"results":outcomes,"model_calls":"unknown_no_retry","paid_api_fallback":False}
    confirmed=sum(r.get("model_calls") in ("subscription_turn_confirmed","subscription_turn_confirmed_no_retry") for r in outcomes)
    unknown=any(r.get("model_calls")=="unknown_no_retry" for r in outcomes)
    return {"status":"HOST_RESULTS" if jobs else "HOLD","plan":plan,"results":sorted(outcomes,key=lambda r:r["id"]),
            "confirmed_subscription_turns":confirmed,"model_calls":"unknown_no_retry" if unknown else "subscription_turns_confirmed" if confirmed else 0,
            "paid_api_fallback":False,"artifact_verification_required":True}
