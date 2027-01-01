#!/usr/bin/env python3
"""Fail-closed workspace UI discovery. Full check requires actual strict project replay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import design_gate as gate
import ide_v1_design_registry as dyn

# Only generated VCS/dependency caches are omitted. dist/build are inspected:
# a new deployed HTML artifact is not a silent exemption.
EXCLUDED = {".git", "node_modules", "__pycache__", ".cache"}
UI_SUFFIXES = {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"}
TEMPLATE = "examples/design-gate-template"
TEMPLATE_FILES = {
    "design_plan.json": "acf89c61a43c63b6e6e272928b3f4c273146e1c43199a5f7f207d8203a2ca226",
    "README.md": "8fd6399b898ec70b2c318d42ef875c3419f424d4395f5878eb34c69c05d99953",
    "ui.css": "1550b00055a0e0b33eb029469aaae60fcfd440303dfec258067e34ba186c66da",
}
LIMIT = 100000
MAX_DEPTH = 32
STATIC_FIXTURE = 'examples/design-gate-static-demo'
_REPARSE_ATTR = 0x400
# Reviewed legacy debt, not a product pass; never expand automatically.
KNOWN_PRODUCT_HOLD = frozenset({'{"code": "UNREGISTERED_UI_SOURCE", "path": "demo-split/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "src/ui/index.html"}', '{"code": "PROJECT_AUDIT_HOLD", "project": "."}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/demo/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/benchmarks/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/replay/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/guide/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/hub/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/investor/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "src/ui/workflow.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/press/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "src/universe/preview/preview.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/deck/index.html"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/demo/quick-arithmetic.html"}', '{"code": "UNREGISTERED_PLAN", "project": "."}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/debug-node-replay/index.html"}', '{"code": "NO_PRODUCT_PROJECT_REGISTERED"}', '{"code": "UNREGISTERED_UI_SOURCE", "path": "docs/roi/index.html"}'})



def require(ok, error):
    if not ok:
        raise gate.Hold(error)


def linked(p):
    # AGY cross-review: Windows junction/reparse points cannot be treated as ordinary files.
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & _REPARSE_ATTR) or p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())


def relative(root, p):
    require(not linked(p) and p.resolve().is_relative_to(root), "workspace_path_escape")
    return p.relative_to(root).as_posix()


def registry_path(root, rel):
    require(type(rel) is str and (rel == "." or (
        re.fullmatch(r"[A-Za-z0-9_. /-]{1,300}", rel) and
        Path(rel).as_posix() == rel and not rel.startswith("/") and
        all(x not in (".", "..") and not x.startswith(".") and not x.endswith((" ", ".")) for x in Path(rel).parts)
    )), "unsafe_workspace_registry_path")
    path = root if rel == "." else root / rel
    require(path.is_dir() and path.resolve().is_relative_to(root), "missing_workspace_project")
    for p in [path, *path.parents]:
        if p == root:
            break
        require(not linked(p), "workspace_link_blocked")
    return path


def scan(root):
    plans, audits, ui, excluded = set(), set(), set(), []
    count = 0
    def walk_error(_):
        raise gate.Hold("workspace_walk_error")
    for here, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        folder = Path(here)
        relative(root, folder)
        require(len(folder.relative_to(root).parts) <= MAX_DEPTH, "workspace_depth_limit")
        for name in list(dirs):
            count += 1
            require(count <= LIMIT, "workspace_inventory_limit")
            child = folder / name
            require(not linked(child), "workspace_link_blocked")
            if name in EXCLUDED:
                # Do not resolve excluded caches or descend through links.
                dirs.remove(name)
                excluded.append(child.relative_to(root).as_posix())
            else:
                relative(root, child)
        for name in files:
            count += 1
            require(count <= LIMIT, "workspace_inventory_limit")
            file = folder / name
            require(not linked(file) and file.is_file(), "workspace_nonregular_file")
            if name in {gate.PLAN, gate.AUDIT} or file.suffix.lower() in UI_SUFFIXES:
                rel = relative(root, file)
                if name == gate.PLAN:
                    plans.add(folder.relative_to(root).as_posix())
                if name == gate.AUDIT:
                    audits.add(folder.relative_to(root).as_posix())
                if file.suffix.lower() in UI_SUFFIXES:
                    ui.add(rel)
    return plans, audits, ui, sorted(excluded)


def template_matches(root):
    folder = root / TEMPLATE
    if not folder.is_dir() or linked(folder):
        return False
    actual = {}
    for p in folder.iterdir():
        if not p.is_file() or linked(p) or p.stat().st_size > gate.MAX_FILE:
            return False
        actual[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return actual == TEMPLATE_FILES


def discover(root):
    require(not linked(root), "workspace_root_link")
    root = root.resolve(strict=True)
    require(root.is_dir(), "workspace_not_directory")
    require(not linked(root / "design_gate_projects.json"), "workspace_registry_link")
    reg = gate.read_json(root / "design_gate_projects.json")
    gate.fields(reg, ("schema", "projects"))
    require(reg["schema"] == "nol.design-gate-projects.v1", "invalid_workspace_registry")
    projects = reg["projects"]
    require(type(projects) is list and len(projects) <= 100 and
            all(type(x) is str for x in projects) and
            len(projects) == len({x.casefold() for x in projects}), "invalid_workspace_projects")
    paths = {rel: registry_path(root, rel) for rel in projects}
    plans, audits, ui, excluded = scan(root)
    exempt = TEMPLATE if TEMPLATE in plans and TEMPLATE not in paths and template_matches(root) else None
    required = plans - ({exempt} if exempt else set())
    problems, coverage, bindings = [], set(), {}
    for rel in sorted(required - set(paths)):
        problems.append({"code": "UNREGISTERED_PLAN", "project": rel})
        # Explicitly record root HOLD separately from registration absence.
        try:
            recorded = gate.read_json((root if rel == "." else root / rel) / gate.AUDIT)
            if recorded.get("status") != "PASS_SCOPED":
                problems.append({"code": "PROJECT_AUDIT_HOLD", "project": rel})
        except (OSError, ValueError, KeyError, TypeError):
            problems.append({"code": "PROJECT_AUDIT_MISSING_OR_INVALID", "project": rel})
    for rel in sorted(audits - plans):
        # The known independent dogfood diagnostic is not a gate audit or a product.
        if rel == "reports/design-dogfood":
            try:
                diagnostic = gate.read_json(root / rel / gate.AUDIT)
                if diagnostic.get("schema") == "nol.design-dogfood-receipt.v1":
                    continue
            except (OSError, ValueError, KeyError, TypeError):
                pass
        problems.append({"code": "ORPHAN_AUDIT", "project": rel})
    for rel, path in sorted(paths.items()):
        try:
            if rel not in plans:
                raise gate.Hold("registered_plan_missing")
            plan = gate.read_json(path / gate.PLAN)
            require(plan.get("schema") == gate.SCHEMA, "registered_plan_schema")
            inventory, _ = gate.source_inventory(path.resolve(), plan.get("sourceRoots", ["."]))
            require(type(plan.get("sourceFiles")) is list and inventory == sorted(plan["sourceFiles"]),
                    "registered_scope_inventory_mismatch")
            scoped = {(path / x).relative_to(root).as_posix() for x in inventory}
            require(not coverage.intersection(scoped), "overlapping_registered_scope")
            coverage.update(scoped)
            audit = gate.read_json(path / gate.AUDIT)
            require(audit.get("status") == "PASS_SCOPED", "registered_audit_HOLD")
            bindings[rel] = gate.digest({"plan": gate.file_bind(path,[gate.PLAN],"source"), "audit": gate.file_bind(path,[gate.AUDIT],"source"), "sources": gate.file_bind(path,inventory,"source"), "evidence": gate.file_bind(path,plan["evidenceFiles"],"evidence") if plan.get("evidenceFiles") else []})
        except (OSError, ValueError, TypeError, KeyError):
            problems.append({"code": "REGISTERED_PLAN_OR_AUDIT_HOLD", "project": rel})
    try:
        dynamic = dyn.load(root, coverage, ui, linked)
    except dyn.DynamicRegistryError as e:
        raise gate.Hold(str(e)) from None
    dynamic_paths = {r["path"] for r in dynamic or ()}
    for rel in sorted(ui - coverage - dynamic_paths):
        problems.append({"code": "UNREGISTERED_UI_SOURCE", "path": rel})
    if not projects:
        problems.append({"code": "NO_PROJECT_REGISTERED"})
    elif not any(p not in {STATIC_FIXTURE, "examples/ide-v1-sample"} for p in projects):
        problems.append({"code": "NO_PRODUCT_PROJECT_REGISTERED"})
    out = {"schema": "nol.design-workspace-discovery.v1", "status": "HOLD" if problems else "DISCOVERY_OK_UNVERIFIED",
            "registered_projects": sorted(paths), "detected_plans": sorted(plans),
            "detected_ui_sources": sorted(ui), "excluded_generated_dirs": excluded,
            "known_nonproduct_template": exempt, "problems": problems, "registered_bindings": bindings,
            "discovery_scope": "explicit workspace, design_plan.json plus HTML/JSX/TSX/Vue/Svelte files; CSS/JS-only UI outside plans and external projects are not reliably discoverable",
            "runtime_llm_calls": 0}
    if dynamic is not None:
        # Separate declaration-only binding; it never satisfies static registration.
        out["dynamic_declared"] = dyn.declared(dynamic)
    return out


def new_debt(result):
    return [x for x in result["problems"] if json.dumps(x,sort_keys=True) not in KNOWN_PRODUCT_HOLD]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("discover", "check", "check-new"))
    parser.add_argument("--project", required=True)
    args = parser.parse_args(argv)
    try:
        root = Path(args.project).absolute()
        result = discover(root)
        root = root.resolve(strict=True)
        if result["problems"] and (args.command != "check-new" or new_debt(result)):
            print(json.dumps(result, ensure_ascii=True))
            return 1
        if args.command == "discover":
            print(json.dumps(result, ensure_ascii=True))
            return 0
        verified = []
        for rel in result["registered_projects"]:
            target = registry_path(root, rel)
            p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("design_gate.py")),
                                "check", "--project", str(target), "--require-browser"],
                               capture_output=True, timeout=240, check=False)
            require(p.returncode == 0, "strict_registered_project_HOLD:" + rel)
            proof = json.loads(p.stdout)
            require(proof.get("status") == "PASS_STATIC_BROWSER" and proof.get("browser_proof", {}).get("status") == "PASS_STATIC_BROWSER",
                    "missing_strict_browser_proof:" + rel)
            verified.append({"project": rel, "audit_sha256": proof["audit_sha256"],
                             "browser_proof_sha256": proof["browser_proof"]["browser_proof_sha256"]})
        e2e = None
        if "dynamic_declared" in result:
            try:
                e2e = dyn.run_e2e(root, result["dynamic_declared"]["sources"],
                                  Path(__file__).resolve().parents[1], linked)
            except dyn.DynamicRegistryError as err:
                raise gate.Hold(str(err)) from None
        # Check newly added files or changed registry/coverage after replay too.
        require(discover(root) == result, "workspace_discovery_changed")
        if e2e is not None:
            # Dynamic E2E evidence never upgrades static/product status.
            result["dynamic_e2e"] = e2e
            result["dynamic_declared"] = {**result["dynamic_declared"], "status": "E2E_PASS_DYNAMIC_ONLY_HOLD"}
        result["status"] = "HOLD_KNOWN_PRODUCT_DEBT_NO_NEW_OMISSIONS" if result["problems"] else "PASS_REGISTERED_WORKSPACE_STATIC_BROWSER"
        result["product_release_status"] = "HOLD" if result["problems"] or e2e is not None else "PASS_REGISTERED_STATIC_SCOPE"
        result["verified"] = verified
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (gate.Hold, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as e:
        reason = str(e) if isinstance(e, gate.Hold) else type(e).__name__
        print(json.dumps({"status": "HOLD", "reason": reason}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
