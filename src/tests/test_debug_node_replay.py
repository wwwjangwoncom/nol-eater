import copy,json,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src/cli'))
import debug_node_replay as m
def load():return json.loads((ROOT/'fixtures/debug_node_replay/real-python.json').read_text())
class Replay(unittest.TestCase):
    def parity(self,v,status="VERIFIED_PATCH",reason=None):
        outs=[]
        for cmd in ([sys.executable,"-B","nol.py"],["node","nol.mjs"]):
            p=subprocess.run(cmd+["run",m.NODE,"--input",json.dumps(v,ensure_ascii=True,separators=(",",":"))],cwd=ROOT,capture_output=True,text=True,encoding="utf-8",timeout=15)
            z=json.loads(p.stdout)
            if status=="reject":self.assertNotEqual(p.returncode,0);self.assertEqual(z["error"]["code"],"SCHEMA");continue
            self.assertEqual(p.returncode,0,(z,p.stderr));self.assertEqual(z["extra_llm_calls"],0);self.assertEqual(z["result"]["value"]["status"],status)
            if reason:self.assertIn(reason,z["result"]["value"]["reasons"])
            outs.append(z)
        if outs:self.assertEqual(outs[0]["result"],outs[1]["result"]);self.assertEqual(outs[0]["result_sha256"],outs[1]["result_sha256"]);return outs[0]["result"]["value"]
    def test_actual(self):
        v=load();a=self.parity(v);self.assertEqual(len(a["trace"]),8);self.assertTrue(a["breakpoint_reached"]);self.assertTrue(a["patch_verified"])
        v["patch"]=None;self.parity(v,"REPRODUCED")
        v=load();v["breakpoint"]="post_replay_2";self.assertTrue(self.parity(v)["breakpoint_reached"])
    def test_binding_and_ambiguity(self):
        for mutate,reason in [
            (lambda v:v["snapshot"].update(input_sha256="0"*64),"snapshot_hash_mismatch"),
            (lambda v:v["snapshot"].update(env_sha256="0"*64),"snapshot_hash_mismatch"),
            (lambda v:v["oracle"].update(verified=False),"oracle_unverified_or_hash_mismatch"),
            (lambda v:v["pre_replays"][0].update(source_sha256="0"*64),"replay_binding_or_outcome_mismatch"),
            (lambda v:v["pre_replays"][1].update(outcome={"kind":"error","code":"SCHEMA"}),"replay_binding_or_outcome_mismatch"),
            (lambda v:v["pre_replays"].pop(),"missing_pre_replay"),
            (lambda v:v["patch"].update(changed_node_ids=["notion.poll_diff.v1","radar.metrics_diff.v1"]),"patch_scope_unverified_or_not_single_node"),
            (lambda v:v["patch"].update(scope_verified=False),"patch_scope_unverified_or_not_single_node"),
            (lambda v:v["patch"]["post_replays"][1].update(node_id="radar.metrics_diff.v1"),"replay_binding_or_outcome_mismatch"),
            (lambda v:v["patch"]["post_replays"].pop(),"missing_post_replay"),
            (lambda v:v["patch"]["post_replays"][0].update(extra_llm_calls=1),"replay_binding_or_outcome_mismatch")]:
            v=load();mutate(v);self.parity(v,"HOLD",reason)
        v=load();v["oracle"]["expected"]=v["snapshot"]["recorded_outcome"];v["oracle"]["expected_sha256"]=m.sha(v["oracle"]["expected"]);self.parity(v,"HOLD","recorded_outcome_matches_oracle")
    def test_schema(self):
        v=load();v["snapshot"]["input"]={"constructor":"x"};self.parity(v,"reject")
        v=load();v["snapshot"]["input"]={"float":1.5};self.parity(v,"reject")
        v=load();v["breakpoint"]="invented";self.parity(v,"reject")
    def test_notion_exact_kst_and_neighbor(self):
        original=load()["snapshot"]["input"]
        for cmd in ([sys.executable,"-B","nol.py"],["node","nol.mjs"]):
            def call(v,node="notion.poll_diff.v1"):
                p=subprocess.run(cmd+["run",node,"--input",json.dumps(v)],cwd=ROOT,capture_output=True,text=True,encoding="utf-8",timeout=10)
                return p.returncode,json.loads(p.stdout)
            for t in ("2026-12-28T01:00:00+08:60","2026-12-28T01:00:00+09:01","2026-12-28T01:00:00Z"):
                v=copy.deepcopy(original);v["now_kst"]=t;code,z=call(v);self.assertNotEqual(code,0);self.assertEqual(z["error"]["code"],"SCHEMA")
            for t,supp in [("2026-12-28T00:00:00+09:00",True),("2026-12-28T04:59:59.999999+09:00",True),("2026-12-28T05:00:00+09:00",False)]:
                v=copy.deepcopy(original);v["now_kst"]=t;code,z=call(v);self.assertEqual(code,0);self.assertEqual(z["result"]["value"]["rest_suppressed"],supp)
            v=json.loads((ROOT/"fixtures/automation_priority/radar.json").read_text());code,z=call(v,"radar.metrics_diff.v1");self.assertEqual(code,0)
if __name__=="__main__":unittest.main()