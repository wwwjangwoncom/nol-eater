"""Offline tests; no service inference or credentials."""
import pathlib, sys, unittest, subprocess, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import model_catalog_discovery as c
import model_cli_router as router

AUTH={"loggedIn":True,"authMethod":"claude.ai","apiProvider":"firstParty","subscriptionType":"pro"}
NEW="claude-opus-9-1"
def fixture(mid=NEW):
    return (f"## 3.2.0\n- Added Claude Opus 9.1 (`{mid}`)\n"
            "- Removed Claude Opus 9.0 (`claude-opus-9-0`)\n"
            "- Changed docs for `claude-fake-99`\n"
            "## 3.1.0\n- Added Claude Opus 9.0 (`claude-opus-9-0`)\n").encode()

class CatalogTests(unittest.TestCase):
    def test_exact_dynamic_ids_and_removed(self):
        out=c.discover_claude_catalog("3.1.0",now=100,fetch=fixture,cache={})
        self.assertTrue(out["current"]);self.assertEqual(out["latest_release"],"3.2.0")
        self.assertEqual([x["model"] for x in out["candidates"]],[NEW])
        self.assertFalse(out["candidates"][0]["installed_version_meets_announcement"])
        self.assertEqual(out["model_calls"],0)
        self.assertFalse(out["paid_api_fallback"])
        self.assertEqual(c.merge_claude_candidates(out,True,now=100)["models"],[])
    def test_cache_stale_version_and_backward_clock(self):
        calls=[]
        def fetch():
            calls.append(1); return fixture(f"claude-opus-9-{len(calls)}")
        cache={}
        r1=c.discover_claude_catalog("3.1.0",now=100,fetch=fetch,cache=cache,max_age=60)
        r2=c.discover_claude_catalog("3.1.0",now=150,fetch=fetch,cache=cache,max_age=60)
        self.assertEqual(len(calls),1);self.assertEqual(r1,r2)
        r2["candidates"].clear()
        self.assertEqual(len(c.discover_claude_catalog("3.1.0",now=155,fetch=fetch,cache=cache,max_age=60)["candidates"]),1)
        c.discover_claude_catalog("3.1.0",now=161,fetch=fetch,cache=cache,max_age=60)
        c.discover_claude_catalog("3.1.1",now=162,fetch=fetch,cache=cache,max_age=60)
        c.discover_claude_catalog("3.1.1",now=90,fetch=fetch,cache=cache,max_age=60)
        self.assertEqual(len(calls),4)
    def test_network_failure_and_bad_cache(self):
        cache={}
        c.discover_claude_catalog("3.1.0",now=100,fetch=fixture,cache=cache)
        def fail():raise OSError("synthetic failure")
        out=c.discover_claude_catalog("3.1.0",now=401,fetch=fail,cache=cache)
        self.assertFalse(out["current"]); self.assertEqual(out["candidates"],[])
        self.assertEqual(c.merge_claude_candidates(out,True,now=401)["models"],[])
        self.assertFalse(c.discover_claude_catalog("",now=100,fetch=fixture,cache={})["current"])
        cache={"3.1.0":{"ts":100,"result":{"current":True,"candidates":[{"model":"claude-fake-99"}]}}}
        out=c.discover_claude_catalog("3.1.0",now=101,fetch=fail,cache=cache)
        self.assertFalse(out["current"])
        self.assertFalse(c.discover_claude_catalog("3.1.0",now=100,fetch=lambda:b"not release",cache={})["current"])
        # Redirect handler explicitly refuses all redirects.
        from urllib.error import HTTPError
        from urllib.request import Request
        with self.assertRaises(HTTPError):
            c._NoRedirect().redirect_request(Request(c.OFFICIAL_SOURCE),None,302,"redirect",{}, "https://other.invalid/")
    def test_auth_fields_and_overrides(self):
        self.assertTrue(c.validate_claude_auth(AUTH))
        for change in [{"loggedIn":False},{"authMethod":"apiKey"},{"apiProvider":"thirdParty"},
                       {"subscriptionType":"free"},{"subscriptionType":[]},{"ANTHROPIC_BASE_URL":"synthetic"},
                       {"nested":{"API_Key_Helper":"synthetic"}},{"extraUsage":True}]:
            self.assertFalse(c.validate_claude_auth({**AUTH,**change}))
    def test_fresh_exact_bound_receipt_only(self):
        catalog=c.discover_claude_catalog("3.1.0",now=100,fetch=fixture,cache={})
        a,e="a"*64,"e"*64
        rec={"requested_model":NEW,"cli_version":"3.1.0","account_binding_sha256":a,"executable_sha256":e,
             "source_sha256":catalog["source_sha256"],"approval_nonce":"unique-synthetic-approval-1",
             "trusted_host_authorized":True,"no_overage_verified":True,"sanitized_environment_verified":True,
             "external_override_present":False,"auto_fallback":False,"exit_code":0,"timestamp":100,
             "result":"NOL_MODEL_PROBE_OK","result_type":"result","result_subtype":"success","is_error":False,"modelUsage":{NEW:{"outputTokens":4}}}
        def confirm(r=rec,model=NEW,verify=lambda x,b:True):
            return c.confirm_claude_probe_result(model,"3.1.0",AUTH,r,catalog=catalog,
                account_binding_sha256=a,executable_sha256=e,verify_host_receipt=verify,now=101)
        proof=confirm();self.assertIsInstance(proof,c.VerifiedClaudeProbe)
        def merge(records,**kw):
            args=dict(account_binding_sha256=a,executable_sha256=e,verify_proof=lambda p:True,now=101)
            args.update(kw);return c.merge_claude_candidates(catalog,True,records,**args)["models"]
        self.assertEqual(merge([proof]),[NEW]);self.assertEqual(merge([proof],now=401),[])
        self.assertEqual(merge([proof],account_binding_sha256="b"*64),[])
        self.assertEqual(merge([proof],verify_proof=None),[])
        self.assertEqual(merge([{"requested":NEW,"status":"PROBE_CONFIRMED","success":True}]),[])
        self.assertEqual(merge([proof,{"requested_model":NEW,"status":"PROBE_REJECTED"}]),[])
        self.assertIsNone(confirm(verify=lambda *x:False));self.assertIsNone(confirm(model="opus"))
        for changed in [{"timestamp":-500},{"exit_code":False},{"modelUsage":{NEW:None}},
                        {"modelUsage":{"claude-opus-9-0":{"outputTokens":4}}},
                        {"no_overage_verified":False},{"external_override_present":True},{"cli_version":""},
                        {"source_sha256":"b"*64},{"auto_fallback":True},{"result_subtype":"error"},{"is_error":True}]:
            self.assertIsNone(confirm({**rec,**changed}),changed)
        self.assertEqual(c.merge_claude_candidates({**catalog,"official_source":"https://bad.invalid/"},True,[proof],now=101)["models"],[])
    def test_explicit_probe_receipt_terminal_rejection_and_warning(self):
        import model_claude_probe as cp
        from dataclasses import replace
        import json
        auth={**AUTH,"email":"synthetic@example.test","orgId":"synthetic"}
        a=cp.claude_account_binding(auth)
        cat=c.discover_claude_catalog("3.1.0",now=100,fetch=fixture,cache={})
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp).resolve();exe=root/"claude.exe";exe.write_bytes(b"test")
            w=root/"workspace";w.mkdir()
            cfg=router.Provider(str(exe),router.file_sha(exe),{"work":str(w)},True,a)
            app=cp.ClaudeProbeApproval(NEW,"3.1.0",cat["source_sha256"],a,cfg.executable_sha256,
                "work","synthetic-approval-0001",100,200,True,True,True,True)
            seen=[];consumed=set()
            def consume(a):
                if a.nonce in consumed:return False
                consumed.add(a.nonce);return True
            warning='[claude-code:unrecognized_model] '+json.dumps({"model":NEW,"query_source":"sdk"})
            def transport(args,**kw):
                seen.append(args[1:])
                self.assertNotIn("ANTHROPIC_API_KEY",kw["env"])
                if args[1:]==["--version"]:return subprocess.CompletedProcess(args,0,"3.1.0 (Claude Code)","")
                if args[1:]==["auth","status"]:return subprocess.CompletedProcess(args,0,json.dumps(auth),"")
                self.assertEqual(args[args.index("--model")+1],NEW)
                self.assertEqual(args[-1],"Reply NOL_MODEL_PROBE_OK exactly.")
                return subprocess.CompletedProcess(args,0,json.dumps({"result":"NOL_MODEL_PROBE_OK","type":"result","subtype":"success","is_error":False,
                    "modelUsage":{NEW:{"outputTokens":4}}}),warning)
            deny=cp.run_approved_claude_probe(cfg,NEW,cat,replace(app,user_approved=False),consume,verify_host_approval=lambda a,b:True,now=101,run=transport)
            self.assertEqual(deny["status"],"HOLD");self.assertEqual(seen,[])
            unattested=cp.run_approved_claude_probe(cfg,NEW,cat,app,consume,now=101,run=transport)
            self.assertEqual(unattested["status"],"HOLD");self.assertEqual(seen,[])
            valid=cp.run_approved_claude_probe(cfg,NEW,cat,app,consume,verify_host_approval=lambda a,b:True,now=101,run=transport)
            self.assertEqual(valid["status"],"PROBE_CONFIRMED");self.assertEqual(valid["model_calls"],1)
            self.assertEqual(len(seen),3) # metadata, metadata, one targeted call
            dup=cp.run_approved_claude_probe(cfg,NEW,cat,app,consume,verify_host_approval=lambda a,b:True,now=102,run=transport)
            self.assertEqual(dup["status"],"HOLD");self.assertEqual(len(seen),5) # no second inference
            def reject(args,**kw):
                if "--print" in args:
                    seen.append(args[1:]);return subprocess.CompletedProcess(args,1,"",warning)
                return transport(args,**kw)
            r=cp.run_approved_claude_probe(cfg,NEW,cat,replace(app,nonce="synthetic-approval-0002"),consume,verify_host_approval=lambda a,b:True,now=103,run=reject)
            self.assertEqual(r["status"],"PROBE_REJECTED");self.assertEqual(r["model_calls"],"unknown_no_retry")
            self.assertEqual(len(seen),8)
            kw=dict(account_binding_sha256=a,executable_sha256=cfg.executable_sha256,verify_proof=lambda p:True,now=103)
            self.assertEqual(c.merge_claude_candidates(cat,True,[valid["proof"]],**kw)["models"],[NEW])
            out=c.merge_claude_candidates(cat,True,[valid["proof"],r["proof"]],**kw)
            self.assertEqual(out["models"],[]);self.assertEqual(out["candidates"][0]["status"],"PROBE_REJECTED")
            self.assertFalse(cp._unrecognized(warning,"claude-opus-9-2"))
            import copy
            for mutation in ("hash","removed"):
                mutable=copy.deepcopy(cat)
                def mutate(approval):
                    if mutation=="hash":mutable["source_sha256"]="b"*64
                    else:mutable["candidates"].clear()
                    return True
                count=len(seen)
                denied=cp.run_approved_claude_probe(cfg,NEW,mutable,replace(app,nonce="synthetic-mutation-"+mutation),
                  mutate,verify_host_approval=lambda a,b:True,now=104,run=transport)
                self.assertEqual(denied["status"],"HOLD")
                self.assertEqual(denied["reason"],"expired_or_changed_after_consumption")
                self.assertEqual(len(seen),count+2) # metadata only, no inference

    def test_auto_scheduler_latest_verified_and_removal(self):
        from test_model_cli_checkpoint import roster,CheckpointTests
        t=CheckpointTests();t.setUp()
        try:
            current=lambda:roster(models=("gpt-6.2-sol","gpt-6.3-astra","latest"))
            def issue(attempt,snapshot):return t.issue(attempt,snapshot)
            kw=dict(checkpoint_path=t.root/"auto.json",refresh_roster=current,issue_receipt=issue,
                 providers={"codex":t.cfg},consume_receipt=t.consume,now=101,
                 run=t.transport,probe=lambda *a,**k:{"ok":True})
            out=router.run_checkpointed_model_job(t.job,**kw)
            self.assertEqual(out["status"],"COMPLETED");self.assertEqual(t.executed,["gpt-6.3-astra"])
            self.assertEqual(router.run_checkpointed_model_job(t.job,**{**kw,"refresh_roster":lambda:None})["status"],"ALREADY_COMPLETED")
            x=router.run_checkpointed_model_job(t.job,**{**kw,"checkpoint_path":t.root/"hold.json",
                "refresh_roster":lambda:roster(models=("gpt-6.3-astra",),scope="provider_shared_not_model_specific")})
            self.assertEqual(x["status"],"HOLD");self.assertEqual(len(t.executed),1)
            y=router.run_checkpointed_model_job({**t.job,"model":"gpt-6.9-absent"},**{**kw,"checkpoint_path":t.root/"hold2.json"})
            self.assertEqual(y["status"],"HOLD");self.assertEqual(len(t.executed),1)
        finally:t.doCleanups()

if __name__=="__main__":unittest.main()
