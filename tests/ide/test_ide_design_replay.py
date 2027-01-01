"""Actual fixed-scope IDE browser design replay; unknown/AA/target failures stay FAIL."""
import argparse,copy,hashlib,json,os,pathlib,queue,re,shutil,subprocess,sys,tempfile,threading,time
from urllib.parse import urlsplit
import psutil
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools"))
from design_dynamic_replay import measurement_script,contrast
def sha(b):return hashlib.sha256(b).hexdigest()
def stop_owned_tree(proc):
    # Snapshot only our launcher lineage; never select user processes by name.
    try: parent=psutil.Process(proc.pid);children=parent.children(recursive=True)
    except psutil.NoSuchProcess:children=[]
    for child in reversed(children):
        try:child.terminate()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(children,timeout=3)
    for child in alive:
        try:child.kill()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(alive,timeout=3)
    if proc.poll() is None:proc.terminate()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
    assert not alive,"owned child process survived teardown"

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=pathlib.Path,required=True);args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    result={"scope":"fixed actual IDE shell, two themes, five emulated viewports, observed states only","rows":[],"errors":[],"error_details":[]}
    paths=subprocess.check_output(["git","ls-files","src/ide/web"],cwd=ROOT,text=True).splitlines()
    assert paths, "no registered IDE web files"
    assets={};raw_assets={}
    for name in paths:
        expected=subprocess.check_output(["git","show","HEAD:"+name],cwd=ROOT)
        assert (ROOT/name).read_bytes()==expected, "source differs from commit"
        assets[name]=sha(expected);raw_assets[name]=expected
    result["reference_commit"]=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    result["assets"]=assets;result["source_sha256"]=sha(json.dumps(assets,sort_keys=True,separators=(",",":")).encode())
    rows=result["rows"];external=[];errors=result["errors"];colors={}
    with tempfile.TemporaryDirectory(prefix="nol-ide-ui-replay-") as td:
        td=pathlib.Path(td).resolve(strict=True)
        ws=td/"fixture";shutil.copytree(ROOT/"examples/ide-v1-sample",ws)
        q=queue.Queue();stderr_path=td/"server.stderr";err=stderr_path.open("wb");secret=""
        host=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide","--workspace",str(ws),"--port","0","--allow-shell","--no-browser"],stdout=subprocess.PIPE,stderr=err,text=True,encoding="utf-8")
        readiness_started=time.perf_counter();readiness_lines=0
        def reader():
            nonlocal readiness_lines
            for line in host.stdout:
                readiness_lines+=1
                try:
                    x=json.loads(line)
                    if isinstance(x,dict) and "url" in x:q.put(x)
                except ValueError:pass
            q.put(None)
        info=None
        threading.Thread(target=reader,daemon=True).start()
        try:
            info=q.get(timeout=15)
            result["readiness"]={"elapsed_ms":round((time.perf_counter()-readiness_started)*1000,3),"stdout_lines":readiness_lines,"child_exit":host.poll()}
            if info is None:raise EOFError
            base=info["url"].rstrip("/")+"/";secret=info["token"];launch=info["launch_url"];assert re.fullmatch(r"http://127\.0\.0\.1:\d+/",base) and launch==base+"#session="+secret and re.fullmatch(r"[A-Za-z0-9_-]{40,80}",secret)
            with sync_playwright() as pw:
                chrome=os.environ.get("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                opts={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"],"env":{k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","PATH","USERPROFILE","HOME","LOCALAPPDATA","APPDATA","LANG","LC_ALL"}}}
                if pathlib.Path(chrome).exists():opts["executable_path"]=chrome
                browser=pw.chromium.launch(**opts)
                result["browser_version"]=browser.version
                try:
                    for theme in ("light","dark"):
                        for w,h in ((390,844),(768,1024),(800,900),(1280,720),(1440,900)):
                            ctx=browser.new_context(viewport={"width":w,"height":h},color_scheme=theme,service_workers="block")
                            def route(r):
                                u=urlsplit(r.request.url);v=urlsplit(base)
                                if (u.scheme,u.netloc)==(v.scheme,v.netloc):r.continue_()
                                else:external.append("external_request");r.abort()
                            ctx.route("**/*",route)
                            ctx.route_web_socket("**/*",lambda r:r.close(code=1008,reason="blocked"))
                            page=ctx.new_page();page.on("pageerror",lambda e:errors.append("pageerror"))
                            def grab(state):
                                page.wait_for_timeout(80)
                                m=page.evaluate(measurement_script());m["state"]=state;m["theme_request"]=theme;m["viewport"]=w
                                assert secret not in page.locator("body").inner_text() and not page.evaluate("location.hash")
                                shot=out/f"{theme}-{w}-{state}.png";page.screenshot(path=str(shot));m["screenshot_sha256"]=sha(shot.read_bytes())
                                rows.append(m)
                            phase="bootstrap"
                            try:
                                # Bootstrap authenticates during navigation; register before navigation, not the workspace click.
                                with page.expect_response(lambda r:r.url.endswith("/api/session") and r.ok) as session_response:page.goto(launch)
                                page.wait_for_function("!location.hash");page.locator("#welcome-screen").wait_for(state="visible")
                                # Measure actual theme rather than treating a media preference as a change.
                                assert page.locator("html").get_attribute("data-theme")==theme
                                colors.setdefault(theme,page.locator("body").evaluate("(e)=>getComputedStyle(e).backgroundColor"))
                                phase="asset_parity"
                                for path,expected in assets.items():
                                    rel=path.removeprefix("src/ide/web/")
                                    r=page.request.get(base+rel)
                                    assert r.ok, "served asset missing: "+rel
                                    body=r.body()
                                    if rel.endswith(".html") and b"NOL_CSP_NONCE" in raw_assets[path]:
                                        csp=r.headers.get("content-security-policy","")
                                        style=[x.strip() for x in csp.split(";") if x.strip().startswith("style-src ")]
                                        assert len(style)==1
                                        matches=re.findall(r"'nonce-([A-Za-z0-9_-]{20,80})'",style[0])
                                        assert len(matches)==1, "unique CSP nonce absent"
                                        nonce=matches[0].encode("ascii")
                                        expected_body=raw_assets[path].replace(b"NOL_CSP_NONCE",nonce)
                                        assert body==expected_body and b"NOL_CSP_NONCE" not in body, "served HTML differs beyond exact nonce substitution"
                                        fresh=page.request.get(base+rel);assert fresh.ok and fresh.body()!=body and nonce not in fresh.body(),"nonce not rotated"
                                    else:assert sha(body)==expected, "served source mismatch: "+rel
                                phase="welcome_focus"
                                page.keyboard.press("Tab");focus=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}")
                                assert focus["tag"]!="BODY" and focus["visible"] and focus["outline"]!="none" and focus["width"]>0, "welcome keyboard focus"
                                grab("welcome")
                                phase="workspace_open"
                                page.locator("#open-workspace").click()
                                phase="unauth_session_probe"
                                assert session_response.value.ok and not page.request.get(base+"api/session").ok
                                page.locator("#workspace").wait_for(state="visible")
                                phase="palette"
                                page.locator("#open-palette").click();page.locator("#palette-query").fill("calc.py");page.locator('#palette-results [data-path="calc.py"]').wait_for(state="visible");grab("palette")
                                phase="file_open"
                                page.locator('#palette-results [data-path="calc.py"]').click();page.locator("#active-file").wait_for(state="visible");grab("file_open")
                                phase="terminal"
                                if not page.locator("#terminal-panel").is_visible():page.locator("#terminal-toggle").click()
                                page.locator("#terminal-panel").wait_for(state="visible");page.locator("#terminal-command").scroll_into_view_if_needed();grab("terminal")
                                phase="git"
                                if not page.locator("#git-panel").is_visible():page.locator("#git-toggle").click()
                                page.locator("#git-panel").wait_for(state="visible");page.locator("#git-paths").scroll_into_view_if_needed();grab("git")
                                phase="innovations"
                                if not page.locator("#innovations-panel").is_visible():page.locator("#innovations-toggle").click()
                                page.locator("#innovations-panel").wait_for(state="visible");page.locator("#innovation-impact-run").scroll_into_view_if_needed();grab("innovations")
                                # Both innovation feature sections must be actually reachable, not just markup.
                                for state,selector in (("design","#innovation-design-preview"),("ai","#innovation-ai-capture")):
                                    phase=state
                                    entry=page.locator(selector);entry.scroll_into_view_if_needed();assert entry.is_visible() and entry.evaluate("(e)=>{const r=e.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}");grab(state)
                                phase="workspace_focus"
                                page.keyboard.press("Tab")
                                kb=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}")
                                assert kb["tag"]!="BODY" and kb["visible"] and kb["outline"]!="none" and kb["width"]>0,"workspace keyboard focus"
                            except Exception as e:
                                errors.append(f"{theme}/{w}: {type(e).__name__}")
                                # Bound diagnostics to synthetic scenario labels and known transport categories.
                                # Never print exception messages (which may contain a launch fragment/token).
                                message=str(e)
                                kind=("connection_refused" if "ECONNREFUSED" in message or "ERR_CONNECTION_REFUSED" in message else
                                      "connection_reset" if "ECONNRESET" in message or "ERR_CONNECTION_RESET" in message else
                                      "assertion" if isinstance(e,AssertionError) else "timeout" if "Timeout" in type(e).__name__ else "other")
                                result["error_details"].append({"theme":theme,"viewport":w,"phase":phase,"kind":kind,"host_alive":host.poll() is None})
                            finally:ctx.close()
                finally:browser.close()
        except Exception as e:
            errors.append(type(e).__name__)
            if info is None:
                result["launch_error"]={"type":type(e).__name__,"exit_code":host.poll(),"stderr_bytes":stderr_path.stat().st_size,"elapsed_ms":round((time.perf_counter()-readiness_started)*1000,3),"stdout_lines":readiness_lines}
        finally:
            stop_owned_tree(host)
            err.close()
            raw=stderr_path.read_text(encoding="utf-8",errors="replace")
            if secret:raw=raw.replace(secret,"[REDACTED]")
            (out/"server.stderr.txt").write_text(re.sub(r"#session=[A-Za-z0-9_-]+","#session=[REDACTED]",raw),encoding="utf-8")
    result["theme_body_colors"]=colors;result["external_requests"]=len(external)
    if len(colors)!=2 or len(set(colors.values()))!=2:errors.append("distinct theme backgrounds unproven")
    result["expected_states"]=80;result["actual_states"]=len(rows)
    if rows:
        result["contrast"]=contrast(copy.deepcopy(rows))
        result["overflow_states"]=sum(r["scrollWidth"]>r["width"] for r in rows)
        result["below24_states"]=sum(r["below24"]>0 for r in rows)
        result["unnamed_states"]=sum(r["unnamedControls"]>0 for r in rows)
    c=result.get("contrast",{})
    passed=len(rows)==80 and not errors and not external and c.get("failed_occurrences")==0 and c.get("unknown_background_samples")==0 and result["overflow_states"]==result["below24_states"]==result["unnamed_states"]==0
    result["status"]="PASS_SCOPED_DYNAMIC_UI" if passed else "FAIL"
    result["physical_mobile"]="HOLD_EXTERNAL";result["runtime_llm_calls"]=0
    result["proof_sha256"]=sha(json.dumps(result,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
    (out/"receipt.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    if secret:
        assert all(secret.encode() not in f.read_bytes() for f in out.rglob("*") if f.is_file()), "Sensitive token detected in evidence"
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","assets","contrast")},ensure_ascii=False))
    return 0 if passed else 1
if __name__=="__main__":sys.exit(main())
