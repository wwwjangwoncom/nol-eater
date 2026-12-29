"""V3.2 registered adapter parity and no authority claims."""
import json, pathlib, sys, tempfile, unittest, copy, subprocess
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/cli'));sys.path.insert(0,str(ROOT/'tools'));sys.path.insert(0,str(ROOT/'tests'));sys.path.insert(0,str(ROOT))
import patec_v32_recovery as workflow
import patec_v32_stage_nodes as stage
from test_patec_v31_recovery import fixture

PIN="f3e34a1bacd437f1afac8fc1eab38392d518832cb452a5cad87adaa2ed98083e"
class Stage32(unittest.TestCase):
    def setUp(self):
        self.rows,self.gold,_=fixture(8800)
        self.registry={"version":workflow.VERSION,"source_sha256":workflow.source_pin(),"policies":{}}
    def test_real_plan_matches_workflow(self):
        data={"records":self.rows,"registry":self.registry}
        self.assertEqual(stage.run(stage.IDS[0],data),workflow.plan(self.rows,self.registry))
        self.assertEqual(stage.run(stage.IDS[0],{**data,"registry":None}),workflow.plan(self.rows,None))
    def test_preview_matches_relock_without_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'reg.json'
            plan=workflow.plan(self.rows,self.registry)
            result=workflow.relock(self.rows,plan["approval_sha256"],p)
            registry=workflow.registry_read(p);raw=p.read_bytes()
            with patch("os.replace",side_effect=AssertionError("pure writes forbidden")),patch("os.mkdir",side_effect=AssertionError("pure mkdir forbidden")):
                preview=stage.run(stage.IDS[1],{"records":self.rows,"registry":registry})
            self.assertEqual(p.read_bytes(),raw)
            self.assertEqual(preview["rows"],result["rows"]);self.assertEqual(preview["remaining_holds"],120)
            self.assertEqual(preview["reexecuted"],60);self.assertEqual(preview["status"],"PURE_POLICY_PREVIEW")
            self.assertFalse(preview["registry_persisted"]);self.assertFalse(preview["approval_authority"])
    def test_tamper_pins_and_policy(self):
        bad={**self.registry,"source_sha256":"0"*64}
        self.assertRaises(ValueError,stage.run,stage.IDS[0],{"records":self.rows,"registry":bad})
        bad={**self.registry,"policies":{"0"*64:{"task":"lead","kind":"newline_pairs"}}}
        self.assertRaises(ValueError,stage.run,stage.IDS[1],{"records":self.rows,"registry":bad})
        original=pathlib.Path.read_bytes
        def changed(self):
            return b"bad" if self.name=="patec_v32_recovery.py" else original(self)
        with patch.object(pathlib.Path,"read_bytes",changed):
            self.assertRaises(ValueError,stage.run,stage.IDS[0],{"records":self.rows,"registry":None})
    def test_actual_nol_registry_dispatch_with_pin(self):
        # Same production registry + dispatch code; inject only proposed pin in
        # this process until root merges shared nol.py. No on-disk source changes.
        import nol
        with patch.dict(nol.AUTOMATION_PINS,{"patec_v32_stage_nodes.py":PIN}):
            for node in stage.IDS:
                desc=nol.main(["inspect",node]);self.assertEqual(desc["source_sha256"],PIN)
                input_data={"records":self.rows[:12],"registry":self.registry}
                out=nol.main(["run",node,"--input",json.dumps(input_data)])
                self.assertEqual(out["extra_llm_calls"],0)
                self.assertEqual(out["result"]["value"],stage.run(node,input_data))
if __name__=="__main__":unittest.main()

