import copy,json,os,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/"src/cli"))
import launch_eta_progress as eta
NODE="task.eta_progress.v1"
def s(id,dep=(),st="pending",actual=None,elapsed=None,history=(100,200,300)):
    return {"id":id,"depends_on":list(dep),"status":st,"actual_ms":actual,"elapsed_ms":elapsed,"history_ms":list(history)}
class ETA(unittest.TestCase):
    def parity(self,v,valid=True):
        j=subprocess.run(["node","--input-type=module","-e","import {run} from './src/cli/launch_eta_progress.mjs'; try{console.log(JSON.stringify(run(process.argv[1],JSON.parse(process.argv[2]))))}catch(e){process.exit(2)}",NODE,json.dumps(v)],cwd=ROOT,capture_output=True,text=True)
        cp=subprocess.run([os.environ["NOL_ETA_CPP"],NODE],input=json.dumps(v),capture_output=True,text=True,encoding="utf8") if os.environ.get("NOL_ETA_CPP") else None
        if not valid:
            with self.assertRaises(ValueError):eta.run(NODE,v)
            self.assertEqual(j.returncode,2)
            if cp is not None:self.assertEqual(cp.returncode,2)
            return
        a=eta.run(NODE,v);self.assertEqual(j.returncode,0,j.stderr);self.assertEqual(a,json.loads(j.stdout))
        if cp is not None:self.assertEqual(cp.returncode,0,cp.stderr);self.assertEqual(a,json.loads(cp.stdout))
        return a
    def test_parallel(self):
        v={"stages":[s("a",st="completed",actual=120),s("b",["a"],"running",elapsed=50),s("c",["a"],history=(300,400,500)),s("d",["b","c"])]}
        a=self.parity(v);self.assertEqual(a["remaining_estimate_ms"],600);self.assertEqual(a["progress_basis_points"],2500);self.assertEqual(a["measured_completed_stage_duration_sum_ms"],120)
        v["stages"].reverse();self.assertEqual(a,self.parity(v))
    def test_serial_and_complete(self):
        a=self.parity({"stages":[s("a"),s("b",["a"])]});self.assertEqual(a["remaining_estimate_ms"],400)
        a=self.parity({"stages":[s("a",st="completed",actual=100,history=()),s("b",["a"],"completed",actual=200)]});self.assertEqual((a["status"],a["remaining_estimate_ms"],a["progress_basis_points"]),("COMPLETE",0,10000))
    def test_hold(self):
        for st in (s("a",history=(100,200)),s("a",st="blocked"),s("a",st="running",elapsed=200),s("a",st="running",elapsed=300)):
            a=self.parity({"stages":[st,s("b")]});self.assertEqual((a["status"],a["remaining_estimate_ms"]),("HOLD",None));self.assertEqual(len(a["hold_reasons"]),1)
    def test_bounds_even(self):
        a=self.parity({"stages":[s("a",history=(100,201,202,300)),s("b",["a"],history=(2592000000,)*3)]});self.assertEqual(a["remaining_estimate_ms"],2592000202)
        a=self.parity({"stages":[s("a",history=(100.0,200.0,300.0))]});self.assertEqual(a["remaining_estimate_ms"],200)
    def test_invalid(self):
        for v in [[],[s("a",["a"])],[s("a",["b"]),s("b",["a"])],[s("a",["missing"])],[s("a"),s("a")],[s("a",["b","b"]),s("b")],[s("a",st="completed",actual=None)],[s("a",st="pending",actual=1)],[s("a",st="running",elapsed=None)],[s("a",st="running",elapsed=True)],[s("a",history=(1,2,3.5))],[s("a",history=(1,2,2592000001))],[s("a"),s("b",["a"],"completed",actual=100)],[s("a"),s("b",["a"],"running",elapsed=0)]]:
            self.parity({"stages":v},False)
if __name__=="__main__":unittest.main()
