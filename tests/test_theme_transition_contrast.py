"""Actual per-frame demo shell theme contrast. Exact reviewed offline assets only.
This is a focused browser regression, not a full WCAG certification."""
import argparse, json, os, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if not __debug__:raise RuntimeError("optimized execution refused")

def must(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def lum(value):
    m = re.fullmatch(r"rgb\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)", value)
    must(m is not None, "unsupported_or_transparent_shell_color:" + value)
    rgb = [int(n) / 255 for n in m.groups()]
    must(all(0 <= x <= 1 for x in rgb), "invalid_shell_color")
    return sum(w * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) for x,w in zip(rgb, (.2126,.7152,.0722)))

def ratio(foreground, background):
    f,b = lum(foreground), lum(background)
    return (max(f,b)+.05)/(min(f,b)+.05)

FRAME_PROBE = """async (kind)=>{
 const selectors='.topbar .nav-btn,.topbar .util-btn,.topbar .gh-star,.topbar .nol-theme-toggle';
 const controls=[...document.querySelectorAll(selectors)];
 const snapshot=()=>controls.map(e=>{const s=getComputedStyle(e);
  return {id:e.id||e.className,foreground:s.color,background:s.backgroundColor,transition:s.transitionProperty,duration:s.transitionDuration};});
 const rows=[],start=performance.now();
 if(kind==='high')document.querySelector('#btnContrast').click();
 else document.querySelector('.nol-theme-toggle input').click();
 rows.push({elapsed_ms:performance.now()-start,controls:snapshot()});
 await new Promise(resolve=>{const loop=()=>{rows.push({elapsed_ms:performance.now()-start,controls:snapshot()});
  if(performance.now()-start>=320)resolve();else requestAnimationFrame(loop)};requestAnimationFrame(loop)});
 return rows;
}"""
EXPECTED={"btnAgent","btnCmdPalette","btnCompare","btnContrast","btnLang","btnLiveWire","btnLod100k","btnModels","btnOverview","btnPlugin","btnResources"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project",type=Path,default=ROOT)
    p.add_argument("--expected-source-commit",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--expect-failure",action="store_true",help="Explicit proof-only baseline negative; never production PASS.")
    args=p.parse_args()
    sys.path.insert(0,str(args.project.resolve(strict=True)/"tools"))
    import design_dynamic_replay as replay
    must(re.fullmatch(r"[a-f0-9]{40}",args.expected_source_commit) is not None,"full_reviewed_sha_required")
    profile,snapshot=replay.load_snapshot(args.project.resolve(strict=True))
    must(profile["source_commit"]==args.expected_source_commit,"reviewed_source_mismatch")
    results=[];failures=[]
    with sync_playwright() as pw:
        exe=Path(os.environ.get("NOL_CHROMIUM",pw.chromium.executable_path))
        if not exe.is_file():
            exe=next((x for x in [Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Google/Chrome/Application/chrome.exe",Path("/usr/bin/chromium"),Path("/usr/bin/google-chrome"),Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")] if x.is_file()),None)
        must(exe is not None,"chromium_unavailable")
        safe_env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","PATH","USERPROFILE","HOME","LOCALAPPDATA","APPDATA","LANG","LC_ALL"}}
        browser=pw.chromium.launch(executable_path=str(exe),headless=True,env=safe_env,args=["--disable-background-networking","--disable-sync","--disable-extensions"])
        version=browser.version
        try:
            for width in replay.WIDTHS:
                ctx,page,blocked,errors,downloads,popups=replay.configure_context(browser,snapshot,width,mobile=width==390)
                try:
                    replay.ready(page)
                    page.wait_for_function("()=>window.demoState.animation_state==='settled'")
                    for kind in ("white","dark","high"):
                        frames=page.evaluate(FRAME_PROBE,kind)
                        must(len(frames)>=2,"no_animation_frame_observation")
                        count=0;minimum=99.
                        for frame in frames:
                            ctr=frame["controls"]
                            ids=[v["id"] for v in ctr]
                            must(len(ids)==13 and len(ids)==len(set(ids)) and set(ids)==EXPECTED|{"gh-star","nol-theme-toggle"},"header_control_inventory_mismatch")
                            for v in ctr:
                                r=ratio(v["foreground"],v["background"]);v["ratio"]=round(r,6);minimum=min(minimum,r)
                                if v["id"] in EXPECTED:
                                    if v["transition"]!="border-color":
                                        failures.append({"width":width,"toggle":kind,"kind":"non_atomic_header_transition","id":v["id"],"transition":v["transition"]})
                                if r<4.5:
                                    failures.append({"width":width,"toggle":kind,"kind":"contrast_below_AA","elapsed_ms":frame["elapsed_ms"],**v})
                                    count+=1
                        results.append({"width":width,"toggle":kind,"frames":len(frames),"min_ratio":round(minimum,6),"contrast_failures":count,"raw":frames})
                        page.wait_for_timeout(50)
                    must(not blocked and not errors and not downloads and not popups,"unexpected_dynamic_traffic_or_browser_error")
                finally:
                    ctx.close()
        finally:
            browser.close()
    must(len(results)==15 and {(r["width"],r["toggle"]) for r in results}=={(w,k) for w in (390,768,800,1280,1440) for k in ("white","dark","high")},"theme_state_inventory_mismatch")
    actual_contrast_failures=sum(f["kind"]=="contrast_below_AA" for f in failures)
    status=("EXPECTED_FAILURE_PROOF_ONLY" if args.expect_failure and actual_contrast_failures else "FAIL") if (failures or args.expect_failure) else "PASS_SCOPED"
    receipt={"schema":"nol.shell-theme.frame-contrast.v1","status":status, "source_commit":profile["source_commit"],"browser":version,"scope":"Actual per-frame shell color transitions at five emulated widths; desktop/mobile physical devices and other UI not certified.","runtime_llm_calls":0,"failures":failures,"results":results}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open("x",encoding="utf8") as f:json.dump(receipt,f,indent=2)
    print(json.dumps({k:v for k,v in receipt.items() if k not in ("failures","results")}|{"failed_samples":len(failures),"min_ratio":min(r["min_ratio"] for r in results),"states":len(results),"frames":sum(r["frames"] for r in results)}))
    if args.expect_failure:must(actual_contrast_failures>0,"baseline_negative_did_not_reproduce")
    else:must(not failures,"atomic_theme_contrast_regression_failed")
if __name__=="__main__":main()
