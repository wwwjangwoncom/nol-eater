"""Synthetic fixtures only; no CLI or provider execution."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_agent_execution_dag import H, NOW, dag, plan, receipt, refresh, sample, snapshot, states, task
import agent_dispatch_lifecycle as lifecycle


def payload():
    d = sample()
    return dict(dag_input=d, event=dict(kind="initial", observed_at=NOW,
                verified=True, evidence_sha256=H),
                roles=[dict(task_id=t["id"], role="other", review_of=None) for t in d["tasks"]])


def run(data):
    return lifecycle.run(lifecycle.NODE, data)


def bind(data, kind, r):
    data["dag_input"]["receipts"] = [r]
    data["event"].update(kind=kind, task_id=r["task_id"], evidence_sha256=r["receipt_sha256"])


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.x = payload()
        self.d = self.x["dag_input"]
        self.job = plan(self.d)["ready_batch"][0]

    def single(self):
        self.d["tasks"] = self.d["tasks"][:1]
        self.x["roles"] = self.x["roles"][:1]

    def test_independent(self):
        before = copy.deepcopy(self.x)
        out = run(self.x)
        self.assertEqual(before, self.x)
        self.assertEqual(out, run(self.x))
        dag.sealed(out, "result_sha256")
        self.assertEqual(out["status"], "DISPATCH_REQUIRED")
        self.assertEqual(states(out), dict(a="READY", b="READY", c="WAIT_DEPENDENCY"))
        self.assertEqual(len(out["ready_batch"]), 2)
        self.assertFalse(out["dispatch_authorized"])
        self.assertEqual(out["external_actions"] + out["extra_llm_calls"], 0)

    def test_refresh(self):
        for kind in ("quota_reset", "job_completed", "handoff", "job_failed"):
            x = payload()
            if kind == "quota_reset":
                x["event"]["kind"] = kind
            else:
                done = kind == "job_completed"
                bind(x, kind, receipt(self.job, "completed" if done else "failed",
                                      H if done else None, safe=True))
            for stale in ("catalog", "provider", "quota"):
                a = snapshot("antigravity", ["synthetic-a", "synthetic-b"], "shared-gemini")
                b = snapshot("codex", ["synthetic-c"], "shared-codex")
                if stale == "catalog":
                    for s in (a, b):
                        s["observed_at"] = s["quotas"][0]["observed_at"] = NOW - 1
                elif stale == "provider":
                    b["observed_at"] -= 1
                else:
                    b["quotas"][0]["observed_at"] -= 1
                x["dag_input"]["catalog"] = refresh.run(refresh.NODE, dict(
                    as_of=NOW - int(stale == "catalog"), prior=[], current=[a, b]))
                out = run(x)
                self.assertEqual(out["status"], "REFRESH_REQUIRED")
                self.assertFalse(out["ready_batch"])

    def test_review(self):
        self.d["tasks"] = [task("a"), task("b", ["a"])]
        self.x["roles"] = [dict(task_id="a", role="author", review_of=None),
                           dict(task_id="b", role="reviewer", review_of="a")]
        bind(self.x, "job_completed", receipt(self.job, "completed", H))
        self.assertEqual(plan(self.d)["ready_batch"][0]["model_id"], self.job["model_id"])
        out = run(self.x)
        job = out["ready_batch"][0]
        self.assertEqual(job["model_id"], "synthetic-b")
        self.assertEqual(job["graph_sha256"], out["graph_sha256"])
        dag.sealed(job, "dispatch_key")
        self.d["availability"] = self.d["availability"][:1]
        out = run(self.x)
        self.assertFalse(out["ready_batch"])
        self.assertEqual(out["tasks"][1]["reason"], "reviewer_model_collision")
        self.d["tasks"][1]["deps"] = []
        with self.assertRaises(ValueError):
            run(self.x)

    def test_cross_provider_collision_with_active_capacity(self):
        self.d["tasks"][2]["deps"] = ["a"]
        self.x["roles"][0]["role"] = "author"
        self.x["roles"][2].update(role="reviewer", review_of="a")
        jobs = plan(self.d)["ready_batch"]
        bind(self.x, "job_completed", receipt(jobs[0], "completed", H))
        self.d["receipts"].append(receipt(jobs[1], "assigned"))
        self.d["catalog"] = refresh.run(refresh.NODE, dict(as_of=NOW, prior=[], current=[
            snapshot("antigravity", ["synthetic-a", "synthetic-b"], "shared-gemini"),
            snapshot("codex", ["synthetic-a"], "shared-codex")]))
        self.d["availability"][2].update(model_id="synthetic-a", max_parallel=2)
        self.assertEqual(plan(self.d)["ready_batch"][0]["provider"], "codex")
        self.assertFalse(run(self.x)["ready_batch"])
        self.d["availability"][1]["max_parallel"] = 2
        self.assertEqual(run(self.x)["ready_batch"][0]["model_id"], "synthetic-b")
        self.d["capacity"][0]["concurrency_limit"] = 1
        self.assertFalse(run(self.x)["ready_batch"])

    def test_active(self):
        self.single()
        for status in ("assigned", "unknown", "running"):
            self.d["receipts"] = [receipt(self.job, status)]
            out = run(self.x)
            self.assertFalse(out["ready_batch"])
            self.assertEqual(states(out)["a"], "RUNNING" if status == "running" else "HOLD")
        self.d["as_of"] += 120001
        self.assertEqual(states(run(self.x))["a"], "HOLD")

    def test_failure(self):
        bind(self.x, "job_failed", receipt(self.job, "failed"))
        self.assertEqual(states(run(self.x)), dict(a="FAILED", b="READY", c="BLOCKED"))
        self.single()
        bind(self.x, "handoff", receipt(self.job, "failed", safe=True))
        job = run(self.x)["ready_batch"][0]
        self.assertEqual((job["attempt"], job["provider"]), (2, "codex"))
        for field, value in (("observed_at", NOW-1), ("kind", "job_completed"),
                             ("evidence_sha256", H), ("verified", False)):
            x = copy.deepcopy(self.x)
            x["event"][field] = value
            self.assertEqual(run(x)["status"], "HOLD")
            self.assertFalse(run(x)["ready_batch"])

    def test_capacity_and_capability(self):
        self.single()
        self.d["tasks"][0]["capabilities"] = ["absent"]
        self.assertEqual(run(self.x)["tasks"][0]["reason"], "missing_capability")
        self.d["tasks"][0]["capabilities"] = ["code"]
        for c in self.d["capacity"]:
            c["concurrency_limit"] = 0
        self.assertEqual(run(self.x)["tasks"][0]["reason"], "shared_capacity")

    def test_auth_and_quota(self):
        self.single()
        self.d["availability"] = self.d["availability"][:1]
        self.d["capacity"] = self.d["capacity"][:1]
        for bp, auth in ((0, True), (5000, None)):
            s = snapshot("antigravity", ["synthetic-a"], "shared-gemini", bp)
            s["authenticated"] = auth
            self.d["catalog"] = refresh.run(refresh.NODE, dict(as_of=NOW, prior=[], current=[s]))
            self.assertEqual(run(self.x)["status"], "HOLD")

    def test_replayed_event_cannot_lower_latest_receipt_floor(self):
        x=payload();d=x["dag_input"];jobs=plan(d)["ready_batch"]
        a=receipt(jobs[0],"completed",H);b=receipt(jobs[1],"failed")
        b["observed_at"]=NOW+1000;b["receipt_sha256"]=dag.sha({k:v for k,v in b.items() if k!="receipt_sha256"})
        d["as_of"]=NOW+1000;d["receipts"]=[a,b]
        for event in (dict(kind="job_completed",task_id=a["task_id"],observed_at=NOW,verified=True,evidence_sha256=a["receipt_sha256"]),dict(kind="initial",observed_at=NOW,verified=True,evidence_sha256=H)):
            x["event"]=event;out=run(x);self.assertEqual(out["status"],"REFRESH_REQUIRED");self.assertFalse(out["ready_batch"])
    def test_availability_must_be_post_event(self):
        self.d["availability"][0]["observed_at"]=NOW-1
        self.assertEqual(run(self.x)["reason"],"availability_refresh_required")
    def test_same_verified_route_alias_not_independent(self):
        self.d["tasks"]=[task("a"),task("b",["a"])]
        self.x["roles"]=[dict(task_id="a",role="author",review_of=None),dict(task_id="b",role="reviewer",review_of="a")]
        bind(self.x,"job_completed",receipt(self.job,"completed",H))
        a=snapshot("antigravity",["synthetic-a","synthetic-b"],"shared-gemini")
        a["models"][1]["route_id"]=a["models"][0]["route_id"]
        b=snapshot("codex",["synthetic-c"],"shared-codex")
        self.d["catalog"]=refresh.run(refresh.NODE,dict(as_of=NOW,prior=[],current=[a,b]))
        self.assertEqual(run(self.x)["ready_batch"][0]["model_id"],"synthetic-c")
    def test_complete(self):
        self.single()
        bind(self.x, "job_completed", receipt(self.job, "completed", H))
        self.assertEqual(run(self.x)["status"], "NO_READY_WORK")
        self.d["catalog"]["result_sha256"] = H
        with self.assertRaises(ValueError):
            run(self.x)
