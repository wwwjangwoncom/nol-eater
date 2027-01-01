"""Independent actual sealed reference result acceptance; no secrets or handles logged."""
import copy,hashlib,hmac,json,math,secrets,shutil,statistics,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import nol
from src.cli.nol_ref_catalog import catalog
from src.cli.nol_ref_parser import compile_source,canonical,NolDiagnostic
from src.cli.nol_ref_registry import GraphRegistry
from src.cli.nol_ref_sealed import SealedResults
SAMPLES=ROOT/"examples/nol-ref"
EXPECTED="00c67b4551aff58ca3389f0fbdd39097eb73169fc41807d423faafed062a5e5a"

def enc(value):return canonical(value).encode("utf-8")
def sha(raw):return hashlib.sha256(raw).hexdigest()

class IndependentSealedAcceptance(unittest.TestCase):
    def setUp(self):
        loaded=nol.automation_registry();self.cat=catalog(loaded)
        self.runner,self.verify=nol.ref_session_runner(loaded,self.cat)
        self.calls=[];self.checks=[]
        def run(node,data):self.calls.append(node);return self.runner(node,data)
        def check():self.checks.append(True);return self.verify()
        self.reg=GraphRegistry(self.cat,run,verify_sources=check)
        self.graph=compile_source((SAMPLES/"selfhost.nol").read_text(encoding="utf8"),self.cat)
        self.data=json.loads((SAMPLES/"selfhost-input.synthetic.json").read_bytes())
    @staticmethod
    def args(receipt,handle):return handle,receipt["graph_sha256"],receipt["input_sha256"],receipt["requested_outputs"]
    def assert_historical(self,result,receipt):
        self.assertEqual(result["status"],"SEALED_REUSE")
        self.assertIs(result["current_disk_verified"],False)
        self.assertIs(result["new_execution"],False)
        self.assertEqual(result["runtime_llm_calls"],0);self.assertEqual(result["external_actions"],0)
        self.assertEqual(result["output_sha256"],receipt["output_sha256"])
        self.assertEqual(result["outputs"],receipt["outputs"])
        self.assertEqual(result["node_receipts"],receipt["node_receipts"])
        for field in ("graph_sha256","contract_sha256","input_sha256","demand_key","requested_outputs"):
            self.assertEqual(result[field],receipt[field])
        self.assertRegex(result["snapshot_sha256"],r"^[0-9a-f]{64}$")
        self.assertNotIn("node_timings_ms",result)
        self.assertNotIn("executed_aliases",result) # historical node receipt retained, no fresh execution receipt
    def test_actual_immutable_copy_and_no_new_calls(self):
        receipt,handle=self.reg.run_and_seal(self.graph,self.data)
        original=copy.deepcopy(receipt);args=self.args(receipt,handle)
        self.assertEqual(receipt["output_sha256"],EXPECTED)
        self.assertEqual(len(self.calls),6);self.assertEqual(len(self.checks),1)
        self.calls.clear();self.checks.clear()
        for _ in range(20):
            result=self.reg.reuse_sealed(*args);self.assert_historical(result,original)
        self.assertEqual(self.calls,[]);self.assertEqual(self.checks,[])
        # Mutate both the first caller's strict receipt and one retrieved copy;
        # neither can change the sealed bytes or deep nested historical values.
        receipt["outputs"]["parity"]=False;receipt["node_receipts"].clear()
        result["outputs"]["parity"]=False;result["node_receipts"].clear()
        final=self.reg.reuse_sealed(*args);self.assert_historical(final,original)
        self.assertEqual(self.calls,[]);self.assertEqual(self.checks,[])
    def test_context_auth_tamper_and_revocation(self):
        receipt,handle=self.reg.run_and_seal(self.graph,self.data,requested_outputs=["parity","graph"])
        args=self.args(receipt,handle);self.calls.clear();self.checks.clear()
        self.assertEqual(self.reg.reuse_sealed(handle,args[1],args[2],["parity","graph"])["output_sha256"],receipt["output_sha256"])
        # Actual SHA from a distinct input, not just a fabricated zero digest.
        changed=copy.deepcopy(self.data);changed["apply_change"]=not changed["apply_change"]
        bad_mac=handle[:-1]+("0" if handle[-1]!="0" else "1")
        for bad in [(bad_mac,*args[1:]),(handle,"0"*64,*args[2:]),(handle,args[1],sha(enc(changed)),args[3]),
                    (handle,args[1],args[2],["parity"]),(handle,args[1],args[2],["parity","parity"]),
                    (handle,args[1],args[2],["parity","absent"]),(handle,args[1],args[2],[])]:
            with self.assertRaises(NolDiagnostic):self.reg.reuse_sealed(*bad)
        other=GraphRegistry(self.cat,self.runner,verify_sources=self.verify)
        with self.assertRaises(NolDiagnostic):other.reuse_sealed(*args)
        self.assertEqual(self.calls,[]);self.assertEqual(self.checks,[])
        self.reg.revoke_sealed()
        with self.assertRaises(NolDiagnostic):self.reg.reuse_sealed(*args)
        with self.assertRaises(NolDiagnostic):GraphRegistry(self.cat,self.runner).run_and_seal(self.graph,self.data)
        with self.assertRaises(NolDiagnostic):SealedResults()._issue(receipt,capability=object())
    def test_detach_revocation_actual_child_reference(self):
        ref=self.reg.attach(self.graph);parent=compile_source((SAMPLES/"parent.nol").read_text(encoding="utf8"),self.reg.catalog())
        receipt,handle=self.reg.run_and_seal(parent,self.data,requested_outputs=["parity"])
        args=self.args(receipt,handle);child=receipt["nested_graph_receipts"]["selfhost"]
        self.assertEqual(set(child["executed_aliases"]),{"delta","build"})
        self.assertEqual(set(child["dormant_aliases"]),{"catalog","index","select","qa"})
        retrieved=self.reg.reuse_sealed(*args)
        self.assertEqual(retrieved["nested_graph_receipts"]["selfhost"]["node_receipts"],child["node_receipts"])
        self.assertEqual(receipt["output_sha256"],"f19427b4a5655c98a7cc755a56b552ea469cb0ccbdcd7d700b0c833d7bd520f7")
        self.reg.detach(ref["node_id"])
        with self.assertRaises(NolDiagnostic):self.reg.reuse_sealed(*args)
        self.reg.attach(self.graph)
        with self.assertRaises(NolDiagnostic):self.reg.reuse_sealed(*args)
    def test_actual_source_drift_new_strict_run_vs_historical_reuse(self):
        original=nol.ROOT
        with tempfile.TemporaryDirectory(prefix="nol-sealed-drift-") as td:
            base=Path(td).resolve(strict=True);dest=base/"src"/"cli";dest.mkdir(parents=True)
            for name in nol.AUTOMATION_PINS:shutil.copyfile(original/"src"/"cli"/name,dest/name)
            nol.ROOT=base
            try:
                loaded=nol.automation_registry();cat=catalog(loaded);runner,verify=nol.ref_session_runner(loaded,cat)
                reg=GraphRegistry(cat,runner,verify_sources=verify)
                receipt,handle=reg.run_and_seal(self.graph,self.data);args=self.args(receipt,handle)
                path=dest/"repo_dag.py";raw=path.read_bytes();path.write_bytes(raw+b" ")
                for fn in (reg.run,reg.run_and_seal):
                    with self.assertRaises(nol.CLIError) as caught:fn(self.graph,self.data)
                    self.assertEqual(caught.exception.code,"INTEGRITY")
                self.assert_historical(reg.reuse_sealed(*args),receipt)
                path.write_bytes(raw)
                self.assertEqual(reg.run(self.graph,self.data)["output_sha256"],receipt["output_sha256"])
            finally:nol.ROOT=original
    def test_fair_interleaved_snapshot_retrieval_benchmark(self):
        receipt,handle=self.reg.run_and_seal(self.graph,self.data);args=self.args(receipt,handle)
        historical=self.reg.reuse_sealed(*args)
        # Independent manual authenticated canonical-snapshot copy baseline:
        # identical semantic payload, session digest+HMAC and input/graph/demand
        # checks, fresh decoded result on every retrieval; both NOT executing.
        semantic={k:v for k,v in historical.items() if k not in ("status","current_disk_verified","new_execution","snapshot_sha256")}
        immutable=enc(semantic);digest=sha(immutable)
        self.assertEqual(digest,historical["snapshot_sha256"])
        # Manual issue validates all equivalent identity/integrity bindings once.
        self.verify()
        self.assertEqual(semantic["graph_sha256"],self.graph["graph_sha256"])
        self.assertEqual(semantic["contract_sha256"],self.graph["contract_sha256"])
        self.assertEqual(semantic["input_sha256"],sha(enc(self.data)))
        self.assertEqual(semantic["demand_key"],sha(enc(["nol.ref-graph.request.v1",semantic["graph_sha256"],semantic["contract_sha256"],semantic["input_sha256"],semantic["requested_outputs"]])))
        self.assertEqual(semantic["output_sha256"],sha(enc(semantic["outputs"])))
        for alias,node_receipt in semantic["node_receipts"].items():
            for field in ("node_id","version","source_sha256"):
                self.assertEqual(node_receipt[field],self.graph["nodes"][alias][field])
        # Hand-written session cache, not the NOL implementation. Authentication
        # covers the immutable full digest, so issue-time field checks are not
        # redundantly reencoded during retrieval in either final implementation.
        secret=secrets.token_bytes(32);sid=secrets.token_hex(8);nonce=secrets.token_hex(16)
        store={nonce:(immutable,digest)}
        def mac(n,d):return hmac.new(secret,f"{sid}|{n}|{d}".encode("ascii"),hashlib.sha256).hexdigest()
        token=f"manual1.{sid}.{nonce}.{mac(nonce,digest)}"
        def manual(handle,graph,input_sha,labels):
            parts=handle.split(".")
            if len(parts)!=4 or parts[0]!="manual1" or parts[1]!=sid or parts[2] not in store:raise ValueError("unknown/revoked session")
            raw,d=store[parts[2]]
            if not hmac.compare_digest(parts[3],mac(parts[2],d)) or not hmac.compare_digest(sha(raw),d):raise ValueError("authentication failure")
            result=json.loads(raw)
            if type(labels) not in (list,tuple) or not all(type(x) is str for x in labels) or len(set(labels))!=len(labels):raise ValueError("invalid demand")
            if result["graph_sha256"]!=graph or result["input_sha256"]!=input_sha or result["requested_outputs"]!=sorted(labels):raise ValueError("binding mismatch")
            return dict(result,status="SEALED_REUSE",new_execution=False,current_disk_verified=False,snapshot_sha256=d)
        manual_args=(token,*args[1:])
        for invalid in ((token+"x",*args[1:]),(token,"0"*64,*args[2:]),(token,args[1],"0"*64,args[3]),(token,args[1],args[2],["parity"]),(token,args[1],args[2],["parity","parity"])):
            with self.assertRaises(ValueError):manual(*invalid)
        copy_result=manual(*manual_args);copy_result["outputs"]["parity"]=False
        self.assertEqual(manual(*manual_args),historical)
        self.calls.clear();self.checks.clear();times={"sealed":[],"manual_authenticated_copy":[],"strict_warm":[]};n=30
        for i in range(n):
            for name in (["sealed","manual_authenticated_copy","strict_warm"] if i%2==0 else ["strict_warm","manual_authenticated_copy","sealed"]):
                t=time.perf_counter_ns()
                if name=="sealed":r=self.reg.reuse_sealed(*args)
                elif name=="manual_authenticated_copy":r=manual(*manual_args)
                else:r=self.reg.run(self.graph,self.data)
                times[name].append((time.perf_counter_ns()-t)/1e6)
                self.assertEqual(r["output_sha256"],EXPECTED)
                if name!="strict_warm":self.assertEqual(r,historical)
                else:self.assertEqual(r["executed_aliases"],[]);self.assertEqual(len(r["cached_aliases"]),6)
        self.assertEqual(self.calls,[]);self.assertEqual(len(self.checks),n)
        store.clear()
        with self.assertRaises(ValueError):manual(*manual_args)
        summary={k:{"p50_ms":statistics.median(v),"p95_ms":sorted(v)[math.ceil(n*.95)-1]} for k,v in times.items()}
        print(json.dumps({"scope":"same actual six-node semantic receipt; NOL sealed vs hand-written immutable authenticated copy, strict warm separately; no node execution in any benchmark arm; no framework ranking","repeats":n,"same_snapshot_bytes":len(immutable),"output_sha256":EXPECTED,"snapshot_sha256":digest,"raw_ms":times,"stats":summary,"runtime_llm_calls":0}))
if __name__=="__main__":unittest.main(verbosity=2)
