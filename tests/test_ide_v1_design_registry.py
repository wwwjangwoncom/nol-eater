import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import design_gate_workspace as ws
import ide_v1_design_registry as dyn

A, B = dyn.ALLOWED
HTML = b"<!doctype html><title>dyn</title>"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def put(root, rel, data=HTML):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def static_registry(root, projects=()):
    put(root, "design_gate_projects.json",
        json.dumps({"schema": "nol.design-gate-projects.v1", "projects": list(projects)}).encode())


def dyn_registry(root, sources=None, **over):
    doc = {"schema": dyn.SCHEMA, "sources": sources if sources is not None else [{"path": A, "sha256": sha(HTML)}]}
    doc.update(over)
    put(root, dyn.REGISTRY, json.dumps(doc).encode())


def codes(r):
    return {p["code"] for p in r["problems"]}


def report():
    return {"cases":{n:{"status":"HOLD_EXTERNAL" if n==dyn.HOLD_CASE else "PASS","evidence":{}} for n in dyn.EXPECTED_CASES},"live_ai_opt_in":False,"hosted_deterministic_scope":False,"pass":len(dyn.EXPECTED_CASES)-1,"fail":0,"hold":1}


def visual(assets,commit):
    r={"status":"PASS_SCOPED_DYNAMIC_UI","physical_mobile":"HOLD_EXTERNAL","runtime_llm_calls":0,"assets":assets,"source_sha256":dyn._digest(assets),"reference_commit":commit,"expected_states":80,"actual_states":80,"rows":[{"theme_request":t,"viewport":w,"state":s,"contrastPairs":[{}],"unknownTextBackgrounds":0,"scrollWidth":w,"width":w,"below24":0,"unnamedControls":0} for t in ("light","dark") for w in (390,768,800,1280,1440) for s in ("welcome","palette","file_open","terminal","git","innovations","design","ai")],"errors":[],"external_requests":0,"theme_body_colors":{"light":"white","dark":"black"},"contrast":{"measured_occurrences":80,"failed_occurrences":0,"unknown_background_samples":0},"overflow_states":0,"below24_states":0,"unnamed_states":0}
    r["proof_sha256"]=dyn._digest(r);return r


class RegistryDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.r = Path(self._t.name)
        static_registry(self.r)
        put(self.r, A)

    def tearDown(self):
        self._t.cleanup()

    def test_absent_registry_is_legacy(self):
        res = ws.discover(self.r)
        self.assertNotIn("dynamic_declared", res)
        self.assertIn({"code": "UNREGISTERED_UI_SOURCE", "path": A}, res["problems"])

    def test_declared_binding_separate_and_not_pass(self):
        dyn_registry(self.r)
        res = ws.discover(self.r)
        self.assertNotIn({"code": "UNREGISTERED_UI_SOURCE", "path": A}, res["problems"])
        self.assertEqual(res["dynamic_declared"]["status"], "DECLARED_UNVERIFIED")
        self.assertEqual(res["dynamic_declared"]["product_release_status"], "HOLD")
        self.assertEqual(res["registered_bindings"], {})
        self.assertEqual(res["status"], "HOLD")  # no static product registered
        self.assertIn("NO_PROJECT_REGISTERED", codes(res))

    def test_known_hold_set_unchanged(self):
        self.assertIn('{"code": "NO_PRODUCT_PROJECT_REGISTERED"}', ws.KNOWN_PRODUCT_HOLD)
        self.assertEqual(len(ws.KNOWN_PRODUCT_HOLD), 19)
        self.assertEqual(hashlib.sha256(json.dumps(sorted(ws.KNOWN_PRODUCT_HOLD),separators=(",",":")).encode()).hexdigest(),"c211326154fc4172361eaa288b2eb096c6acaf060ee0a62060f18bed6f1aadb0")

    def test_wrong_hash_and_changed_hash(self):
        dyn_registry(self.r, [{"path": A, "sha256": "0" * 64}])
        with self.assertRaises(ws.gate.Hold):
            ws.discover(self.r)
        dyn_registry(self.r)
        put(self.r, A, HTML + b"<!-- changed -->")
        with self.assertRaises(ws.gate.Hold):
            ws.discover(self.r)

    def test_schema_strictness(self):
        bad = [
            {"schema": "x", "sources": [{"path": A, "sha256": sha(HTML)}]},
            {"schema": dyn.SCHEMA, "sources": [], },
            {"schema": dyn.SCHEMA, "sources": [{"path": "docs/index.html", "sha256": sha(HTML)}]},
            {"schema": dyn.SCHEMA, "sources": [{"path": "../" + A, "sha256": sha(HTML)}]},
            {"schema": dyn.SCHEMA, "sources": [{"path": A, "sha256": sha(HTML).upper()}]},
            {"schema": dyn.SCHEMA, "sources": [{"path": A, "sha256": sha(HTML), "x": 1}]},
            {"schema": dyn.SCHEMA, "sources": [{"path": A, "sha256": sha(HTML)}] * 2},
            {"schema": dyn.SCHEMA, "sources": [{"path": A, "sha256": sha(HTML)}], "extra": 1},
        ]
        for doc in bad:
            put(self.r, dyn.REGISTRY, json.dumps(doc).encode())
            with self.assertRaises(ws.gate.Hold, msg=doc):
                ws.discover(self.r)
        put(self.r, dyn.REGISTRY, b'{"schema":"%s","schema":"%s","sources":[]}' % (dyn.SCHEMA.encode(), dyn.SCHEMA.encode()))
        with self.assertRaises(ws.gate.Hold):
            ws.discover(self.r)

    def test_extra_unregistered_html_still_fails(self):
        dyn_registry(self.r)
        put(self.r, B)  # allowed target but not declared
        put(self.r, "docs/other/index.html")
        res = ws.discover(self.r)
        paths = {p.get("path") for p in res["problems"]}
        self.assertTrue({B, "docs/other/index.html"} <= paths)
        self.assertNotIn(A, paths)

    def test_overlap_with_static_scope_blocks(self):
        put(self.r, "design_gate_projects.json",
            json.dumps({"schema": "nol.design-gate-projects.v1", "projects": ["src/ide/web"]}).encode())
        folder = self.r / "src/ide/web"
        put(folder, "design_plan.json", json.dumps(
            {"schema": "nol.design-plan.v1", "sourceRoots": ["."], "sourceFiles": ["index.html"]}).encode())
        put(folder, "design_audit.json", b'{"status":"PASS_SCOPED"}')
        dyn_registry(self.r)
        with self.assertRaises(ws.gate.Hold):
            ws.discover(self.r)

    def test_symlink_blocked(self):
        target = self.r / "real.html"
        put(self.r, "real.html")
        (self.r / A).unlink()
        try:
            os.symlink(target, self.r / A)
        except OSError:
            self.skipTest("symlink privilege unavailable")
        dyn_registry(self.r)
        with self.assertRaises(ws.gate.Hold):
            ws.discover(self.r)

    def test_reparse_attribute_blocked(self):
        dyn_registry(self.r)
        real = ws.linked
        with patch.object(ws, "linked", side_effect=lambda p: p.name == "web" or real(p)):
            with self.assertRaises(ws.gate.Hold):
                ws.discover(self.r)


