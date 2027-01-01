"""Fresh local browser proof: actual screenshots, explicit user-facing diagnosis/repair clicks."""
import hashlib,io,json,os,pathlib,sys,threading,time
from functools import partial
from urllib.parse import urlsplit, unquote
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from PIL import Image
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
R=pathlib.Path(__file__).resolve().parents[1]
OUT=R/'reports'/'v31-browser-proof';OUT.mkdir(parents=True,exist_ok=True)
class Handler(SimpleHTTPRequestHandler):
    # Portable MIME types are part of the local browser fixture, not a product bypass.
    extensions_map={**SimpleHTTPRequestHandler.extensions_map,".mjs":"text/javascript",".js":"text/javascript",".css":"text/css",".json":"application/json",".html":"text/html"}
    def log_message(self,*_): pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=R/'docs'))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}/'
def state(page):
    return page.evaluate("() => window.demoV3.liveRunner.getState()")
def validate(page,broken):
    fixed=state(page);run=fixed['lastRun']
    original={x['uid'] for x in broken['nodes'] if x['defId']!='bug.corrupt_schema.v1'}
    assert original=={x['uid'] for x in fixed['nodes']},'unrelated nodes changed'
    assert len(fixed['edges'])==len(broken['edges'])-1
    assert run['status']=='PASS' and run['fault'] is None and run['runtime_llm_calls']==0
    assert len(run['result_sha256'])==64 and page.locator('#kpiSha').inner_text()==run['result_sha256']
    assert run['result_sha256'] in page.locator('#onboardingProof').inner_text()
    return run
