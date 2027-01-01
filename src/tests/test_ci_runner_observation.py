import copy
import json
import subprocess
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import ci_runner_observation as obs

H="a"*40
def step(n,name,status="completed",conclusion="success"):
    return {"number":n,"name":name,"status":status,"conclusion":conclusion}
def sample(job=("completed","success"),steps=None,run=("completed","success"),labels=("ubuntu-latest",)):
    steps=[step(1,"setup"),step(2,"pytest")] if steps is None else steps
    j={"id":20,"run_id":10,"attempt":1,"head_sha":H,"name":"test (ubuntu)","status":job[0],"conclusion":job[1],
       "labels":list(labels),"steps":steps}
    return {"repository":"acme/repo.x","as_of":1000,
            "runs":[{"id":10,"attempt":1,"head_sha":H,"workflow":"CI","status":run[0],"conclusion":run[1],"jobs":[j]}],
            "bindings":[{"test_id":"t.unit","run_id":10,"attempt":1,"job_id":20,"head_sha":H,"workflow":"CI",
                         "check":"test (ubuntu)","os_label":"ubuntu-latest","step_name":"pytest"}]}
def go(d):return obs.run(obs.NODE,d)
def binding(d):return go(d)["bindings"][0]

class CiRunnerObservationTests(unittest.TestCase):
    def test_pinned_cli_receipt_is_advisory_only(self):
        data=sample()
        p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run",obs.NODE,"--input",json.dumps(data,separators=(",",":"))],capture_output=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stdout)
        out=json.loads(p.stdout)
        self.assertEqual(out["result"]["value"],go(data))
        self.assertEqual(out["extra_llm_calls"],0)
        self.assertFalse(out["result"]["value"]["release_pass"])
    def test_describe_and_node(self):
        self.assertEqual(obs.describe(obs.NODE)["id"],"ci.runner_observation.v1")
        with self.assertRaises(ValueError):obs.run("other",sample())
    def test_success_ready_for_review_only(self):
        r=go(sample());b=r["bindings"][0]
        self.assertEqual((b["status"],b["ready_for_review"],r["ready_for_review"]),("OBSERVED_STEP_SUCCESS",True,[{k:b[k] for k in ("test_id","job_id","os_label","head_sha","workflow","check","job_ref","step_ref","expected_step_name")}]))
        self.assertEqual((r["external_actions"],r["extra_llm_calls"],r["release_pass"]),(0,0,False))
        edge=next(e for e in r["edges"] if e["type"]=="observed_step_for_test");self.assertEqual(edge["to"],"test:t.unit");self.assertEqual(edge["from"],b["step_ref"]);self.assertIn({"type":"job_observed_step","from":b["job_ref"],"to":b["step_ref"]},r["edges"])
        self.assertNotEqual(r["receipts"][0]["snapshot_sha256"],r["receipts"][0]["evidence_sha256"])
        self.assertFalse(any("execution_receipt" in k or "reservation" in k for k in r))
    def test_queued_no_steps(self):
        b=binding(sample(job=("queued",None),steps=[],run=("queued",None)))
        self.assertEqual((b["run_state"],b["job_state"],b["status"],b["reason"]),("QUEUED","QUEUED","HOLD","no_steps_observed"))
    def test_completed_success_job_without_steps_not_success(self):
        b=binding(sample(steps=[]));self.assertEqual((b["status"],b["reason"]),("HOLD","no_steps_observed"))
    def test_running(self):
        b=binding(sample(job=("in_progress",None),steps=[step(1,"pytest","in_progress",None)],run=("in_progress",None)))
        self.assertEqual((b["job_state"],b["step_state"],b["reason"]),("RUNNING","RUNNING","step_running"))
    def test_job_not_success_holds_even_if_step_success(self):
        b=binding(sample(job=("in_progress",None)));self.assertEqual(b["reason"],"job_running")
        b=binding(sample(job=("completed","failure")));self.assertEqual((b["job_state"],b["reason"]),("FAIL","job_fail"))
    def test_failure_cancelled_unknown_skipped(self):
        for c,s in [("failure","FAIL"),("timed_out","FAIL"),("cancelled","CANCELLED"),("skipped","UNKNOWN"),("neutral","UNKNOWN"),(None,"UNKNOWN"),("weird","UNKNOWN")]:
            b=binding(sample(steps=[step(1,"pytest","completed",c)]))
            self.assertEqual(b["step_state"],s);self.assertEqual(b["status"],"HOLD");self.assertFalse(b["ready_for_review"])
        self.assertEqual(binding(sample(steps=[step(1,"pytest","strange",None)]))["step_state"],"UNKNOWN")
    def test_run_state_kept_separate(self):
        b=binding(sample(run=("in_progress",None)));self.assertEqual((b["run_state"],b["job_state"],b["status"]),("RUNNING","SUCCESS","OBSERVED_STEP_SUCCESS"))
    def test_step_name_exact_no_inference(self):
        b=binding(sample(steps=[step(1,"Pytest")]));self.assertEqual(b["reason"],"step_not_found")
        d=sample();d["bindings"][0]["step_name"]="pytest "
        with self.assertRaises(ValueError):go(d)
    def test_unknown_or_ambiguous_os_holds(self):
        for labels in [("self-hosted",),("ubuntu-latest","windows-latest"),()]:
            d=sample(labels=labels);b=binding(d);self.assertEqual(b["reason"],"os_label_unknown_or_ambiguous")
            self.assertIsNone(go(d)["resource_refs"][0]["os_label"])
        d=sample(labels=("self-hosted","windows-2022"));d["bindings"][0]["os_label"]="windows-2022"
        self.assertEqual(go(d)["resource_refs"][0]["os_label"],"windows-2022")
    def test_mismatches_rejected(self):
        def mut(f):
            d=sample();f(d);return d
        cases=[lambda d:d["bindings"][0].update(head_sha="b"*40),lambda d:d["bindings"][0].update(workflow="Other"),
               lambda d:d["bindings"][0].update(check="other"),lambda d:d["bindings"][0].update(os_label="windows-latest"),
               lambda d:d["bindings"][0].update(run_id=11),lambda d:d["bindings"][0].update(attempt=2),
               lambda d:d["bindings"][0].update(job_id=21),lambda d:d["bindings"][0].update(os_label="linux"),
               lambda d:d["runs"][0]["jobs"][0].update(run_id=11),lambda d:d["runs"][0]["jobs"][0].update(attempt=2),
               lambda d:d["runs"][0]["jobs"][0].update(head_sha="b"*40)]
        for f in cases:
            with self.assertRaises(ValueError):go(mut(f))
    def test_exact_keys_and_types(self):
        for f in [lambda d:d.update(extra=1),lambda d:d.pop("bindings"),lambda d:d.update(repository="../x"),lambda d:d.update(repository="a/.."),
                  lambda d:d.update(as_of=1.5),lambda d:d.update(as_of=True),lambda d:d.update(as_of="1"),
                  lambda d:d["runs"][0].update(x=1),lambda d:d["runs"][0]["jobs"][0]["steps"][0].update(x=1),
                  lambda d:d["runs"][0].update(head_sha="A"*40),lambda d:d["runs"][0].update(jobs=[{}]*65),
                  lambda d:d["bindings"][0].update(test_id="bad id")]:
            d=sample();f(d)
            with self.assertRaises(ValueError):go(d)
    def test_duplicates_rejected(self):
        def dup_run(d):d["runs"].append(copy.deepcopy(d["runs"][0]))
        def dup_job(d):
            r=copy.deepcopy(d["runs"][0]);r["id"]=11;r["jobs"][0].update(run_id=11);d["runs"].append(r)
        def dup_check(d):
            j=copy.deepcopy(d["runs"][0]["jobs"][0]);j["id"]=21;d["runs"][0]["jobs"].append(j)
        def dup_step_no(d):d["runs"][0]["jobs"][0]["steps"].append(step(1,"other"))
        def dup_step_name(d):d["runs"][0]["jobs"][0]["steps"].append(step(9,"pytest"))
        def dup_binding(d):d["bindings"].append(copy.deepcopy(d["bindings"][0]))
        def dup_label(d):d["runs"][0]["jobs"][0]["labels"].append("ubuntu-latest")
        for f in (dup_run,dup_job,dup_check,dup_step_no,dup_step_name,dup_binding,dup_label):
            d=sample();f(d)
            with self.assertRaises(ValueError):go(d)
    def test_ref_stable_across_state_and_time(self):
        a=go(sample());b=go(sample(job=("in_progress",None),steps=[],run=("queued",None)))
        c=sample();c["as_of"]=999999;c=go(c)
        self.assertEqual(a["resource_refs"],b["resource_refs"]);self.assertEqual(a["resource_refs"],c["resource_refs"])
        self.assertNotEqual(a["receipts"][0]["snapshot_sha256"],b["receipts"][0]["snapshot_sha256"])
        self.assertNotEqual(a["receipts"][0]["evidence_sha256"],c["receipts"][0]["evidence_sha256"])
    def test_ref_depends_on_identity(self):
        d=sample();d["runs"][0]["workflow"]="Other";d["bindings"][0]["workflow"]="Other"
        self.assertNotEqual(go(d)["resource_refs"][0]["ref"],go(sample())["resource_refs"][0]["ref"])
    def test_permutation_invariance(self):
        d=sample();r0=d["runs"][0];j0=r0["jobs"][0]
        j1=copy.deepcopy(j0);j1.update(id=21,name="test (windows)",labels=["windows-2022"])
        j1["steps"]=[step(1,"pytest"),step(2,"setup")]
        r0["jobs"].append(j1)
        d["bindings"].append({"test_id":"t.win","run_id":10,"attempt":1,"job_id":21,"head_sha":H,"workflow":"CI",
                              "check":"test (windows)","os_label":"windows-2022","step_name":"pytest"})
        base=go(d);rnd=random.Random(1)
        for _ in range(10):
            e=copy.deepcopy(d);rnd.shuffle(e["bindings"]);rnd.shuffle(e["runs"][0]["jobs"])
            for j in e["runs"][0]["jobs"]:rnd.shuffle(j["steps"]);rnd.shuffle(j["labels"])
            self.assertEqual(go(e),base)
        self.assertEqual([x["test_id"] for x in base["ready_for_review"]],["t.unit","t.win"])
    def test_same_test_id_connects_multiple_runners(self):
        d=sample();j=copy.deepcopy(d['runs'][0]['jobs'][0]);j.update(id=21,name='test (windows)',labels=['windows-2022']);d['runs'][0]['jobs'].append(j)
        b=copy.deepcopy(d['bindings'][0]);b.update(job_id=21,check='test (windows)',os_label='windows-2022');d['bindings'].append(b)
        r=go(d);self.assertEqual(len(r['ready_for_review']),2);self.assertEqual({x['test_id'] for x in r['ready_for_review']},{'t.unit'});self.assertEqual(len({x['job_ref'] for x in r['ready_for_review']}),2)
        e=copy.deepcopy(d);e['bindings'].reverse();self.assertEqual(go(e),r)
    def test_host_invalid_plan_rejected_before_network(self):
        sys.path.insert(0,str(ROOT/'tools'));import ci_runner_observe as host
        valid={'repository':'acme/repo','runs':[{'id':10,'attempt':1,'head_sha':H,'workflow':'CI','bindings':[{'test_id':'ide_e2e_hosted','job_id':20,'check':'test (ubuntu)','os_label':'ubuntu-latest','step_name':'pytest'}]}]}
        variants=[{'repository':'../..','runs':valid['runs']},copy.deepcopy(valid),copy.deepcopy(valid)]
        variants[1]['runs'][0]['bindings'][0]['test_id']='bogus_case'
        variants[2]['runs'][0]['bindings']*=2
        with patch.object(host,'get') as network:
            for d in variants:
                with self.assertRaises(ValueError):host.observe(d)
            network.assert_not_called()
    def test_does_not_mutate_input(self):
        d=sample();c=copy.deepcopy(d);go(d);self.assertEqual(d,c)

if __name__=="__main__":unittest.main()
