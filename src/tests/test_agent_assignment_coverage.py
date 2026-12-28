"""Regression tests for agent.assignment_coverage.v1."""
from __future__ import annotations

import copy
import hashlib
import unittest
import sys,pathlib
sys.path[:0]=[str(pathlib.Path(__file__).resolve().parents[2]/"src/cli")]

import agent_assignment_coverage as cov
import agent_execution_dag as dag
import test_agent_execution_dag as t_dag
import test_agent_implementation_evidence_gate as t_gate


def _make_cli_route_input(
    as_of: int,
    providers: list[str],
    *,
    simple: bool = False,
    safe: bool = True,
    authorized: bool = True,
    required_capabilities: list[str] | None = None,
    required_tools: list[str] | None = None,
    granted_permissions: list[str] | None = None,
) -> dict:
    req_caps = required_capabilities if required_capabilities is not None else ["code"]
    req_tools = required_tools if required_tools is not None else ["cli"]
    perms = granted_permissions if granted_permissions is not None else ["read", "write"]
    ev_sha = hashlib.sha256(f"route-ev-{as_of}".encode("utf-8")).hexdigest()
    return {
        "task": {
            "simple": simple,
            "safe": safe,
            "authorized": authorized,
            "required_capabilities": list(req_caps),
            "required_tools": list(req_tools),
            "granted_permissions": list(perms),
        },
        "as_of": as_of // 1000,
        "max_age_seconds": 300,
        "catalog": [],
        "dot": None,
        "clis": [
            {
                "id": pid,
                "official": True,
                "installed": True,
                "authenticated": True,
                "quota_sufficient": True,
                "tested": True,
                "authorized": True,
                "zero_cost": True,
                "capabilities": list(req_caps),
                "permissions": list(perms),
                "tools": list(req_tools),
                "evidence": {
                    "checked_at": as_of // 1000,
                    "verified": True,
                    "sha256": ev_sha,
                },
            }
            for pid in providers
        ],
    }


def _make_routes(dag_input: dict, **kwargs) -> list[dict]:
    providers = sorted({c["provider"] for c in dag_input["catalog"]["providers"] if isinstance(c, dict) and "provider" in c})
    return [
        {
            "task_id": t["id"],
            "input": _make_cli_route_input(dag_input["as_of"], providers, **kwargs),
        }
        for t in dag_input["tasks"]
    ]


def _sign_receipt(receipt: dict) -> dict:
    out = copy.deepcopy(receipt)
    out.pop("receipt_sha256", None)
    out["receipt_sha256"] = dag.sha(out)
    return out


