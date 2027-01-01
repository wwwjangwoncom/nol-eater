"""Independently verify exact expanded IDE browser proof; recompute observed contrast with existing NOL node."""
import argparse, copy, hashlib, json, subprocess
from pathlib import Path
from ide_v1_design_registry import validate_visual, need, DynamicRegistryError, _unique, _const
from design_dynamic_replay import contrast

# Explicit fixed acceptance contract. A change to the test scope requires a reviewed update here.
STATES = ("welcome","palette","file_open","terminal","git","innovations","design","ai",
          "session_saved","session_offer","session_restore_conflict","session_cleared",
          "project_search","project_preview","test_discovered","test_result",
          "debugger_describe","debugger_paused","debugger_step","debugger_finished",
          "extensions_catalog","extensions_consent_hold","extensions_run_result","extensions_detached",
          "lsp_commands","lsp_diagnostics","lsp_definition","lsp_references","lsp_completion","lsp_rename_preview",
          "ts_definition","ts_diagnostics","js_definition","js_references","css_diagnostics","html_completion","rust_definition",
          "js_debugger_describe","js_debugger_paused","js_debugger_step","js_debugger_stopped","nol_format","nol_diagnostic",
          "rust_debugger_describe","rust_debugger_paused","rust_debugger_step","rust_debugger_finished","editor_keyboard_exit",
          "snapshot_built","snapshot_candidates","snapshot_stale_hold","snapshot_refreshed","snapshot_navigate","snapshot_cleared",
          "lsp_format_preview","lsp_format_applied","lsp_completion_preview",
          "fabric_inspector","fabric_connections","fabric_registry")

def sha(data): return hashlib.sha256(data).hexdigest()

def binding(root):
    files=subprocess.check_output(["git","ls-files","src/ide"],cwd=root,text=True).splitlines()
    need(bool(files),"missing_ide_source")
    result={}
    for name in files:
        path=root/name
        need(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root),"unsafe_source")
        stored=subprocess.check_output(["git","show","HEAD:"+name],cwd=root)
        need(len(stored)<=20_000_000 and path.read_bytes()==stored,"source_bytes_changed")
        result[name]=sha(stored)
    return result,subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()

def verify(root, receipt):
    root=root.resolve(strict=True)
    need(receipt.is_file() and not receipt.is_symlink() and receipt.stat().st_size<=64_000_000,"invalid_receipt_file")
    report=json.loads(receipt.read_bytes().decode("utf8"),object_pairs_hook=_unique,parse_constant=_const)
    assets,head=binding(root)
    need(len(STATES)==60 and type(report.get("state_keys")) is list and len(report["state_keys"])==60 and set(report["state_keys"])==set(STATES),"expanded_coverage_contract")
    for key,name in (("probe_sha256","tests/ide/test_ide_v11_design_replay.py"),("measurement_helper_sha256","tools/design_dynamic_replay.py")):
        raw=subprocess.check_output(["git","show","HEAD:"+name],cwd=root)
        need((root/name).read_bytes()==raw and report.get(key)==sha(raw),"expanded_probe_mismatch")
    result=validate_visual(report,assets,head,STATES)
    # Recompute every observed color pair via locked design.a11y_audit.v1; do not trust aggregate status.
    recomputed=contrast(copy.deepcopy(report["rows"]))
    need(recomputed==report["contrast"],"expanded_contrast_receipt_mismatch")
    need(recomputed["failed_occurrences"]==recomputed["unknown_background_samples"]==0,"expanded_contrast_gate")
    need(binding(root)==(assets,head),"expanded_source_changed_during_verify")
    return {**result,"reference_commit":head,"runtime_llm_calls":0,"node_receipt_sha256":recomputed["node_receipt_sha256"],"product_release_status":"HOLD_PHYSICAL_MOBILE"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--project",type=Path,required=True);p.add_argument("--receipt",type=Path,required=True);a=p.parse_args()
    try: print(json.dumps(verify(a.project,a.receipt),ensure_ascii=True));return 0
    except (DynamicRegistryError,OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as e:
        print(json.dumps({"status":"HOLD","reason":type(e).__name__}));return 1
if __name__=="__main__":raise SystemExit(main())
