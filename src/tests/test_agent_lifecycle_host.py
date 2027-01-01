"""Pinned real planner/real router integration; underlying transport synthetic only."""
import copy,json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).resolve().parent))
from src.cli import agent_lifecycle_host as host
from test_agent_execution_dag import H,NOW,dag,receipt,refresh,snapshot,task
from test_model_cli_checkpoint import roster
from test_agent_dispatch_lifecycle import payload
R=host.router

class HostLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name).resolve();exe=root/"fake-cli";exe.write_bytes(b"test fixture")
        ws={}
        for i in ("a","b"):
            p=root/i;p.mkdir();ws[i]=str(p)
        self.cfg=R.Provider(str(exe),R.file_sha(exe),ws,True,"a"*64)
        self.jobs={i:dict(id=i,provider="codex",workspace=i,prompt="SYNTHETIC "+i,approval=True,cost_cap_usd=0) for i in ("a","b")}
        self.tasks=[task("a"),task("b",["a"])];self.roles=[dict(task_id="a",role="author",review_of=None),dict(task_id="b",role="reviewer",review_of="a")]
        for t in self.tasks:t.update(source_sha256=host.task_scope_sha(self.jobs[t["id"]]),allowed_providers=["codex"])
        self.ledger=[];self.refreshes=[];self.reserved=set();self.issued=[];self.consumed=set();self.transport=[]
    def fresh(self,event):
        n=event["observed_at"];self.refreshes.append(event["kind"])
        s=snapshot("codex",["m1","m2"],"shared");s["observed_at"]=n;s["quotas"][0]["observed_at"]=n
        cat=refresh.run(refresh.NODE,dict(as_of=n,prior=[],current=[s]))
        avail=[dict(provider="codex",model_id=m,capabilities=["code"],max_parallel=1,observed_at=n,verified=True,evidence_sha256=H) for m in ("m1","m2")]
        d=dict(as_of=n,catalog=cat,availability=avail,capacity=[dict(provider="codex",group_id="shared",concurrency_limit=2,quota_evidence_sha256=H)],tasks=self.tasks,receipts=self.ledger)
        return dict(dag_input=d,model_roster=roster(models=("m1","m2"),checked=n//1000,observed=n//1000,reset=n//1000+100,exe=self.cfg.executable_sha256))
    def build(self,proposal):return {**self.jobs[proposal["task_id"]],"model":proposal["model_id"]}
    def issue(self,job,roster):
        self.issued.append(job["model"]);n=roster["checked_at"]
        return R.Receipt(R.digest(job),"codex",True,True,True,True,n,n+60,job["id"],R.model_quota_binding(roster,"codex",job["model"]))
    def reserve(self,key,dispatch_key):
        if key in self.reserved:return False
        self.reserved.add(key);return True
    def consume(self,r):
        if r.evidence_id in self.consumed:return False
        self.consumed.add(r.evidence_id);return True
    def trans(self,args,**kwargs):
        self.transport.append(args[args.index("--model")+1]);return subprocess.CompletedProcess(args,0,'{"type":"turn.completed","private":"SYNTHETIC"}\n','')
    def call(self,event,**kw):
        opts=dict(authorized_session=True,refresh_inputs=self.fresh,build_job=self.build,issue_receipt=self.issue,reserve_dispatch=self.reserve,consume_receipt=self.consume,providers={"codex":self.cfg},now=event["observed_at"]//1000,run=self.trans,probe=lambda *a,**k:{"ok":True});opts.update(kw)
        return host.dispatch_event(event,self.roles,**opts)
    def initial(self):return dict(kind="initial",observed_at=NOW,verified=True,evidence_sha256=H)
    def test_event_chain_actual_router_mock_transport(self):
        event=self.initial();first=self.call(event);self.assertEqual(first["status"],"HOST_RESULTS",first);self.assertEqual(self.transport,["m1"]);self.assertEqual(first["results"][0]["model_calls"],"subscription_turn_confirmed")
        self.assertNotIn("SYNTHETIC",json.dumps(first));self.assertTrue(first["artifact_verification_required"])
        duplicate=self.call(event);self.assertEqual(duplicate["results"][0]["reason"],"dispatch_key_already_reserved_or_uncertain");self.assertEqual(self.transport,["m1"]);self.assertEqual(self.issued,["m1"])
        # Model completion alone does not create a verified artifact: simulated host attests separately.
        r=receipt(first["plan"]["ready_batch"][0],"completed",H);r["observed_at"]=NOW+1000;r["receipt_sha256"]=dag.sha({k:v for k,v in r.items() if k!="receipt_sha256"});self.ledger=[r]
        second=self.call(dict(kind="job_completed",observed_at=NOW+1000,task_id="a",verified=True,evidence_sha256=r["receipt_sha256"]))
        self.assertEqual(second["results"][0]["status"],"COMPLETED",second);self.assertEqual(self.transport,["m1","m2"]);self.assertEqual(self.refreshes,["initial","initial","job_completed"])
    def test_authorization_and_scope_fail_closed(self):
        self.assertEqual(self.call(self.initial(),authorized_session=False)["status"],"HOLD");self.assertEqual(self.refreshes,[])
        out=self.call(self.initial(),build_job=lambda p:{**self.build(p),"prompt":"different"});self.assertEqual(out["results"][0]["reason"],"authorized_task_scope_mismatch");self.assertEqual(self.transport,[]);self.assertFalse(self.reserved)
    def test_route_change_does_not_duplicate_same_logical_attempt(self):
        first=self.call(self.initial());self.assertEqual(self.transport,["m1"])
        def changed(event):
            x=self.fresh(event);x["dag_input"]["availability"]=x["dag_input"]["availability"][1:];return x
        out=self.call(self.initial(),refresh_inputs=changed);self.assertEqual(out["plan"]["ready_batch"][0]["model_id"],"m2")
        self.assertNotEqual(out["plan"]["ready_batch"][0]["dispatch_key"],first["plan"]["ready_batch"][0]["dispatch_key"])
        self.assertEqual(out["results"][0]["reason"],"dispatch_key_already_reserved_or_uncertain");self.assertEqual(self.transport,["m1"]);self.assertEqual(self.issued,["m1"])
    def test_stale_host_roster_never_launches(self):
        def stale(event):
            x=self.fresh(event);x["model_roster"]["providers"][0]["observed_at"]=event["observed_at"]//1000-1;return x
        out=self.call(self.initial(),refresh_inputs=stale);self.assertEqual(out["results"][0]["reason"],"host_provider_not_refreshed_after_event");self.assertFalse(self.transport)
    def test_reserved_receipt_failure_is_visible_and_no_retry(self):
        out=self.call(self.initial(),issue_receipt=lambda *a:None);self.assertEqual(out["results"][0]["reason"],"fresh_exact_approval_receipt_missing");self.assertTrue(out["results"][0]["reservation_held"]);self.assertEqual(out["model_calls"],0)
        duplicate=self.call(self.initial());self.assertEqual(duplicate["results"][0]["reason"],"dispatch_key_already_reserved_or_uncertain");self.assertFalse(self.transport)
    def test_subsecond_pre_event_metadata_is_held(self):
        event={**self.initial(),"observed_at":NOW+1};out=self.call(event)
        self.assertEqual(out["results"][0]["reason"],"host_roster_not_refreshed_after_event");self.assertFalse(self.transport)
    def test_real_cli_pinned_node(self):
        data=payload();p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run",host.NODE,"--input",json.dumps(data,separators=(",",":"))],capture_output=True,timeout=30);self.assertEqual(p.returncode,0,p.stdout)
        out=json.loads(p.stdout);self.assertEqual(out["result"]["value"]["status"],"DISPATCH_REQUIRED");self.assertEqual(out["extra_llm_calls"],0);self.assertFalse(out["result"]["value"]["dispatch_authorized"])
if __name__=="__main__":unittest.main()