def attempt(browser,label,viewport,record=False,one_click=False):
    context=browser.new_context(viewport=viewport,is_mobile=label.startswith('mobile'),has_touch=label.startswith('mobile'),device_scale_factor=1)
    page=context.new_page();errors=[];external=[];console_errors=[];failed=[];responses=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda m:console_errors.append(m.text.replace(base,'loopback/')[:300]) if m.type=='error' else None)
    page.on('request',lambda x:external.append(x.url) if not x.url.startswith(base) else None)
    page.on('requestfailed',lambda x:failed.append({'path':urlsplit(x.url).path,'reason':str(x.failure)[:200]}))
    page.on('response',responses.append)
    t0=time.perf_counter();response=page.goto(base+'demo/')
    def assets():
        rows=[]
        for res in responses:
            if not res.url.startswith(base):continue
            path=unquote(urlsplit(res.url).path)
            relative=path.lstrip('/')+('index.html' if path.endswith('/') else '')
            expected=(R/'docs'/relative).resolve()
            if not expected.is_relative_to(R/'docs') or expected.suffix not in {'.html','.mjs','.js','.css','.json'}:continue
            row={'path':path,'status':res.status,'mime':res.headers.get('content-type','')}
            try:
                body=res.body();row['response_sha256']=hashlib.sha256(body).hexdigest()
                row['expected_sha256']=hashlib.sha256(expected.read_bytes()).hexdigest()
                row['match']=row['response_sha256']==row['expected_sha256']
            except Exception as exc:
                row.update(match=False,body_error=type(exc).__name__)
            rows.append(row)
        return rows
    def diagnostic():
        return {'legacy_fixture':label,'response_status':response.status if response else None,'expected_url':page.url==base+'demo/','document_ready':page.evaluate('document.readyState'),'button_count':page.locator('#btnOpenBroken').count(),'js_errors':[e.replace(base,'loopback/')[:300] for e in errors],'console_errors':console_errors,'external_request_count':len(external),'failed_requests':failed,'assets':assets(),'boot_state':page.evaluate("() => ({title:document.title,host:!!document.querySelector('#onboardingHost'),moduleScript:!!document.querySelector('script[type=module]'),demoBoot:!!window.demoV3})")}
    required={'/demo/','/demo/demo_v2.mjs','/demo/vendor/radial_unified_layout.mjs',
              '/demo/vendor/registry_lod_sync.mjs','/demo/live_runner.mjs','/demo/compare_sim.mjs',
              '/demo/lod_100k_canvas.mjs','/demo/command_palette.mjs','/demo/workspace_editor.mjs',
              '/demo/workspace_intro.mjs','/i18n.mjs','/demo/data/registry_preview_fixture.json',
              '/demo/data/model_manifest.json','/demo/data/resource_manifest.json'}
    try:
        assert response and response.status==200 and response.body()==(R/'docs/demo/index.html').read_bytes(),'wrong served demo HTML'
        deadline=time.monotonic()+30
        while True:
            assert not errors and not failed,'module boot encountered failed request or script error'
            assert not any(res.url.startswith(base) and urlsplit(res.url).path in required and res.status!=200 for res in responses),'required module or fixture HTTP failure'
            remaining=deadline-time.monotonic()
            assert remaining>0,'legacy demo did not finish actual module boot'
            try:
                page.locator('#btnOpenBroken').wait_for(timeout=min(250,max(1,remaining*1000)))
                break
            except BrowserTimeout:
                continue
    except Exception:
        print(json.dumps(diagnostic(),ensure_ascii=True),flush=True)
        raise
    proof=diagnostic()
    assert required <= {a['path'] for a in proof['assets']},proof
    assert all(proof['boot_state'][key] for key in ('host','moduleScript','demoBoot')),proof
    print(json.dumps({'legacy_asset_integrity':label,'assets':len(proof['assets']),'all_match':all(a['match'] and a['status']==200 for a in proof['assets']),'failed_requests':proof['failed_requests'],'console_errors':proof['console_errors'],'boot_state':proof['boot_state']},ensure_ascii=True),flush=True)
    assert proof['assets'] and all(a['match'] and a['status']==200 for a in proof['assets']),proof
    assert not failed,proof
    load_ms=(time.perf_counter()-t0)*1000
    assert page.locator('#btnRepairBroken').is_enabled()
    frames=[];starts=[]
    def shot():
        starts.append(time.perf_counter())
        frames.append(Image.open(io.BytesIO(page.screenshot())).convert('RGB'))
    if record:shot()
    start=time.perf_counter()
    if one_click:
        page.locator('#btnRepairBroken').click()
        trace=page.evaluate('() => window.demoV3.intro.getProof()');broken=trace['diagnosis'];diag_ms=None
        assert trace['repaired']['lastRun']['status']=='PASS'
    else:
        page.locator('#btnOpenBroken').click();broken=state(page);diag_ms=(time.perf_counter()-start)*1000
        assert page.locator('#feature').inner_text().startswith('trace_localize')
        if record:shot()
        page.locator('#btnRepairBroken').click()
    assert broken['lastRun']['status']!='PASS' and broken['lastRun']['fault']['fault_node_id']=='bug.corrupt_schema.v1'
    run=validate(page,broken);repair_ms=(time.perf_counter()-start)*1000
    assert repair_ms<10000,'two-click interaction over 10s'
    if record:shot()
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),'mobile overflow'
    page.screenshot(path=str(OUT/f'{label}-repair.png'))
    page.locator('#btnRunWire').click();rerun=state(page)['lastRun']
    assert rerun['status']=='PASS' and rerun['result_sha256']==run['result_sha256']
    assert not errors and not external,(errors,external)
    if record:
        shot()
        # Each displayed image is an exact screenshot. Presentation hold is deliberate, not runtime.
        path=R/'docs'/'social'/'nol-eater-v31-repair.gif';frames[0].save(path,save_all=True,append_images=frames[1:],duration=[2200,3300,4100,2400],loop=0,optimize=True)
        with Image.open(path) as saved:
            duration=sum((saved.seek(i),saved.info['duration'])[1] for i in range(saved.n_frames))
            assert duration==12000
        media={'gif':str(path.relative_to(R).as_posix()),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'duration_ms':duration,'capture_kind':'real unmodified browser screenshots with presentation holds','viewport':viewport}
    else:media=None
    context.close()
    return {'device':label,'load_ms':round(load_ms,3),'diagnose_ms':round(diag_ms,3) if diag_ms is not None else None,'interaction_ms':round(repair_ms,3),'clicks':1 if one_click else 2,'fresh_browser':True,'actual_fault':broken['lastRun']['fault'],'actual_pass':run,'rerun_sha_match':True,'external_requests':external,'errors':errors,'media':media}
try:
    with sync_playwright() as p:
        chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe' if os.name=='nt' else p.chromium.executable_path)
        browser=p.chromium.launch(executable_path=chrome,headless=True)
        results=[attempt(browser,'desktop',{'width':1280,'height':720},True),attempt(browser,'desktop-single',{'width':1280,'height':720},one_click=True),attempt(browser,'mobile-single',{'width':375,'height':812},one_click=True)]
        browser.close()
    (OUT/'repair-browser-proof.json').write_text(json.dumps(results,indent=2,ensure_ascii=True)+'\n',encoding='utf8')
    print(json.dumps([{k:r[k] for k in ('device','load_ms','diagnose_ms','interaction_ms','clicks','rerun_sha_match','media')} for r in results]))
finally:server.shutdown()

