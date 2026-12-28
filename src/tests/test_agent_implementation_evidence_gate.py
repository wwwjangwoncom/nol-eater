import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"src/cli"),str(ROOT/"src/tests")]
import agent_execution_dag as dag
import test_agent_execution_dag as dt
import agent_implementation_evidence_gate as gate

H="a"*64
P="b"*64
Q="c"*64
NOW=dt.NOW
def seal(v):return {**v,"receipt_sha256":dag.sha(v)}
def reseal(v):return seal({k:x for k,x in v.items() if k!="receipt_sha256"})

def sample():
    d=dt.sample()
    p=dag.run(dag.NODE,d)
    job=p["ready_batch"][0]
    assignment={k:job[k] for k in ("task_id","provider","model_id","source_sha256","dispatch_key")}
    assignment.update(task_kind="coding",intent="implementation",allowed_paths=["src/cli/example.py"],
                      authorized=True,assigned_at=NOW,reservation_groups=[{"group_id":"shared-gemini","quota_evidence_sha256":H}],
                      reservation_sha256=Q)
    provider={k:assignment[k] for k in ("task_id","provider","model_id","intent","source_sha256","dispatch_key")}
    provider.update(status="SUCCESS",completed=True,verified=True,output_sha256=H,emitted_patch_sha256=P,
                    overage_disabled=True,observed_at=NOW)
    changes=[{"path":"src/cli/example.py","before_sha256":H,"after_sha256":Q}]
    applied={"diff_sha256":P,"model_patch_sha256":P,"changes":changes,"applied":True,"verified":True}
    independent={"status":"PASS","verified":True,"independent":True,"reviewer":"local-independent-verifier",
                 "observed_at":NOW+1,"tested_diff_sha256":P,"tested_changes_sha256":dag.sha(changes),
                 "tests_passed":4,"tests_failed":0}
    return {"as_of":NOW+1,"catalog":d["catalog"],"dag":p,"assignment":assignment,
            "provider_receipt":seal(provider),"applied_patch":seal(applied),"independent_test":seal(independent)}

def run(x):return gate.run(gate.NODE,x)
class EvidenceGateTests(unittest.TestCase):
    def assertHold(self,x):
        r=run(x)
        self.assertFalse(r["verified_cli_implementation"])
        self.assertEqual(r["extra_llm_calls"],0)
        self.assertEqual(r["external_actions"],0)
        self.assertNotEqual(r.get("status"),"CLI_IMPLEMENTATION_VERIFIED")
    def test_exact_valid_and_float_cli(self):
        d=sample();r=run(d)
        self.assertTrue(r["verified_cli_implementation"],r)
        self.assertEqual(r,run(copy.deepcopy(d)))
        self.assertEqual(r,run(json.loads(json.dumps(d),parse_int=float)))
        self.assertEqual(r["extra_llm_calls"],0)
        print("valid_semantic_receipt="+json.dumps(r,sort_keys=True))
    def test_manual_review_and_missing(self):
        for who in ("root-manual","review","analysis","missing"):
            d=sample()
            if who=="root-manual":d["assignment"]["provider"]=who;d["assignment"]["model_id"]=None
            elif who=="review":d["assignment"]["intent"]="review";d["provider_receipt"]["intent"]="review";d["provider_receipt"]=reseal(d["provider_receipt"])
            elif who=="analysis":d["assignment"]["task_kind"]="analysis"
            else:d["provider_receipt"]=None
            with self.subTest(who=who):self.assertHold(d)
    def test_provider_mismatch_and_no_code(self):
        for field,bad in (("model_id","other"),("provider","codex"),("intent","review"),("completed",False),
                          ("status","FAILED"),("verified",False),("output_sha256",None),("overage_disabled",False),
                          ("source_sha256",Q),("dispatch_key",Q),("observed_at",NOW+1)):
            d=sample();d["provider_receipt"][field]=bad;d["provider_receipt"]=reseal(d["provider_receipt"])
            with self.subTest(field=field):self.assertHold(d)
    def test_applied_path_diff_tamper(self):
        for field,bad in (("diff_sha256",Q),("model_patch_sha256",Q),("applied",False),("verified",False),("changes",[]),
                          ("changes",[{"path":"../escape","before_sha256":H,"after_sha256":Q}]),
                          ("changes",[{"path":"src/cli/CON.py","before_sha256":H,"after_sha256":Q}]),
                          ("changes",[{"path":"src/cli/other.py","before_sha256":H,"after_sha256":Q}]),
                          ("changes",[{"path":"src/cli/example.py","before_sha256":H,"after_sha256":H}])):
            d=sample();d["applied_patch"][field]=bad;d["applied_patch"]=reseal(d["applied_patch"])
            with self.subTest(field=field,bad=bad):self.assertHold(d)
        d=sample();d["applied_patch"]["diff_sha256"]=Q;self.assertHold(d)
    def test_independent_coverage(self):
        for field,bad in (("verified",False),("independent",False),("status","FAIL"),("tests_passed",0),("tests_failed",1),
                          ("tested_diff_sha256",Q),("tested_changes_sha256",Q),("observed_at",NOW-1),("reviewer","antigravity")):
            d=sample();d["independent_test"][field]=bad;d["independent_test"]=reseal(d["independent_test"])
            with self.subTest(field=field):self.assertHold(d)
    def test_catalog_dag_quota_scope(self):
        for field,bad in (("authorized",False),("dispatch_key",Q),("reservation_groups",[]),
                          ("reservation_groups",[{"group_id":"shared-gemini","quota_evidence_sha256":Q}]),
                          ("assigned_at",NOW+1),("source_sha256",Q)):
            d=sample();d["assignment"][field]=bad
            with self.subTest(field=field):self.assertHold(d)
        d=sample();d["catalog"]["result_sha256"]=Q;self.assertHold(d)
        d=sample();d["dag"]["result_sha256"]=Q;self.assertHold(d)
        d=sample();d["as_of"]+=300001;self.assertHold(d)
        d=sample();d["as_of"]+=0.5;self.assertHold(d)
if __name__=="__main__":unittest.main()
