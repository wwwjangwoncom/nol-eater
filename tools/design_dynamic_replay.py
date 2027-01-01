#!/usr/bin/env python3
"""Trusted replay of one reviewed dynamic NOL public demo, not a generic JS sandbox."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

import design_gate as gate

ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(__file__).with_name("design_dynamic_profile.json")
PROFILE_SHA = "8fbca592731df214e140cc9bb52d9b945e8e268231bd96af6dc074b08ece2d5a"
SVG_PROBE = Path(__file__).with_name("design_svg_contrast_probe.mjs")
SVG_PROBE_SHA = "dbdbdc8a4500f7554015c78dda2153fde21d795942eed831f0f68ddd7c450dbe"
ORIGIN = "http://nol-dynamic.invalid"
ENTRY = "docs/demo/index.html"
WIDTHS = (390, 768, 800, 1280, 1440)
MIME = {".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",
        ".mjs":"text/javascript; charset=utf-8",".json":"application/json; charset=utf-8"}
# Caller-supplied paths, code, URLs, selectors or state expressions are never accepted.
FILE_COUNT = 20
MAX_PINNED_FILE = 2_000_000


class ReplayHold(ValueError):
    pass


def must(ok, reason):
    if not ok:
        raise ReplayHold(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def linked(path):
    try:
        stat = os.lstat(path)
    except OSError:
        return True
    return bool(getattr(stat,"st_file_attributes",0)&0x400) or path.is_symlink()


def load_snapshot(root):
    root = root.resolve(strict=True)
    must(not linked(PROFILE) and PROFILE.stat().st_size < 50000, "profile_missing_or_unsafe")
    raw = PROFILE.read_bytes()
    must(sha(raw) == PROFILE_SHA, "reviewed_profile_pin_mismatch")
    profile = json.loads(raw)
    must(profile["schema"] == "nol.dynamic-reviewed-profile.v1" and profile["entrypoint"] == ENTRY, "invalid_reviewed_profile")
    files = profile["files"]
    must(len(files) == FILE_COUNT and ENTRY in files, "reviewed_profile_inventory")
    snapshot = {}
    for rel, meta in sorted(files.items()):
        must(re.fullmatch(r"docs/[A-Za-z0-9_/.-]+", rel) and ".." not in Path(rel).parts and Path(rel).suffix in MIME,
             "unsafe_profile_path")
        path = root / rel
        must(path.is_file() and path.resolve().is_relative_to(root), "profile_asset_missing")
        for p in (path,*path.parents):
            if p == root:
                break
            must(not linked(p), "profile_asset_reparse")
        size = meta["bytes"]
        must(type(size) is int and 0 < size <= MAX_PINNED_FILE, "profile_asset_size")
        with path.open("rb") as f:
            data=f.read(size+1)
        # Mandatory exact metadata, no "expected and" missing-pin bypass.
        must(len(data)==size and sha(data)==meta["sha256"], "reviewed_asset_SHA_mismatch:"+rel)
        snapshot["/"+rel]=(data,MIME[Path(rel).suffix])
    return profile,snapshot


def routed_asset(snapshot, method, url):
    u=urlsplit(url)
    if method != "GET" or u.scheme!="http" or u.netloc!="nol-dynamic.invalid" or u.query or u.fragment:
        return None
    return snapshot.get(u.path)


def configure_context(browser, snapshot, width, mobile=False):
    ctx=browser.new_context(viewport={"width":width,"height":844 if mobile else 900},
                            device_scale_factor=1, is_mobile=mobile, has_touch=mobile,
                            java_script_enabled=True, service_workers="block", accept_downloads=False,
                            color_scheme="dark", ignore_https_errors=False)
    blocked=[]; errors=[]; downloads=[]; popups=[]
    def route(r):
        asset=routed_asset(snapshot,r.request.method,r.request.url)
        if asset is None:
            blocked.append({"kind":"blocked_request","method":r.request.method})
            r.abort("blockedbyclient")
            return
        data,ctype=asset
        r.fulfill(status=200,body=data,headers={"Content-Type":ctype,"Cache-Control":"no-store",
                   "X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer"})
    ctx.route("**/*",route)
    # WebSocket traffic is blocked independently of HTTP route policy.
    must(hasattr(ctx,"route_web_socket"),"websocket_blocker_unavailable")
    def ws(route):
        blocked.append({"kind":"blocked_websocket"})
        route.close(code=1008,reason="blocked")
    ctx.route_web_socket("**/*",ws)
    page=ctx.new_page()
    page.on("pageerror",lambda _: errors.append("pageerror"))
    page.on("download",lambda d:downloads.append("download"))
    page.on("popup",lambda p:popups.append("popup"))
    return ctx,page,blocked,errors,downloads,popups


# Inspector code is fixed and reads DOM; no project-controlled assertions.
MEASURE = r"""() => {
 const root=document.documentElement,body=document.body;
 const svgAudit=auditSvgRectText(document,true);
 const svgParents=new Set();
 const visible=e=>{const r=e.getBoundingClientRect(), s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility==='visible'&&s.opacity!=='0'};
 const inview=e=>{const r=e.getBoundingClientRect(); return visible(e)&&r.bottom>0&&r.right>0&&r.top<innerHeight&&r.left<innerWidth};
 const rgba=x=>{const m=x.match(/^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)$/);return m?[...m.slice(1,4).map(Number),m[4]===undefined?1:Number(m[4])]:null};
 const hex=x=>'#'+x.slice(0,3).map(v=>v.toString(16).padStart(2,'0')).join('');
 const pairs=[]; const unknownKinds={};let unknown=0,texts=0;
 const walker=document.createTreeWalker(body,NodeFilter.SHOW_TEXT);
 let t; while(t=walker.nextNode()){
  if(!t.nodeValue.trim()||!inview(t.parentElement))continue;
  const range=document.createRange();range.selectNodeContents(t);
  if(![...range.getClientRects()].some(r=>r.bottom>0&&r.top<innerHeight&&r.width>0&&r.right>0&&r.left<innerWidth))continue;
  texts++;
  if(t.parentElement instanceof SVGElement){
   const proof=svgAudit.verified.get(t.parentElement);
   if(proof){ pairs.push({foreground:proof.foreground,background:proof.background,textSize:proof.textSize});svgParents.add(t.parentElement);continue; }
   unknown++;const k=t.parentElement.tagName+":"+(t.parentElement.getAttribute("class")||"");unknownKinds[k]=(unknownKinds[k]||0)+1;continue;
  }
  const a=getComputedStyle(t.parentElement),fg=rgba(a.color);let bg=null,bad=false;
  for(let e=t.parentElement;e;e=e.parentElement){
   const s=getComputedStyle(e),c=rgba(s.backgroundColor);
   if(s.backgroundImage!=='none'||s.filter!=='none'||s.opacity!=='1'||s.mixBlendMode!=='normal'||!c||c[3]!==0&&c[3]!==1){bad=true;break}
   if(c[3]===1){bg=c;break}
  }
  if(bad||!bg||!fg||fg[3]!==1){unknown++;const k=t.parentElement.tagName+":"+(t.parentElement.getAttribute("class")||"");unknownKinds[k]=(unknownKinds[k]||0)+1;continue}
  const size=parseFloat(a.fontSize),weight=parseFloat(a.fontWeight);
  pairs.push({foreground:hex(fg),background:hex(bg),textSize:size>=24||size>=18.667&&weight>=700?'large':'normal'});
 }
 const smallKinds={};const control=[...document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[tabindex]')].filter(e=>visible(e));
 let below24=0,below44=0,unnamed=0,negativeTab=0;
 for(const e of control){
   const r=e.getBoundingClientRect();
   if(Math.min(r.width,r.height)<24){below24++;const k=e.tagName+":"+(e.getAttribute("class")||"");smallKinds[k]=(smallKinds[k]||0)+1;}
   if(Math.min(r.width,r.height)<44)below44++;
   const name=(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||e.textContent||e.title||'').trim();
   if(!name&&e.tagName!=='INPUT'&&e.tagName!=='SELECT'&&e.tagName!=='TEXTAREA')unnamed++;
   if(e.tabIndex<0&&!e.disabled)negativeTab++;
 }
 const nav=[...document.querySelectorAll('.nav-links,.studio-nav,.scene-nav,.top-actions,.nav-utils,.studio-utils,.util-btns')].filter(visible).map(e=>{
  const r=e.getBoundingClientRect(),children=[...e.children].filter(visible);
  const clipped=children.filter(c=>{const b=c.getBoundingClientRect();return b.left<r.left-1||b.right>r.right+1||b.left< -1||b.right>innerWidth+1}).length;
  return {clientWidth:e.clientWidth,scrollWidth:e.scrollWidth,childCount:children.length,clipped};
 });
 const active=document.activeElement,s=active?getComputedStyle(active):null;
 return {width:innerWidth,height:innerHeight,scrollWidth:Math.max(root.scrollWidth,body.scrollWidth),
  domElementCount:document.querySelectorAll('*').length,visibleTextNodes:texts,unknownTextBackgrounds:unknown,unknownKinds,smallKinds,
  contrastPairs:pairs,svgVerifiedTextParents:svgParents.size,svgUnknownReasons:svgAudit.unknown,svgEvidenceScope:svgAudit.limitations,controls:control.length,below24,below44,unnamedControls:unnamed,negativeTabControls:negativeTab,
  nav,focus:active?{tag:active.tagName,focusVisible:active.matches(':focus-visible'),outlineWidth:s.outlineWidth}:null,
  language:document.documentElement.lang,theme:document.querySelector('.nol-theme-toggle input')?.checked?'white-shell':'g100-shell',
  graphNodeCount:document.querySelectorAll('#wireSvg .wire-node').length};
}"""
def measurement_script():
    must(not linked(SVG_PROBE) and SVG_PROBE.is_file() and SVG_PROBE.stat().st_size<=16000,"svg_probe_missing_or_unsafe")
    with SVG_PROBE.open("rb") as f: raw=f.read(16001)
    must(len(raw)<=16000 and sha(raw)==SVG_PROBE_SHA,"svg_probe_pin_mismatch")
    code=raw.decode("utf8")
    must(code.count("export function auditSvgRectText")==1,"svg_probe_export_mismatch")
    return MEASURE.replace("() => {", "() => {\n"+code.replace("export function auditSvgRectText","function auditSvgRectText",1)+"\n",1)


STATE = """() => {
 const v=window.demoV3.liveRunner.getState(), r=v.lastRun;
 return {nodeCount:v.nodeCount,edgeCount:v.edgeCount,status:r?.status??null,
   result_sha256:r?.result_sha256??null,runtime_llm_calls:r?.runtime_llm_calls??null,
   fault:r?.fault?.error_code??null};
}"""
LOD = "() => {const s=window.demoV3.lod100k.getStats();return {totalNodes:s.totalNodes,active:s.active,visibleRendered:s.visibleRendered,frameCount:s.frameCount,drawMs:s.drawMs};}"


def ready(page):
    page.goto(ORIGIN+"/"+ENTRY,wait_until="load",timeout=15000)
    page.wait_for_function("() => window.demoV2Ready === true",timeout=15000)


def click(page,id):
    # id is only passed by the fixed implementation below.
    page.locator("#"+id).click(timeout=8000)


def grab(page, state, width, output, rows, scroll_stage=False):
    if scroll_stage:
        page.locator("#stage").scroll_into_view_if_needed(timeout=8000)
    page.wait_for_timeout(80)
    m=page.evaluate(measurement_script())
    m["state"]=state
    m["requested_width"]=width
    # Take the actual rendered graph/controls; screenshot is evidence, not a proof override.
    if width in (390,1440) and state in ("overview","wire_pass","wire_fault","wire_repaired","lod100k","white_shell","high_contrast"):
        shot=output/f"{width}-{state}.png"
        page.screenshot(path=str(shot),full_page=False,timeout=10000)
        m["screenshot"]=shot.name
        m["screenshot_sha256"]=sha(shot.read_bytes())
    rows.append(m)


def workflow(browser,snapshot,width,output,rows):
    ctx,page,blocked,errors,downloads,popups=configure_context(browser,snapshot,width,mobile=width==390)
    behavior={}
    try:
        ready(page); page.keyboard.press("Tab")
        grab(page,"overview",width,output,rows)
        click(page,"btnLiveWire"); click(page,"btnResetWire")
        good=page.evaluate(STATE); must(good["status"]=="PASS" and good["nodeCount"]==4 and good["edgeCount"]==3 and good["runtime_llm_calls"]==0,"wire_initial_state")
        grab(page,"wire_pass",width,output,rows,width==390)
        click(page,"btnInjectBug"); bad=page.evaluate(STATE)
        must(bad["status"]=="FAULT_LOCALIZED" and bad["fault"] and bad["runtime_llm_calls"]==0,"wire_fault_not_localized")
        grab(page,"wire_fault",width,output,rows,width==390)
        click(page,"btnResetWire"); restored=page.evaluate(STATE)
        must(restored["status"]=="PASS" and restored["result_sha256"]==good["result_sha256"] and restored["runtime_llm_calls"]==0,"wire_restore_SHA_mismatch")
        grab(page,"wire_repaired",width,output,rows,width==390)
        click(page,"btnCompare"); grab(page,"compare",width,output,rows,width==390)
        click(page,"btnLod100k"); page.wait_for_timeout(250)
        lod=page.evaluate(LOD); must(lod["totalNodes"]==100000 and lod["active"],"LOD_fixture_not_active")
        grab(page,"lod100k",width,output,rows,width==390)
        page.locator('[data-testid="lod-search"]').fill("demo")
        choice=page.locator(".nol-lod-result").first
        choice.wait_for(state="visible",timeout=8000); choice.click()
        must(page.locator('[data-testid="lod-breadcrumb"]').inner_text().strip() not in ("", "Overview"),"LOD_search_focus_missing")
        grab(page,"lod_search",width,output,rows,width==390)
        click(page,"btnOverview")
        page.locator(".nol-theme-toggle input").check()
        grab(page,"white_shell",width,output,rows)
        page.locator(".nol-theme-toggle input").uncheck()
        click(page,"btnContrast"); click(page,"btnLang")
        grab(page,"high_contrast",width,output,rows)
        must(not blocked and not errors and not downloads and not popups,"unexpected_dynamic_traffic_or_browser_error")
        behavior={"width":width,"normal":good,"fault":bad,"restored":restored,"lod":lod,"external_attempts":len(blocked),"page_errors":len(errors)}
    finally:
        ctx.close()
    return behavior


def heap_sample(cdp, page, cycle, elapsed):
    # CDP renderer heap/DOM only; process RSS, device temperature, GPU and battery are not measured.
    heap=cdp.send("Runtime.getHeapUsage")
    dom=cdp.send("Memory.getDOMCounters")
    view=page.evaluate("() => ({width:innerWidth,scrollWidth:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)})")
    return {"cycle":cycle,"elapsed_s":round(elapsed,3),"heap_used_bytes":int(heap["usedSize"]),"heap_total_bytes":int(heap["totalSize"]),
            "dom_nodes":dom["nodes"],"js_event_listeners":dom["jsEventListeners"],"documents":dom["documents"],**view}


def soak(browser,snapshot,seconds):
    ctx,page,blocked,errors,downloads,popups=configure_context(browser,snapshot,390,mobile=True)
    samples=[]; cycle=0; hashes=set()
    try:
        ready(page); cdp=ctx.new_cdp_session(page)
        start=time.perf_counter()
        samples.append(heap_sample(cdp,page,0,0))
        while time.perf_counter()-start < seconds:
            click(page,"btnLiveWire"); click(page,"btnResetWire"); click(page,"btnRunWire")
            state=page.evaluate(STATE)
            must(state["status"]=="PASS" and state["runtime_llm_calls"]==0,"soak_run_failed")
            hashes.add(state["result_sha256"])
            click(page,"btnLod100k"); page.wait_for_timeout(40);click(page,"btnOverview")
            cycle+=1
            samples.append(heap_sample(cdp,page,cycle,time.perf_counter()-start))
            must(not blocked and not errors and not downloads and not popups,"unexpected_soak_traffic_or_error")
        must(cycle>0 and len(hashes)==1,"soak_determinism_failed")
        return {"status":"PASS_REPLAY_SCOPE","actual_duration_s":round(time.perf_counter()-start,3),"cycles":cycle,
                "unique_run_hashes":len(hashes),"samples":samples,"heap_delta_bytes":samples[-1]["heap_used_bytes"]-samples[0]["heap_used_bytes"],
                "heap_peak_bytes":max(x["heap_used_bytes"] for x in samples),"dom_delta":samples[-1]["dom_nodes"]-samples[0]["dom_nodes"],
                "viewport_overflow_samples":sum(x["scrollWidth"]>x["width"] for x in samples),
                "scope":"390px mobile emulator; renderer heap/DOM counters without forced GC, not leak certification or physical device"}
    finally:
        ctx.close()


def bypass_probes(browser,snapshot):
    # Fixed adversarial probes use separate fresh context, never count as app behavior.
    ctx,page,blocked,errors,downloads,popups=configure_context(browser,snapshot,390,True)
    try:
        ready(page)
        negative=page.evaluate("""async () => {
          async function reject(url, init) { try { await fetch(url,init); return false; } catch {return true;} }
          return {post:await reject('/docs/demo/index.html',{method:'POST',body:'x'}),
                  unpinned:await reject('/docs/demo/unknown-probe.json'),
                  query:await reject('/docs/demo/index.html?unexpected=1')};
        }""")
        try:
            page.goto("http://untrusted.invalid/blocked-probe",timeout=3000)
            negative["external_navigation"]=False
        except Exception:
            negative["external_navigation"]=True
        must(all(negative.values()) and len(blocked)>=4,"offline_bypass_probe_failed")
        return {"status":"PASS","probes":negative,"blocked_attempts":len(blocked)}
    finally:
        ctx.close()


def contrast(rows):
    counts={}; unknown=0
    for r in rows:
        unknown+=r["unknownTextBackgrounds"]
        for x in r.pop("contrastPairs"):
            key=(x["foreground"],x["background"],x["textSize"])
            counts[key]=counts.get(key,0)+1
    keys=sorted(counts); must(bool(keys),"no_dynamic_contrast_samples")
    outputs=[]; failed=0; receipts=[]
    for i in range(0,len(keys),200):
        group=keys[i:i+200]
        checks=[{"id":str(j),"foreground":a,"background":b,"textSize":c} for j,(a,b,c) in enumerate(group)]
        receipt=gate.node("design.a11y_audit.v1",{"checks":checks})
        receipts.append(receipt["result_sha256"])
        for k,v in zip(group,receipt["value"]["colorPairs"]):
            if not v["passAA"]: failed+=counts[k]
            outputs.append({"pair":list(k),"occurrences":counts[k],"ratio":v["ratioExact"],"passAA":v["passAA"]})
    return {"unique_pairs":len(keys),"measured_occurrences":sum(counts.values()),"failed_occurrences":failed,
            "unknown_background_samples":unknown,"pair_results":outputs,"node_receipt_sha256":receipts}


def run(root, output, seconds):
    from playwright.sync_api import sync_playwright
    profile,snapshot=load_snapshot(root)
    binding=gate.registry_binding()
    rule=gate.node("design.rule_lookup.v1",{"purpose":"ibm-enterprise-console","platform":"web"})
    must(rule["value"]["baseSystem"]=="ibm-carbon","unexpected_design_base")
    output.mkdir(exist_ok=False,parents=True)
    rows=[]; behaviors=[]
    with sync_playwright() as p:
        path=Path(p.chromium.executable_path)
        if not path.is_file():
            candidates=[Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Google/Chrome/Application/chrome.exe",
                        Path("/usr/bin/chromium"),Path("/usr/bin/google-chrome"),Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
            path=next((x for x in candidates if x.is_file()),None)
            must(path is not None,"chromium_unavailable")
        # No secret/token env inherited by the page or browser child.
        safe_env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","PATH","USERPROFILE","HOME","LOCALAPPDATA","APPDATA","LANG","LC_ALL"}}
        browser=p.chromium.launch(executable_path=str(path),headless=True,env=safe_env,
                args=["--disable-background-networking","--disable-sync","--disable-extensions"])
        version=browser.version
        try:
            bypass=bypass_probes(browser,snapshot)
            for width in WIDTHS:
                behaviors.append(workflow(browser,snapshot,width,output,rows))
                print(f"dynamic replay width {width} complete",file=sys.stderr,flush=True)
            stability=soak(browser,snapshot,seconds)
        finally:
            browser.close()
    must(load_snapshot(root)[0]==profile,"reviewed_sources_changed_during_replay")
    aa=contrast(rows)
    visual={"document_overflows":sum(r["scrollWidth"]>r["width"] for r in rows),
            "nav_overflows":sum(any(n["scrollWidth"]>n["clientWidth"]+1 or n["clipped"] for n in r["nav"]) for r in rows),
            "states_with_targets_below24":sum(r["below24"]>0 for r in rows),"contrast":aa}
    result={"schema":"nol.dynamic-browser-proof.v1","status":"HOLD","replay_status":"PASS_REPLAY_SCOPE",
            "reason":"Dynamic state replay is not universal UI or physical device certification; unresolved legacy visual/keyboard conditions remain HOLD.",
            "physical_mobile":"HOLD_EXTERNAL","browser":"Chromium headless "+version,"profile_sha256":PROFILE_SHA,
            "source_commit":profile["source_commit"],"probe_sha256":sha(Path(__file__).read_bytes()),"svg_probe_sha256":SVG_PROBE_SHA,"registry":binding,"baseSystem":"ibm-carbon","rule_sha256":rule["result_sha256"],
            "widths":list(WIDTHS),"states":rows,"behavior":behaviors,"visual":visual,"soak":stability,
            "bypass_tests":bypass,"unexpected_external_attempts":0,"runtime_llm_calls":0,
            "limitations":["actual document/DOM viewport, sampled opaque HTML and narrowly proven local SVG shape text only; no universal WCAG or arbitrary compositing proof",
              "keyboard focus samples not exhaustive, SVG/canvas geometry not certified",
              "browser routing and reviewed code pin are not an OS-wide sandbox or general untrusted JS executor",
              "physical touch hardware, long-term leak, thermal, power and memory device measurements remain external"]}
    result["proof_sha256"]=gate.digest(result)
    (output/"dynamic_replay.json").write_bytes(gate.canonical(result)+b"\n")
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project",default=str(ROOT))
    p.add_argument("--out",required=True)
    p.add_argument("--soak-seconds",type=int,default=60)
    p.add_argument("--measure-only",action="store_true",help="Exit 0 only for scoped replay; status remains HOLD for release.")
    args=p.parse_args(argv)
    try:
        must(30<=args.soak_seconds<=300,"soak_seconds_out_of_bounds")
        result=run(Path(args.project).resolve(),Path(args.out).resolve(),args.soak_seconds)
        print(json.dumps({"status":result["status"],"replay_status":result["replay_status"],"states":len(result["states"]),
                          "visual":{k:v for k,v in result["visual"].items() if k!="contrast"},
                          "contrast":{k:v for k,v in result["visual"]["contrast"].items() if k not in ("pair_results","node_receipt_sha256")},
                          "soak":{k:v for k,v in result["soak"].items() if k!="samples"},"proof_sha256":result["proof_sha256"]}))
        return 0 if args.measure_only else 2
    except (ReplayHold,gate.Hold,OSError,ValueError,TypeError,KeyError,ImportError) as e:
        print(json.dumps({"status":"HOLD","reason":str(e) if isinstance(e,(ReplayHold,gate.Hold)) else type(e).__name__}),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
