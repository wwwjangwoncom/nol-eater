"""Actual localhost IDE acceptance. Run against assembled candidate, never the original user workspace."""
import traceback
import argparse,hashlib,json,os,pathlib,queue,re,shutil,subprocess,sys,tempfile,threading,time
import psutil
from playwright.sync_api import sync_playwright,expect

ROOT=pathlib.Path(__file__).resolve().parents[2]
def digest(b):return hashlib.sha256(b).hexdigest()
def git(ws,*args):return subprocess.check_output(["git","-C",str(ws),*args],text=True).strip()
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
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=pathlib.Path,required=True);mode=parser.add_mutually_exclusive_group();mode.add_argument("--live-ai",action="store_true");mode.add_argument("--hosted",action="store_true");parser.add_argument("--owner-overage-off-confirmed",action="store_true",help="Only use after direct owner confirmation; no machine billing verification implied");args=parser.parse_args()
    if args.live_ai != args.owner_overage_off_confirmed:parser.error("--live-ai requires explicit owner overage-off attestation; no live call is made otherwise")
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    cases={};receipt={"scope":"actual synthetic local workspace; emulated viewports, not physical device","cases":cases,"live_ai_opt_in":args.live_ai,"hosted_deterministic_scope":args.hosted,"owner_overage_off_attestation":args.owner_overage_off_confirmed}
    secret=""
    def safe_error(e):
        # Exception strings can contain partial request credentials; never persist them.
        return type(e).__name__
    def test(name,fn):
        try: cases[name]={"status":"PASS","evidence":fn()}
        except Exception as e:cases[name]={"status":"FAIL","error":safe_error(e),"frames":[{"file":pathlib.Path(f.filename).name,"line":f.lineno,"function":f.name} for f in traceback.extract_tb(e.__traceback__) if pathlib.Path(f.filename).name==pathlib.Path(__file__).name]}
    with tempfile.TemporaryDirectory(prefix="nol-ide-e2e-") as tmp:
        tmp=pathlib.Path(tmp).resolve(strict=True)
        ws=tmp/"workspace";shutil.copytree(ROOT/"examples/ide-v1-sample",ws)
        git(ws,"init");git(ws,"config","commit.gpgsign","false");git(ws,"config","core.autocrlf","false");git(ws,"config","core.hooksPath",os.devnull);git(ws,"config","user.name","NOL E2E");git(ws,"config","user.email","nol-e2e@example.invalid");git(ws,"add",".");git(ws,"-c","core.hooksPath=/dev/null","commit","-m","synthetic baseline")
        stderr_path=tmp/"server.stderr";stderr=stderr_path.open("wb")
        start=time.perf_counter()
        p=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide","--workspace",str(ws),"--port","0","--allow-shell","--no-browser"],stdout=subprocess.PIPE,stderr=stderr,text=True,encoding="utf-8")
        q=queue.Queue()
        readiness_started=time.perf_counter();readiness_lines=0
        def collect():
            nonlocal readiness_lines
            for line in p.stdout:
                readiness_lines+=1
                try:
                    obj=json.loads(line)
                    if isinstance(obj,dict) and "url" in obj:q.put(obj)
                except ValueError:continue
            q.put(None)
        info=None
        t=threading.Thread(target=collect,daemon=True);t.start()
        try:
            info=q.get(timeout=15)
            receipt["readiness"]={"elapsed_ms":round((time.perf_counter()-readiness_started)*1000,3),"stdout_lines":readiness_lines,"child_exit":p.poll()}
            if info is None:raise EOFError
            server_ms=(time.perf_counter()-start)*1000;url=info["url"];secret=info["token"];launch=info["launch_url"];assert re.fullmatch(r"http://127\.0\.0\.1:\d+/?",url) and launch==url.rstrip("/")+"/#session="+secret and re.fullmatch(r"[A-Za-z0-9_-]{40,80}",secret)
            with sync_playwright() as pw:
                chrome=os.getenv("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                options={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"]}
                if pathlib.Path(chrome).exists():options["executable_path"]=chrome
                browser=pw.chromium.launch(**options)
                ctx=browser.new_context(viewport={"width":1440,"height":900},record_video_dir=str(out/"video"),record_video_size={"width":1440,"height":900})
                page=ctx.new_page();errors=[];external=[]
                page.on("pageerror",lambda e:errors.append(safe_error(e)))
                page.on("request",lambda r:external.append(r.url.split("?")[0]) if not r.url.startswith(url.rstrip("/")+"/") and r.url not in ("about:blank",url) else None)
                # Bootstrap may complete on navigation or on the explicit workspace click.
                # Register before either one; never infer success from visibility alone.
                bootstrap=[]
                def session_response(r):
                    if r.url.endswith("/api/session") and r.ok:bootstrap.append(r.status)
                page.on("response",session_response)
                ui_start=time.perf_counter();page.goto(launch);page.wait_for_function("!location.hash")
                page.locator("#open-workspace").click()
                deadline=time.perf_counter()+15
                while not bootstrap and time.perf_counter()<deadline:page.wait_for_timeout(20)
                page.remove_listener("response",session_response)
                assert 200 in bootstrap,"authenticated session response not observed"
                page.locator("#workspace").wait_for(state="visible");elapsed=server_ms+(time.perf_counter()-ui_start)*1000
                test("launch_le_3s",lambda: ({"elapsed_ms":elapsed} if elapsed<=3000 else (_ for _ in ()).throw(AssertionError(f"{elapsed:.3f}ms >3000"))))
                def open_file(name):
                    page.locator("#open-palette").click();page.locator("#palette-query").fill(name)
                    page.locator(f'#palette-results [data-path="{name}"]').click()
                    expect(page.locator("#active-file")).to_contain_text(name)
                def edit(name,content):
                    open_file(name)
                    editor=page.locator(".cm-content[contenteditable=true]")
                    editor.wait_for(state="visible",timeout=15000)
                    expect(editor).to_contain_text((ws/name).read_text(encoding="utf-8").splitlines()[0])
                    wanted=digest(content.encode("utf-8"));prior=digest((ws/name).read_bytes());replies=[];started=time.perf_counter()
                    def file_response(response):
                        if not response.url.endswith("/api/file") or response.request.method!="POST":return
                        try:
                            data=response.request.post_data_json
                            if data.get("path")==name:
                                text=data.get("text");replies.append({"status":response.status,"text_sha256":digest(text.encode("utf-8")) if isinstance(text,str) else None,"expected_sha256":data.get("expected_sha256")})
                        except (TypeError,ValueError,AttributeError):replies.append({"malformed_response":True})
                    page.on("response",file_response)
                    try:
                        editor.click();editor.press("ControlOrMeta+a");page.keyboard.insert_text(content)
                        page.locator("#save-file").click()
                        # Wait for the actual authenticated matching write response AND exact on-disk bytes.
                        deadline=time.perf_counter()+10
                        while time.perf_counter()<deadline:
                            actual=digest((ws/name).read_bytes())
                            if actual==wanted and any(r.get("status")==200 and r.get("text_sha256")==wanted for r in replies):return
                            page.wait_for_timeout(50)
                        raise AssertionError("actual matching save response and disk SHA not observed")
                    finally:
                        page.remove_listener("response",file_response)
                        receipt.setdefault("save_observations",[]).append({"path":name,"prior_sha256":prior,"wanted_sha256":wanted,"disk_sha256":digest((ws/name).read_bytes()),"responses":replies,"elapsed_ms":round((time.perf_counter()-started)*1000,3),"active_file":page.locator("#active-file").inner_text()})
                def file_case():
                    original=(ws/"calc.py").read_text(encoding="utf-8")
                    updated=original+"\n# saved by actual UI\n"
                    edit("calc.py",updated)
                    assert git(ws,"diff","--","calc.py")
                    return {"path":"calc.py","sha256":digest((ws/"calc.py").read_bytes())}
                test("file_palette_edit_save",file_case)
                def terminal_case():
                    if not page.locator("#terminal-panel").is_visible():page.locator("#terminal-toggle").click()
                    page.locator("#terminal-command").fill("python app.py");page.locator("#terminal-run").click()
                    expect(page.locator("#terminal-output")).to_contain_text("NOL_IDE_SYNTHETIC_FAILURE",timeout=15000)
                    line=page.locator('#diagnostics-list button[data-path="app.py"][data-line="5"]')
                    jump=int(line.get_attribute("data-line"));assert jump==5
                    line.click();expect(page.locator("#active-file")).to_contain_text("app.py")
                    actual_line=page.locator(".cm-content[contenteditable=true]").evaluate("(e)=>{let n=getSelection().anchorNode;if(n?.nodeType===3)n=n.parentElement;const l=n?.closest('.cm-line');return [...e.querySelectorAll('.cm-line')].indexOf(l)+1}")
                    assert actual_line==jump
                    return {"actual_error":True,"jump_line":jump}
                test("shell_error_jump",terminal_case)
                def git_case():
                    if not page.locator("#git-panel").is_visible():page.locator("#git-toggle").click()
                    head_before=git(ws,"rev-parse","HEAD");page.locator("#git-paths").fill("calc.py");page.locator("#git-stage").click()
                    for _ in range(50):
                        if git(ws,"diff","--cached","--name-only").splitlines()==["calc.py"]:break
                        page.wait_for_timeout(50)
                    else:raise AssertionError("not staged")
                    page.locator("#git-message").fill("synthetic UI commit");page.locator("#git-commit").click()
                    for _ in range(50):
                        if git(ws,"log","-1","--format=%s")=="synthetic UI commit":break
                        page.wait_for_timeout(50)
                    else:raise AssertionError("commit absent")
                    assert git(ws,"rev-parse","HEAD")!=head_before and git(ws,"diff-tree","--no-commit-id","--name-only","-r","HEAD").splitlines()==["calc.py"]
                    return {"commit":git(ws,"rev-parse","HEAD")}
                test("git_stage_commit",git_case)
                headers={"X-NOL-Session":secret,"Origin":url.rstrip("/")}
                bootstrap=page.request.get(url.rstrip("/")+"/api/session",headers=headers);assert bootstrap.ok
                def api(name,data):
                    r=page.request.post(url.rstrip("/")+"/api/innovation/"+name,data=data,headers=headers)
                    assert r.ok, f"API {name} HTTP {r.status}"
                    return r.json()
                def show_innovations():
                    if not page.locator("#innovations-panel").is_visible():page.locator("#innovations-toggle").click()
                def invoke_ui(name,button,panel,expected_payload,timeout=30000):
                    show_innovations()
                    with page.expect_response(lambda r:r.url.endswith("/api/innovation/"+name) and r.request.method=="POST",timeout=timeout) as event:
                        page.locator(button).click()
                    response=event.value;assert response.ok
                    actual=response.json()
                    assert response.request.post_data_json==expected_payload
                    expect(page.locator(panel+" .nol-status")).to_have_text(re.compile("^"+re.escape(actual["status"])+"(?:$|:.*)"),timeout=timeout)
                    for key in ("result_sha256","output_sha256","capture_id"):
                        if actual.get(key):
                            expect(page.locator(panel+" .nol-out")).to_contain_text(str(actual[key]),timeout=timeout)
                    return actual
                def impact_case():
                    paths=["dag/leaf.py","dag/consumer.py","dag/independent.py"]
                    show_innovations();page.locator("#innovation-impact-paths").fill("\n".join(paths))
                    a=invoke_ui("impact","#innovation-impact-run","#innovation-impact-panel",{"paths":paths})
                    old=(ws/paths[0]).read_text(encoding="utf-8");edit(paths[0],old.replace("(1+","(9+"))
                    b=invoke_ui("impact","#innovation-impact-run","#innovation-impact-panel",{"paths":paths})
                    assert a["status"]==b["status"]=="PASS" and set(a["executed"])==set(paths) and set(b["executed"])==set(paths[:2]) and set(b["cache_hits"])=={paths[2]} and b["cold_equal"] is True
                    return {"executed":b["executed"],"cache_hits":b["cache_hits"],"output_sha256":b["output_sha256"],"cold_equal":b["cold_equal"]}
                test("selective_dependency_reexecution",impact_case)
                def design_case():
                    original=(ws/"styles.css").read_text(encoding="utf-8")
                    edit("styles.css",original+"\n#problem { color: #eee; background: #fff; font-size: 9px; }\n")
                    show_innovations();page.locator("#innovation-design-html").fill("index.html");page.locator("#innovation-design-css").fill("styles.css")
                    a=invoke_ui("design","#innovation-design-preview","#innovation-design-panel",{"path":"index.html","style_paths":["styles.css"]})
                    edit("styles.css",original)
                    b=invoke_ui("design","#innovation-design-preview","#innovation-design-panel",{"path":"index.html","style_paths":["styles.css"]})
                    receipt["design_status_observed"]={"before":a.get("status"),"after":b.get("status"),"before_codes":[x.get("code") for x in a.get("diagnostics",[])],"after_codes":[x.get("code") for x in b.get("diagnostics",[])]}
                    assert a["status"]=="FAIL" and b["status"]=="PASS_STATIC"
                    return {"before_status":a["status"],"after_status":b["status"]}
                test("live_design_repair",design_case)
                def denied_ai():
                    show_innovations()
                    consent=page.locator("#innovation-ai-consent")
                    assert not consent.is_checked()
                    calls=[]
                    def seen(req):
                        if req.url.endswith("/api/innovation/ai-capture"):calls.append(True)
                    page.on("request",seen)
                    try:
                        page.locator("#innovation-ai-capture").click()
                        expect(page.locator("#innovation-ai-panel .nol-status")).to_contain_text("HOLD")
                        assert not calls,"unchecked UI must not dispatch"
                    finally:page.remove_listener("request",seen)
                    payloads=[
                        {"task_id":"mail-triage","approved":False,"overage_disabled_confirmed":True},
                        {"task_id":"mail-triage","approved":True},
                        {"task_id":"mail-triage","approved":True,"overage_disabled_confirmed":False},
                    ]
                    results=[]
                    for data in payloads:
                        r=page.request.post(url.rstrip("/")+"/api/innovation/ai-capture",data=data,headers=headers)
                        a=r.json()
                        assert a.get("status") in ("REJECT","HOLD") and a.get("runtime_llm_calls")==0 and not a.get("capture_id")
                        results.append({"http":r.status,"status":a["status"],"runtime_llm_calls":0})
                    return {"ui_requests_without_consent":0,"rejected_api":results}
                test("ai_requires_exact_approval",denied_ai)
                if args.live_ai:
                    def ai():
                        show_innovations();consent=page.locator("#innovation-ai-consent");expect(page.locator("#innovation-ai-panel")).to_contain_text("I confirm subscription overage is disabled");assert args.owner_overage_off_confirmed;consent.check()
                        a=invoke_ui("ai-capture","#innovation-ai-capture","#innovation-ai-panel",{"task_id":"mail-triage","approved":True,"overage_disabled_confirmed":True},timeout=180000)
                        assert a["status"]=="CAPTURED" and a["capture_id"] and a["runtime_llm_calls"]==1
                        expect(page.locator("#innovation-capture-id")).to_have_value(a["capture_id"])
                        b=invoke_ui("ai-reuse","#innovation-ai-reuse","#innovation-ai-panel",{"capture_id":a["capture_id"]})
                        assert b["status"]=="VERIFIED_REUSE" and b["runtime_llm_calls"]==0 and a["result_sha256"]==b["result_sha256"] and a["verified_output"]==b["verified_output"]
                        return {"capture_id":a["capture_id"],"model":a.get("model"),"result_sha256":b["result_sha256"],"reuse_llm_calls":0,"capture_llm_calls":1,"billing_status":a.get("billing_status"),"owner_attested_overage_off":True}
                    test("actual_subscribed_ai_promote_reuse",ai)
                else:cases["actual_subscribed_ai_promote_reuse"]={"status":"HOLD_EXTERNAL","reason":"--live-ai not enabled"}
                def views():
                    evidence=[]
                    for w,h in ((390,844),(768,1024),(800,900),(1280,720),(1440,900)):
                        page.set_viewport_size({"width":w,"height":h});page.wait_for_timeout(200)
                        size=page.evaluate("() => ({width:innerWidth,scroll:document.documentElement.scrollWidth})")
                        assert secret not in page.locator("body").inner_text() and not page.evaluate("location.hash")
                        shot=out/f"viewport-{w}.png";page.screenshot(path=str(shot))
                        assert size["scroll"]<=w, size
                        evidence.append({"width":w,"sha256":digest(shot.read_bytes())})
                    return evidence
                test("five_viewports",views)
                ctx.close();browser.close()
                def video_case():
                    videos=[f for f in (out/"video").glob("*.webm") if f.stat().st_size>0];assert videos
                    return {"videos":[{"name":f.name,"bytes":f.stat().st_size,"sha256":digest(f.read_bytes())} for f in videos]}
                test("actual_browser_capture",video_case)
                test("no_external_or_js_error",lambda:{"external":0,"page_errors":0} if not external and not errors else (_ for _ in ()).throw(AssertionError(f"external={len(external)} page_errors={len(errors)}")))
        except Exception as e:
            cases["harness"]={"status":"FAIL","error":safe_error(e)}
            if info is None:
                receipt["launch_error"]={"type":type(e).__name__,"exit_code":p.poll(),"stderr_bytes":stderr_path.stat().st_size,"elapsed_ms":round((time.perf_counter()-readiness_started)*1000,3),"stdout_lines":readiness_lines}
        finally:
            stop_owned_tree(p)
            stderr.close()
            raw=stderr_path.read_text(encoding="utf-8",errors="replace")
            if secret:raw=raw.replace(secret,"[REDACTED]")
            (out/"server.stderr.txt").write_text(re.sub(r"#session=[A-Za-z0-9_-]+","#session=[REDACTED]",raw),encoding="utf-8")
    receipt["pass"]=sum(c["status"]=="PASS" for c in cases.values());receipt["fail"]=sum(c["status"]=="FAIL" for c in cases.values());receipt["hold"]=sum(c["status"].startswith("HOLD") for c in cases.values())
    (out/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
    if secret:
        assert all(secret.encode() not in f.read_bytes() for f in out.rglob("*") if f.is_file()), "Sensitive token detected in evidence"
    print(json.dumps({k:v for k,v in receipt.items() if k!="cases"}))
    return 1 if receipt["fail"] else 2 if receipt["hold"] and not args.hosted else 0
if __name__=="__main__":sys.exit(main())
