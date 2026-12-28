"""520 actual multilang files, independent cold parity and bounded regression tests."""
import hashlib,json,pathlib,subprocess,sys,tempfile,time,statistics,unittest
from unittest.mock import patch
R=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'src/cli'))
from repo_dag import *
from repo_dag_host import stable_snapshot,existing_index
def fixture(root):
    paths=[];deps={}
    ext=["py","js","rs","cpp"]
    for lane in range(20):
        for k in range(26):
            p=f"lane{lane:02d}/node{k:02d}.{ext[(lane+k)%4]}"
            ds=[paths[-1]] if k else []
            # Shared transitive branch joins a separate lane node at deterministic points.
            if lane and k==13:ds.append(f"lane{lane-1:02d}/node12.{ext[(lane-1+12)%4]}")
            paths.append(p);deps[p]=ds
            f=root/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(make_source(language(p),lane*100+k+1,ds).encode("utf8"))
    assert len(paths)==520
    return paths,deps
def dependents(deps,start):
    dirty=set(start)
    while True:
        nxt=dirty|{p for p,ds in deps.items() if any(d in dirty for d in ds)}
        if nxt==dirty:return dirty
        dirty=nxt
def js_run(node,data):
    code="import fs from 'node:fs';import {run} from './src/cli/repo_dag.mjs';try{const x=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(run(x.node,x.data)))}catch(e){process.exitCode=2}"
    p=subprocess.run(['node','--input-type=module','-e',code],cwd=R,input=json.dumps({"node":node,"data":data}),capture_output=True,text=True,timeout=30)
    return json.loads(p.stdout) if p.returncode==0 else None
def benchmark(root):
    paths,deps=fixture(root);before=stable_snapshot(root,paths)
    assert js_run(INDEX,{"files":before})==run(INDEX,{"files":before})
    runs=[];cold_ms=[];inc_ms=[]
    for lane,k in [(3,20),(9,18),(15,25),(2,12)]:
        p=paths[lane*26+k];orig=(root/p).read_bytes()
        t=time.perf_counter_ns();builder=Builder();base=builder.build(before);baseline_ms=(time.perf_counter_ns()-t)/1e6
        assert len(base["executed"])==520 and len(base["cache_hits"])==0
        (root/p).write_bytes(make_source(language(p),99999999,deps[p]).encode())
        t=time.perf_counter_ns();after=stable_snapshot(root,paths);read_ms=(time.perf_counter_ns()-t)/1e6
        t=time.perf_counter_ns();inc=builder.build(after);inc_t=(time.perf_counter_ns()-t)/1e6
        t=time.perf_counter_ns();fresh=Builder().build(after,True);cold_t=(time.perf_counter_ns()-t)/1e6
        expected=dependents(deps,[p])
        assert set(inc["executed"])==expected and len(inc["cache_hits"])+len(expected)==520
        assert inc["output_sha256"]==fresh["output_sha256"] and inc["output_manifest"]==fresh["output_manifest"]
        assert len(fresh["executed"])==520
        actual_js=js_run(BUILD,{"before":before,"after":after})
        expected_py=run(BUILD,{"before":before,"after":after})
        assert actual_js==expected_py and actual_js["parity"] and actual_js["incremental"]["output_sha256"]==inc["output_sha256"]
        # Verify no-change and exact active manifest.
        same=builder.build(after);assert not same["executed"] and len(same["cache_hits"])==520
        assert same["output_sha256"]==inc["output_sha256"]
        runs.append({"changed_file":p,"actual_file_count":len(paths),"baseline_ms":baseline_ms,"snapshot_read_ms":read_ms,"incremental_ms":inc_t,"fresh_full_ms":cold_t,"executed_nodes":len(inc["executed"]),"cache_hits":len(inc["cache_hits"]),"executed_paths":inc["executed"],"cold_executed_nodes":len(fresh["executed"]),"incremental_sha256":inc["output_sha256"],"fresh_sha256":fresh["output_sha256"],"no_change_cache_hits":len(same["cache_hits"]),"python_js_full_result_sha256":expected_py["result_sha256"],"python_js_parity":True,"output_manifest":inc["output_manifest"]})
        cold_ms.append(cold_t);inc_ms.append(inc_t);(root/p).write_bytes(orig)
    return {"status":"PASS","scope":"actual restricted numeric source graph artifact construction; not general native compilation","source_files":len(paths),"languages":{l:sum(language(p)==l for p in paths) for l in LANGS.values()},"repeats":len(runs),"python_js_520_case_parity":len(runs)+1,"median_cold_ms":statistics.median(cold_ms),"median_incremental_ms":statistics.median(inc_ms),"runs":runs,"runtime_llm_calls":0,"external_actions":0}
