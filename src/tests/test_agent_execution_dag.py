import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import agent_execution_dag as dag
import agent_catalog_refresh as refresh

NOW=1000000
H="a"*64
def snapshot(provider,ids,group,remaining=5000):
    return {"provider":provider,"source":refresh.SOURCES[provider],"observed_at":NOW,
            "binary_version":"1.0","binary_sha256":H,"source_sha256":H,
            "catalog_complete":True,"source_verified":True,"authenticated":True,
            "overage_disabled":True,
            "models":[{"id":i,"route_id":i,"efforts":[],"default_effort":None,"listed":True,
                       "route_verified":True,"quota_group_ids":[group]} for i in ids],
            "quotas":[{"group_id":group,"observed_at":NOW,"remaining_bp":remaining,
                       "evidence_sha256":H,"verified":True}]}
def task(k,deps=(),caps=("code",)):
    return {"id":k,"source_sha256":dag.sha(k),"deps":list(deps),"capabilities":list(caps),
            "allowed_providers":["antigravity","codex"],"max_attempts":2}
def sample():
    catalog=refresh.run(refresh.NODE,{"as_of":NOW,"prior":[],"current":[
        snapshot("antigravity",["synthetic-a","synthetic-b"],"shared-gemini"),
        snapshot("codex",["synthetic-c"],"shared-codex")]})
    availability=[{"provider":p,"model_id":m,"capabilities":["code"],"max_parallel":1,
                   "observed_at":NOW,"verified":True,"evidence_sha256":H}
                  for p,m in [("antigravity","synthetic-a"),("antigravity","synthetic-b"),("codex","synthetic-c")]]
    return {"as_of":NOW,"catalog":catalog,"availability":availability,
            "capacity":[{"provider":p,"group_id":g,"concurrency_limit":n,"quota_evidence_sha256":H}
                        for p,g,n in [("antigravity","shared-gemini",2),("codex","shared-codex",1)]],
            "tasks":[task("a"),task("b"),task("c",("a","b"))],"receipts":[]}
def receipt(job,status,artifact=None,verified=True,safe=False,evidence=H):
    r={k:job[k] for k in ("task_id","source_sha256","attempt","provider","model_id","dependency_artifacts")}
    r.update(status=status,observed_at=NOW,artifact_sha256=artifact,verified=verified,
             verification_sha256=evidence,no_turn_verified=safe,zero_spend_verified=safe,
             no_external_effects_verified=safe)
    return {**r,"receipt_sha256":dag.sha(r)}
def states(out):return {r["id"]:r["state"] for r in out["tasks"]}
def plan(d):return dag.run(dag.NODE,d)
# Fixed local process: no model, file, secret, command supplied by manifest, or network.
SCRIPT="import time,sys,json,hashlib;t=time.perf_counter_ns();time.sleep(.3);v=hashlib.sha256(('artifact:'+sys.argv[1]).encode()).hexdigest();print(json.dumps({'id':sys.argv[1],'start_ns':t,'end_ns':time.perf_counter_ns(),'artifact_sha256':v}))"
def actual(job):
    t=time.perf_counter()
    p=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","-c",SCRIPT,job["task_id"]],
                     capture_output=True,encoding="utf-8",timeout=5,check=True)
    o=json.loads(p.stdout)
    assert o["artifact_sha256"]==hashlib.sha256(("artifact:"+job["task_id"]).encode()).hexdigest()
    return o,receipt(job,"completed",o["artifact_sha256"],evidence=dag.sha(o)),round((time.perf_counter()-t)*1000,3)
