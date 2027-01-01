"""Actual authenticated IDE Extension Center browser lifecycle; no AI or network."""
import argparse,hashlib,json,os,pathlib,re,shutil,subprocess,sys,tempfile,time
from playwright.sync_api import sync_playwright,expect
from test_ide_v1_e2e import stop_owned_tree
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools"))
from design_dynamic_replay import measurement_script,contrast
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True,type=pathlib.Path);args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    result={"source_commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":{},"runtime_llm_calls":0,"external_network_calls":0}
    with tempfile.TemporaryDirectory(prefix="nol-extension-browser-") as t:
        ws=pathlib.Path(t).resolve(strict=True)/"synthetic";ws.mkdir();(ws/"README.md").write_text("Local synthetic extension sample")
        host=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide","--workspace",str(ws),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8")
        secret=""
        try:
            data=json.loads(host.stdout.readline());base=data["url"].rstrip("/");secret=data["token"];launch=data["launch_url"]
            assert launch==base+"/#session="+secret
            with sync_playwright() as pw:
                opts={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"]}
                chrome=os.getenv("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                if pathlib.Path(chrome).is_file():opts["executable_path"]=chrome
                browser=pw.chromium.launch(**opts)
                ctx=browser.new_context(viewport={"width":1440,"height":900},color_scheme="light",service_workers="block")
                ext=[];ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else (ext.append("blocked"),r.abort()))
                page=ctx.new_page();page.goto(launch);page.wait_for_function("!location.hash")
                page.locator("#open-workspace").click();page.locator("#extensions-toggle").click();panel=page.locator("#extensions-panel");expect(panel).to_be_visible()
                asset_hashes={}
                for name in ("extensions.js","extensions.css"):
                    expected=subprocess.check_output(["git","show","HEAD:src/ide/web/"+name],cwd=ROOT)
                    served=page.request.get(base+"/"+name)
                    assert served.ok and served.body()==expected
                    asset_hashes[name]=sha(expected)
                result["served_extension_assets"]=asset_hashes
                a="ext-ext-json-sha";b="ext-ext-sha-only"
                def tid(id,suffix):return page.get_by_test_id(id+"-"+suffix)
                def connect(id,action,expected):
                    tid(id,"consent").check()
                    with page.expect_response(lambda r:r.url.endswith("/api/extensions/"+action),timeout=15000) as event:tid(id,action).click()
                    r=event.value;assert r.ok;v=r.json();assert v["status"]=="OK"
                    assert v.get("result")==expected if expected else True
                    return v
                def run(id,value):
                    tid(id,"input").fill(value);tid(id,"consent").check()
                    with page.expect_response(lambda r:r.url.endswith("/api/extensions/run"),timeout=15000) as event:tid(id,"run").click()
                    v=event.value.json();assert v["status"]=="OK" and v["extra_llm_calls"]==v["external_network_calls"]==0
                    expect(tid(id,"output")).to_have_text(v["output"])
                    return v
                # Unchecked consent click must not dispatch.
                seen=[];handler=lambda r:seen.append(True) if r.url.endswith("/api/extensions/connect") else None
                page.on("request",handler);tid(a,"connect").click();expect(tid(a,"status")).to_contain_text("HOLD");page.remove_listener("request",handler);assert not seen
                result["cases"]["no_consent_ui"]="PASS"
                pin_a=tid(a,"pin").inner_text();pin_b=tid(b,"pin").inner_text()
                aa=connect(a,"connect","attached");expect(tid(a,"status")).to_have_text("State: attached")
                bb=connect(b,"connect","attached");expect(tid(b,"status")).to_have_text("State: attached")
                ra=run(a,'{"a":1}')
                oracle=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","-m","json.tool"],input=b'{"a":1}',capture_output=True,check=True).stdout
                assert ra["output"]==sha(oracle) and len(ra["receipts"])==2
                d=connect(a,"disconnect","detached");expect(tid(a,"status")).to_have_text("State: detached")
                rb=run(b,"abc");assert rb["output"]==sha(b"abc")
                assert ra["receipts"][-1]["tool_sha256"]==rb["receipts"][0]["tool_sha256"] and ra["receipts"][-1]["node_id"]!=rb["receipts"][0]["node_id"]
                ar=connect(a,"connect","reused");expect(tid(a,"status")).to_have_text("State: attached")
                with page.expect_response(lambda r:r.url.endswith("/api/extensions/verify")) as verification:tid(a,"verify").click()
                v=verification.value.json();assert v["status"]=="OK" and v["manifest_sha256"]==pin_a and v["attached"] is True
                expect(tid(a,"output")).to_contain_text(pin_a)
                assert aa["receipt"]["after_graph_sha256"]==ar["receipt"]["after_graph_sha256"] and d["retained"] is True
                result["cases"]["actual_lifecycle_shared_descriptor"]={"pass":True,"shared_tool_sha256":rb["receipts"][0]["tool_sha256"],"graph_sha256":ar["receipt"]["after_graph_sha256"],"output_sha256":rb["output_sha256"],"shared_member_identity":"HOLD_UNSUPPORTED"}
                headers={"X-NOL-Session":secret,"Origin":base}
                def reject(payload):
                    r=page.request.post(base+"/api/extensions/connect",headers=headers,data=payload);j=r.json();assert j["status"]=="REJECT" and j.get("extra_llm_calls")==0
                reject({"extension_id":"ext.sha_only","pin":"0"*64,"grants":["local.text_sha256.v1"],"approved":True})
                reject({"extension_id":"ext.sha_only","pin":pin_b,"grants":["local.text_sha256.v1","network"],"approved":True})
                assert page.request.post(base+"/api/extensions/list",data={},headers={"Origin":base}).status==403
                result["cases"]["tamper_grant_auth_rejections"]="PASS"
                rows=[]
                # Capture actual extension panel under both themes and five viewports.
                for theme in ("light","dark"):
                    page.locator("#theme-toggle").set_checked(theme=="light")
                    expect(page.locator("html")).to_have_attribute("data-theme",theme)
                    for width,height in ((390,844),(768,1024),(800,900),(1280,720),(1440,900)):
                        page.set_viewport_size({"width":width,"height":height})
                        tid(b,"consent").focus();page.keyboard.press("Tab")
                        assert tid(b,"input").evaluate("(e)=>document.activeElement===e && e.matches(':focus-visible') && getComputedStyle(e).outlineStyle!=='none' && parseFloat(getComputedStyle(e).outlineWidth)>0")
                        tid(b,"run").scroll_into_view_if_needed()
                        page.wait_for_timeout(100);m=page.evaluate(measurement_script());m.update(theme=theme,viewport=width,actual_keyboard_focus=True)
                        assert secret not in page.locator("body").inner_text()
                        shot=out/f"extensions-{theme}-{width}.png";page.screenshot(path=str(shot));m["screenshot_sha256"]=sha(shot.read_bytes());rows.append(m)
                import copy
                aa=contrast(copy.deepcopy(rows));result["visual"]={"rows":rows,"contrast":aa,"overflow":sum(r["scrollWidth"]>r["width"] for r in rows),"below24":sum(r["below24"]>0 for r in rows),"unnamed":sum(r["unnamedControls"]>0 for r in rows)}
                assert aa["failed_occurrences"]==aa["unknown_background_samples"]==result["visual"]["overflow"]==result["visual"]["below24"]==result["visual"]["unnamed"]==0
                assert not ext
                result["cases"]["visual_keyboard_scoped"]="PASS"
                ctx.close();browser.close()
        except Exception as e:
            import traceback
            result["failure"]={"type":type(e).__name__,"frames":[{"file":pathlib.Path(f.filename).name,"line":f.lineno} for f in traceback.extract_tb(e.__traceback__) if pathlib.Path(f.filename).name==pathlib.Path(__file__).name]}
        finally:stop_owned_tree(host)
    result["status"]="FAIL" if "failure" in result else "PASS_SCOPED"
    (out/"receipt.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    if secret:assert all(secret.encode() not in f.read_bytes() for f in out.glob("*") if f.is_file()),"session secret in artifacts"
    print(json.dumps({k:v for k,v in result.items() if k!="visual"}))
    return int(result["status"]!="PASS_SCOPED")
if __name__=="__main__":sys.exit(main())
