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

def write(root, rel, value):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(json.dumps(value).encode())

def registry(root, projects):
    write(root, "design_gate_projects.json", {"schema":"nol.design-gate-projects.v1","projects":projects})

def ui(root, rel):
    p=root/rel; p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"<!doctype html><title>fixture</title>")

def plan(root, rel, source_roots, sources, status="PASS_SCOPED"):
    folder = root if rel == "." else root / rel
    folder.mkdir(parents=True, exist_ok=True)
    write(folder, "design_plan.json", {"schema":"nol.design-plan.v1","sourceRoots":source_roots,"sourceFiles":sources})
    write(folder, "design_audit.json", {"status":status})

def codes(result):
    return {p["code"] for p in result["problems"]}


class WorkspaceGuardTests(unittest.TestCase):
    def test_root_detected_without_registry_and_HOLD(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp); registry(r,[]); ui(r,"web/index.html");plan(r,".",["web"],["web/index.html"],"HOLD")
            self.assertTrue({"UNREGISTERED_PLAN","PROJECT_AUDIT_HOLD","UNREGISTERED_UI_SOURCE","NO_PROJECT_REGISTERED"}<=codes(ws.discover(r)))

    def test_root_registered_HOLD_and_stale_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);registry(r,["."]);ui(r,"web/index.html");plan(r,".",["web"],["web/index.html"],"HOLD")
            self.assertIn("REGISTERED_PLAN_OR_AUDIT_HOLD",codes(ws.discover(r)))
            plan(r,".",["web"],["web/index.html"])
            self.assertEqual(ws.discover(r)["status"],"DISCOVERY_OK_UNVERIFIED")
            # A caller-authored PASS_SCOPED marker is never actual strict proof.
            p=subprocess.run([sys.executable,"-B",str(ROOT/"tools/design_gate_workspace.py"),"check","--project",str(r)],capture_output=True)
            self.assertNotEqual(p.returncode,0)
            self.assertIn(b"strict_registered_project_HOLD",p.stderr)

    def test_fixture_only_not_product(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);registry(r,[ws.STATIC_FIXTURE]);ui(r,ws.STATIC_FIXTURE+"/index.html");plan(r,ws.STATIC_FIXTURE,["."],["index.html"])
            self.assertIn("NO_PRODUCT_PROJECT_REGISTERED",codes(ws.discover(r)))

    def test_uncovered_sibling_and_build_and_new_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);registry(r,["."]);ui(r,"web/index.html");plan(r,".",["web"],["web/index.html"])
            self.assertEqual(ws.discover(r)["problems"],[])
            ui(r,"new/Panel.tsx");ui(r,"dist/unregistered.html");plan(r,"new",["."],["Panel.tsx"])
            result=ws.discover(r)
            self.assertIn("UNREGISTERED_PLAN",codes(result))
            self.assertIn("UNREGISTERED_UI_SOURCE",codes(result))
            paths={p.get("path") for p in result["problems"]}
            self.assertTrue({"new/Panel.tsx","dist/unregistered.html"}<=paths)

    def test_known_product_debt_does_not_exempt_new_paths(self):
        legacy={"code":"UNREGISTERED_UI_SOURCE","path":"docs/demo/index.html"}
        new={"code":"UNREGISTERED_UI_SOURCE","path":"docs/new/index.html"}
        self.assertEqual(ws.new_debt({"problems":[legacy,new]}),[new])
        self.assertEqual(ws.new_debt({"problems":[legacy]}),[])

    def test_content_changes_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp); registry(r,["."]); ui(r,"web/index.html"); plan(r,".",["web"],["web/index.html"])
            before=ws.discover(r); (r/"web/index.html").write_bytes(b"<!doctype html><title>changed</title>")
            self.assertNotEqual(before["registered_bindings"],ws.discover(r)["registered_bindings"])

    def test_walk_error_blocks(self):
        def error_walk(root, **kwargs):
            kwargs["onerror"](PermissionError())
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(ws.os,"walk",side_effect=error_walk):
                with self.assertRaises(ws.gate.Hold):ws.scan(Path(tmp))

    def test_overlapping_registered_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);registry(r,[".","web"]);ui(r,"web/index.html");plan(r,".",["web"],["web/index.html"]);plan(r,"web",["."],["index.html"])
            self.assertIn("REGISTERED_PLAN_OR_AUDIT_HOLD",codes(ws.discover(r)))

    def test_registry_paths_and_duplicate_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)
            for values in (["../external"],["app","APP"],[".hidden"],["/absolute"]):
                registry(r,values)
                with self.assertRaises(ws.gate.Hold):ws.discover(r)

    def test_link_or_reparse_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"placeholder"
            p.write_bytes(b"fixture")
            class Reparse:
                st_file_attributes=0x400
            with patch.object(ws.os,"lstat",return_value=Reparse()):
                self.assertTrue(ws.linked(p))
            # Exercise a real filesystem link when ordinary user privileges allow it.
            link=root/"unregistered.html"
            try: os.symlink(p,link)
            except OSError:
                # Windows privileges can prevent creation; path reparse has been tested separately.
                self.assertFalse(link.exists())
            else:
                registry(root,[])
                with self.assertRaises(ws.gate.Hold):ws.discover(root)

    def test_known_template_exact_not_blanket_examples_exclusion(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);registry(r,[]);target=r/ws.TEMPLATE
            target.parent.mkdir(parents=True)
            shutil.copytree(ROOT/ws.TEMPLATE,target)
            self.assertEqual(ws.discover(r)["known_nonproduct_template"],ws.TEMPLATE)
            ui(r,ws.TEMPLATE+"/new.html")
            self.assertIsNone(ws.discover(r)["known_nonproduct_template"])
            self.assertIn("UNREGISTERED_UI_SOURCE",codes(ws.discover(r)))


if __name__=="__main__":
    unittest.main()
