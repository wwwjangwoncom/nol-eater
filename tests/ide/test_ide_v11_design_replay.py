"""Actual next-wave fixed-scope IDE browser design replay; unknown/AA/target failures stay FAIL."""
import argparse,copy,hashlib,json,os,pathlib,queue,re,shutil,subprocess,sys,tempfile,threading,time
from urllib.parse import urlsplit
import psutil
from playwright.sync_api import sync_playwright,expect
ROOT=pathlib.Path(__file__).resolve().parents[2]
DOC_START="Meta+ArrowUp" if sys.platform=="darwin" else "Control+Home"
DOC_END="Meta+ArrowDown" if sys.platform=="darwin" else "Control+End"
STATES=("welcome","palette","file_open","terminal","git","innovations","design","ai",
        "session_saved","session_offer","session_restore_conflict","session_cleared",
        "project_search","project_preview","test_discovered","test_result",
        "debugger_describe","debugger_paused","debugger_step","debugger_finished",
        "extensions_catalog","extensions_consent_hold","extensions_run_result","extensions_detached",
        "lsp_commands","lsp_diagnostics","lsp_definition","lsp_references","lsp_completion","lsp_rename_preview",
        "ts_definition","ts_diagnostics","js_definition","js_references","css_diagnostics","html_completion","rust_definition",
        "js_debugger_describe","js_debugger_paused","js_debugger_step","js_debugger_stopped","nol_format","nol_diagnostic","rust_debugger_describe","rust_debugger_paused","rust_debugger_step","rust_debugger_finished","editor_keyboard_exit",
        "snapshot_built","snapshot_candidates","snapshot_stale_hold","snapshot_refreshed","snapshot_navigate","snapshot_cleared",
        "lsp_format_preview","lsp_format_applied","lsp_completion_preview","fabric_inspector","fabric_connections","fabric_registry")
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
    p=argparse.ArgumentParser();p.add_argument("--out",type=pathlib.Path,required=True);p.add_argument("--diagnostic",action="store_true")
    p.add_argument("--lsp-node",default=os.environ.get("NOL_LSP_NODE") or shutil.which("node"))
    p.add_argument("--lsp-pyright-tarball",default=os.environ.get("NOL_LSP_PYRIGHT_TARBALL") or str(pathlib.Path.home()/"nol-lsp-tools-pyright-1.1.414"/"pyright-1.1.414.tgz"))
    p.add_argument("--lsp-web-tools",default=os.environ.get("NOL_LSP_WEB_TOOLS") or str(pathlib.Path.home()/"nol-lsp-tools-web-20270102"))
    p.add_argument("--lsp-rust-analyzer",default=os.environ.get("NOL_LSP_RUST_ANALYZER") or str(pathlib.Path.home()/"nol-lsp-tools-rust-analyzer-20261228"/"rust-analyzer.exe"))
    p.add_argument("--lsp-rustfmt",default=os.environ.get("NOL_LSP_RUSTFMT"))
    p.add_argument("--dap-adapter",default=os.environ.get("NOL_DAP_EXTERNAL_ADAPTER"))
    p.add_argument("--dap-adapter-sha256",default=os.environ.get("NOL_DAP_EXTERNAL_ADAPTER_SHA256"))
    args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    if not args.lsp_node or not pathlib.Path(args.lsp_node).is_file() or not pathlib.Path(args.lsp_pyright_tarball).is_file() or not (pathlib.Path(args.lsp_web_tools)/"package-lock.json").is_file() or not pathlib.Path(args.lsp_rust_analyzer).is_file():
        (out/"receipt.json").write_text(json.dumps({"status":"HOLD_EXTERNAL","reason":"Verified local Node/Pyright/web-language tools and Rust Analyzer required for actual LSP states; no state skipped or fabricated","expected_states":len(STATES)*10}),encoding="utf-8");return 2
    if not args.lsp_rustfmt or not pathlib.Path(args.lsp_rustfmt).is_file():
        (out/"receipt.json").write_text(json.dumps({"status":"HOLD_EXTERNAL","reason":"Explicit local Rustfmt required for full reviewed provider set","expected_states":len(STATES)*10}),encoding="utf-8");return 2
    if not args.dap_adapter or not pathlib.Path(args.dap_adapter).is_file() or not args.dap_adapter_sha256 or sha(pathlib.Path(args.dap_adapter).read_bytes())!=args.dap_adapter_sha256 or not shutil.which("rustc"):
        (out/"receipt.json").write_text(json.dumps({"status":"HOLD_EXTERNAL","reason":"Explicit SHA-pinned CodeLLDB adapter and local Rust compiler required for real debugger states; no state skipped or fabricated","expected_states":len(STATES)*10}),encoding="utf-8");return 2
    result={"lsp_node_sha256":sha(pathlib.Path(args.lsp_node).read_bytes()),"lsp_pyright_tarball_sha256":sha(pathlib.Path(args.lsp_pyright_tarball).read_bytes()),"lsp_web_tools_lock_sha256":sha((pathlib.Path(args.lsp_web_tools)/"package-lock.json").read_bytes()),"lsp_rust_analyzer_sha256":sha(pathlib.Path(args.lsp_rust_analyzer).read_bytes()),"scope":"fixed actual IDE next-wave shell, session/project/debugger/extensions/multi-provider LSP states, two themes, five emulated viewports, observed states only","rows":[],"errors":[]}
    paths=subprocess.check_output(["git","ls-files","src/ide"],cwd=ROOT,text=True).splitlines()
    assert paths, "no registered IDE web files"
    assets={};raw_assets={}
    for name in paths:
        expected=subprocess.check_output(["git","show","HEAD:"+name],cwd=ROOT)
        assert (ROOT/name).read_bytes()==expected, "source differs from commit"
        assets[name]=sha(expected);raw_assets[name]=expected
    result["reference_commit"]=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    result["probe_sha256"]=sha(pathlib.Path(__file__).read_bytes());result["measurement_helper_sha256"]=sha((ROOT/"tools/design_dynamic_replay.py").read_bytes());result["assets"]=assets;result["source_sha256"]=sha(json.dumps(assets,sort_keys=True,separators=(",",":")).encode())
    rows=result["rows"];external=[];errors=result["errors"];colors={}
    with tempfile.TemporaryDirectory(prefix="nol-ide-ui-replay-") as td:
        ws=pathlib.Path(td).resolve()/"fixture";shutil.copytree(ROOT/"examples/ide-v1-sample",ws)
        (ws/"test_visual_fixture.py").write_bytes(b"import unittest\nclass VisualTest(unittest.TestCase):\n    def test_ok(self): self.assertEqual(1+1,2)\n")
        (ws/"debug_visual.py").write_bytes(b"def add(a):\n    interim = a + 1\n    return interim\n\nx = 3\ny = add(x)\nz = y * 2\nassert z == 8\n")
        (ws/"a.py").write_bytes(b'def greet(name: str) -> str:\n    return "Hi " + name\n')
        (ws/"b.py").write_bytes(b"from a import greet\nvalue = greet(42)\ngre\n")
        (ws/"a.ts").write_bytes(b'export function greet(name: string): string { return "Hi " + name; }\n')
        (ws/"b.ts").write_bytes(b'import { greet } from "./a";\nconst value = greet(42);\ngre\n')
        # Distinct JS base names avoid TypeScript module substitution to a.ts when both a.ts and a.js exist.
        # Initial 62c7cb2 actual diagnostic stopped at JS definition with same-basename fixture; preserve that receipt.
        (ws/"js_source.js").write_bytes(b'export function greet(name) { return name; }\n')
        (ws/"js_use.js").write_bytes(b'import { greet } from "./js_source";\nconst value = greet(42);\n')
        (ws/"lsp_sample.css").write_bytes(b"a { color: #ggg; unknown-prop:1; }\n")
        (ws/"lsp_sample.html").write_bytes(b"<div><")
        (ws/"src").mkdir(exist_ok=True)
        (ws/"src/lib.rs").write_bytes(b"mod util;\npub fn call()->i32 { util::greet() }\n")
        (ws/"src/util.rs").write_bytes(b"pub fn greet()->i32 { 42 }\n")
        lsp_original={x:(ws/x).read_bytes() for x in ("a.py","b.py","a.ts","b.ts","js_source.js","js_use.js","lsp_sample.css","lsp_sample.html","src/lib.rs","src/util.rs")}
        (ws/"sample.js").write_bytes(b"let value = 3;\nvalue += 2;\nvalue += 4;\nsetInterval(() => {}, 1000);\n")
        nol_original=(ROOT/"examples/nol-ref/selfhost.nol").read_bytes()
        nol_bad=nol_original.decode("utf-8").splitlines();nol_i=next(i for i,x in enumerate(nol_bad) if x.startswith("node "));nol_bad[nol_i]=nol_bad[nol_i][:-64]+"0"*64
        (ws/"selfhost.nol").write_bytes(nol_original);(ws/"broken.nol").write_bytes(("\n".join(nol_bad)+"\n").encode())
        snap_original=b"snapshot_alpha\n";snap_changed=b"prefix\nsnapshot_alpha\n";snap_file=ws/"snapshot-note.txt";snap_file.write_bytes(snap_original)
        fmt_original=b"const datum={a:1,b:2};\n";fmt_file=ws/"format-fixture.ts";fmt_file.write_bytes(fmt_original)
        calc_original=(ws/"calc.py").read_bytes()
        rust_main=ws/"main.rs";rust_bin=ws/("main.exe" if os.name=="nt" else "main")
        rust_main.write_bytes(b"fn main() {\n    let mut n = 41i32;\n    n += 1;\n    std::hint::black_box(n);\n}\n")
        build=subprocess.run(["rustc","-g","-C","opt-level=0",str(rust_main),"-o",str(rust_bin)],cwd=ws,capture_output=True,timeout=60)
        if build.returncode!=0:
            (out/"receipt.json").write_text(json.dumps({"status":"HOLD_EXTERNAL","reason":"Local synthetic Rust debug binary build failed","compiler_exit":build.returncode,"expected_states":len(STATES)*10}),encoding="utf-8");return 2
        result["lsp_rustfmt_sha256"]=sha(pathlib.Path(args.lsp_rustfmt).read_bytes());result["dap_adapter_sha256"]=args.dap_adapter_sha256;result["dap_program_sha256"]=sha(rust_bin.read_bytes());result["dap_source_sha256"]=sha(rust_main.read_bytes())
        env=dict(os.environ,NOL_DAP_EXTERNAL_TRANSPORT="codelldb-reverse",NOL_DAP_EXTERNAL_ADAPTER=args.dap_adapter,NOL_DAP_EXTERNAL_ADAPTER_SHA256=args.dap_adapter_sha256,NOL_DAP_EXTERNAL_PROGRAM=str(rust_bin),NOL_DAP_EXTERNAL_PROGRAM_SHA256=result["dap_program_sha256"])
        q=queue.Queue();stderr_path=pathlib.Path(td)/"server.stderr";err=stderr_path.open("wb");secret=""
        host=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide","--workspace",str(ws),"--port","0","--allow-shell","--allow-lsp","--lsp-node",args.lsp_node,"--lsp-pyright-tarball",args.lsp_pyright_tarball,"--lsp-web-tools",args.lsp_web_tools,"--lsp-rust-analyzer",args.lsp_rust_analyzer,"--lsp-rustfmt",args.lsp_rustfmt,"--no-browser"],env=env,stdout=subprocess.PIPE,stderr=err,text=True,encoding="utf-8")
        def reader():
            for line in host.stdout:
                try:
                    x=json.loads(line)
                    if isinstance(x,dict) and "url" in x:q.put(x)
                except ValueError:pass
        threading.Thread(target=reader,daemon=True).start()
        try:
            info=q.get(timeout=15);base=info["url"].rstrip("/")+"/";secret=info["token"];launch=info["launch_url"];assert re.fullmatch(r"http://127\.0\.0\.1:\d+/",base) and launch==base+"#session="+secret and re.fullmatch(r"[A-Za-z0-9_-]{40,80}",secret)
            with sync_playwright() as pw:
                chrome=os.environ.get("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                opts={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"],"env":{k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","PATH","USERPROFILE","HOME","LOCALAPPDATA","APPDATA","LANG","LC_ALL"}}}
                if pathlib.Path(chrome).exists():opts["executable_path"]=chrome
                browser=pw.chromium.launch(**opts)
                result["browser_version"]=browser.version
                try:
                    for theme in ("light","dark"):
                        for w,h in (((390,844),) if theme=="light" else ((1440,900),)) if args.diagnostic else ((390,844),(768,1024),(800,900),(1280,720),(1440,900)):
                            ctx=browser.new_context(viewport={"width":w,"height":h},color_scheme=theme,service_workers="block")
                            def route(r):
                                u=urlsplit(r.request.url);v=urlsplit(base)
                                if (u.scheme,u.netloc)==(v.scheme,v.netloc):r.continue_()
                                else:external.append("external_request");r.abort()
                            ctx.route("**/*",route)
                            ctx.route_web_socket("**/*",lambda r:r.close(code=1008,reason="blocked"))
                            page=ctx.new_page();page.on("pageerror",lambda e:errors.append("pageerror"))
                            def grab(state,entry=None):
                                if entry is not None:
                                    entry.scroll_into_view_if_needed()
                                    assert entry.is_visible() and entry.evaluate("(e)=>{const r=e.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}"),state
                                page.wait_for_timeout(80)
                                m=page.evaluate(measurement_script());m["state"]=state;m["theme_request"]=theme;m["viewport"]=w
                                assert secret not in page.locator("body").inner_text() and not page.evaluate("location.hash")
                                shot=out/f"{theme}-{w}-{state}.png";page.screenshot(path=str(shot));m["screenshot_sha256"]=sha(shot.read_bytes())
                                rows.append(m)
                            try:
                                page.goto(launch);page.wait_for_function("!location.hash");page.locator("#welcome-screen").wait_for(state="visible")
                                # Measure actual theme rather than treating a media preference as a change.
                                assert page.locator("html").get_attribute("data-theme")==theme
                                colors.setdefault(theme,page.locator("body").evaluate("(e)=>getComputedStyle(e).backgroundColor"))
                                for path,expected in assets.items():
                                    if not path.startswith("src/ide/web/"):continue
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
                                page.keyboard.press("Tab");focus=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}")
                                assert focus["tag"]!="BODY" and focus["visible"] and focus["outline"]!="none" and focus["width"]>0, "welcome keyboard focus"
                                grab("welcome")
                                page.locator("#open-workspace").click()
                                assert not page.request.get(base+"api/session").ok and not page.request.get(base+"api/session-state").ok
                                page.locator("#workspace").wait_for(state="visible")
                                page.locator("#open-palette").click();page.locator("#palette-query").fill("calc.py");page.locator('#palette-results [data-path="calc.py"]').wait_for(state="visible");grab("palette")
                                page.locator('#palette-results [data-path="calc.py"]').click();page.locator("#active-file").wait_for(state="visible");grab("file_open")
                                if not page.locator("#terminal-panel").is_visible():page.locator("#terminal-toggle").click()
                                page.locator("#terminal-panel").wait_for(state="visible");page.locator("#terminal-command").scroll_into_view_if_needed();grab("terminal")
                                if not page.locator("#git-panel").is_visible():page.locator("#git-toggle").click()
                                page.locator("#git-panel").wait_for(state="visible");page.locator("#git-paths").scroll_into_view_if_needed();grab("git")
                                if not page.locator("#innovations-panel").is_visible():page.locator("#innovations-toggle").click()
                                page.locator("#innovations-panel").wait_for(state="visible");page.locator("#innovation-impact-run").scroll_into_view_if_needed();grab("innovations")
                                # Both innovation feature sections must be actually reachable, not just markup.
                                for state,selector in (("design","#innovation-design-preview"),("ai","#innovation-ai-capture")):
                                    entry=page.locator(selector);entry.scroll_into_view_if_needed();assert entry.is_visible() and entry.evaluate("(e)=>{const r=e.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}");grab(state)
                                # Actual recovery state, never load or write a user's workspace.
                                page.locator("#innovations-toggle").click()
                                expect(page.locator("#active-file")).to_contain_text("calc.py")
                                ed=page.locator('[data-testid=editor-content]');ed.click();page.keyboard.press(DOC_END);page.keyboard.press("Enter");page.keyboard.type("# visual recovery draft")
                                page.locator("#session-toggle").check()
                                expect(page.locator("#session-state")).to_contain_text("Session recovery on: saved.",timeout=15000)
                                saved=page.evaluate("async()=>window.nolIde.api('/api/session-state')");assert saved["state"]["tabs"] and "visual recovery draft" in saved["state"]["tabs"][0]["draft_text"]
                                grab("session_saved",page.locator("#session-state"))
                                (ws/"calc.py").write_bytes(calc_original+b"\n# external visual conflict\n")
                                old=page;page=ctx.new_page();page.on("pageerror",lambda e:errors.append("pageerror"));page.goto(launch)
                                expect(page.locator("#session-restore")).to_be_enabled(timeout=15000)
                                expect(page.locator("#session-summary")).to_contain_text("conflict")
                                grab("session_offer",page.locator("#session-restore"))
                                page.locator("#session-restore").click()
                                expect(page.locator("#active-file")).to_contain_text("conflict",timeout=15000)
                                expect(page.locator('[data-testid=editor-content]')).to_contain_text("visual recovery draft")
                                expect(page.locator("#autosave-toggle")).not_to_be_checked()
                                grab("session_restore_conflict",page.locator("#session-state"))
                                assert (ws/"calc.py").read_bytes()==calc_original+b"\n# external visual conflict\n"
                                page.once("dialog",lambda d:d.accept())
                                page.locator("#session-clear-ws").click()
                                expect(page.locator("#session-state")).to_contain_text("cleared",timeout=10000)
                                assert page.evaluate("async()=>window.nolIde.api('/api/session-state')")["state"] is None
                                grab("session_cleared",page.locator("#session-clear-ws"));old.close(run_before_unload=False)
                                (ws/"calc.py").write_bytes(calc_original)
                                # Actual project search/preview and approved synthetic unittest.
                                project=page.locator("#project-tools-host")
                                project.locator("summary").click()
                                query=project.get_by_label("Search query");query.fill("add_one")
                                project.get_by_role("button",name="Search",exact=True).click()
                                expect(project.get_by_label("Search results").locator("button").first).to_be_visible(timeout=15000)
                                grab("project_search",project.get_by_label("Search results").locator("button").first)
                                project.get_by_label("Replacement").fill("add_one_preview")
                                project.get_by_role("button",name="Preview replacement").click()
                                expect(project.get_by_role("button",name="Apply preview")).to_be_enabled(timeout=15000)
                                grab("project_preview",project.get_by_label("Proposed changes"))
                                assert (ws/"calc.py").read_bytes()==calc_original
                                # Actual approved immutable candidate snapshot, stale verification, refresh and navigation.
                                snap_file.write_bytes(snap_original)
                                initial_file=page.locator("#active-file").inner_text()
                                build_snapshot=project.get_by_role("button",name="Build snapshot",exact=True)
                                warm_snapshot=project.get_by_role("button",name="Search snapshot candidates",exact=True)
                                page.once("dialog",lambda d:d.accept());build_snapshot.click()
                                expect(project).to_contain_text("Snapshot v1",timeout=30000);expect(project).to_contain_text("freshness unknown");expect(project).to_contain_text("search.snapshot_query.v1")
                                grab("snapshot_built",project.get_by_text("Snapshot built",exact=True))
                                query.fill("snapshot_alpha");warm_snapshot.click()
                                hits=project.get_by_label("Snapshot candidates");hit=hits.get_by_role("button",name="snapshot-note.txt:1:1",exact=True);expect(hit).to_be_visible(timeout=30000)
                                grab("snapshot_candidates",hit)
                                snap_file.write_bytes(snap_changed);hit.click()
                                expect(project).to_contain_text("source_changed",timeout=30000);expect(page.locator("#active-file")).to_have_text(initial_file)
                                grab("snapshot_stale_hold",project.get_by_text(re.compile("HOLD.*source_changed")))
                                project.get_by_label("Changed files (comma separated)").fill("snapshot-note.txt")
                                project.get_by_role("button",name="Refresh changed files",exact=True).click()
                                expect(project).to_contain_text("Snapshot refreshed",timeout=30000)
                                grab("snapshot_refreshed",project.get_by_text("Snapshot refreshed",exact=True))
                                warm_snapshot.click();hits.get_by_role("button",name="snapshot-note.txt:2:1",exact=True).click(timeout=30000)
                                expect(page.locator("#active-file")).to_contain_text("snapshot-note.txt",timeout=15000)
                                expect(page.locator(".cm-activeLine")).to_have_text("snapshot_alpha")
                                assert snap_file.read_bytes()==snap_changed
                                grab("snapshot_navigate",page.locator(".cm-content"))
                                project.get_by_role("button",name="Clear snapshot",exact=True).click()
                                expect(project).to_contain_text("Snapshot cleared");expect(warm_snapshot).to_be_disabled();expect(hits.get_by_role("button")).to_have_count(0)
                                grab("snapshot_cleared",project.get_by_text("Snapshot cleared",exact=True))
                                # Clear the synthetic stale fixture for the next exact viewport; the next build is explicit.
                                snap_file.write_bytes(snap_original)
                                # Actual typed fabric UI, on the same session after successful live snapshot verification.
                                page.locator("#innovations-toggle").click();fabric=page.locator("#node-fabric-panel")
                                expect(fabric).to_be_visible(timeout=15000)
                                with page.expect_response(lambda r:r.url.endswith("/api/fabric") and r.ok,timeout=15000) as refreshed_fabric:page.locator("#node-fabric-refresh").click()
                                fabric_data=refreshed_fabric.value.json();counts=fabric_data["counts"]
                                assert counts["registered"]==len(fabric_data["nodes"]) and counts["registered"]>=61 and counts["edges"]==len(fabric_data["edges"])
                                expect(page.locator("#node-fabric-status")).to_have_attribute("data-state","loaded")
                                grab("fabric_inspector",page.locator("#node-fabric-status"))
                                connections=page.locator("#node-fabric-connections")
                                for role in ("snapshot_hit.v1","verified_source_position.v1"):
                                    assert any(c.get("type")==role and c.get("status")=="VERIFIED" for c in fabric_data["connections"]),(role,"missing live verified edge")
                                    expect(connections.get_by_text(re.compile(re.escape(role)+".*VERIFIED")).last).to_be_visible()
                                grab("fabric_connections",connections.get_by_text(re.compile("verified_source_position\\.v1.*VERIFIED")).last)
                                fabric.locator("details summary").click();registry=page.locator("#node-fabric-registry");expect(registry.locator("li")).to_have_count(counts["registered"])
                                expect(registry).to_contain_text("Inputs:");expect(registry).to_contain_text("Outputs:");expect(registry).to_contain_text("Invoked in this session")
                                grab("fabric_registry",registry.locator("li").first)
                                page.locator("#innovations-toggle").click()
                                project.get_by_role("button",name="Discover tests").click()
                                run_test=project.get_by_role("button",name=re.compile("Run .*VisualTest.*test_ok",re.I))
                                expect(run_test).to_be_visible(timeout=15000)
                                grab("test_discovered",run_test)
                                page.once("dialog",lambda d:d.accept());run_test.click()
                                expect(project.get_by_label("Test output")).to_contain_text("OK",timeout=20000)
                                grab("test_result",project.get_by_label("Test output"))
                                # Actual source pin and synthetic debugger breakpoint/step/finish.
                                page.locator("#debugger-open").click()
                                dbg=page.locator("#debugger-panel");expect(dbg).to_be_visible()
                                dbg.get_by_label("Script path").fill("debug_visual.py")
                                dbg.get_by_label("Breakpoint lines (comma separated positive integers)").fill("6")
                                with page.expect_response(lambda r:r.url.endswith("/api/debugger/describe") and r.ok) as described:dbg.get_by_role("button",name="Describe").click()
                                assert described.value.json()["source_sha256"]==sha((ws/"debug_visual.py").read_bytes())
                                grab("debugger_describe",dbg.get_by_role("group",name="Source pin"))
                                dbg.get_by_role("checkbox").check();dbg.get_by_role("button",name="Launch with approval").click()
                                expect(dbg.get_by_role("status")).to_contain_text("paused",timeout=10000)
                                expect(dbg.locator(".nol-locals").first).to_contain_text("3")
                                grab("debugger_paused",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Step in",exact=True).click()
                                expect(dbg.get_by_text("debug_visual.py:2",exact=True).first).to_be_visible(timeout=10000)
                                grab("debugger_step",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Continue",exact=True).click();expect(dbg.get_by_role("status")).to_contain_text("finished",timeout=10000)
                                grab("debugger_finished",dbg.get_by_role("status"))
                                # Actual approved Node Inspector session via real UI. No substitute Python run.
                                dbg.get_by_label("Script path").fill("sample.js")
                                dbg.get_by_label("Breakpoint lines (comma separated positive integers)").fill("2")
                                with page.expect_response(lambda r:r.url.endswith("/api/debugger/describe") and r.ok) as described:dbg.get_by_role("button",name="Describe").click()
                                d=described.value.json();assert d["backend"]=="node" and d.get("provider_ready") and d["source_sha256"]==sha((ws/"sample.js").read_bytes())
                                expect(dbg.locator(".nol-pin")).to_contain_text("Node Inspector DAP")
                                grab("js_debugger_describe",dbg.get_by_role("group",name="Source pin"))
                                dbg.get_by_role("checkbox").check();dbg.get_by_role("button",name="Launch with approval").click()
                                expect(dbg.get_by_role("status")).to_contain_text("paused",timeout=15000)
                                expect(dbg.locator(".nol-locals").first).to_contain_text("value")
                                expect(dbg.locator(".nol-locals").first).to_contain_text("3")
                                grab("js_debugger_paused",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Step over",exact=True).click()
                                expect(dbg.get_by_text("sample.js:3",exact=True).first).to_be_visible(timeout=15000)
                                grab("js_debugger_step",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Stop",exact=True).click()
                                expect(dbg.get_by_role("status")).to_contain_text("stopped",timeout=15000)
                                grab("js_debugger_stopped",dbg.get_by_role("status"))
                                # Same synthetic Rust source compiled locally and separately SHA-pinned for real CodeLLDB.
                                dbg.get_by_label("Script path").fill("main.rs")
                                dbg.get_by_label("Breakpoint lines (comma separated positive integers)").fill("3")
                                with page.expect_response(lambda r:r.url.endswith("/api/debugger/describe") and r.ok) as described:dbg.get_by_role("button",name="Describe").click()
                                d=described.value.json();assert d["backend"]=="external" and d.get("provider_ready") and d["source_sha256"]==sha(rust_main.read_bytes())
                                expect(dbg.locator(".nol-pin")).to_contain_text("CodeLLDB")
                                grab("rust_debugger_describe",dbg.get_by_role("group",name="Source pin"))
                                dbg.get_by_role("checkbox").check();dbg.get_by_role("button",name="Launch with approval").click()
                                expect(dbg.get_by_role("status")).to_contain_text("paused",timeout=20000)
                                expect(dbg.get_by_text("main.rs:3",exact=True).first).to_be_visible()
                                expect(dbg.locator(".nol-locals").first).to_contain_text("41")
                                grab("rust_debugger_paused",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Step over",exact=True).click()
                                expect(dbg.get_by_text("main.rs:4",exact=True).first).to_be_visible(timeout=20000)
                                expect(dbg.locator(".nol-locals").first).to_contain_text("42")
                                grab("rust_debugger_step",dbg.locator(".nol-event").first)
                                dbg.get_by_role("button",name="Continue",exact=True).click()
                                expect(dbg.get_by_role("status")).to_contain_text("finished",timeout=20000)
                                expect(dbg.get_by_text("Cleanup confirmed:",exact=False).first).to_be_visible()
                                grab("rust_debugger_finished",dbg.get_by_role("status"))
                                # Actual bundled-only extension catalog/consent/lifecycle, no downloads or AI.
                                page.locator("#extensions-toggle").click()
                                ext=page.locator("#extensions-panel");expect(ext).to_be_visible()
                                card=page.get_by_test_id("ext-ext-sha-only")
                                expect(card).to_be_visible(timeout=15000)
                                grab("extensions_catalog",card.get_by_test_id("ext-ext-sha-only-permissions"))
                                ext_status=card.get_by_test_id("ext-ext-sha-only-status")
                                card.get_by_test_id("ext-ext-sha-only-connect").click();expect(ext_status).to_contain_text("HOLD")
                                grab("extensions_consent_hold",ext_status)
                                card.get_by_test_id("ext-ext-sha-only-consent").check()
                                with page.expect_response(lambda r:r.url.endswith("/api/extensions/connect") and r.ok,timeout=15000) as connected:card.get_by_test_id("ext-ext-sha-only-connect").click()
                                assert connected.value.json()["status"]=="OK"
                                expect(ext_status).to_have_text("State: attached",timeout=15000)
                                card.get_by_test_id("ext-ext-sha-only-input").fill("abc")
                                card.get_by_test_id("ext-ext-sha-only-consent").check()
                                with page.expect_response(lambda r:r.url.endswith("/api/extensions/run") and r.ok,timeout=15000) as executed:card.get_by_test_id("ext-ext-sha-only-run").click()
                                data=executed.value.json();assert data["status"]=="OK" and data["output"]==sha(b"abc") and data["extra_llm_calls"]==data["external_network_calls"]==0
                                output_box=card.get_by_test_id("ext-ext-sha-only-output");expect(output_box).to_have_text(sha(b"abc"))
                                grab("extensions_run_result",output_box)
                                card.get_by_test_id("ext-ext-sha-only-consent").check()
                                with page.expect_response(lambda r:r.url.endswith("/api/extensions/disconnect") and r.ok,timeout=15000) as disconnected:card.get_by_test_id("ext-ext-sha-only-disconnect").click()
                                assert disconnected.value.json()["status"]=="OK"
                                expect(ext_status).to_have_text("State: detached",timeout=15000)
                                grab("extensions_detached",ext_status)
                                # Actual local Pyright (no mock, no remote calls), surfaced through editor/palette.
                                page.locator("#file-tree button[data-path='b.py']").click()
                                expect(page.locator("#active-file")).to_contain_text("b.py")
                                lsp_editor=page.locator('[data-testid=editor-content]')
                                def lsp_position(line,col):
                                    lsp_editor.click();page.keyboard.press(DOC_START)
                                    for _ in range(line-1):page.keyboard.press("ArrowDown")
                                    page.keyboard.press("Home")
                                    for _ in range(col-1):page.keyboard.press("ArrowRight")
                                def lsp_command(name,action=None):
                                    page.locator("#open-palette").click();page.locator("#palette-query").fill(">Language server: "+name)
                                    cmd=page.locator("#palette-results").get_by_role("option",name="Language server: "+name,exact=True)
                                    if action is None:cmd.click();return
                                    with page.expect_response(lambda r:r.url.endswith("/api/lsp") and r.request.post_data_json.get("action")==action,timeout=120000) as event:cmd.click()
                                    d=event.value.json();assert event.value.ok and d["status"]=="OK",(action,d.get("status"))
                                    return d
                                lsp_position(2,10);page.locator("#open-palette").click();page.locator("#palette-query").fill(">Language server:")
                                expect(page.locator("#palette-results button")).to_have_count(7)
                                grab("lsp_commands",page.locator("#palette-results").get_by_role("option",name="Language server: diagnostics",exact=True))
                                page.keyboard.press("Escape")
                                d=lsp_command("diagnostics","diagnostics");assert d.get("diagnostics")
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=20000)
                                grab("lsp_diagnostics",page.locator("#palette-results button").first);page.keyboard.press("Escape")
                                d=lsp_command("cross-file definition","definition");assert any(i["path"]=="a.py" for i in d["locations"])
                                expect(page.locator("#active-file")).to_contain_text("a.py",timeout=15000)
                                expect(lsp_editor).to_contain_text("def greet")
                                grab("lsp_definition",lsp_editor)
                                page.locator("#editor-tabs button[data-path='b.py']").click();lsp_position(2,10)
                                d=lsp_command("find references","references");assert d.get("locations")
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=15000)
                                grab("lsp_references",page.locator("#palette-results button").first);page.keyboard.press("Escape")
                                lsp_position(3,4);d=lsp_command("completion","completion");assert any(i.get("label")=="greet" for i in d.get("items",[]))
                                greet_item=next(i for i in d["items"] if i.get("label")=="greet");greet_completion=page.locator("#palette-results").get_by_role("option",name="greet"+("" if greet_item.get("safe_edit") else " (preview only)"),exact=True);expect(greet_completion).to_be_visible(timeout=15000)
                                grab("lsp_completion",greet_completion);page.keyboard.press("Escape")
                                lsp_position(2,10);lsp_command("rename preview");page.locator("#palette-query").fill("welcome")
                                with page.expect_response(lambda r:r.url.endswith("/api/lsp") and r.request.post_data_json.get("action")=="rename_preview",timeout=30000) as renamed:page.locator("#palette-results").get_by_role("option",name="Preview rename to welcome",exact=True).click()
                                d=renamed.value.json();assert renamed.value.ok and d["status"]=="OK" and d.get("edits")
                                page.locator("#palette-results").get_by_role("option",name="a.py (preview only)",exact=True).click()
                                expect(page.locator("#git-diff")).to_contain_text("LSP rename preview (no write)")
                                grab("lsp_rename_preview",page.locator("#git-diff"))
                                assert all((ws/x).read_bytes()==b for x,b in lsp_original.items())
                                # Actual extension-selected provider queries, never route an unsupported language to a fallback PASS.
                                provider_status=page.evaluate("async()=>window.nolIde.api('/api/lsp',{method:'POST',body:{action:'status'}})")
                                assert provider_status["status"]=="OK" and all(provider_status["providers"].values()),provider_status
                                def provider_file(path,line,col):
                                    page.locator("#open-palette").click();page.locator("#palette-query").fill(path)
                                    page.locator("#palette-results button[data-path='"+path+"']").click(timeout=15000)
                                    expect(page.locator("#active-file")).to_contain_text(path)
                                    lsp_position(line,col)
                                provider_file("b.ts",2,15)
                                d=lsp_command("cross-file definition","definition");assert any(i["path"]=="a.ts" for i in d.get("locations",[]))
                                expect(page.locator("#active-file")).to_contain_text("a.ts",timeout=20000)
                                grab("ts_definition",lsp_editor)
                                provider_file("b.ts",2,15)
                                d=lsp_command("diagnostics","diagnostics");assert d["engine"]=="typescript" and d.get("diagnostics")
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=15000)
                                grab("ts_diagnostics",page.locator("#palette-results button").first);page.keyboard.press("Escape")
                                provider_file("js_use.js",2,15)
                                d=lsp_command("cross-file definition","definition");assert any(i["path"]=="js_source.js" for i in d.get("locations",[]))
                                expect(page.locator("#active-file")).to_contain_text("js_source.js",timeout=20000)
                                grab("js_definition",lsp_editor)
                                provider_file("js_use.js",2,15)
                                d=lsp_command("find references","references");assert len(d.get("locations",[]))>=2
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=15000)
                                grab("js_references",page.locator("#palette-results button").first);page.keyboard.press("Escape")
                                provider_file("lsp_sample.css",1,12)
                                d=lsp_command("diagnostics","diagnostics");assert d["engine"]=="css" and d.get("diagnostics")
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=15000)
                                grab("css_diagnostics",page.locator("#palette-results button").first);page.keyboard.press("Escape")
                                provider_file("lsp_sample.html",1,7)
                                d=lsp_command("completion","completion");assert d.get("items")
                                expect(page.locator("#palette-results button").first).to_be_visible(timeout=15000)
                                grab("html_completion",page.locator("#palette-results button").first)
                                unsupported=next(i for i in d["items"] if not i.get("safe_edit") and isinstance(i.get("label"),str))
                                no_edit_before=lsp_editor.inner_text();page.locator("#palette-results").get_by_role("option",name=unsupported["label"]+" (preview only)",exact=True).first.click()
                                expect(page.locator("#status-message")).to_contain_text(unsupported.get("hold") or "preview only",timeout=10000)
                                assert lsp_editor.inner_text()==no_edit_before and (ws/"lsp_sample.html").read_bytes()==lsp_original["lsp_sample.html"]
                                grab("lsp_completion_preview",page.locator("#status-message"))
                                provider_file("src/lib.rs",2,28)
                                d=lsp_command("cross-file definition","definition");assert any(i["path"]=="src/util.rs" for i in d.get("locations",[]))
                                expect(page.locator("#active-file")).to_contain_text("src/util.rs",timeout=20000)
                                grab("rust_definition",lsp_editor)
                                provider_file("format-fixture.ts",1,1)
                                d=lsp_command("format preview","format_preview");assert d["preview_only"] and d["text"].encode()!=fmt_original and d["source_sha256"]==sha(fmt_original)
                                expect(page.locator("#git-diff")).to_contain_text("Language formatting preview (no write)")
                                assert fmt_file.read_bytes()==fmt_original
                                grab("lsp_format_preview",page.locator("#git-diff"))
                                page.locator("#palette-results").get_by_role("option",name="Apply formatting to current buffer (not saved)",exact=True).click()
                                expect(page.locator("#status-message")).to_contain_text("Formatting applied to buffer, not saved")
                                assert lsp_editor.inner_text().strip()==d["text"].strip() and fmt_file.read_bytes()==fmt_original
                                grab("lsp_format_applied",lsp_editor)
                                provider_file("selfhost.nol",1,1)
                                expect(page.locator("#language-status")).to_contain_text("nol:locked-reference",timeout=10000)
                                assert page.evaluate("async()=> (await import('/vendor/editor.bundle.js')).languageNameFor('selfhost.nol')")=="NOL locked references"
                                page.locator("#open-palette").click();page.get_by_text("Format document",exact=True).first.click()
                                expect(page.locator("#status-message")).to_contain_text("Format applied to buffer",timeout=10000)
                                assert (ws/"selfhost.nol").read_bytes()==nol_original
                                grab("nol_format",lsp_editor)
                                provider_file("broken.nol",1,1)
                                expect(page.locator("#diagnostics-list")).to_contain_text("E_SHA",timeout=10000)
                                page.locator("#diagnostics-list button").first.click()
                                page.wait_for_function("(expected)=>document.querySelector('.cm-activeLine')?.textContent===expected",arg=nol_bad[nol_i],timeout=10000)
                                grab("nol_diagnostic",page.locator("#diagnostics-list button").first)
                                assert all((ws/x).read_bytes()==b for x,b in lsp_original.items())
                                # CodeMirror consumes Tab for indentation. The actual documented escape sequence must
                                # leave the editor, land on a keyboard-visible control, and never silently alter disk bytes.
                                editor_focus=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e),w=e.closest('.cm-editor'),z=w&&getComputedStyle(w);return {editor:e.matches('.cm-content'),visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth),wrapperOutline:z?.outlineStyle,wrapperWidth:parseFloat(z?.outlineWidth||'0')}}")
                                assert editor_focus["editor"] and editor_focus["visible"] and ((editor_focus["outline"]!="none" and editor_focus["width"]>0) or (editor_focus["wrapperOutline"]!="none" and editor_focus["wrapperWidth"]>0)),f"editor visible keyboard focus: {editor_focus}"
                                expect(page.locator("#editor-keyboard-hint")).to_be_visible()
                                expect(page.locator(".cm-content")).to_have_attribute("aria-describedby","editor-keyboard-hint")
                                assert editor_focus["wrapperOutline"]=="solid" and editor_focus["wrapperWidth"]>=2,"reviewed Carbon 2px editor focus ring"
                                page.keyboard.press("Escape");page.keyboard.press("Tab")
                                kb=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e);return {id:e.id,tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}")
                                assert kb["id"]=="exit-editor" and kb["visible"] and kb["outline"]=="solid" and kb["width"]>=2,f"workspace keyboard focus: {kb}"
                                grab("editor_keyboard_exit",page.locator("#exit-editor"))
                                page.keyboard.press("Enter");assert page.evaluate("document.activeElement.matches('#diagnostics-list button[data-line]')"),"Exit editor Enter must focus actual diagnostic"
                            except Exception as e:errors.append(f"{theme}/{w}: {type(e).__name__}: {str(e).replace(secret, chr(42)*10)[:220]}")
                            finally:
                                (ws/"calc.py").write_bytes(calc_original);ctx.close()
                finally:browser.close()
        except Exception as e:errors.append(type(e).__name__)
        finally:
            stop_owned_tree(host)
            err.close()
            raw=stderr_path.read_text(encoding="utf-8",errors="replace")
            if secret:raw=raw.replace(secret,"[REDACTED]")
            (out/"server.stderr.txt").write_text(re.sub(r"#session=[A-Za-z0-9_-]+","#session=[REDACTED]",raw),encoding="utf-8")
    result["theme_body_colors"]=colors;result["external_requests"]=len(external)
    if len(colors)!=2 or len(set(colors.values()))!=2:errors.append("distinct theme backgrounds unproven")
    result["state_keys"]=list(STATES);result["expected_states"]=len(STATES)*(2 if args.diagnostic else 10);result["actual_states"]=len(rows)
    expected={(theme,w,state) for theme in ("light","dark") for w in ((390,) if theme=="light" else (1440,)) if args.diagnostic for state in STATES} if args.diagnostic else {(theme,w,state) for theme in ("light","dark") for w in (390,768,800,1280,1440) for state in STATES}
    actual={(r["theme_request"],r["viewport"],r["state"]) for r in rows}
    if expected!=actual:errors.append("missing/extra exact viewport-theme-state tuples")
    if rows:
        result["contrast"]=contrast(copy.deepcopy(rows))
        result["overflow_states"]=sum(r["scrollWidth"]>r["width"] for r in rows)
        result["below24_states"]=sum(r["below24"]>0 for r in rows)
        result["unnamed_states"]=sum(r["unnamedControls"]>0 for r in rows)
    c=result.get("contrast",{})
    passed=len(rows)==result["expected_states"] and expected==actual and not errors and not external and c.get("failed_occurrences")==0 and c.get("unknown_background_samples")==0 and result["overflow_states"]==result["below24_states"]==result["unnamed_states"]==0
    result["status"]=("DIAGNOSTIC_ONLY" if args.diagnostic else "PASS_SCOPED_DYNAMIC_UI") if passed else "FAIL"
    result["physical_mobile"]="HOLD_EXTERNAL";result["runtime_llm_calls"]=0
    result["proof_sha256"]=sha(json.dumps(result,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
    (out/"receipt.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    if secret:
        assert all(secret.encode() not in f.read_bytes() for f in out.rglob("*") if f.is_file()), "Sensitive token detected in evidence"
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","assets","contrast")},ensure_ascii=False))
    return (2 if args.diagnostic else 0) if passed else 1
if __name__=="__main__":sys.exit(main())
