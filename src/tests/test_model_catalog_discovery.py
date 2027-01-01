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
             "result":"NOL_MODEL_PROBE_OK","modelUsage":{NEW:{"outputTokens":4}}}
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
                        {"source_sha256":"b"*64},{"auto_fallback":True}]:
            self.assertIsNone(confirm({**rec,**changed}),changed)
        self.assertEqual(c.merge_claude_candidates({**catalog,"official_source":"https://bad.invalid/"},True,[proof],now=101)["models"],[])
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
