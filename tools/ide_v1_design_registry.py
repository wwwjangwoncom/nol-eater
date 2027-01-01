#!/usr/bin/env python3
"""Narrow dynamic-source registry for the IDE v1 UI (never static certification).

A declaration alone is never a PASS: `run_e2e` must execute the fixed trusted
actual E2E runner and validate its real visual-gate measurements.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

REGISTRY = "design_gate_dynamic_sources.json"
SCHEMA = "nol.ide-v1-dynamic-sources.v1"
ALLOWED = ("src/ide/web/index.html", "examples/ide-v1-sample/index.html")
RUNNER = "tests/ide/test_ide_v1_e2e.py"
VISUAL_RUNNER = "tests/ide/test_ide_design_replay.py"
TIMEOUT = 900
MAX_FILE = 20_000_000
MAX_REGISTRY = 65_536
MAX_OUTPUT = 5_000_000
HOLD_CASE = "actual_subscribed_ai_promote_reuse"
EXPECTED_CASES = frozenset({"launch_le_3s","file_palette_edit_save","shell_error_jump","git_stage_commit","selective_dependency_reexecution","live_design_repair","ai_requires_exact_approval","actual_subscribed_ai_promote_reuse","five_viewports","actual_browser_capture","no_external_or_js_error"})
ZERO_KEYS = ("failed_occurrences", "unknown_background_samples", "document_overflows", "below24", "unnamed_controls")
# Only non-credential process variables are passed to the runner.
ENV_ALLOW = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP",
             "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
             "PROGRAMDATA", "LANG", "LC_ALL")


class DynamicRegistryError(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise DynamicRegistryError(reason)


def _unique(rows):
    out = {}
    for k, v in rows:
        need(k not in out, "dynamic_duplicate_key")
        out[k] = v
    return out


def _const(_):
    raise DynamicRegistryError("dynamic_nonfinite_json")


def _regular(root, rel, linked):
    """Regular, non-linked file strictly under root; returns its Path."""
    path = root.joinpath(*rel.split("/"))
    for p in [path, *path.parents]:
        if p == root:
            break
        need(not linked(p), "dynamic_link_blocked")
    need(path.is_file() and path.resolve().is_relative_to(root) and path.stat().st_size <= MAX_FILE,
         "dynamic_source_missing_or_unsafe")
    return path


def _bind(root, rows, linked):
    for row in rows:
        b = _regular(root, row["path"], linked).read_bytes()
        need(hashlib.sha256(b).hexdigest() == row["sha256"], "dynamic_source_hash_mismatch:" + row["path"])


def load(root, static_coverage, ui_sources, linked):
    """Return None when the registry is absent; else validated sorted source rows."""
    reg = root / REGISTRY
    if not os.path.lexists(reg):
        return None
    need(not linked(reg) and reg.is_file() and reg.stat().st_size <= MAX_REGISTRY, "dynamic_registry_unsafe")
    try:
        data = json.loads(reg.read_bytes().decode("utf8"), object_pairs_hook=_unique, parse_constant=_const)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise DynamicRegistryError("dynamic_registry_invalid_json") from None
    need(type(data) is dict and set(data) == {"schema", "sources"} and data["schema"] == SCHEMA,
         "dynamic_registry_schema")
    sources = data["sources"]
    need(type(sources) is list and 1 <= len(sources) <= len(ALLOWED), "dynamic_registry_sources")
    rows = []
    for s in sources:
        need(type(s) is dict and set(s) == {"path", "sha256"}, "dynamic_registry_source_fields")
        need(type(s["path"]) is str and s["path"] in ALLOWED, "dynamic_registry_path_not_allowed")
        need(type(s["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", s["sha256"]), "dynamic_registry_sha256")
        rows.append({"path": s["path"], "sha256": s["sha256"]})
    need(len({r["path"] for r in rows}) == len(rows), "dynamic_registry_duplicate_path")
    for r in rows:
        need(r["path"] not in static_coverage, "dynamic_overlaps_static_scope:" + r["path"])
        need(r["path"] in ui_sources, "dynamic_source_not_discovered:" + r["path"])
    _bind(root, rows, linked)
    return sorted(rows, key=lambda r: r["path"])


def declared(rows):
    """Separate, declaration-only binding. Never a PASS by itself."""
    return {"schema": SCHEMA, "sources": rows, "status": "DECLARED_UNVERIFIED",
            "product_release_status": "HOLD", "static_certification": False}


def recheck(root, rows, linked):
    need(not linked(root / REGISTRY), "dynamic_registry_unsafe")
    _bind(root, rows, linked)


def _clean_env():
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_ALLOW}
    env["PYTHONUTF8"] = "1"
    return env


def validate_report(report):
    need(type(report) is dict and type(report.get("cases")) is dict, "e2e_report_shape")
    cases = report["cases"]
    need(set(cases)==EXPECTED_CASES, "e2e_required_cases_mismatch")
    need(report.get("live_ai_opt_in") is False and report.get("hosted_deterministic_scope") is False,
         "e2e_unexpected_execution_mode")
    for name,c in cases.items():
        need(type(c) is dict and c.get("status") == ("HOLD_EXTERNAL" if name==HOLD_CASE else "PASS"),
             "e2e_case_status:"+name)
        if name!=HOLD_CASE: need(type(c.get("evidence")) is dict or type(c.get("evidence")) is list,"e2e_missing_evidence:"+name)
    need(report.get("pass")==len(EXPECTED_CASES)-1 and report.get("fail")==0 and report.get("hold")==1,"e2e_aggregate_mismatch")
    return {n:c["status"] for n,c in sorted(cases.items())}


def _digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


def validate_visual(report, expected_assets, reference_commit, expected_state_names=("welcome","palette","file_open","terminal","git","innovations","design","ai")):
    need(type(report) is dict and report.get("status")=="PASS_SCOPED_DYNAMIC_UI","visual_gate_not_pass")
    need(report.get("physical_mobile")=="HOLD_EXTERNAL" and report.get("runtime_llm_calls")==0,"visual_gate_scope")
    need(report.get("assets")==expected_assets and report.get("source_sha256")==_digest(expected_assets) and report.get("reference_commit")==reference_commit,"visual_gate_source_mismatch")
    need(report.get("proof_sha256")==_digest({k:v for k,v in report.items() if k!="proof_sha256"}),"visual_proof_hash_mismatch")
    count=len(expected_state_names)*10
    need(report.get("expected_states")==count and report.get("actual_states")==count and len(report.get("rows",[]))==count,"visual_coverage_mismatch")
    states={(t,w,s) for t in ("light","dark") for w in (390,768,800,1280,1440) for s in expected_state_names}
    need({(r.get("theme_request"),r.get("viewport"),r.get("state")) for r in report["rows"]}==states,"visual_state_set_mismatch")
    need(report.get("errors")==[] and report.get("external_requests")==0,"visual_errors_or_network")
    colors=report.get("theme_body_colors",{});need(set(colors)=={"light","dark"} and len(set(colors.values()))==2,"visual_theme_unproven")
    c=report.get("contrast",{});need(type(c.get("measured_occurrences")) is int and c["measured_occurrences"]>0,"visual_nothing_measured")
    for k in ("failed_occurrences","unknown_background_samples"):need(type(c.get(k)) is int and c[k]==0,"visual_contrast:"+k)
    for k in ("overflow_states","below24_states","unnamed_states"):need(type(report.get(k)) is int and report[k]==0,"visual_control:"+k)
    rows=report["rows"]
    need(all(type(r.get("contrastPairs")) is list and type(r.get("unknownTextBackgrounds")) is int and type(r.get("scrollWidth")) is int and type(r.get("width")) is int and type(r.get("below24")) is int and type(r.get("unnamedControls")) is int for r in rows),"visual_raw_measurement_shape")
    need(sum(len(r["contrastPairs"]) for r in rows)==c["measured_occurrences"] and sum(r["unknownTextBackgrounds"] for r in rows)==c["unknown_background_samples"],"visual_raw_contrast_mismatch")
    need(sum(r["scrollWidth"]>r["width"] for r in rows)==report["overflow_states"] and sum(r["below24"]>0 for r in rows)==report["below24_states"] and sum(r["unnamedControls"]>0 for r in rows)==report["unnamed_states"],"visual_raw_controls_mismatch")
    return {"status":report["status"],"proof_sha256":report["proof_sha256"],"state_count":count,"measured_occurrences":c["measured_occurrences"],"physical_mobile":"HOLD_EXTERNAL"}


def _receipt(output):
    path=output/"receipt.json";need(path.is_file() and not path.is_symlink() and path.stat().st_size<=MAX_OUTPUT,"e2e_receipt_missing_or_unsafe")
    try:return json.loads(path.read_bytes().decode("utf8"),object_pairs_hook=_unique,parse_constant=_const)
    except (UnicodeDecodeError,json.JSONDecodeError):raise DynamicRegistryError("e2e_report_invalid_json") from None


def _visual_failure_summary(output):
    """Allowlisted diagnostic counters only: no raw logs, exception messages or tokens."""
    try:
        report=_receipt(output)
        if type(report) is not dict:return {"receipt":"invalid"}
    except (DynamicRegistryError,OSError,ValueError,TypeError):
        return {"receipt":"unavailable"}
    summary={"receipt":"present"}
    for k in ("expected_states","actual_states","overflow_states","below24_states","unnamed_states","external_requests"):
        n=report.get(k)
        if type(n) is int and 0<=n<=1000000:summary[k]=n
    contrast=report.get("contrast")
    if type(contrast) is dict:
        summary["contrast"]={k:contrast[k] for k in ("measured_occurrences","failed_occurrences","unknown_background_samples") if type(contrast.get(k)) is int and 0<=contrast[k]<=1000000}
    phases={"bootstrap","asset_parity","welcome_focus","workspace_open","unauth_session_probe","palette","file_open","terminal","git","innovations","design","ai","workspace_focus"}
    kinds={"connection_refused","connection_reset","assertion","timeout","other"}
    details=report.get("error_details")
    if type(details) is list:
        summary["errors"]=[]
        for d in details[:10]:
            if (type(d) is dict and type(d.get("theme")) is str and d["theme"] in {"light","dark"} and
                type(d.get("viewport")) is int and d["viewport"] in {390,768,800,1280,1440} and
                type(d.get("phase")) is str and d["phase"] in phases and type(d.get("kind")) is str and
                d["kind"] in kinds and type(d.get("host_alive")) is bool):
                summary["errors"].append({k:d[k] for k in ("theme","viewport","phase","kind","host_alive")})
    return summary


def _command(root,runner,output,rc):
    try:p=subprocess.run([sys.executable,"-B","-X","utf8",runner,"--out",str(output)],cwd=str(root),env=_clean_env(),capture_output=True,timeout=TIMEOUT,check=False)
    except subprocess.TimeoutExpired:raise DynamicRegistryError("e2e_timeout") from None
    if p.returncode!=rc:
        reason=f"e2e_returncode:{runner}:{p.returncode}"
        if runner==VISUAL_RUNNER:reason+=":"+json.dumps(_visual_failure_summary(output),sort_keys=True,separators=(",",":"))
        raise DynamicRegistryError(reason)
    return _receipt(output)


def _web_binding(root,linked):
    paths=subprocess.check_output(["git","ls-files","src/ide/web"],cwd=root,text=True).splitlines()
    need(bool(paths),"visual_assets_missing")
    result={r:hashlib.sha256(_regular(root,r,linked).read_bytes()).hexdigest() for r in paths}
    commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    return result,commit


def run_e2e(root,rows,trusted_root,linked,output=None):
    root,trusted_root=root.resolve(),trusted_root.resolve();need(root==trusted_root,"dynamic_runner_root_mismatch")
    r1=_regular(root,RUNNER,linked);r2=_regular(root,VISUAL_RUNNER,linked)
    binding,head=_web_binding(root,linked)
    temporary=output is None
    parent=Path(tempfile.mkdtemp(prefix="ide-v1-e2e-")) if temporary else Path(output).resolve()
    if not temporary:parent.mkdir(parents=True,exist_ok=False)
    try:
        cases=validate_report(_command(root,RUNNER,parent/"functional",2))
        visual=validate_visual(_command(root,VISUAL_RUNNER,parent/"visual",0),binding,head)
        recheck(root,rows,linked)
        need(_web_binding(root,linked)==(binding,head),"visual_assets_changed")
        return {"status":"PASS_DYNAMIC_E2E_WITH_HOLD_EXTERNAL","returncode":2,"runner":RUNNER,"runner_sha256":hashlib.sha256(r1.read_bytes()).hexdigest(),"visual_runner_sha256":hashlib.sha256(r2.read_bytes()).hexdigest(),"cases":cases,"visual_gate":visual}
    finally:
        if temporary:shutil.rmtree(parent,ignore_errors=True)


def main():
    import design_gate_workspace as ws
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("command",choices=("replay",));p.add_argument("--project",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    try:
        root=Path(a.project).resolve();report=ws.discover(root);need("dynamic_declared" in report,"dynamic_registry_missing")
        need(not ws.new_debt(report),"new_ui_debt")
        proof=run_e2e(root,report["dynamic_declared"]["sources"],Path(__file__).resolve().parents[1],ws.linked,Path(a.out))
        need(ws.discover(root)==report,"workspace_discovery_changed")
        print(json.dumps(proof,ensure_ascii=True));return 0
    except (DynamicRegistryError,ws.gate.Hold,OSError,ValueError,subprocess.SubprocessError) as e:
        print(json.dumps({"status":"HOLD","reason":str(e)}),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
