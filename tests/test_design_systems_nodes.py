#!/usr/bin/env python3
"""Stdlib-only tests for the seven offline design.* NOL-EATER nodes.

Deterministic, no network, zero LLM calls. Run: python3 -B tests/test_design_systems_nodes.py
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures/design_systems"
DATA = ROOT / "src/cli/design_systems_data"
MODULE = ROOT / "src/cli/design_systems_nodes.py"
CHECKS = 0

NODES = {
    "design.source_search.v1": "source_search.json",
    "design.rule_lookup.v1": "rule_lookup.json",
    "design.token_lookup.v1": "token_lookup.json",
    "design.component_select.v1": "component_select.json",
    "design.a11y_audit.v1": "a11y_audit.json",
    "design.responsive_audit.v1": "responsive_audit.json",
    "design.system_suite.v1": "system_suite.json",
}
PROTECTED = {
    "src/grader/grader_worker.mjs": "16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208",
    ".github/workflows/historical-audit.yml": "9d2d0aec8958e21f523ce3fafd86c3e2f5f7ca7cc0edb75f768b53ff0e51870d",
}


def ok(cond, message):
    global CHECKS
    CHECKS += 1
    assert cond, message


def cli(*args, expected=0):
    p = subprocess.run([sys.executable, "-B", str(ROOT / "nol.py"), *args], cwd=ROOT,
                       env={**os.environ, "PATH": ""}, capture_output=True, text=True, encoding="utf-8", timeout=30)
    data = json.loads(p.stdout)
    assert p.returncode == expected, (args, p.returncode, p.stdout[:500], p.stderr[:500])
    return data


def run_node(node, payload, expected=0):
    return cli("run", node, "--input", json.dumps(payload, ensure_ascii=False), expected=expected)


def value_of(env, expected_sha=True):
    ok(env.get("backend") == "python-automation" and env.get("extra_llm_calls") == 0, "automation envelope required")
    val = env["result"]["value"]
    canon = json.dumps(val, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if expected_sha:
        ok(hashlib.sha256(canon.encode("utf-8")).hexdigest() == env["result_sha256"], "result_sha256 must equal canonical value hash")
    return val


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_registry_and_bundle():
    import importlib.util
    listing = cli("list", "--automation")
    ids = {n["id"] for n in listing["nodes"]}
    ok(set(NODES) <= ids, "all seven design nodes must be registered in nol.py --automation")
    pin = listing["automation_source_sha256"]["design_systems_nodes.py"]
    ok(pin == sha(MODULE), "module pin must equal file SHA-256")
    for node in NODES:
        desc = cli("inspect", node)
        ok(desc["id"] == node and desc["source_sha256"] == pin, "inspect id/pin")
        ok(desc["capabilities"] and not any(desc["capabilities"].values()), "all capabilities must be false")
        ok(desc["extra_llm_calls"] == 0, "zero LLM calls")
    bad = cli("inspect", "design.not_a_node.v1", expected=1)
    ok(bad["error"]["code"] == "UNKNOWN_NODE", "unknown design node rejected")
    # bundle manifest pin + every file hash/bytes matches manifest; no unpinned files
    spec = importlib.util.spec_from_file_location("dsn_mod", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ok(mod.MANIFEST_SHA256 == sha(DATA / "manifest.json"), "bundle manifest pin")
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    on_disk = {p.relative_to(DATA).as_posix() for p in DATA.rglob("*") if p.is_file() and p.name != "manifest.json"}
    ok(on_disk == set(manifest["files"]), "bundle files exactly match manifest")
    for rel, meta in manifest["files"].items():
        ok(sha(DATA / rel) == meta["sha256"] and (DATA / rel).stat().st_size == meta["bytes"], "bundle file hash " + rel)
    ok(set(manifest["systems"]) == {"apple-hig", "material-3", "fluent-2", "ibm-carbon", "atlassian", "ant-design"}, "six systems in bundle manifest")
    # protected files untouched
    for rel, digest in PROTECTED.items():
        ok(sha(ROOT / rel) == digest, "protected file unchanged: " + rel)
    try:
        p = subprocess.run(["git", "diff", "--name-only", "main...HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=20)
        if p.returncode == 0:
            changed = [x for x in p.stdout.split() if x]
            # PR9 prohibited any UI edits. The owner separately authorized the
            # Carbon dogfood migration: only these four presentation assets may change.
            approved_ui = {"src/ui/index.html", "src/ui/styles.css", "src/ui/workflow.css", "src/ui/workflow.html"}
            for path in changed:
                ok(not path.startswith(("src/engine/", "src/grader/", ".github/workflows/historical-audit.yml")), "protected path changed: " + path)
                if path.startswith("src/ui/"):
                    ok(path in approved_ui, "UI change outside authorized presentation scope: " + path)
    except (OSError, subprocess.SubprocessError):
        pass


def test_fixtures_and_determinism():
    for node, name in NODES.items():
        payload = json.loads((FIX / name).read_text(encoding="utf-8"))
        a = run_node(node, payload)
        b = run_node(node, payload)
        va = value_of(a)
        ok(a["result_sha256"] == b["result_sha256"] and va == b["result"]["value"], "deterministic replay: " + node)
        ok(va["node"] == node and va["extra_llm_calls"] == 0, "node echo: " + node)


def test_source_search():
    v = value_of(run_node("design.source_search.v1", json.loads((FIX / "source_search.json").read_text(encoding="utf-8"))))
    ok(v["total_matches"] == 29 and v["returned"] == 3 and len(v["matches"]) == 3, "fixture counts")
    ok(v["matches"][0]["url"] == "https://m3.material.io/components/all-buttons", "top match")
    ok(all(m["url"].startswith("https://") for m in v["matches"]), "https urls")
    v2 = value_of(run_node("design.source_search.v1", {"query": {"topic": "accessibility", "system": "material-3"}, "limit": 50}))
    ok(v2["total_matches"] > 0 and all(m["topic"] == "accessibility" for m in v2["matches"]), "topic filter")
    v3 = value_of(run_node("design.source_search.v1", {"query": {"keyword": "color"}, "limit": 20}))
    ok(len({m["system"] for m in v3["matches"]}) >= 3, "cross-system keyword search")
    ok(all(m["score"] > 0 for m in v3["matches"]), "positive scores")
    run_node("design.source_search.v1", {"query": {}}, expected=1)
    run_node("design.source_search.v1", {"query": {"system": "nope"}}, expected=1)
    run_node("design.source_search.v1", {"query": {"topic": "nope"}}, expected=1)
    run_node("design.source_search.v1", [], expected=1)


def test_rule_lookup():
    expected = {"ios-native-app": ("apple-hig", None), "macos-native-app": ("apple-hig", None),
                "android-native-app": ("material-3", None), "cross-platform-mobile-web": ("material-3", "fluent-2"),
                "microsoft-ecosystem-web": ("fluent-2", None), "ibm-enterprise-console": ("ibm-carbon", "ant-design"),
                "team-collaboration-app": ("atlassian", "fluent-2"), "b2b-admin-console-react": ("ant-design", "ibm-carbon"),
                "data-dense-dashboard": ("ant-design", "ibm-carbon"), "internal-tool-fast": ("ant-design", "fluent-2")}
    for purpose, (base, fb) in expected.items():
        v = value_of(run_node("design.rule_lookup.v1", {"purpose": purpose}))
        ok(v["matched"] is True and v["baseSystem"] == base and v["fallback"] == fb, "purpose " + purpose)
        ok(v["doNotMix"] and v["mustFollow"] and v["mixingPolicy"]["default"] == "single-base-system", "policy present")
    for alias, base in [("관리자 페이지", "ant-design"), ("Jira", "atlassian"), ("팀즈", "fluent-2"), ("flutter", "material-3"), ("아이폰 앱", "apple-hig")]:
        v = value_of(run_node("design.rule_lookup.v1", {"purpose": alias}))
        ok(v["matched"] and v["baseSystem"] == base, "alias " + alias)
    f = value_of(run_node("design.rule_lookup.v1", json.loads((FIX / "rule_lookup.json").read_text(encoding="utf-8"))))
    ok(f["baseSystem"] == "ant-design" and f["systemStatus"] == "verified", "fixture rule")
    plat = value_of(run_node("design.rule_lookup.v1", {"purpose": "zzz-unknown", "platform": "ios"}))
    ok(plat["matched"] and plat["baseSystem"] == "apple-hig", "platform inference")
    miss = value_of(run_node("design.rule_lookup.v1", {"purpose": "zzz-unknown"}))
    ok(miss["matched"] is False and len(miss["availablePurposes"]) == 10, "no-match listing")
    warn = value_of(run_node("design.rule_lookup.v1", {"purpose": "ios-native-app", "platform": "android"}))
    ok("platformWarning" in warn, "platform mismatch warning")
    run_node("design.rule_lookup.v1", {"purpose": ""}, expected=1)


def test_token_lookup():
    m3 = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "color", "theme": "light", "limit": 100}))
    ok(m3["tokens"]["primary"] == "#6750a4" and m3["count"] == 49, "m3 light primary")
    m3d = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "color", "theme": "dark", "limit": 100}))
    ok(m3d["tokens"]["primary"] == "#d0bcff", "m3 dark primary")
    m3s = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "shape"}))
    ok(m3s["tokens"]["corner-medium"] == "12px" and m3s["count"] == 12, "m3 shape")
    m3t = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "typography", "name": "body-large"}))
    ok(m3t["tokens"]["body-large.fontSize"] == "1rem" and m3t["tokens"]["body-large.lineHeight"] == "1.5rem", "m3 typography")
    ok(len(value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "breakpoints"}))["tokens"]) == 5, "m3 breakpoints")
    m3n = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "color", "name": "primary"}))
    ok(m3n["count"] >= 5 and all("primary" in k for k in m3n["tokens"]), "name filter")

    fl = value_of(run_node("design.token_lookup.v1", {"system": "fluent-2", "kind": "color", "theme": "webLight", "limit": 200}))
    ok(fl["tokens"]["colorNeutralForeground1"] == "#242424" and fl["count"] == 164, "fluent light")
    fd = value_of(run_node("design.token_lookup.v1", {"system": "fluent-2", "kind": "color", "theme": "webDark", "limit": 200}))
    ok(fd["tokens"]["colorNeutralForeground1"] == "#ffffff", "fluent dark")
    fs = value_of(run_node("design.token_lookup.v1", {"system": "fluent-2", "kind": "spacing"}))
    ok(fs["tokens"]["spacingHorizontalM"] == "12px" and fs["count"] == 11, "fluent spacing")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "fluent-2", "kind": "shape"}))["tokens"]["borderRadiusMedium"] == "4px", "fluent radius")
    ok(len(value_of(run_node("design.token_lookup.v1", {"system": "fluent-2", "kind": "breakpoints"}))["tokens"]) == 6, "fluent breakpoints")

    cw = value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "white", "limit": 200}))
    ok(cw["count"] == 234 and cw["returned"] == 200, "carbon white count/limit")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "white", "name": "background", "limit": 20}))["tokens"]["background"] == "#ffffff", "carbon white background")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "white", "name": "text-primary"}))["tokens"]["text-primary"] == "#161616", "carbon white text-primary")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "white", "name": "focus"}))["tokens"]["focus"] == "#0f62fe", "carbon white focus")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "g10"}))["tokens"]["background"] == "#f4f4f4", "carbon g10")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "color", "theme": "g100", "name": "text-primary"}))["tokens"]["text-primary"] == "#f4f4f4", "carbon g100")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "radius", "name": "border-radius-08"}))["tokens"]["border-radius.border-radius-08"] == "0.5rem", "carbon radius")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "motion", "name": "fast-01"}))["tokens"]["durations.fast-01"] == "70ms", "carbon motion")
    ok(len(value_of(run_node("design.token_lookup.v1", {"system": "ibm-carbon", "kind": "breakpoints"}))["tokens"]) == 5, "carbon breakpoints")

    al = value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "color", "theme": "light", "limit": 200}))
    ok(al["count"] == 477 and al["returned"] == 200, "atlassian light count/limit")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "color", "theme": "light", "name": "color.text"}))["tokens"]["color.text"] == "#292A2E", "atlassian light color.text")
    ad = value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "color", "theme": "dark", "name": "color.text"}))
    ok(ad["tokens"]["color.text"] == "#CECFD2", "atlassian dark")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "shape", "name": "radius.xsmall"}))["tokens"]["radius.xsmall"] == "2px", "atlassian shape")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "spacing", "name": "space.100"}))["tokens"]["space.100"] == "8px", "atlassian spacing")
    ok("Atlassian Sans" in value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "typography", "name": "font.heading.large"}))["tokens"]["font.heading.large"], "atlassian typography")
    ok(len(value_of(run_node("design.token_lookup.v1", {"system": "atlassian", "kind": "breakpoints"}))["tokens"]) == 6, "atlassian breakpoints")

    an = value_of(run_node("design.token_lookup.v1", {"system": "ant-design", "kind": "color"}))
    ok(an["tokens"]["primary"] == "#1677FF" and an["count"] == 26, "ant color")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ant-design", "kind": "spacing"}))["tokens"]["sm"] == "8px", "ant spacing")
    ok(value_of(run_node("design.token_lookup.v1", {"system": "ant-design", "kind": "shape"}))["tokens"]["DEFAULT"] == "6px", "ant radius")
    ok(len(value_of(run_node("design.token_lookup.v1", {"system": "ant-design", "kind": "breakpoints"}))["tokens"]) == 7, "ant breakpoints")

    ap = value_of(run_node("design.token_lookup.v1", {"system": "apple-hig", "kind": "typography", "name": "Body."}))
    ok(ap["tokens"]["Body.sizePt"] == 17 and ap["tokens"]["Body.leadingPt"] == 22, "apple dynamic type body")
    apb = value_of(run_node("design.token_lookup.v1", {"system": "apple-hig", "kind": "breakpoints"}))
    ok(apb["count"] == 0 and "브레이크포인트" in apb["note"], "apple has no numeric breakpoints")
    apc = value_of(run_node("design.token_lookup.v1", {"system": "apple-hig", "kind": "color"}))
    ok("system-defined colors" in apc["tokens"]["summary"], "apple color rule summary")

    allm3 = value_of(run_node("design.token_lookup.v1", {"system": "material-3", "kind": "all"}))
    ok(allm3["counts"]["color"] == 49 and len(allm3["officialSources"]) >= 2, "kind all summary")
    run_node("design.token_lookup.v1", {"system": "nope"}, expected=1)
    run_node("design.token_lookup.v1", {"system": "material-3", "kind": "nope"}, expected=1)
    run_node("design.token_lookup.v1", {"system": "material-3", "kind": "color", "theme": "neon"}, expected=1)


def test_component_select():
    f = value_of(run_node("design.component_select.v1", json.loads((FIX / "component_select.json").read_text(encoding="utf-8"))))
    ok(f["matches"][0]["id"] == "text-field" and f["total_matches"] == 12 and f["rolesDetected"] == ["input"], "fixture component")
    ok(len(f["antiPatterns"]) >= 3, "antiPatterns present")
    ko = value_of(run_node("design.component_select.v1", {"need": "탭", "system": "atlassian", "limit": 3}))
    ok(ko["matches"][0]["id"] == "tabs", "korean synonym tab")
    btn = value_of(run_node("design.component_select.v1", {"need": "확인 버튼", "platform": "android", "limit": 3}))
    ok(btn["resolvedSystems"] == ["material-3"] and any(m["id"] in ("buttons", "button") or "button" in m["id"] for m in btn["matches"]), "platform android mapping")
    chart = value_of(run_node("design.component_select.v1", {"need": "차트", "system": "apple-hig"}))
    ok(chart["matches"][0]["id"] == "charts", "apple charts")
    modal = value_of(run_node("design.component_select.v1", {"need": "modal", "platform": "web", "limit": 5}))
    ok(len(modal["resolvedSystems"]) == 5 and "웹 후보 5개" in modal["note"] and len({m["system"] for m in modal["matches"]}) >= 3, "web multi-system")
    ok(any(m["system"] == "ant-design" and m["id"] == "modal" for m in modal["matches"]), "ant modal in web results")
    none = value_of(run_node("design.component_select.v1", {"need": "냉장고", "system": "ant-design"}))
    ok(none["total_matches"] == 0 and "일치하는 컴포넌트가 없다" in none["note"], "no-match note")
    run_node("design.component_select.v1", {"need": "button"}, expected=1)
    run_node("design.component_select.v1", {"need": "button", "platform": "moon"}, expected=1)


def test_a11y_audit():
    v = value_of(run_node("design.a11y_audit.v1", json.loads((FIX / "a11y_audit.json").read_text(encoding="utf-8"))))
    pairs = {p["id"]: p for p in v["colorPairs"]}
    ok(pairs["ant-white-on-primary"]["ratio"] == 4.1 and pairs["ant-white-on-primary"]["passAA"] is False, "ant primary fails AA normal text")
    ok(pairs["black-on-white"]["ratio"] == 21.0 and pairs["black-on-white"]["passAA"] and pairs["black-on-white"]["passAAA"], "21:1 passes AAA")
    ok(pairs["border-subtle"]["ratio"] == 1.61 and pairs["border-subtle"]["passAA"] is False and pairs["border-subtle"]["passAAA"] is None, "ui non-text 3:1")
    ok(v["summary"] == {"pairs": 3, "passAA": 1, "failAA": 2, "failAAA": 1, "uiChecks": 4, "uiFail": 0}, "fixture summary")
    ok(v["overall"] == "FAIL", "overall fail due to contrast")
    large = value_of(run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#767676", "background": "#ffffff", "textSize": "large"}]}))
    ok(large["colorPairs"][0]["ratio"] == 4.54 and large["colorPairs"][0]["passAA"] and large["colorPairs"][0]["passAAA"], "large text thresholds")
    sh = value_of(run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#fff", "background": "#000"}]}))
    ok(sh["colorPairs"][0]["ratio"] == 21.0, "short hex accepted")
    ui_fail = value_of(run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#000000", "background": "#ffffff"}],
                                                         "ui": {"focusVisible": False, "keyboardReachable": True, "ariaLabel": True, "touchTargetPx": 32, "platform": "apple"}}))
    ok(ui_fail["overall"] == "FAIL" and sum(1 for c in ui_fail["uiChecks"] if c["status"] == "FAIL") == 2, "apple 44pt + focus fail")
    ui_pass = value_of(run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#000000", "background": "#ffffff"}],
                                                          "ui": {"focusVisible": True, "keyboardReachable": True, "ariaLabel": True, "touchTargetPx": 44, "platform": "apple"}}))
    ok(ui_pass["overall"] == "PASS" and ui_pass["uiChecks"][-1]["status"] == "PASS", "apple 44pt pass")
    android = value_of(run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#000000", "background": "#ffffff"}],
                                                          "ui": {"touchTargetPx": 47, "platform": "android"}}))
    ok(android["overall"] == "FAIL" and android["uiChecks"][0]["minPx"] == 48, "android 48dp threshold")
    run_node("design.a11y_audit.v1", {"checks": []}, expected=1)
    run_node("design.a11y_audit.v1", {"checks": [{"foreground": "red", "background": "#fff"}]}, expected=1)
    run_node("design.a11y_audit.v1", {"checks": [{"foreground": "#000000", "background": "#ffffff", "textSize": "huge"}]}, expected=1)


def test_responsive_audit():
    f = value_of(run_node("design.responsive_audit.v1", json.loads((FIX / "responsive_audit.json").read_text(encoding="utf-8"))))
    ok(f["breakpoint"]["name"] == "md" and f["overall"] == "PASS" and len(f["findings"]) == 5, "carbon md fixture")
    ok(all(x["status"] == "PASS" for x in f["findings"]), "all carbon md checks pass")
    bad = value_of(run_node("design.responsive_audit.v1", {"system": "ibm-carbon", "viewportWidth": 800, "layout": {"columns": 16, "gutterPx": 20, "marginPx": 32}}))
    fails = {x["check"] for x in bad["findings"] if x["status"] == "FAIL"}
    ok(bad["overall"] == "FAIL" and fails == {"columns", "gutter", "margin"}, "carbon mismatch fails")
    widths = {319: "sm", 320: "sm", 671: "sm", 672: "md", 1055: "md", 1056: "lg", 1312: "xlg", 1584: "max", 3000: "max"}
    for w, name in widths.items():
        v = value_of(run_node("design.responsive_audit.v1", {"system": "ibm-carbon", "viewportWidth": w}))
        ok(v["breakpoint"]["name"] == name, f"carbon {w} -> {name}")
    ok(value_of(run_node("design.responsive_audit.v1", {"system": "ant-design", "viewportWidth": 1440, "layout": {"columns": 24, "gutterPx": 24}}))["overall"] == "PASS", "ant xl pass")
    ant_bad = value_of(run_node("design.responsive_audit.v1", {"system": "ant-design", "viewportWidth": 1440, "layout": {"columns": 16, "gutterPx": 20}}))
    ok(ant_bad["breakpoint"]["name"] == "xl" and ant_bad["overall"] == "FAIL", "ant fails columns/gutter")
    ok(value_of(run_node("design.responsive_audit.v1", {"system": "ant-design", "viewportWidth": 1920}))["breakpoint"]["name"] == "xxxl", "ant xxxl")
    m3 = value_of(run_node("design.responsive_audit.v1", {"system": "material-3", "viewportWidth": 500, "layout": {"columns": 4, "touchTargetPx": 44}}))
    ok(m3["breakpoint"]["name"] == "compact" and {x["check"] for x in m3["findings"] if x["status"] == "FAIL"} == {"touch_target"}, "m3 compact 48dp")
    ok(value_of(run_node("design.responsive_audit.v1", {"system": "material-3", "viewportWidth": 500, "layout": {"columns": 4, "touchTargetPx": 48}}))["overall"] == "PASS", "m3 48dp pass")
    for w, name in [(1023, "large"), (1024, "x-large"), (1366, "xx-large"), (1919, "xx-large"), (1920, "xxx-large")]:
        v = value_of(run_node("design.responsive_audit.v1", {"system": "fluent-2", "viewportWidth": w}))
        ok(v["breakpoint"]["name"] == name, f"fluent {w} -> {name}")
    ok(value_of(run_node("design.responsive_audit.v1", {"system": "fluent-2", "viewportWidth": 800, "layout": {"gutterPx": 13}}))["overall"] == "FAIL", "fluent ramp rejects 13px")
    ok(value_of(run_node("design.responsive_audit.v1", {"system": "fluent-2", "viewportWidth": 800, "layout": {"gutterPx": 16}}))["overall"] == "PASS", "fluent ramp accepts 16px")
    for w, name in [(479, "xxs"), (480, "xs"), (768, "sm"), (1024, "md"), (1440, "lg"), (1768, "xl")]:
        v = value_of(run_node("design.responsive_audit.v1", {"system": "atlassian", "viewportWidth": w}))
        ok(v["breakpoint"]["name"] == name, f"atlassian {w} -> {name}")
    apple = value_of(run_node("design.responsive_audit.v1", {"system": "apple-hig", "viewportWidth": 390, "layout": {"touchTargetPx": 44}}))
    ok(apple["breakpoint"] is None and apple["overall"] == "PASS" and apple["findings"][0]["status"] == "INFO", "apple size-class note + 44pt pass")
    apple_bad = value_of(run_node("design.responsive_audit.v1", {"system": "apple-hig", "viewportWidth": 390, "layout": {"touchTargetPx": 40}}))
    ok(apple_bad["overall"] == "FAIL", "apple 40pt fails")
    run_node("design.responsive_audit.v1", {"system": "nope", "viewportWidth": 800}, expected=1)
    run_node("design.responsive_audit.v1", {"system": "ibm-carbon", "viewportWidth": 0}, expected=1)


def test_suite_reference_only():
    v = value_of(run_node("design.system_suite.v1", {"action": "list"}))
    ok(v["suite_kind"] == "reference-only" and v["detachable"] is True, "suite is reference-only")
    leaf = ["design.source_search.v1", "design.rule_lookup.v1", "design.token_lookup.v1", "design.component_select.v1", "design.a11y_audit.v1", "design.responsive_audit.v1"]
    ok([n["id"] for n in v["nodes"]] == leaf and len(v["graph"]["edges"]) == 5, "suite references six leaf nodes")
    ok(all(n["kind"] == "leaf-node-reference" and n["detachable"] for n in v["nodes"]), "leaf reference flags")
    ok(set(v) <= {"node", "schema", "suite_kind", "action", "detachable", "nodes", "graph", "detachPolicy", "dataBundle", "extra_llm_calls", "result_sha256"}, "suite carries no duplicated logic data")
    ok(v["dataBundle"]["manifest_sha256"] == sha(DATA / "manifest.json") and len(v["dataBundle"]["systems"]) == 6, "suite bundle ref")
    plan = value_of(run_node("design.system_suite.v1", json.loads((FIX / "system_suite.json").read_text(encoding="utf-8"))))
    ok(len(plan["steps"]) == 6 and [s["node"] for s in plan["steps"]] == leaf, "plan order")
    for step in plan["steps"]:
        env = run_node(step["node"], step["exampleInput"])
        ok(value_of(env)["node"] == step["node"], "suite example input actually runs: " + step["node"])
    run_node("design.system_suite.v1", {"action": "explode"}, expected=1)


def main():
    tests = [test_registry_and_bundle, test_fixtures_and_determinism, test_source_search, test_rule_lookup,
             test_token_lookup, test_component_select, test_a11y_audit, test_responsive_audit, test_suite_reference_only]
    for t in tests:
        t()
        print("PASS", t.__name__)
    print(json.dumps({"status": "PASS", "test_groups": len(tests), "assertions": CHECKS, "nodes": len(NODES),
                      "runtime_extra_llm_calls": 0, "network_calls": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