class DAGTest(unittest.TestCase):
    def test_real_parallel_then_serial(self):
        d=sample()
        first=plan(d)
        self.assertEqual(first,plan(copy.deepcopy(d)))
        self.assertEqual([x["task_id"] for x in first["ready_batch"]],["a","b"])
        self.assertEqual(states(first),{"a":"READY","b":"READY","c":"WAIT_DEPENDENCY"})
        t=time.perf_counter()
        with ThreadPoolExecutor(max_workers=2) as e:
            x,y=list(e.map(actual,first["ready_batch"]))
        wall=round((time.perf_counter()-t)*1000,3)
        overlap=min(x[0]["end_ns"],y[0]["end_ns"])-max(x[0]["start_ns"],y[0]["start_ns"])
        self.assertGreater(overlap,0)
        d["receipts"]=[x[1],y[1]]
        second=plan(d)
        self.assertEqual([j["task_id"] for j in second["ready_batch"]],["c"])
        z=actual(second["ready_batch"][0])
        self.assertGreaterEqual(z[0]["start_ns"],max(x[0]["end_ns"],y[0]["end_ns"]))
        d["receipts"].append(z[1])
        third=plan(d)
        self.assertEqual(states(third),{"a":"COMPLETED","b":"COMPLETED","c":"COMPLETED"})
        self.assertFalse(third["ready_batch"])
        self.assertEqual(third["extra_llm_calls"],0)
        print(json.dumps({"parallel_actual_wall_ms":wall,"actual_overlap_ms":overlap/1e6,
                          "children":[x[0],y[0],z[0]],"individual_wall_ms":[x[2],y[2],z[2]],
                          "first":first,"second":second,"third":third},sort_keys=True))
    def test_shared_capacity_and_duplicate(self):
        d=sample();d["capacity"][0]["concurrency_limit"]=1;d["capacity"][1]["concurrency_limit"]=0
        first=plan(d);self.assertEqual(len(first["ready_batch"]),1)
        job=first["ready_batch"][0]
        self.assertEqual(states(first)["b"],"HOLD")
        d["receipts"]=[receipt(job,"running")]
        next_=plan(d)
        self.assertEqual(states(next_)["a"],"RUNNING")
        self.assertFalse(next_["ready_batch"])
        d["receipts"]=[receipt(job,"unknown")]
        self.assertFalse(plan(d)["ready_batch"])
    def test_failure_and_handover(self):
        d=sample()
        jobs=plan(d)["ready_batch"]
        # Verified pre-turn/no spend/no external effect enables a different provider.
        d["receipts"]=[receipt(jobs[0],"failed",safe=True)]
        r=plan(d)
        new=next(j for j in r["ready_batch"] if j["task_id"]=="a")
        self.assertNotEqual(new["provider"],jobs[0]["provider"])
        self.assertEqual(new["attempt"],2)
        self.assertEqual(states(r)["c"],"WAIT_DEPENDENCY")
        d["receipts"]=[receipt(jobs[0],"failed",safe=False)]
        r=plan(d);self.assertEqual(states(r)["a"],"FAILED");self.assertEqual(states(r)["c"],"BLOCKED")
        d["receipts"]=[receipt(jobs[0],"completed","b"*64,verified=False)]
        r=plan(d);self.assertEqual(states(r)["a"],"HOLD");self.assertEqual(states(r)["c"],"WAIT_DEPENDENCY")
    def test_cycle_dangling_and_stale(self):
        d=sample();d["tasks"][0]["deps"]=["c"]
        self.assertEqual(plan(d)["status"],"HOLD")
        d=sample();d["tasks"][0]["deps"]=["absent"]
        self.assertEqual(plan(d)["status"],"HOLD")
        d=sample();d["as_of"]+=300001
        self.assertFalse(plan(d)["ready_batch"])
        d=sample();d["capacity"][0]["quota_evidence_sha256"]="b"*64;d["capacity"][1]["concurrency_limit"]=0
        self.assertFalse(plan(d)["ready_batch"])
    def test_quota_unverified_and_capability(self):
        d=sample();d["tasks"][0]["capabilities"]=["unknown-cap"]
        self.assertEqual(states(plan(d))["a"],"HOLD")
        d=sample();d["capacity"]=[]
        self.assertFalse(plan(d)["ready_batch"])
        d=sample();d["availability"][0]["verified"]=False;d["availability"][1]["verified"]=False
        d["capacity"][1]["concurrency_limit"]=0
        self.assertFalse(plan(d)["ready_batch"])
        d=sample();d["catalog"]["result_sha256"]="0"*64
        with self.assertRaises(ValueError):plan(d)
    def test_receipt_artifact_dependency_tamper(self):
        d=sample()
        jobs=plan(d)["ready_batch"]
        d["receipts"]=[receipt(jobs[0],"completed","b"*64),receipt(jobs[1],"completed","c"*64)]
        dep=plan(d)["ready_batch"][0]
        bad=copy.deepcopy(dep);bad["dependency_artifacts"]["a"]="0"*64
        d["receipts"].append(receipt(bad,"completed","d"*64))
        self.assertEqual(states(plan(d))["c"],"BLOCKED")
        d["receipts"][0]["artifact_sha256"]="0"*64
        with self.assertRaises(ValueError):plan(d)
    def test_cli_numeric_normalization(self):
        d=sample(); f=json.loads(json.dumps(d),parse_int=float,parse_float=float)
        self.assertEqual(plan(d),plan(f))
        f["as_of"]=NOW+0.5
        with self.assertRaises(ValueError):plan(f)
        f=json.loads(json.dumps(d),parse_int=float);f["tasks"][0]["max_attempts"]=True
        with self.assertRaises(ValueError):plan(f)
    def test_no_duplicate_task_or_receipt(self):
        d=sample();d["tasks"].append(d["tasks"][0])
        with self.assertRaises(ValueError):plan(d)
        d=sample();job=plan(d)["ready_batch"][0];r=receipt(job,"assigned")
        d["receipts"]=[r,r]
        with self.assertRaises(ValueError):plan(d)
if __name__=="__main__":unittest.main()