class E2ETests(unittest.TestCase):
    def setUp(self):
        self._t=tempfile.TemporaryDirectory();self.r=Path(self._t.name).resolve();put(self.r,A);put(self.r,dyn.RUNNER,b"# fixture");put(self.r,dyn.VISUAL_RUNNER,b"# fixture")
        self.rows=[{"path":A,"sha256":sha(HTML)}];self.assets={A:sha(HTML)};self.head="a"*40
    def tearDown(self):self._t.cleanup()
    def test_exact_functional_cases_and_hold(self):
        self.assertEqual(len(dyn.validate_report(report())),len(dyn.EXPECTED_CASES))
        for mutation in (lambda x:x["cases"].pop("file_palette_edit_save"),lambda x:x["cases"][dyn.HOLD_CASE].update(status="PASS"),lambda x:x.update(live_ai_opt_in=True),lambda x:x.update(fail=1),lambda x:x["cases"]["launch_le_3s"].pop("evidence")):
            r=report();mutation(r)
            with self.assertRaises(dyn.DynamicRegistryError):dyn.validate_report(r)
    def test_visual_requires_complete_real_state_and_exact_binding(self):
        self.assertEqual(dyn.validate_visual(visual(self.assets,self.head),self.assets,self.head)["state_count"],80)
        for mutation in (lambda x:x.update(actual_states=79),lambda x:x["rows"].pop(),lambda x:x["contrast"].update(failed_occurrences=1),lambda x:x["contrast"].update(unknown_background_samples=1),lambda x:x.update(below24_states=1),lambda x:x.update(unnamed_states=1),lambda x:x.update(overflow_states=1),lambda x:x.update(reference_commit="b"*40),lambda x:x.update(external_requests=1),lambda x:x["contrast"].update(measured_occurrences=0),lambda x:x.update(theme_body_colors={"light":"same","dark":"same"})):
            r=visual(self.assets,self.head);mutation(r);r.pop("proof_sha256");r["proof_sha256"]=dyn._digest(r)
            with self.assertRaises(dyn.DynamicRegistryError):dyn.validate_visual(r,self.assets,self.head)
    def test_expanded_tuple_scope_rejects_missing_duplicate_or_wrong_state(self):
        from ide_expanded_receipt_verify import STATES
        r=visual(self.assets,self.head);sample=r["rows"][0]
        r["rows"]=[{**sample,"theme_request":t,"viewport":w,"state":s,"width":w,"scrollWidth":w} for t in ("light","dark") for w in (390,768,800,1280,1440) for s in STATES]
        count=len(STATES)*10;r["expected_states"]=r["actual_states"]=r["contrast"]["measured_occurrences"]=count
        def seal(x):x.pop("proof_sha256",None);x["proof_sha256"]=dyn._digest(x);return x
        self.assertEqual(dyn.validate_visual(seal(r),self.assets,self.head,STATES)["state_count"],count)
        for change in (lambda x:x["rows"].pop(),lambda x:x["rows"].__setitem__(1,x["rows"][0]),lambda x:x["rows"][0].update(state="unknown_state")):
            x=json.loads(json.dumps(r));change(x)
            with self.assertRaises(dyn.DynamicRegistryError):dyn.validate_visual(seal(x),self.assets,self.head,STATES)
    def test_fixed_runner_and_environment(self):
        with patch.dict(os.environ,{"ANTHROPIC_API_KEY":"x","OPENAI_API_KEY":"x","GITHUB_TOKEN":"x"}):
            self.assertFalse(any("KEY" in k or "TOKEN" in k for k in dyn._clean_env()))
        with patch.object(dyn,"_web_binding",return_value=(self.assets,self.head)),patch.object(dyn,"_command",side_effect=[report(),visual(self.assets,self.head)]) as m:
            self.assertEqual(dyn.run_e2e(self.r,self.rows,self.r,ws.linked)["status"],"PASS_DYNAMIC_E2E_WITH_HOLD_EXTERNAL")
        self.assertEqual([(c.args[1],c.args[3]) for c in m.call_args_list],[(dyn.RUNNER,2),(dyn.VISUAL_RUNNER,0)])
    def test_missing_or_bad_actual_receipt(self):
        with self.assertRaises(dyn.DynamicRegistryError):dyn._receipt(self.r)
        put(self.r,"receipt.json",b"not json")
        with self.assertRaises(dyn.DynamicRegistryError):dyn._receipt(self.r)
        with patch.object(dyn.subprocess,"run",return_value=subprocess.CompletedProcess([],0)):
            with self.assertRaises(dyn.DynamicRegistryError):dyn._command(self.r,dyn.RUNNER,self.r,2)
    def test_actual_failed_subprocess_retains_only_allowlisted_diagnostics(self):
        # Exercise a real benign failing assertion, including adversarial fields that must never escape.
        put(self.r,dyn.VISUAL_RUNNER,b"""import json, pathlib, sys
out=pathlib.Path(sys.argv[-1]);out.mkdir()
try:assert False, 'private-fixture-secret'
except AssertionError:
    (out/'receipt.json').write_text(json.dumps({'actual_states':1,'expected_states':80,'errors':['private-fixture-secret'],'error_details':[{'theme':'light','viewport':800,'phase':'unauth_session_probe','kind':'assertion','host_alive':True,'raw':'private-fixture-secret'},{'theme':'private-fixture-secret','viewport':800,'phase':'private-fixture-secret','kind':'other','host_alive':True}]}))
    sys.exit(1)
""")
        with self.assertRaises(dyn.DynamicRegistryError) as ctx:
            dyn._command(self.r,dyn.VISUAL_RUNNER,self.r/'failed-actual',0)
        reason=str(ctx.exception)
        self.assertIn('e2e_returncode:'+dyn.VISUAL_RUNNER+':1:',reason)
        self.assertNotIn('private-fixture-secret',reason)
        summary=json.loads(reason.split(':1:',1)[1]);self.assertEqual(summary['actual_states'],1)
        self.assertEqual(summary['errors'],[{'theme':'light','viewport':800,'phase':'unauth_session_probe','kind':'assertion','host_alive':True}])

    def test_root_mismatch(self):
        with tempfile.TemporaryDirectory() as other:
            with self.assertRaises(dyn.DynamicRegistryError):dyn.run_e2e(Path(other).resolve(),self.rows,self.r,ws.linked)
    def test_binding_rechecked(self):
        with patch.object(dyn,"_web_binding",side_effect=[(self.assets,self.head),({},self.head)]),patch.object(dyn,"_command",side_effect=[report(),visual(self.assets,self.head)]):
            with self.assertRaises(dyn.DynamicRegistryError):dyn.run_e2e(self.r,self.rows,self.r,ws.linked)


class CliTests(unittest.TestCase):
    def test_check_new_runs_dynamic_and_keeps_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp).resolve();static_registry(r);put(r,A);dyn_registry(r)
            with patch.object(ws,"new_debt",return_value=[]),patch.object(dyn,"run_e2e",return_value={"status":"PASS_DYNAMIC_E2E_WITH_HOLD_EXTERNAL"}) as m,patch("builtins.print") as pr:
                rc=ws.main(["check-new","--project",str(r)])
            self.assertEqual(rc,0);m.assert_called_once();out=json.loads(pr.call_args.args[0]);self.assertEqual(out["product_release_status"],"HOLD")
            self.assertEqual(out["dynamic_declared"]["status"],"E2E_PASS_DYNAMIC_ONLY_HOLD")
    def test_absent_registry_does_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp).resolve();static_registry(r)
            with patch.object(ws,"new_debt",return_value=[]),patch.object(dyn,"run_e2e") as m,patch("builtins.print"):
                self.assertEqual(ws.main(["check-new","--project",str(r)]),0)
            m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
