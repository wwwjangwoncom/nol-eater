"""Browser proof over actual local NOL interfaces; never changes site or live data."""
import hashlib
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import subprocess
import threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["docs/index.html", "docs/demo/index.html", "docs/demo/quick-arithmetic.html",
         "docs/benchmarks/index.html", "docs/debug-node-replay/index.html", "docs/deck/index.html",
         "docs/guide/index.html", "docs/hub/index.html", "docs/investor/index.html",
         "docs/press/index.html", "docs/replay/index.html", "docs/roi/index.html",
         "demo-split/index.html", "src/ui/index.html", "src/ui/workflow.html",
         "src/universe/preview/preview.html"]
WIDTHS = [390, 768, 800, 1280, 1440]
SCREENSHOTS = {"docs/index.html", "docs/demo/index.html", "src/ui/index.html", "src/ui/workflow.html"}
OUT = ROOT / "reports" / "design-dogfood"
JS = r"""() => {
  const root = document.documentElement, body = document.body;
  const rgb = x => {const m=x.match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([.\d]+))?\)$/);return m ? [Number(m[1]),Number(m[2]),Number(m[3]),m[4]===undefined?1:Number(m[4])]:null;};
  const hex=x=>"#"+x.slice(0,3).map(y=>y.toString(16).padStart(2,"0")).join("");
  const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=="hidden"&&s.display!=="none"};
  const controls=[...document.querySelectorAll("header button, header a[href], nav a[href], nav button, button#run, button#btnLiveWire, #chatPane button")].filter(visible);
  const sample = e => {
    const s=getComputedStyle(e), f=rgb(s.color); let bg=null, unknown=false;
    for(let t=e;t;t=t.parentElement){const st=getComputedStyle(t);if(st.backgroundImage!=="none"){unknown=true;break;}const c=rgb(st.backgroundColor);if(c&&c[3]===1){bg=c;break;}if(c&&c[3]>0){unknown=true;break;}}
    if(!bg||!f||f[3]!==1||unknown) return null;
    const size=parseFloat(s.fontSize), weight=parseFloat(s.fontWeight);
    return {label:(e.getAttribute("aria-label")||e.textContent||e.id||e.tagName).trim().slice(0,60),foreground:hex(f),background:hex(bg),textSize:size>=24||(size>=18.666&&weight>=700)?"large":"normal"};
  };
  const textElements=[...document.querySelectorAll("h1,h2,h3,h4,p,li,label,th,td,strong,small,code,span,a,button")].filter(e=>{
    const b=e.getBoundingClientRect();return visible(e)&&b.bottom>0&&b.right>0&&b.top<innerHeight&&b.left<innerWidth&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
  }).slice(0,100);
  const textSamples=textElements.map(sample).filter(Boolean);
  const samples=[];
  for(const e of controls.slice(0,20)){
    const s=getComputedStyle(e), f=rgb(s.color); let bg=null, unknown=false;
    for (let t=e;t;t=t.parentElement){const st=getComputedStyle(t);if(st.backgroundImage!=="none"){unknown=true;break;}const c=rgb(st.backgroundColor);if(c&&c[3]===1){bg=c;break;}if(c&&c[3]>0){unknown=true;break;}}
    if(bg&&f&&f[3]===1&&!unknown){samples.push({label:(e.getAttribute("aria-label")||e.textContent||e.id||e.tagName).trim().slice(0,60),foreground:hex(f),background:hex(bg)});}
  }
  const sizes=controls.map(e=>({label:(e.getAttribute("aria-label")||e.textContent||e.id||e.tagName).trim().slice(0,60),width:Math.round(e.getBoundingClientRect().width*10)/10,height:Math.round(e.getBoundingClientRect().height*10)/10}));
  const navRegions=[...document.querySelectorAll(".nav-links,.studio-nav,.scene-nav,.top-actions,.nav-utils,.studio-utils,.util-btns")].filter(visible).map(e=>{
    const r=e.getBoundingClientRect(), children=[...e.children].filter(visible), clipped=children.filter(c=>{const b=c.getBoundingClientRect();return b.left<r.left-1||b.right>r.right+1||b.left< -1||b.right>innerWidth+1;});
    return {classes:e.className,clientWidth:e.clientWidth,scrollWidth:e.scrollWidth,children:children.length,clipped:clipped.map(c=>(c.textContent||c.id||c.tagName).trim().slice(0,60)),overflow:e.scrollWidth>e.clientWidth+1||clipped.length>0};
  });
  return {viewport:innerWidth,scrollWidth:Math.max(root.scrollWidth,body.scrollWidth),navRegions,controls:sizes.length,below24:sizes.filter(s=>s.width<24||s.height<24),below44:sizes.filter(s=>s.width<44||s.height<44),sampledColors:samples,sampledTextColors:textSamples,skippedTextColors:textElements.length-textSamples.length,skippedColorControls:Math.min(20,controls.length)-samples.length,theme:document.querySelector(".nol-theme-toggle input")?.checked?"white":"g100",tokenBackground:getComputedStyle(root).getPropertyValue("--nol-color-g100-background").trim()};
}"""
class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        rel=path.split('?')[0].lstrip('/')
        if rel in ('styles.css','i18n.js','app.js','star_lab.js','impact_lab.js','bundle_lab.js'):
            return str(ROOT / 'src/ui' / rel)
        return super().translate_path(path)
    def log_message(self,*args): pass

