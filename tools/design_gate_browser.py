"""Trusted local browser replay for a deliberately small static HTML/CSS subset.

No caller scripts, external resources, images, iframes, or opaque compositing.
This is not a full WCAG certifier or proof about unlisted project files.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote, quote

WIDTHS = (390, 768, 800, 1280, 1440)
HEIGHT = 900
ORIGIN = "http://nol-static.invalid"
TAGS = set("html head title meta link body main header footer nav section article aside div span p h1 h2 h3 h4 h5 h6 ul ol li dl dt dd strong em b i small code pre blockquote br hr a button label".split())
SAFE_CSS = set("color background background-color display margin margin-top margin-right margin-bottom margin-left padding padding-top padding-right padding-bottom padding-left gap row-gap column-gap width min-width max-width height min-height max-height box-sizing border border-top border-right border-bottom border-left border-color border-style border-width border-top-color border-top-style border-top-width border-radius font-family font-size font-weight line-height text-align text-decoration-line outline-style outline-width outline-color outline-offset appearance flex flex-direction flex-wrap flex-grow flex-shrink flex-basis justify-content align-items align-content align-self grid-template-columns grid-template-rows grid-auto-flow position overflow overflow-x overflow-y cursor vertical-align white-space".split())
ATTRS = set("id class lang dir title role aria-label aria-describedby tabindex type href rel name content charset".split())

class BrowserHold(ValueError):
    pass

def must(ok, reason):
    if not ok:
        raise BrowserHold(reason)

class Markup(HTMLParser):
    def handle_starttag(self, tag, attrs):
        must(tag in TAGS, "unsupported_static_html_tag")
        keys = [k for k, _ in attrs]
        must(len(keys) == len(set(keys)) and all(k in ATTRS for k in keys), "unsupported_static_html_attribute")
        a = dict(attrs)
        if tag == "link":
            must((a.get("rel") or "").lower().split() == ["stylesheet"] and bool(a.get("href")), "unsupported_static_link")
        elif "href" in a:
            must(tag == "a" and isinstance(a["href"], str) and a["href"].startswith("#"), "unsupported_static_navigation")
        if tag == "meta":
            must("charset" in a or a.get("name") in {"viewport", "description"}, "unsupported_static_meta")
        if "tabindex" in a:
            must(a["tabindex"] == "0" and tag in {"a", "button"}, "unsupported_tabindex")
        if "role" in a:
            must(a["role"] in {"main","navigation","region","banner","contentinfo","complementary"}, "unsupported_static_role")
    handle_startendtag = handle_starttag

# Fixed inspection code, not supplied by project/plan.
MEASURE = r"""
() => {
 const bad=[], pairs=[], controls=[], seen=new Set();
 const px=x=>Number.parseFloat(x)||0;
 const fail=x=>{if(!seen.has(x)){seen.add(x);bad.push(x);}};
 const visible=e=>{const s=getComputedStyle(e);return s.display!=='none'&&s.visibility==='visible'&&e.getClientRects().length>0};
 const rgb=s=>{
   const m=s.match(/^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\s*\)$/);
   if(!m)return null;
   const a=m[4]===undefined?1:Number(m[4]);return {hex:'#'+m.slice(1,4).map(x=>Number(x).toString(16).padStart(2,'0')).join(''),a};
 };
 const bg=(e,include=true)=>{
   for(let x=include?e:e.parentElement;x;x=x.parentElement){
      const c=rgb(getComputedStyle(x).backgroundColor);
      if(!c||c.a!==0&&c.a!==1){fail('unknown_background_compositing');return null;}
      if(c.a===1)return c.hex;
   }
   fail('no_explicit_opaque_background');return null;
 };
 const fg=(s)=>{const c=rgb(s);if(!c||c.a!==1){fail('unknown_foreground_alpha');return null;}return c.hex;};
 const pair=(f,b,kind)=>{if(f&&b)pairs.push({foreground:f,background:b,textSize:kind})};
 const outer=(e)=>bg(e,false);
 const layout=document.documentElement;
 if(Math.max(layout.scrollWidth,document.body.scrollWidth)>innerWidth+1)fail('horizontal_overflow');
 if(!visible(document.body))fail('body_not_visible');
 for(const e of [document.documentElement,document.body,...document.body.querySelectorAll('*')]){
   if(getComputedStyle(e).display==='contents')fail('unsupported_display_contents');
   if(!visible(e))continue;
   const s=getComputedStyle(e);
   if(s.opacity!=='1'||s.filter!=='none'||s.backdropFilter!=='none'||s.mixBlendMode!=='normal'||
      s.backgroundBlendMode!=='normal'||s.backgroundImage!=='none'||s.transform!=='none'||
      s.clipPath!=='none'||s.maskImage!=='none'||s.animationName!=='none'||
      s.textShadow!=='none'||s.boxShadow!=='none'||s.zIndex!=='auto')
      fail('unsupported_visual_compositing');
   if(!['static','relative'].includes(s.position)||s.position==='relative'&&[s.top,s.right,s.bottom,s.left].some(x=>!['auto','0px'].includes(x)))fail('unsupported_positioning');
   if(['hidden','clip','scroll'].includes(s.overflowX)||['hidden','clip','scroll'].includes(s.overflowY))fail('unsupported_clipping');
   for(const ps of ['::before','::after']) if(!['none','normal'].includes(getComputedStyle(e,ps).content))fail('unsupported_generated_content');
 }
 const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 let t, texts=0;
 while(t=w.nextNode()){
    if(!t.nodeValue.trim()||!visible(t.parentElement))continue;
    const r=document.createRange();r.selectNodeContents(t);
    const rects=[...r.getClientRects()].filter(x=>x.width>0&&x.height>0);
    if(!rects.length){fail('unmeasured_visible_text');continue;}
    for(const x of rects)if(x.left<-.5||x.right>innerWidth+.5||x.top<-.5)fail('text_outside_viewport_width');
    const s=getComputedStyle(t.parentElement);
    if(px(s.fontSize)<12)fail('tiny_text');
    if(s.lineHeight!=='normal'&&px(s.lineHeight)<px(s.fontSize))fail('overlapping_line_height');
    const large=px(s.fontSize)>=24||(px(s.fontSize)>=18.667&&px(s.fontWeight)>=700);
    pair(fg(s.color),bg(t.parentElement),large?'large':'normal');texts++;
 }
 if(!texts)fail('no_visible_text');
 const list=[...document.querySelectorAll('a[href],button')].filter(visible);
 if(!list.length)fail('no_measurable_interactive_control');
 for(const e of list){
    const s=getComputedStyle(e), r=e.getBoundingClientRect();
    const label=(e.getAttribute('aria-label')||e.textContent||'').trim();
    if(!label||e.tabIndex<0)fail('control_name_or_keyboard_missing');
    if(r.width<24||r.height<24||r.left<-.5||r.right>innerWidth+.5)fail('control_target_or_overflow');
    if(e.tagName==='A'){
       if(!s.textDecorationLine.includes('underline'))fail('link_distinction_unverified');
    }else{
       const f=bg(e),o=outer(e);
       if(f===o){
          if(px(s.borderTopWidth)<1||s.borderTopStyle==='none')fail('control_boundary_missing');
          else pair(fg(s.borderTopColor),o,'ui');
       }else pair(f,o,'ui');
    }
    controls.push({width:r.width,height:r.height});
 }
 return {bad,pairs,texts,controls};
}
"""
FOCUS = r"""
() => {
 const visible=e=>getComputedStyle(e).visibility==='visible'&&getComputedStyle(e).display!=='none'&&e.getClientRects().length>0;
 const list=[...document.querySelectorAll('a[href],button')].filter(visible), e=document.activeElement;
 const ix=list.indexOf(e);
 if(ix<0)return {ok:false};
 const s=getComputedStyle(e), px=x=>Number.parseFloat(x)||0;
 const rgb=x=>{const m=x.match(/^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\s*\)$/);if(!m)return null;return {hex:'#'+m.slice(1,4).map(y=>Number(y).toString(16).padStart(2,'0')).join(''),a:m[4]===undefined?1:Number(m[4])};};
 const f=rgb(s.outlineColor);
 if(s.outlineStyle==='none'||px(s.outlineWidth)<2||!f||f.a!==1)return {ok:false};
 for(let x=e.parentElement;x;x=x.parentElement){const c=rgb(getComputedStyle(x).backgroundColor);if(!c||c.a!==0&&c.a!==1)return {ok:false};if(c.a===1)return {ok:true,index:ix,pair:{foreground:f.hex,background:c.hex,textSize:'ui'}};}
 return {ok:false};
}
"""

def prove(root, plan, actual, node, safe_path, digest):
    """Replay every listed static HTML at fixed viewport widths and color schemes."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise BrowserHold("browser_dependency_unavailable") from None
    probe_hash=hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()
    must(probe_hash==actual.get("browser_probe_sha256"),"browser_probe_pin_mismatch")
    snapshots={}
    for row in actual["sources"]:
        rel=row["path"]
        ext=Path(rel).suffix.lower()
        must(ext in {".html",".htm",".css"}, "unsupported_dynamic_or_native_source")
        b=safe_path(root,rel).read_bytes()
        must(hashlib.sha256(b).hexdigest()==row["sha256"] and len(b)==row["bytes"],"source_changed_before_browser")
        text=b.decode("utf8")
        if ext in {".html",".htm"}:
            m=Markup();m.feed(text);m.close()
        else:
            must(not re.search(r"\burl\s*\(|@import\b",text,re.I),"unsupported_css_external_asset")
            for block in re.findall(r"\{([^{}]*)\}",text):
                for declaration in block.split(";"):
                    if declaration.strip():
                        prop=declaration.split(":",1)[0].strip().lower()
                        must(prop.startswith("--nol-") or prop in SAFE_CSS,"unsupported_css_property")
        snapshots[rel]=b
    htmls=sorted(k for k in snapshots if Path(k).suffix.lower() in {".html",".htm"})
    must(bool(htmls),"browser_no_static_html_entrypoint")
    must(len(htmls)<=20,"too_many_static_html_entrypoints")
    allowed=set()
    for x in actual["tokens"].values():
        c=x.get("value")
        if isinstance(c,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",c):
            allowed.add(c.lower())
    req_target=max(24,float(plan["ui"]["touchTargetPx"]))
    results=[]; external=[]
    try:
        with sync_playwright() as p:
            exe=None
            # Only bundled browsers or known standard installed Chrome; no download/install.
            if not Path(p.chromium.executable_path).is_file():
                candidates=[]
                for env in ("ProgramFiles","ProgramFiles(x86)"):
                    if os.environ.get(env):
                        candidates.append(Path(os.environ[env])/"Google/Chrome/Application/chrome.exe")
                candidates += [Path("/usr/bin/chromium"),Path("/usr/bin/google-chrome"),Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
                exe=next((str(x) for x in candidates if x.is_file()),None)
                must(exe is not None,"browser_executable_unavailable")
            kwargs={"headless":True,"args":["--disable-background-networking"]}
            if exe:kwargs["executable_path"]=exe
            browser=p.chromium.launch(**kwargs)
            version=browser.version
            try:
                for rel in htmls:
                    for scheme in ("light","dark"):
                        for width in WIDTHS:
                            context=browser.new_context(viewport={"width":width,"height":HEIGHT},device_scale_factor=1,
                                                        color_scheme=scheme,java_script_enabled=False,service_workers="block",accept_downloads=False)
                            try:
                                def route(r):
                                    u=urlsplit(r.request.url); k=unquote(u.path.lstrip("/"))
                                    if u.scheme=="http" and u.netloc=="nol-static.invalid" and not u.query and k in snapshots and r.request.method=="GET":
                                        mime="text/css" if k.endswith(".css") else "text/html"
                                        r.fulfill(status=200,content_type=mime+"; charset=utf-8",body=snapshots[k])
                                    else:
                                        external.append("blocked");r.abort()
                                context.route("**/*",route)
                                page=context.new_page()
                                page.goto(ORIGIN+"/"+quote(rel),wait_until="load",timeout=10000)
                                m=page.evaluate(MEASURE)
                                must(not external,"blocked_external_or_unlisted_browser_request")
                                must(not m["bad"],"browser_"+m["bad"][0] if m["bad"] else "browser_measurement")
                                must(all(min(c["width"],c["height"])>=req_target for c in m["controls"]),"browser_touch_target_below_minimum")
                                seen=[]
                                for _ in m["controls"]:
                                    page.keyboard.press("Tab")
                                    f=page.evaluate(FOCUS)
                                    must(f["ok"] and f["index"] not in seen,"browser_keyboard_focus_unverified")
                                    seen.append(f["index"]);m["pairs"].append(f["pair"])
                                must(not external,"blocked_external_or_unlisted_browser_request")
                                unique={(x["foreground"],x["background"],x["textSize"]):x for x in m["pairs"]}
                                must(0<len(unique)<=200,"browser_contrast_pairs_unmeasured")
                                checks=[{"id":"browser-"+str(i+1),**unique[k]} for i,k in enumerate(sorted(unique))]
                                must(all(x["foreground"] in allowed and x["background"] in allowed for x in checks),"browser_color_not_approved_token")
                                receipt=node("design.a11y_audit.v1",{"checks":checks,"ui":{"focusVisible":True,"keyboardReachable":True,"ariaLabel":True,"touchTargetPx":req_target,"platform":"wcag-aa"}})
                                must(receipt["value"].get("overall")=="PASS" and receipt["value"]["summary"]["failAA"]==0,"browser_AA_FAIL")
                                results.append({"entrypoint":rel,"scheme":scheme,"viewport_width":width,"viewport_height":HEIGHT,"visible_text_nodes":m["texts"],"control_count":len(m["controls"]),"keyboard_focus_count":len(seen),"horizontal_overflow":False,"actual_contrast_pairs":checks,"a11y_result_sha256":receipt["result_sha256"]})
                            finally:
                                context.close()
            finally:
                browser.close()
    except BrowserHold:
        raise
    except Exception:
        raise BrowserHold("browser_execution_unavailable_or_failed") from None
    for row in actual["sources"]:
        b=safe_path(root,row["path"]).read_bytes()
        must(hashlib.sha256(b).hexdigest()==row["sha256"] and len(b)==row["bytes"],"source_changed_after_browser")
    result={"schema":"nol.static-browser-proof.v1","status":"PASS_STATIC_BROWSER","scope":"listed static HTML/CSS; computed text and control contrast, horizontal overflow, measured target sizes, sequential keyboard focus; not universal WCAG or native/dynamic UI certification","engine":"Chromium","browser_version":version,"audit_sha256":actual["audit_sha256"],"source_sha256":digest(actual["sources"]),"probe_sha256":probe_hash,"viewports":list(WIDTHS),"schemes":["light","dark"],"measurements":results,"external_request_attempts":len(external),"network_calls":0,"runtime_llm_calls":0}
    result["browser_proof_sha256"]=digest(result)
    return result

