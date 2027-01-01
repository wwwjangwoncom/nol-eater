"""First-build composer from semantic contracts, actual locked execution and local geometry lifecycle."""
import hashlib,json,subprocess,sys,tempfile,time,unittest,itertools
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.cli import repo_dag
from src.cli import nol_ref_composer as comp
from src.cli.nol_ref_parser import compile_source,format_graph
def c(kind,unit,role):return {"type":kind,"unit":unit,"role":role}
def canonical(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def sha(v):return hashlib.sha256(canonical(v)).hexdigest()
def call(action,request):
    start=time.perf_counter()
    p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref",action,"--input","-"],input=canonical(request),capture_output=True,timeout=30)
    return p.returncode,json.loads(p.stdout),round((time.perf_counter()-start)*1000,3)
def snapshot_request():
    before=[{"path":"leaf.py","source":repo_dag.make_source("python",3,[])},{"path":"user.py","source":repo_dag.make_source("python",7,["leaf.py"])}]
    events=[{"op":"upsert","path":"leaf.py","source":repo_dag.make_source("python",5,[])}]
    return {"name":"fresh_repo","inputs":{"prior":c("array","source_snapshot.v1","repo.snapshot.before"),"prior_sha":c("sha256","sha256","repo.snapshot.before.sha"),"event_status":c("string","status.v1","repo.events.status"),"events":c("array","repo_events.v1","repo.events")},
        "outputs":{"index":c("sha256","sha256","repo.graph.sha"),"snapshot":c("sha256","sha256","repo.snapshot.after.sha"),"parity":c("bool","bool","build.parity")},
        "values":{"prior":before,"prior_sha":sha(before),"event_status":"controlled_transaction","events":events}}
def promotion_request():
    before=[{"path":"a.py","sha256":"1"*64},{"path":"b.py","sha256":"2"*64}]
    after=[{"path":"a.py","sha256":"3"*64},{"path":"b.py","sha256":"2"*64}]
    tests=[{"case_id":"changed","dependency_paths":["a.py"]},{"case_id":"unchanged","dependency_paths":["b.py"]}]
    return {"name":"fresh_selection","inputs":{"before":c("array","manifest_sha.v1","tests.manifest.before"),"after":c("array","manifest_sha.v1","tests.manifest.after"),"tests":c("array","test_cases.v1","tests.cases")},
         "outputs":{"count":c("number","count.records.v1","tests.selected.count")},"values":{"before":before,"after":after,"tests":tests}}
class ComposeTests(unittest.TestCase):
    def test_actual_fresh_graph_and_manual_parity(self):
        r=snapshot_request()
        code,out,wall=call("compose-run",r)
        self.assertEqual(code,0,out)
        self.assertEqual(out["status"],"EXECUTED")
        self.assertEqual(len(out["nodes"]),3)
        self.assertTrue(out["execution"]["outputs"]["parity"])
        self.assertEqual(out["execution"]["runtime_llm_calls"],0)
        ids={n["node_id"]:n for n in out["nodes"]}
        pins={
          "build.incremental_dag.v1":"6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc",
          "repo.graph_index.v1":"6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc",
          "repo.snapshot_delta.v1":"e8516ce0f6c62f40633f3f5edb973ddaf8254db82e354db735eac8fb55b6035c"}
        # Independently specified manual graph edges; no reuse of composer workflow template.
        manual="\n".join(["@R 1 fresh_repo","in prior:array","in prior_sha:sha256","in event_status:string","in events:array",
            "node n01=build.incremental_dag.v1@1.0.0#"+pins["build.incremental_dag.v1"],
            "node n02=repo.graph_index.v1@1.0.0#"+pins["repo.graph_index.v1"],
            "node n03=repo.snapshot_delta.v1@1.0.0#"+pins["repo.snapshot_delta.v1"],
            "$prior>n01.before","n03.snapshot>n01.after","n03.snapshot>n02.files",
            "$prior>n03.prior","$prior_sha>n03.prior_sha256","$event_status>n03.event_status","$events>n03.events",
            "emit index=n02.graph_sha256","emit snapshot=n03.snapshot_sha256","emit parity=n01.parity",""])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp).resolve()/"manual.nol";p.write_text(manual,encoding="utf8",newline="\n")
            start=time.perf_counter()
            result=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","run","--source",str(p),"--input","-"],input=canonical(r["values"]),capture_output=True,timeout=30)
            manual_wall=(time.perf_counter()-start)*1000
            self.assertEqual(result.returncode,0,result.stdout)
            manual_receipt=json.loads(result.stdout)
        self.assertEqual(manual_receipt["graph_sha256"],out["graph_sha256"])
        self.assertEqual(manual_receipt["output_sha256"],out["execution"]["output_sha256"])
        self.assertEqual(manual_receipt["outputs"],out["execution"]["outputs"])
        self.assertEqual(set(ids),set(pins))
        print(json.dumps({"test":"first_build_repo","fresh_graph_nodes":len(ids),"compose_wall_ms":wall,"manual_run_wall_ms":round(manual_wall,3),"compose_ms":out["compose_ms"],"execute_ms":out["execute_ms"],"contract_bytes":len(canonical({k:v for k,v in r.items() if k!="values"})),"generated_source_bytes":len(out["source"].encode()),"manual_source_bytes":len(manual.encode()),"graph_sha256":out["graph_sha256"],"output_sha256":out["execution"]["output_sha256"],"output":out["execution"]["outputs"],"runtime_llm_calls":0,"human_author_time":"unmeasured"},ensure_ascii=True))
    def test_birth_attach_detach_and_other_reference_survives(self):
        r=promotion_request()
        code,proposal,_=call("compose-run",r)
        self.assertEqual(code,2,proposal);self.assertEqual(proposal["status"],"PROPOSED")
        self.assertEqual(proposal["missing"][0]["contract"]["role"],"tests.selected.count")
        code,blocked,_=call("compose-promote-run",{**r,"approved_promotion":False})
        self.assertEqual(code,2,blocked)
        spoof={"name":"spoof","inputs":{"rows":c("array","selected_cases.v1","tests.selected"),"status":c("string","status.v1","tests.selection.status")},"outputs":r["outputs"],"values":{"rows":[],"status":"READY"},"approved_promotion":True}
        code,blocked,_=call("compose-promote-run",spoof)
        self.assertEqual(code,2,blocked);self.assertTrue("locked_selection_predecessor" in blocked["reason"] or "ambiguous_source" in blocked["reason"],blocked)
        code,out,wall=call("compose-promote-run",{**r,"approved_promotion":True})
        self.assertEqual(code,0,out);self.assertEqual(out["status"],"EXECUTED")
        self.assertEqual(out["execution"]["outputs"],{"count":1})
        p=out["promotion"];self.assertEqual(p["status"],"PROMOTED_SESSION_ONLY")
        self.assertEqual(p["identity"]["evidence"]["positive"],3)
        self.assertEqual(p["identity"]["evidence"]["negative"],6)
        life=p["lifecycle"];self.assertTrue(life["old_parent_rejected"]);self.assertTrue(life["source_identity_preserved"])
        self.assertEqual(len(life["parent"]["nodes"]),1)
        self.assertEqual(life["parent_execution"]["output_sha256"],life["remaining_reference_output_sha256"])
        fresh=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","compose-catalog"],capture_output=True,timeout=30)
        self.assertEqual(fresh.returncode,0);self.assertNotIn("composer.selected_count.v1",json.loads(fresh.stdout)["catalog"])
        print(json.dumps({"test":"first_birth","wall_ms":wall,"proposal":proposal["missing"],"new_node":p["identity"]["node_id"],"new_source_sha256":p["identity"]["source_sha256"],"fixture_positive":3,"fixture_negative":6,"capture_ledger_sha256":p["capture_ledger_sha256"],"graph_sha256":out["graph_sha256"],"output_sha256":out["execution"]["output_sha256"],"output":out["execution"]["outputs"],"detached_reference_rejected":True,"other_reference_survives":True,"runtime_llm_calls":0},ensure_ascii=True))
    def test_actual_catalog_no_unpromoted_star(self):
        p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","compose-catalog"],capture_output=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stdout);catalog=json.loads(p.stdout)
        self.assertEqual(catalog["status"],"READY")
        self.assertEqual(len(catalog["catalog"]),15)
        self.assertTrue({"primitive.u32_compare.v1","primitive.u32_increment.v1","primitive.u32_multiply.v1","primitive.order_select_text.v1"}<=set(catalog["catalog"]))
        self.assertNotIn("composer.selected_count.v1",catalog["catalog"])
        self.assertEqual(set(catalog["catalog"]),set(catalog["port_roles"]))
    def test_all_input_output_permutations(self):
        import nol
        modules=nol.ref_modules();catalog=modules["nol_ref_catalog"].catalog(nol.automation_registry())
        r=snapshot_request();expected=None;count=0
        for inputs in itertools.permutations(r["inputs"].items()):
            for outputs in itertools.permutations(r["outputs"].items()):
                g=comp.compose({"name":r["name"],"inputs":dict(inputs),"outputs":dict(outputs)},catalog,comp.ROLE_BINDINGS,lambda source:compile_source(source,catalog),format_graph)
                self.assertEqual(g["status"],"COMPOSED",g)
                signature=(g["source"],g["graph_sha256"],g["semantic_contract_sha256"])
                if expected is None:expected=signature
                self.assertEqual(signature,expected);count+=1
        self.assertEqual(count,144)
    def test_negatives_and_order(self):
        r=snapshot_request();plan={k:v for k,v in r.items() if k!="values"}
        code,a,_=call("compose",plan)
        self.assertEqual(code,0,a)
        code,b,_=call("compose",{**plan,"inputs":dict(reversed(list(plan["inputs"].items()))),"outputs":dict(reversed(list(plan["outputs"].items())))})
        self.assertEqual(code,0,b);self.assertEqual(a["source"],b["source"]);self.assertEqual(a["graph_sha256"],b["graph_sha256"])
        bad={**plan,"inputs":{**plan["inputs"],"duplicate":plan["inputs"]["prior"]}}
        code,got,_=call("compose",bad);self.assertEqual(code,2,got);self.assertIn("ambiguous",got["reason"])
        bad={**plan,"inputs":{**plan["inputs"],"prior":{**plan["inputs"]["prior"],"unit":"wrong.v1"}}}
        code,got,_=call("compose",bad);self.assertEqual(code,2,got);self.assertIn("mismatch",got["reason"])
        bad={**r,"values":{**r["values"],"event_status":"unknown"}}
        code,got,_=call("compose-run",bad);self.assertEqual(code,2,got);self.assertEqual(got["status"],"HOLD")
        cat={"foo.loop.v1":{"version":"1.0.0","source_sha256":"0"*64,"effect":"pure_det","inputs":{"x":"number"},"outputs":{"y":"number"}}}
        role={"foo.loop.v1":{"inputs":{"x":["count","loop"]},"outputs":{"y":["count","loop"]}}}
        req={"name":"cycle","inputs":{},"outputs":{"out":c("number","count","loop")}}
        got=comp.compose(req,cat,role,lambda s:compile_source(s,cat),format_graph);self.assertIn("cycle",got["reason"])
        ambiguous={**req,"inputs":{"external":c("number","count","loop")}}
        got=comp.compose(ambiguous,cat,role,lambda s:compile_source(s,cat),format_graph);self.assertIn("ambiguous_source",got["reason"])
        malformed={1:cat["foo.loop.v1"]};got=comp.compose(req,malformed,{1:role["foo.loop.v1"]},lambda s:compile_source(s,cat),format_graph);self.assertEqual(got["status"],"HOLD")
        cat["foo.loop.v1"]["effect"]="network";got=comp.compose(req,cat,role,lambda s:compile_source(s,cat),format_graph);self.assertIn("effect",got["reason"])
if __name__=="__main__":unittest.main()