def main():
    phase = sys.argv[1]
    assert phase in {"before", "after", "nav-before", "nav-after"}
    out=OUT / phase
    out.mkdir(parents=True,exist_ok=True)
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_address[1]}/"
    rows=[]
    only_native = "--native-only" in sys.argv
    pages = [x for x in PAGES if x.startswith("src/ui/")] if only_native else PAGES
    if phase.startswith("nav-"):
        pages=[x for x in PAGES if any(mark in (ROOT/x).read_text(encoding="utf-8") for mark in ("nav-links","studio-nav","scene-nav"))]
    workflow = subprocess.Popen(["node",str(ROOT/"nol-workflow-ui.mjs"),"0"],cwd=ROOT,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        workflow_base=json.loads(workflow.stdout.readline())["url"]+"/"
        with sync_playwright() as p:
            default=Path(r"C:/Program Files/Google/Chrome/Application/chrome.exe")
            chrome=os.environ.get("NOL_CHROMIUM",str(default) if default.exists() else p.chromium.executable_path)
            browser=p.chromium.launch(executable_path=chrome,headless=True)
            for path in pages:
                for width in WIDTHS:
                    page=browser.new_page(viewport={"width":width,"height":844 if width<800 else 900},device_scale_factor=1)
                    errors=[]; external=[]; http_errors=[]
                    page.on("pageerror",lambda err:errors.append(str(err)[:180]))
                    page.on("response",lambda response:http_errors.append({"path":urlsplit(response.url).path,"status":response.status}) if response.status>=400 else None)
                    def route(r):
                        if r.request.url.startswith((base,workflow_base,"data:")): r.continue_()
                        else: external.append(r.request.url.split("?")[0]); r.abort()
                    page.route("**/*",route)
                    row={"surface":path,"width":width}
                    try:
                        response=page.goto(workflow_base if path=="src/ui/workflow.html" else base+path,wait_until="domcontentloaded",timeout=10000)
                        page.wait_for_timeout(200)
                        row.update(page.evaluate(JS))
                        page.keyboard.press("Tab")
                        row["firstFocus"]=page.evaluate("""()=>{const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,name:(e.getAttribute('aria-label')||e.textContent||e.id||'').trim().slice(0,60),outlineStyle:s.outlineStyle,outlineWidth:s.outlineWidth,focusVisible:e.matches(':focus-visible')}}""")
                        row["http_status"]=response.status if response else None
                        if path in SCREENSHOTS and width in (390,1440):
                            shot=out/(path.replace("/","-").replace(".html","")+f"-{width}.png")
                            page.screenshot(path=str(shot),full_page=False,timeout=10000)
                            row["screenshot"]=shot.relative_to(ROOT).as_posix()
                            row["screenshot_sha256"]=hashlib.sha256(shot.read_bytes()).hexdigest()
                        if phase=="after" and path in SCREENSHOTS and width==1440:
                            page.locator(".nol-theme-toggle input").first.check()
                            page.wait_for_timeout(100)
                            row["light"]=page.evaluate(JS)
                            shot=out/(path.replace("/","-").replace(".html","")+"-1440-light.png")
                            page.screenshot(path=str(shot),full_page=False,timeout=10000)
                            row["light"]["screenshot"]=shot.relative_to(ROOT).as_posix()
                            row["light"]["screenshot_sha256"]=hashlib.sha256(shot.read_bytes()).hexdigest()
                    except Exception as e:
                        row["error"]=str(e)[:180]
                    row["page_errors"]=errors
                    row["http_errors"]=http_errors
                    row["external_attempts"]=len(external)
                    page.close()
                    rows.append(row)
                print(phase,path,len(rows),flush=True)
            browser.close()
    finally:
        workflow.terminate()
        workflow.wait(timeout=5)
        server.shutdown()
    if only_native:
        old=json.loads((out/"browser_receipts.json").read_text(encoding="utf-8"))
        rows=[r for r in old["rows"] if r["surface"] not in pages]+rows
    result={"phase":phase,"browser":"Chromium headless, local HTTP; no external requests permitted","rows":rows}
    (out/"browser_receipts.json").write_text(json.dumps(result,indent=2,ensure_ascii=True),encoding="utf-8")
    print(json.dumps({"phase":phase,"surfaces":len({r["surface"] for r in rows}),"rows":len(rows),"nav_overflow_rows":sum(any(n["overflow"] for n in r.get("navRegions",[])) for r in rows),"errors":sum(bool(r.get("error") or r["page_errors"] or r.get("http_status")!=200) for r in rows),"overflow":sum(r.get("scrollWidth",0)>r["width"] for r in rows),"small_touch24":sum(len(r.get("below24",[])) for r in rows),"small_touch44":sum(len(r.get("below44",[])) for r in rows),"screenshot_count":sum("screenshot" in r for r in rows)},ensure_ascii=True))

if __name__=="__main__": main()
