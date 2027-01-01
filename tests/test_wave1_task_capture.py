import copy, hashlib, json, pathlib, subprocess, sys, tempfile, time, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
FIX=ROOT/"fixtures/wave1_assistant_tasks.json"
HOST=ROOT/"tools/wave1_task_capture.py"
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
def sha(x):return hashlib.sha256(canon(x)).hexdigest()
def run(state,cmd,plan,ok=True):
    start=time.perf_counter_ns()
    p=subprocess.run([sys.executable,"-B",str(HOST),"--state-dir",str(state),cmd],input=canon(plan),capture_output=True,timeout=40)
    if (p.returncode==0)!=ok:raise AssertionError((p.returncode,p.stdout,p.stderr))
    return json.loads(p.stdout),round((time.perf_counter_ns()-start)/1e6,3)
class Test(unittest.TestCase):
    def test_three_independent_tasks(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);rows=[]
            for f in json.loads(FIX.read_bytes()):
                plan=f["plan"];a,ms=run(root,"capture",plan);b,rms=run(root,"reuse",plan)
                self.assertEqual(a["receipt_sha256"],b["receipt_sha256"])
                self.assertEqual(a["result_sha256"],b["result_sha256"])
                self.assertEqual(a["reference"],b["reference"])
                self.assertEqual(b["runtime_llm_calls"],0)
                bad=copy.deepcopy(plan);bad["input"]["unexpected"]="bad";run(root,"capture",bad,False)
                receipt=root/("task-"+sha(plan)+".json");good=receipt.read_bytes();r=json.loads(good)
                r["receipt"]["verified_output"]={"fake":True};r["receipt_sha256"]=sha(r["receipt"])
                receipt.write_bytes(canon(r));run(root,"reuse",plan,False);receipt.write_bytes(good)
                run(root,"reuse",plan)
                rows.append({"capture":a,"reuse":b,"capture_ms":ms,"reuse_ms":rms})
            self.assertEqual(len(json.loads((root/"tasks-ledger.json").read_bytes())),3)
            print(json.dumps({"rows":rows,"negative_cases":6,"clean_recovery":True},ensure_ascii=True))
if __name__=="__main__":unittest.main()
