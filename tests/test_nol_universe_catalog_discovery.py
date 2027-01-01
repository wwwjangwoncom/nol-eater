"""Registered universe discovery, source-pin-bound adapters and fresh non-template composition."""
import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
NEW={"rust.module_file_graph.v1","rust.module_impact.v1","task.eta_progress.v1","launch.post_monitor.v1","search.snapshot_query.v1","primitive.u32_compare.v1","primitive.u32_increment.v1","primitive.u32_multiply.v1","primitive.order_select_text.v1"}
def c(kind,unit,role):return {"type":kind,"unit":unit,"role":role}
def canonical(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def cli(*args,data=None):
    p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref",*args],input=data,capture_output=True,timeout=60)
    return p.returncode,json.loads(p.stdout)
def stages():
    return [{"id":"build","depends_on":[],"status":"completed","actual_ms":100,"elapsed_ms":None,"history_ms":[90,100,110]},
            {"id":"test","depends_on":["build"],"status":"pending","actual_ms":None,"elapsed_ms":None,"history_ms":[100,110,120]}]
def eta_request(output_role="task.eta.progress"):
    return {"name":"fresh_eta","inputs":{"stages":c("array","eta_stages.v1","task.eta.stages")},
            "outputs":{"progress":c("number","basis_points.v1",output_role)},"values":{"stages":stages()}}
def search_request():
    text="alpha\nbeta alpha\n"
    files=[{"path":"a.txt","sha256":hashlib.sha256(text.encode()).hexdigest(),"text":text}]
    return {"name":"fresh_search","inputs":{"files":c("array","search_files.v1","search.files"),"query":c("string","search_query.v1","search.query")},
            "outputs":{"hits":c("array","search_matches.v1","search.matches"),"snapshot":c("sha256","sha256","search.snapshot.id")},
            "values":{"files":files,"query":"alpha"}}
class UniverseCatalogDiscovery(unittest.TestCase):
    def test_actual_cli_discovers_every_automation_pin_id(self):
        code,out=cli("compose-catalog");self.assertEqual(code,0,out)
        discovered=set(nol.automation_registry())
        inv=out["inventory"];self.assertEqual(set(inv["nodes"]),discovered)
        self.assertEqual(inv["discovered"],len(discovered))
        eligible={k for k,v in inv["nodes"].items() if v["status"]=="ELIGIBLE"}
        self.assertEqual(eligible,set(out["catalog"]));self.assertEqual(len(eligible),15);self.assertTrue(NEW<=eligible)
        self.assertGreater(inv["counts"]["HOLD"],0)
        self.assertEqual(sum(inv["counts"].values()),len(discovered))
        for node,row in inv["nodes"].items():
            self.assertIn(row["status"],{"ELIGIBLE","UNSUPPORTED","HOLD"});self.assertTrue(row["reason"])
        self.assertEqual(inv["nodes"]["repo.checkout_integrity.v1"]["status"],"UNSUPPORTED")
    def test_identity_and_pin_mismatch_refused(self):
        cat=nol.ref_modules()["nol_ref_catalog"];loaded=dict(nol.automation_registry())
        self.assertEqual(set(cat.catalog(loaded)),set(cat.PORTS))
        module,pin=loaded["launch.post_monitor.v1"]
        bad=dict(loaded);bad["launch.post_monitor.v1"]=(module,"0"*64)
        with self.assertRaises(ValueError):cat.catalog(bad)
        self.assertEqual(cat.inventory(bad)["nodes"]["launch.post_monitor.v1"]["status"],"HOLD")
        other,_=loaded["task.eta_progress.v1"]
        swapped=dict(loaded);swapped["launch.post_monitor.v1"]=(other,pin)
        with self.assertRaises(ValueError):cat.catalog(swapped)
        missing=dict(loaded);del missing["search.snapshot_query.v1"]
        with self.assertRaises(ValueError):cat.catalog(missing)
    def test_fresh_non_template_graph_deterministic(self):
        runs=[cli("compose-run","--input","-",data=canonical(eta_request())) for _ in range(2)]
        for code,out in runs:self.assertEqual(code,0,out);self.assertEqual(out["status"],"EXECUTED")
        a,b=runs[0][1],runs[1][1]
        self.assertEqual([n["node_id"] for n in a["nodes"]],["task.eta_progress.v1"])
        self.assertEqual(a["execution"]["outputs"],{"progress":5000})
        self.assertEqual(a["graph_sha256"],b["graph_sha256"]);self.assertEqual(a["execution"]["output_sha256"],b["execution"]["output_sha256"])
        self.assertEqual(a["execution"]["runtime_llm_calls"],0)
        s=[cli("compose-run","--input","-",data=canonical(search_request())) for _ in range(2)]
        for code,out in s:self.assertEqual(code,0,out);self.assertEqual(out["status"],"EXECUTED")
        self.assertEqual(s[0][1]["graph_sha256"],s[1][1]["graph_sha256"]);self.assertEqual(s[0][1]["execution"]["output_sha256"],s[1][1]["execution"]["output_sha256"])
        self.assertEqual(len(s[0][1]["execution"]["outputs"]["hits"]),2)
        self.assertEqual(s[0][1]["evidence_scope"],{"search.snapshot_query.v1":"supplied_snapshot_candidate_only_not_live_complete"})
    def test_verified_session_fresh_graph_and_catalog_isolation(self):
        session=nol.ref_compose_session(); catalog=session("compose-catalog",{})
        catalog["catalog"].clear();catalog["port_roles"].clear()
        seen=set()
        for i in range(5):
            req=search_request();req["name"]="distinct_search_"+str(i)
            out=session("compose-run",req);self.assertEqual(out["status"],"EXECUTED",out)
            self.assertNotIn(out["graph_sha256"],seen);seen.add(out["graph_sha256"])
            self.assertEqual(len(out["execution"]["outputs"]["hits"]),2)
        self.assertEqual(len(session("compose-catalog",{})["catalog"]),15)
        huge=search_request();huge["values"]["query"]="x"*2_000_001
        self.assertEqual(session("compose-run",huge)["status"],"HOLD")
        # New discovered role must execute through the ordinary @R run route too.
        req=search_request();planned=session("compose-run",req)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp).resolve()/"new_graph.nol";source.write_text(planned["source"],encoding="utf8",newline="\n")
            code,actual=cli("run","--source",str(source),"--input","-",data=canonical(req["values"]))
        self.assertEqual(code,0,actual);self.assertEqual(actual["output_sha256"],planned["execution"]["output_sha256"])
    def test_monitor_ready_and_hold(self):
        old={"observed_at_ms":0,"github":{"stars":1,"forks":0,"issues":0},"youtube_oembed":False,"comments":[]}
        new={**old,"observed_at_ms":7200000,"github":{"stars":2,"forks":0,"issues":0}}
        req={"name":"fresh_monitor","inputs":{"previous":c("object","launch_observation.v1","launch.monitor.previous"),"current":c("object","launch_observation.v1","launch.monitor.current")},"outputs":{"report":c("bool","bool","launch.monitor.should_report")},"values":{"previous":old,"current":new}}
        session=nol.ref_compose_session();out=session("compose-run",req)
        self.assertEqual(out["status"],"EXECUTED",out);self.assertEqual(out["execution"]["outputs"],{"report":True})
        req["values"]["current"]={**new,"youtube_oembed":None}
        self.assertEqual(session("compose-run",req)["status"],"HOLD")
        req["values"]["current"]={**new,"observed_at_ms":1}
        self.assertEqual(session("compose-run",req)["status"],"HOLD")
    def test_selective_import_preserves_full_pin_checks_and_fallback(self):
        session=nol.ref_compose_session();out=session("compose-run",search_request())
        self.assertEqual(out["registry_load"],"selective_verified_manifest")
        original=Path.read_bytes
        def tamper(path):
            result=original(path)
            return result+b"\n# tamper" if path.name=="lod_media_nodes.py" else result
        with patch.object(Path,"read_bytes",tamper):
            with self.assertRaises(nol.CLIError):nol.ref_compose_session()
        def tamper_eta_dep(path):
            result=original(path)
            return result+b"\n# tamper" if path.name=="launch_phase2a.py" else result
        with patch.object(Path,"read_bytes",tamper_eta_dep):
            with self.assertRaises(nol.CLIError):session("compose-run",search_request())
        expected_without_lod={k for k,v in nol.automation_registry().items() if v[0].__name__!="lod_media_nodes"}
        changed=dict(nol.AUTOMATION_PINS);del changed["lod_media_nodes.py"]
        with patch.object(nol,"AUTOMATION_PINS",changed):
            fallback=nol.ref_compose_session();cat=fallback("compose-catalog",{})
            self.assertEqual(cat["registry_load"],"full_dynamic_registry")
            self.assertEqual(set(cat["inventory"]["nodes"]),expected_without_lod)
            self.assertEqual(cat["inventory"]["discovered"],len(expected_without_lod))
            self.assertEqual(fallback("compose-run",search_request())["status"],"EXECUTED")
    def test_missing_role_is_proposed_not_guessed(self):
        req={k:v for k,v in eta_request("task.eta.unregistered").items() if k!="values"}
        code,out=cli("compose","--input","-",data=canonical(req))
        self.assertEqual(out["status"],"PROPOSED",out)
        self.assertEqual(out["missing"],[{"consuming_port":"emit.progress","contract":c("number","basis_points.v1","task.eta.unregistered")}])
if __name__=="__main__":unittest.main()
