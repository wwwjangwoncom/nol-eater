"""Independent regression for responsive evidence and verified bundle boundaries."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("design_audit", ROOT / "src/cli/design_systems_nodes.py")
design = importlib.util.module_from_spec(spec)
spec.loader.exec_module(design)


def responsive(system, layout=None):
    value = {"system": system, "viewportWidth": 800}
    if layout is not None:
        value["layout"] = layout
    return design.run(design.NODE_RESPONSIVE, value)


def rejected(fn, reason):
    try:
        fn()
    except ValueError as exc:
        assert reason in str(exc), str(exc)
    else:
        raise AssertionError("Unexpected accepted input")


def main():
    # Unknown requested properties must not become evidence of conformance.
    apple = responsive("apple-hig", {"columns": 64, "gutterPx": 500, "marginPx": 500})
    assert apple["overall"] == "HOLD"
    assert {f["check"] for f in apple["findings"] if f["status"] == "NOT_CHECKED"} == {"columns", "gutter", "margin"}
    assert responsive("apple-hig")["overall"] == "HOLD"
    assert responsive("apple-hig", {"touchTargetPx": 44})["overall"] == "PASS"
    assert responsive("apple-hig", {"columns": 64, "touchTargetPx": 40})["overall"] == "FAIL"
    assert responsive("atlassian", {"touchTargetPx": 1})["overall"] == "HOLD"
    rejected(lambda: responsive("ibm-carbon", {"platform": "fake"}), "Unknown layout.platform")
    # Verified cached data must not change through nested outputs or helpers.
    args = {"purpose": "b2b-admin-console-react"}
    baseline = design.run(design.NODE_RULE, args)
    expected_sha = baseline["result_sha256"]
    baseline["mustFollow"].append("UNVERIFIED")
    after = design.run(design.NODE_RULE, args)
    assert "UNVERIFIED" not in after["mustFollow"] and after["result_sha256"] == expected_sha
    original = design.DATA_DIR
    with tempfile.TemporaryDirectory(prefix="nol-design-audit-") as tmp:
        try:
            design.DATA_DIR = Path(tmp) / "data"
            shutil.copytree(original, design.DATA_DIR)
            design.CACHE.clear()
            rel = "tokens/material-3.tokens.json"
            path = design.DATA_DIR / rel
            good = path.read_bytes()
            bad = b"{}"
            pinned = design.bundle_manifest()
            # A returned manifest is not trusted mutable state.
            pinned["files"][rel]["sha256"] = hashlib.sha256(bad).hexdigest()
            pinned["files"][rel]["bytes"] = len(bad)
            path.write_bytes(bad)
            rejected(lambda: design.token_doc("material-3"), "size mismatch")
            path.write_bytes(good + b"x")
            rejected(lambda: design.token_doc("material-3"), "size mismatch")
            path.write_bytes(b"x" + good[1:])
            rejected(lambda: design.token_doc("material-3"), "SHA-256 mismatch")
            path.write_bytes(good)
            verified = design.token_doc("material-3")
            path.write_bytes(good + b"x")
            assert design.token_doc("material-3") == verified
            design.CACHE.clear()
            rejected(lambda: design.token_doc("material-3"), "size mismatch")
            # Suite is a manifest reference only; not a global integrity receipt.
            assert design.run(design.NODE_SUITE, {})["suite_kind"] == "reference-only"
            manifest = design.DATA_DIR / "manifest.json"
            manifest.write_bytes(manifest.read_bytes() + b"x")
            design.CACHE.clear()
            rejected(lambda: design.run(design.NODE_SUITE, {}), "size mismatch")
            assert design.run(design.NODE_A11Y, {"checks":[{"foreground":"#000","background":"#fff"}]})["overall"] == "PASS"
        finally:
            design.DATA_DIR = original
            design.CACHE.clear()
    print(json.dumps({"status":"PASS","scope":"responsive evidence, aliased output, bounded pin length, lazy verified snapshot"}))


if __name__ == "__main__":
    main()
