"""Offline host-checkpoint tests using explicit synthetic transport, no live models."""
import json, pathlib, subprocess, sys, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
sys.path.insert(0,str(ROOT/"tools"))
import model_cli_router as r
import agent_cli_probe_local as probe

NOW=101
def roster(models=("m1","m2"),auth=True,checked=100,remaining=90,reset=400,scope="host_verified_model_specific",account="a"*64,exe=None,observed=100):
    q=[{"remaining_percent":remaining,"resets_at":reset,"window_minutes":300},
       {"remaining_percent":remaining,"resets_at":reset,"window_minutes":10080}]
    return {"schema":"nol.live-model-roster.v1","checked_at":checked,"providers":[
        {"provider":"codex","authenticated":auth,"models":list(models),"quota_scope":scope,"account_binding_sha256":account,"executable_sha256":exe or r.hashlib.sha256(b"test fixture").hexdigest(),"observed_at":observed,
         "quota_by_model":{m:q for m in models}}]}

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=pathlib.Path(self.tmp.name).resolve();self.workspace=self.root/"work";self.workspace.mkdir()
        exe=self.root/"fake-cli";exe.write_bytes(b"test fixture")
        self.cfg=r.Provider(str(exe),r.file_sha(exe),{"work":str(self.workspace)},True,"a"*64)
        self.job=dict(id="j1",provider="codex",workspace="work",prompt="SYNTHETIC_PRIVATE_PROMPT",approval=True,cost_cap_usd=0)
        self.choices=[{"provider":"codex","model":m} for m in ("m1","m2")]
        self.issued=[];self.consumed=[];self.executed=[]
    def issue(self,attempt,snapshot):
        self.issued.append(attempt["model"])
        return r.Receipt(r.digest(attempt),attempt["provider"],True,True,True,True,100,200,"receipt-"+attempt["model"],r.model_quota_binding(snapshot,attempt["provider"],attempt["model"]))
    def consume(self,receipt):
        if receipt.evidence_id in self.consumed:return False
        self.consumed.append(receipt.evidence_id);return True
    def transport(self,args,**kw):
        self.executed.append(args[args.index("--model")+1])
        return subprocess.CompletedProcess(args,0,'{"type":"turn.completed","private":"SYNTHETIC_PRIVATE_OUTPUT"}\n','')
    def call(self,name,refresh=None,issue=None,run=None):
        return r.run_checkpointed_model_job(self.job,self.choices,checkpoint_path=self.root/name,
            refresh_roster=refresh or roster,issue_receipt=issue or self.issue,
            providers={"codex":self.cfg},consume_receipt=self.consume,
            now=NOW,run=run or self.transport,probe=lambda *a,**k:{"ok":True})
    def test_removed_model_then_reuse_and_no_duplicate(self):
        x=self.call("checkpoint.json",refresh=lambda:roster(models=("m2",)))
        self.assertEqual(x["status"],"COMPLETED")
        self.assertEqual(self.executed,["m2"]);self.assertEqual(self.issued,["m2"])
        self.assertEqual(x["checkpoint"]["attempts"][0]["reason"],"model_removed_or_unlisted")
        raw=(self.root/"checkpoint.json").read_bytes()
        self.assertNotIn(b"SYNTHETIC_PRIVATE_PROMPT",raw);self.assertNotIn(b"SYNTHETIC_PRIVATE_OUTPUT",raw)
        self.assertEqual(self.call("checkpoint.json")["status"],"ALREADY_COMPLETED")
        self.assertEqual(self.executed,["m2"])
    def test_fresh_receipt_and_prelaunch_retry_only(self):
        def issue(attempt,snapshot):
            if attempt["model"]=="m1":
                x=self.issue(attempt,snapshot)
                return r.Receipt(x.job_sha256,x.provider,True,True,True,False,100,200,x.evidence_id)
            return self.issue(attempt,snapshot)
        x=self.call("checkpoint.json",issue=issue)
        self.assertEqual(x["status"],"COMPLETED");self.assertEqual(self.executed,["m2"])
        self.assertEqual(x["checkpoint"]["attempts"][0]["reason"],"receipt_invalid_or_stale")
    def test_unknown_never_fallback_or_resume(self):
        def fail(args,**kw):
            self.executed.append(args[args.index("--model")+1])
            raise subprocess.TimeoutExpired(args,1)
        x=self.call("checkpoint.json",run=fail)
        self.assertEqual(x["status"],"FAILED_OR_INDETERMINATE")
        self.assertEqual(self.executed,["m1"]);self.assertEqual(self.issued,["m1"])
        self.assertEqual(self.call("checkpoint.json")["status"],"HOLD")
        self.assertEqual(self.executed,["m1"])
    def test_health_fail_closed(self):
        for i,(snapshot,reason) in enumerate([
            (roster(auth=False),"authentication_unverified"),
            (roster(checked=500),"model_roster_stale"),
            (roster(reset=100),"quota_snapshot_expired"),
            (roster(remaining=0),"quota_exhausted"),
            (None,"model_roster_missing"),
            (roster(scope="provider_shared_not_model_specific"),"shared_quota_advisory_only"),
            (roster(account="b"*64),"provider_account_executable_binding_unverified"),
            (roster(exe="c"*64),"provider_account_executable_binding_unverified"),
            (roster(observed=500),"provider_observation_stale"),
        ]):
            x=self.call(f"checkpoint{i}.json",refresh=lambda:snapshot)
            self.assertEqual(x["status"],"HOLD")
            self.assertEqual(x["checkpoint"]["attempts"][0]["reason"],reason)
        self.assertEqual(self.executed,[]);self.assertEqual(self.issued,[])
    def test_receipt_bound_to_model_scope_and_expiry_rechecked(self):
        from dataclasses import replace
        snapshot=roster()
        attempt={**self.job,**self.choices[0]}
        valid=self.issue(attempt,snapshot)
        def no_binding(*args):return replace(valid,model_quota_binding_sha256="0"*64)
        out=self.call("unbound.json",issue=no_binding)
        self.assertEqual(out["status"],"HOLD");self.assertEqual(out["checkpoint"]["attempts"][0]["reason"],"model_quota_reservation_binding_missing")
        self.assertEqual(self.executed,[])
        from unittest.mock import patch
        # Eligibility passes during preparation but the trusted observation expires
        # before launch; no transport invocation is allowed.
        with patch.object(r.time,"time",side_effect=[101,101,401]):
            out=r.run_jobs([attempt],providers={"codex":self.cfg},receipts={attempt["id"]:valid},
                consume_receipt=self.consume,run=self.transport,probe=lambda *a,**k:{"ok":True},model_roster=snapshot)
        self.assertEqual(out["results"][0]["reason"],"receipt_expired_before_launch")
        self.assertEqual(self.executed,[])
    def test_existing_inflight_and_lock(self):
        p=self.root/"x.json"; r._save_checkpoint(p,{"schema":"nol.model-checkpoint.v1","request_sha256":r.digest({"job":self.job,"candidates":self.choices}),"state":"IN_FLIGHT"})
        self.assertEqual(self.call("x.json")["reason"],"checkpoint_existing_no_automatic_retry")
        (self.root/"y.json.lock").write_text("")
        self.assertEqual(self.call("y.json")["reason"],"checkpoint_locked_or_uncertain")
        self.assertEqual(self.executed,[])
        p.write_text('{"state":"COMPLETED"}')
        self.assertEqual(self.call("x.json")["reason"],"checkpoint_invalid_digest")
    def test_metadata_parsers(self):
        rows={"data":[{"id":"gpt-6","model":"gpt-6","hidden":False,"unknown_secret":"DONT_RETURN"},{"id":"secret","hidden":True}],"nextCursor":None}
        self.assertEqual(probe.parse_codex_models(rows),["gpt-6"])
        self.assertEqual(probe.parse_codex_models({**rows,"nextCursor":"cursor"}),[])
        self.assertEqual(probe.parse_agy_models(b"Fetching available models...\ngemini-foo\tGemini foo\n"),["gemini-foo"])
        self.assertEqual(probe.parse_agy_models(b"bad output"),[])
        q=probe.parse_agy_usage_text(b"Gemini Models\tWeekly Limit Remaining\t89%\t2027-01-04T00:36:57Z\n")
        self.assertEqual(q["Gemini Models"][0]["remaining_percent"],89)
        self.assertEqual(probe.parse_agy_usage_text(b"unexpected"),{})
        with self.assertRaises(ValueError):probe.metadata_argv(str(self.root/"cli"),("exec","malicious"))

if __name__=="__main__":unittest.main()