class TestAgentAssignmentCoverage(unittest.TestCase):
    def test_idle_no_claimed_execution_and_safety_flags(self) -> None:
        dag_input = t_dag.sample()
        dag_input["receipts"] = []
        routes = _make_routes(dag_input)
        out = cov.run(cov.NODE, {
            "dag_input": dag_input,
            "routes": routes,
            "implementation_evidence": [],
        })
        self.assertTrue(out["advisory_only"])
        self.assertFalse(out["dispatch_authorized"])
        self.assertEqual(out["extra_llm_calls"], 0)
        self.assertEqual(out["external_actions"], 0)
        self.assertTrue(out["no_auto_retry_or_spend"])
        self.assertEqual(out["coverage_counts"]["attempted_execution"], 0)
        self.assertEqual(out["coverage_counts"]["applied_implementations"], 0)
        self.assertEqual(out["coverage_counts"]["completed_output_receipts"], 0)
        for st in out["model_stats"]:
            self.assertFalse(st["verified_operational_idle"])
            if not st["has_current_verified_receipt"] and st["ready_proposed_count"] == 0:
                self.assertEqual(st["status"], "idle_unobserved")
                self.assertEqual(st["attempted_execution_count"], 0)
        # Deterministic result hash
        out2 = cov.run(cov.NODE, {
            "dag_input": copy.deepcopy(dag_input),
            "routes": copy.deepcopy(routes),
            "implementation_evidence": [],
        })
        self.assertEqual(out["result_sha256"], out2["result_sha256"])

    def test_no_forced_cli_when_nol_or_direct_route(self) -> None:
        dag_input = t_dag.sample()
        dag_input["receipts"] = []
        baseline = dag.run(dag.NODE, copy.deepcopy(dag_input))
        ready_task_ids = {p["task_id"] for p in baseline["ready_batch"]}
        self.assertTrue(ready_task_ids)
        target_tid = sorted(ready_task_ids)[0]

        routes = _make_routes(dag_input)
        # Force a non-CLI route decision (simple task with no CLI tool required).
        for r in routes:
            if r["task_id"] == target_tid:
                r["input"] = _make_cli_route_input(
                    dag_input["as_of"],
                    [],
                    simple=True,
                    required_capabilities=["code"],
                    required_tools=[],
                    granted_permissions=[],
                )
        out = cov.run(cov.NODE, {
            "dag_input": dag_input,
            "routes": routes,
            "implementation_evidence": [],
        })
        decision = next(d for d in out["route_decisions"] if d["task_id"] == target_tid)
        self.assertIn(decision["route"], ("NOL_NODE", "DIRECT_DOT", "HOLD"))
        self.assertNotIn(target_tid, {p["task_id"] for p in out["ready_proposals"]})
        self.assertIn(target_tid, {s["task_id"] for s in out["suppressed_ready"]})

    def test_dependency_ordering_and_shared_group_cap_preserved(self) -> None:
        dag_input = t_dag.sample()
        dag_input["receipts"] = []
        routes = _make_routes(dag_input)
        out = cov.run(cov.NODE, {
            "dag_input": dag_input,
            "routes": routes,
            "implementation_evidence": [],
        })
        baseline = dag.run(dag.NODE, copy.deepcopy(dag_input))
        base_states = {t["id"]: t["state"] for t in baseline["tasks"]}
        out_states = {t["task_id"]: t["state"] for t in out["task_states"]}
        self.assertEqual(out_states, base_states)
        # Dependent tasks remain WAIT_DEPENDENCY.
        for task in dag_input["tasks"]:
            if task.get("deps"):
                self.assertEqual(out_states[task["id"]], "WAIT_DEPENDENCY")
        # Shared group capacity is never exceeded by ready proposals.
        cat_map, _groups = dag.normalized_catalog(dag_input["catalog"], dag_input["as_of"])
        group_counts: dict[str, int] = {}
        for p in out["ready_proposals"]:
            info = cat_map[(p["provider"], p["model_id"])]
            for g in info.get("groups", []):
                group_counts[g] = group_counts.get(g, 0) + 1
        for cap_entry in dag_input.get("capacity", []):
            if isinstance(cap_entry, dict):
                self.assertLessEqual(group_counts.get((cap_entry["provider"],cap_entry["group_id"]), 0), cap_entry["concurrency_limit"])

    def test_no_applied_without_gate_and_verified_applied_and_reject_duplicate_mismatch(self) -> None:
        dag_input = t_dag.sample()
        task = dag_input["tasks"][0]
        job=dag.run(dag.NODE,dag_input)["ready_batch"][0]
        provider=job["provider"]; model_id=job["model_id"]; src_sha=job["source_sha256"]
        completed_receipt=t_dag.receipt(job,"completed",hashlib.sha256(b"artifact-1").hexdigest())
        dag_input["receipts"] = [completed_receipt]
        routes = _make_routes(dag_input)

        # Case A: Completed receipt WITHOUT gate evidence -> NOT applied.
        out_no_ev = cov.run(cov.NODE, {
            "dag_input": dag_input,
            "routes": routes,
            "implementation_evidence": [],
        })
        self.assertEqual(out_no_ev["coverage_counts"]["completed_output_receipts"], 1)
        self.assertEqual(out_no_ev["coverage_counts"]["applied_implementations"], 0)

        # Case B: Valid gate evidence matching assignment -> applied == 1; duplicate -> rejected/HOLD.
        ev_valid = copy.deepcopy(t_gate.sample())
        out_ev = cov.run(cov.NODE, {"dag_input":dag_input,"routes":routes,"implementation_evidence":[ev_valid]})
        self.assertEqual(out_ev["coverage_counts"]["completed_output_receipts"],1)
        self.assertEqual(out_ev["coverage_counts"]["applied_implementations"],1)
        with self.assertRaises(ValueError):
            cov.run(cov.NODE,{"dag_input":dag_input,"routes":routes,"implementation_evidence":[ev_valid,copy.deepcopy(ev_valid)]})
        ev_mismatch=copy.deepcopy(ev_valid);ev_mismatch["assignment"]["source_sha256"]="0"*64
        out_bad=cov.run(cov.NODE,{"dag_input":dag_input,"routes":routes,"implementation_evidence":[ev_mismatch]})
        self.assertEqual(out_bad["coverage_counts"]["applied_implementations"],0)
        self.assertEqual(out_bad["coverage_counts"]["rejected_evidence"],1)

    def test_diversity_and_float_cli(self):
        d=t_dag.sample()
        d["availability"][0]["max_parallel"]=2
        d["capacity"][1]["concurrency_limit"]=0
        inp={"dag_input":d,"routes":_make_routes(d),"implementation_evidence":[]}
        r=cov.run(cov.NODE,inp)
        self.assertEqual(r["plan_strategy"],"diversity_first")
        self.assertEqual(r["coverage_counts"]["ready_proposed"],2)
        self.assertEqual(r["coverage_counts"]["distinct_ready_models"],2)
        self.assertEqual(r["coverage_counts"]["attempted_execution"],0)
        import json
        self.assertEqual(r,cov.run(cov.NODE,json.loads(json.dumps(inp),parse_int=float)))
        d["capacity"]=[]
        self.assertFalse(cov.run(cov.NODE,{"dag_input":d,"routes":_make_routes(d),"implementation_evidence":[]})["ready_proposals"])

    def test_unverified_failed_or_stale_not_credited(self):
        d=t_dag.sample();job=dag.run(dag.NODE,d)["ready_batch"][0]
        for receipt in (t_dag.receipt(job,"completed","b"*64,verified=False),t_dag.receipt(job,"failed",safe=True),t_dag.receipt(job,"failed",safe=False)):
            d["receipts"]=[receipt]
            r=cov.run(cov.NODE,{"dag_input":d,"routes":_make_routes(d),"implementation_evidence":[]})
            self.assertEqual(r["coverage_counts"]["attempted_execution"],0)
            self.assertEqual(r["coverage_counts"]["applied_implementations"],0)
        d["receipts"]=[t_dag.receipt(job,"assigned")]
        r=cov.run(cov.NODE,{"dag_input":d,"routes":_make_routes(d),"implementation_evidence":[]})
        self.assertEqual(r["coverage_counts"]["assigned_reserved"],1)
        self.assertEqual(r["coverage_counts"]["attempted_execution"],0)


if __name__ == "__main__":
    unittest.main()
