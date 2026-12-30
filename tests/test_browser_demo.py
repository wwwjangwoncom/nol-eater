#!/usr/bin/env python3
"""Offline Chromium integration proof; uses existing Playwright, no install or model."""
import hashlib,json,os,pathlib,subprocess,sys,threading,tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
R=pathlib.Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(R/"docs/demo")))
thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
port=server.server_address[1];base=f"http://127.0.0.1:{port}/"
def sha(v):return hashlib.sha256(str(v).encode()).hexdigest()
def cli(node,v):
    p=subprocess.run(["node",str(R/"nol.mjs"),"run",node,"--input",json.dumps({"version":"1.0.0","value":v})],capture_output=True,text=True,timeout=30,check=True)
    return json.loads(p.stdout)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe' if os.name=='nt' else p.chromium.executable_path),headless=True,args=[])
        page=browser.new_page(viewport={"width":1365,"height":900})
        errors=[];external=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda q:external.append(q.url) if not q.url.startswith(base) else None)
        page.goto(base+'quick-arithmetic.html');page.locator("#run").wait_for()
        page.wait_for_function("!document.querySelector('#run').disabled")
        count=0
        for node,v,answer in [('demo.double.v1',21,42),('demo.double.v1',-17,-34),('demo.add_one.v1',-17,-16),('demo.add_one.v1',1000000,1000001),('demo.double.v1',21,42)]:
            page.select_option("#operation",node);page.fill("#value",str(v));page.click("#run");page.wait_for_function("document.querySelector('#status').dataset.state==='success'")
            receipt=json.loads(page.locator("#receipt").inner_text())
            assert receipt["result"]["value"]==answer and receipt["result_sha256"]==sha(answer)
            c=cli(node,v);assert c["result_sha256"]==receipt["result_sha256"] and c["result"]==receipt["result"]
            assert receipt["runtime_llm_calls"]==0 and receipt["network_compute_calls"]==0 and receipt["vm_steps"]>0
            count+=1
        page.screenshot(path=str(pathlib.Path(tempfile.gettempdir())/"nol-browser-demo-desktop.png"),full_page=True)
        page.fill("#value","1000001");page.click("#run");page.wait_for_function("document.querySelector('#status').dataset.state==='error'");assert page.locator("#hash").inner_text()=="—"
        page.set_viewport_size({"width":375,"height":812});page.fill("#value","21");page.click("#run");page.wait_for_function("document.querySelector('#status').dataset.state==='success'")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(pathlib.Path(tempfile.gettempdir())/"nol-browser-demo-mobile.png"),full_page=True)
        assert not errors and not external,(errors,external)
        bad=browser.new_page()
        bad.route("**/registry.json",lambda r:r.fulfill(status=200,body='{"format":"nol-cli-registry/1","nodes":[]}'))
        bad.goto(base+'quick-arithmetic.html');bad.wait_for_function("document.querySelector('#status').dataset.state==='error'");assert bad.locator("#run").is_disabled()
        browser.close()
        print(json.dumps({"status":"PASS","actual_browser_runs":count+1,"cli_parity_runs":count,"invalid_blocked":True,"tamper_blocked":True,"mobile_overflow":False,"external_requests":len(external),"page_errors":len(errors),"runtime_llm_calls":0}))
finally:server.shutdown()
