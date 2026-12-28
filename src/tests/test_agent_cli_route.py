"""Synthetic route replay, not assertions of live provider availability."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "cli"))
import agent_cli_route as route


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "fixtures/cli_route/synthetic.json").read_text())

    def run_route(self):
        return route.run(route.NODE, self.data)

    def test_cli_json_parse_binary64_clock(self):
        self.data = json.loads(json.dumps(self.data), parse_int=float)
        self.assertEqual(self.run_route()["route"], "DIRECT_DOT")
        self.data["as_of"] += 0.5
        with self.assertRaises(ValueError):
            self.run_route()

    def test_simple_dot_needs_no_cli(self):
        r = self.run_route()
        self.assertEqual((r["route"], r["selected"]), ("DIRECT_DOT", "dot"))
        self.assertIn("NO_CLI_NEEDED", r["reasons"])
        self.assertEqual(r["next_fallback"]["target"], "claude")

    def test_validated_node_preempts_dot_and_cli(self):
        d = dict(self.data["dot"])
        del d["safe"]
        self.data["catalog"] = [dict(d, id="report.check.v1", validated=True)]
        self.assertEqual(self.run_route()["route"], "NOL_NODE")
        self.data["catalog"][0]["validated"] = None
        self.assertEqual(self.run_route()["route"], "DIRECT_DOT")

    def test_complex_cli_and_verified_dot_fallback(self):
        self.data["task"]["simple"] = False
        self.assertEqual(self.run_route()["selected"], "claude")
        self.data["clis"][0]["quota_sufficient"] = None
        self.assertEqual(self.run_route()["route"], "DIRECT_DOT")
        self.data["dot"]["safe"] = None
        self.assertEqual(self.run_route()["route"], "HOLD")

    def test_every_cli_gate_fails_closed(self):
        self.data["dot"] = None
        original = copy.deepcopy(self.data["clis"][0])
        for gate in ("quota_sufficient", "official", "installed", "authenticated",
                     "tested", "zero_cost", "authorized"):
            for failed in (False, None):
                self.data["clis"] = [dict(original, **{gate: failed})]
                self.assertEqual(self.run_route()["route"], "HOLD")
        for field, value, reason in (
            ("tools", [], "TOOL_NOT_COVERED"),
            ("capabilities", [], "CAPABILITY_NOT_COVERED"),
            ("permissions", ["unsafe.write"], "PERMISSION_NOT_GRANTED"),
            ("evidence", None, "EVIDENCE_UNKNOWN"),
        ):
            self.data["clis"] = [dict(original, **{field: value})]
            self.assertIn(reason, self.run_route()["alternatives"][0]["reasons"])

    def test_stale_future_unverified_and_no_scope(self):
        self.data["dot"] = None
        e = self.data["clis"][0]["evidence"]
        for observed, verified, reason in (
            (self.data["as_of"] - 301, True, "EVIDENCE_STALE"),
            (self.data["as_of"] + 1, True, "EVIDENCE_FROM_FUTURE"),
            (self.data["as_of"], False, "EVIDENCE_UNVERIFIED"),
        ):
            e.update(checked_at=observed, verified=verified)
            self.assertIn(reason, self.run_route()["alternatives"][0]["reasons"])
        e.update(checked_at=self.data["as_of"], verified=True)
        self.data["task"]["authorized"] = None
        self.assertEqual(self.run_route()["route"], "HOLD")

    def test_priority_and_order_independent_digest(self):
        self.data["task"]["simple"] = False
        self.data["clis"].append(dict(self.data["clis"][0], id="gemini"))
        self.data["priorities"] = {"clis": ["gemini", "claude"]}
        a = self.run_route()
        self.assertEqual(a["selected"], "gemini")
        self.data["clis"].reverse()
        self.assertEqual(a, self.run_route())
        digest = a.pop("result_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(
            a, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest())
        self.assertEqual((a["external_actions"], a["extra_llm_calls"]), (0, 0))

    def test_no_secret_path_command_or_unlisted_provider_fields(self):
        for invalid in ("token", "executable", "command", "api_key"):
            self.data["clis"][0][invalid] = "never use"
            with self.assertRaises(ValueError):
                self.run_route()
            del self.data["clis"][0][invalid]
        self.data["clis"][0]["id"] = "unknown"
        with self.assertRaises(ValueError):
            self.run_route()
