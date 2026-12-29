"""Real local Chromium startup / first LOD entry; no external requests.
Pass baseline repo root as first argument. Physical device not claimed.
"""
import json, os, pathlib, statistics, sys, threading, time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*unused): pass

candidate=pathlib.Path(__file__).resolve().parents[1]
roots={'candidate':candidate}
if len(sys.argv)>1: roots['baseline']=pathlib.Path(sys.argv[1]).resolve()
servers={}
for name,root in roots.items():
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(root/'docs')))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    servers[name]=server
rows=[]
try:
    with sync_playwright() as pw:
        chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
        opts={'headless':True,'args':['--disable-background-networking','--disable-sync','--disable-extensions']}
        if pathlib.Path(chrome).is_file(): opts['executable_path']=chrome
        browser=pw.chromium.launch(**opts)
        names=list(roots)
        for mobile in (False,True):
            for i in range(5):
                for name in (names if i%2==0 else names[::-1]):
                    page=browser.new_page(viewport={'width':390 if mobile else 1366,'height':844 if mobile else 768},device_scale_factor=2 if mobile else 1,is_mobile=mobile,has_touch=mobile,reduced_motion='reduce')
                    errors=[]; external=[]
                    base=f'http://127.0.0.1:{servers[name].server_port}/'
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base) else (external.append(route.request.url), route.abort()))
                    t=time.perf_counter()
                    response=page.goto(base+'demo/',wait_until='commit')
                    assert response.status==200
                    page.wait_for_function('() => window.demoV2Ready === true')
                    ready=(time.perf_counter()-t)*1000
                    lazy=page.locator('[data-testid="lod-search"]').count()==0
                    if name=='candidate': assert lazy, 'hidden LOD initialized on startup'
                    t=time.perf_counter()
                    page.locator('#btnLod100k').click()
                    page.wait_for_function('() => window.demoV3.lod100k.getStats().visibleRendered > 0')
                    first=(time.perf_counter()-t)*1000
                    stats=page.evaluate('window.demoV3.lod100k.getStats()')
                    assert stats['pointCount']==100000 and stats['labelOverlap']==0 and stats['sourceNodes']>0
                    if name=='candidate': assert 0<stats['materializedPoints']<100000
                    assert not errors and not external,(errors,external)
                    rows.append(dict(name=name,mobile_emulated=mobile,run=i,load_ready_ms=ready,first_lod_visible_ms=first,deferred_lod=lazy,point_count=stats['pointCount'],real_nodes=stats['sourceNodes'],draw_ms=stats['drawMs'],visible_rendered=stats['visibleRendered'],label_overlap=stats['labelOverlap'],materialized_points=stats.get('materializedPoints',100000)))
                    page.close()
        browser.close()
finally:
    for server in servers.values():server.shutdown()
summary=[]
for mobile in (False,True):
    for name in roots:
        a=[x for x in rows if x['name']==name and x['mobile_emulated']==mobile]
        summary.append(dict(name=name,mobile_emulated=mobile,n=len(a),load_ready_median_ms=statistics.median(x['load_ready_ms'] for x in a),first_lod_visible_median_ms=statistics.median(x['first_lod_visible_ms'] for x in a),draw_median_ms=statistics.median(x['draw_ms'] for x in a),deferred_count=sum(x['deferred_lod'] for x in a)))
print(json.dumps(dict(status='PASS',note='Fresh contexts, serial alternated variants, actual local Chrome; mobile emulation only. Ready timing from navigation request through demoV2Ready, first LOD button through visible frame. Deferred cost is counted separately, not hidden.',rows=rows,summary=summary),indent=2))