def f(p,b=1,deps=None):return {"path":p,"source":make_source(language(p),b,deps or [])}
class Negative(unittest.TestCase):
 def test_hold(self):
    for bad in [
      [{"path":"x.py","source":"import os\n"}],
      [{"path":"x.py","source":f("x.py")["source"]+"import os\n"}],
      [f("x.py",deps=["no.js"])],
      [f("x.py",deps=["y.js"]),f("y.js",deps=["x.py"])],
      [{"path":"x.md","source":"hello"}]]:
        self.assertEqual(index(bad)["status"],"HOLD");self.assertEqual(Builder().build(bad)["status"],"HOLD");self.assertEqual(js_run(INDEX,{"files":bad}),run(INDEX,{"files":bad}))
 def test_bad_path(self):
    for bad in [[f("x.py"),f("X.py")],[{"path":"../x.py","source":"x"}],[{"path":"C:/x.py","source":"x"}]]:
        with self.assertRaises(ValueError):index(bad)
        self.assertIsNone(js_run(INDEX,{"files":bad}))
 def test_delete_rename_edge(self):
    a=[f("x.py"),f("y.js",deps=["x.py"]),f("z.rs",deps=["y.js"]),f("unused.cpp")]
    b=Builder();b.build(a)
    active=a[:-1];got=b.build(active);self.assertEqual(got["executed"],[]);self.assertNotIn("unused.cpp",[x["path"] for x in got["output_manifest"]])
    self.assertEqual(got["output_sha256"],Builder().build(active)["output_sha256"])
    invalid=[a[1],a[2]];self.assertEqual(b.build(invalid)["status"],"HOLD")
    renamed=[f("new.py"),f("y.js",deps=["new.py"]),a[2]]
    got=b.build(renamed);self.assertEqual(set(got["executed"]),{"new.py","y.js","z.rs"});self.assertEqual(got["output_sha256"],Builder().build(renamed)["output_sha256"])
    edge=[f("new.py"),f("y.js"),a[2]];got=b.build(edge);self.assertEqual(set(got["executed"]),{"y.js","z.rs"});self.assertEqual(got["output_sha256"],Builder().build(edge)["output_sha256"])
 def test_corrupt(self):
    b=Builder();a=[f("x.py"),f("y.js",deps=["x.py"])];b.build(a);b._cache["x.py"]=b._cache["x.py"]._replace(artifact_bytes=b"corrupt")
    r=b.build(a);self.assertIn("x.py",r["executed"]);self.assertEqual(r["output_sha256"],Builder().build(a)["output_sha256"])
 def test_snapshot_changes(self):
    with tempfile.TemporaryDirectory(prefix="nol-dag-snapshot-") as t:
        p=pathlib.Path(t);(p/"x.py").write_bytes(make_source("python",1,[]).encode())
        snap=stable_snapshot(p,["x.py"])
        from repo_dag_host import snapshot
        def mutated(root,paths):
            actual=snapshot(root,paths)
            (p/"x.py").write_bytes(make_source("python",2,[]).encode())
            return actual
        with patch("repo_dag_host.snapshot",side_effect=mutated):
            with self.assertRaises(ValueError):stable_snapshot(p,["x.py"])
 def test_node_contract(self):
    a=[f("x.py"),f("y.js",deps=["x.py"])];b=[f("x.py",2),a[1]]
    r=run(BUILD,{"before":a,"after":b});self.assertTrue(r["parity"]);self.assertEqual(len(r["incremental"]["executed"]),2);self.assertEqual(js_run(BUILD,{"before":a,"after":b}),r)
    r=run(INDEX,{"files":a});self.assertTrue(r["graph_complete"]);self.assertEqual(r["result_sha256"],sha({k:v for k,v in r.items() if k!="result_sha256"}))
if __name__=="__main__":
    suite=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Negative));assert suite.wasSuccessful()
    with tempfile.TemporaryDirectory(prefix="nol-dag-fixture-") as t:
        result=benchmark(pathlib.Path(t))
    result["negative_test_groups"]=suite.testsRun
    target=R/'docs/benchmarks/t13-dag'
    target.mkdir(parents=True,exist_ok=True)
    (target/'raw-receipts.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in result.items() if k!="runs"}))
    for r in result["runs"]:print(json.dumps({k:v for k,v in r.items() if k!="output_manifest"}))
