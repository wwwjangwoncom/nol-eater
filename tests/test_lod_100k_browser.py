"""Real Chromium local-only LOD browser acceptance (desktop + emulated mobile)."""
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
from playwright.sync_api import sync_playwright
import json,statistics,time,sys,os,math
root=Path(__file__).resolve().parents[1]
artifact=Path(os.environ.get('NOL_LOD_ARTIFACT_DIR',str(Path.home()/'nol-live-demo-lod-p2-evidence')));artifact.mkdir(exist_ok=True)
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(root)));Thread(target=srv.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{srv.server_port}/docs/demo/?mode=lod100k';out={}
with sync_playwright() as p:
 exe=os.environ.get('NOL_CHROME_PATH',r'C:\Program Files\Google\Chrome\Application\chrome.exe');browser=p.chromium.launch(headless=True,executable_path=exe if Path(exe).is_file() else None,args=['--disable-background-networking'])
 for mode in ('fixture','actual_graph'):
  for name,w,h,dpr in [('desktop',1366,768,1),('mobile',390,844,2)]:
   page=browser.new_page(viewport={'width':w,'height':h},device_scale_factor=dpr,is_mobile=name=='mobile',has_touch=name=='mobile');errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   # UI owner's pending integration may not be in this isolated branch yet. Use exact composed graph from module, no simulated graph data.
   def intercept(route):
    r=route.fetch();s=r.text();old="createLod100kViewer($('lodCanvas'), $('lodHud'))";actual="createLod100kViewer($('lodCanvas'), $('lodHud'), {domains,registryGraph})";s=s.replace(old,actual) if mode=='actual_graph' else s.replace(actual,old);route.fulfill(response=r,body=s)
   page.route('**/demo_v2.mjs',intercept)
   page.goto(url,wait_until='networkidle');page.wait_for_function('window.demoV3 && !document.getElementById("lod100kView").hidden');page.wait_for_timeout(700)
   stats=lambda:page.evaluate('window.demoV3.lod100k.getStats()')
   cam=lambda:page.evaluate('window.demoV3.lod100k.getCamera()')
   # scroll canvas into view before mouse interaction and verify persistent recovery button in normal flow
   page.locator('#lodCanvas').scroll_into_view_if_needed();page.wait_for_timeout(100);rect=page.locator('#lodCanvas').bounding_box();overview=stats();assert overview['pointCount']==100000 and overview['labelOverlap']==0 and overview['visibleRendered']>0
   assert overview['sourceNodes']>0 if mode=='actual_graph' else overview['sourceNodes']==0
   assert page.get_by_test_id('lod-reset').is_visible();old=stats()['frameCount'];page.wait_for_timeout(250);assert stats()['frameCount']==old,('idle RAF churn',mode,name,old,stats())
   page.screenshot(path=str(artifact/f'after-{mode}-{name}-overview.png'))
   # Zoom around unobstructed cursor using actual canvas bounds; world point must be preserved.
   x=rect['x']+rect['width']*.58;y=rect['y']+rect['height']*.43
   page.evaluate("window.__lodWheel=null;document.getElementById('lodCanvas').addEventListener('wheel',e=>{const r=e.target.getBoundingClientRect();window.__lodWheel={sx:e.clientX-r.left-Math.round(r.width)/2,sy:e.clientY-r.top-Math.round(r.height)/2,camera:window.demoV3.lod100k.getCamera()}},{capture:true,once:true})")
   page.mouse.move(x,y);page.mouse.wheel(0,-350);page.wait_for_timeout(1400);wheel=page.evaluate('window.__lodWheel');assert wheel,(mode,name,rect);a=wheel['camera'];sx=wheel['sx'];sy=wheel['sy'];wx=a['x']+sx/a['scale'];wy=a['y']+sy/a['scale'];b=cam();anchor_error=math.hypot(wx-(b['x']+sx/b['scale']),wy-(b['y']+sy/b['scale']));assert b['scale']>a['scale'] and anchor_error<0.6,(mode,name,a,b,anchor_error)
   # actual sampled frame timings over motion; not idle FPS.
   detail=[]
   for _ in range(12):page.mouse.wheel(0,-100);page.wait_for_timeout(65);detail.append(stats())
   page.wait_for_timeout(800);page.screenshot(path=str(artifact/f'after-{mode}-{name}-zoom.png'))
   # Drive canvas far outward until genuinely empty, then recover via newly persistent independent reset.
   for _ in range(25):
    page.mouse.move(rect['x']+rect['width']*.18,rect['y']+rect['height']*.45);page.mouse.down();page.mouse.move(rect['x']+rect['width']*.83,rect['y']+rect['height']*.45,steps=4);page.mouse.up();page.wait_for_timeout(25)
    if stats()['visibleRendered']==0 and stats()['visibleRealNodes']==0:break
   page.wait_for_timeout(300);empty=stats();assert page.get_by_test_id('lod-reset').is_visible(),(mode,name,empty)
   if empty['visibleRendered']==0 and empty['visibleRealNodes']==0:
    assert page.get_by_test_id('lod-empty-recovery').is_visible();page.screenshot(path=str(artifact/f'after-{mode}-{name}-empty.png'));page.get_by_test_id('lod-empty-reset').click()
   else:page.get_by_test_id('lod-reset').click()
   page.wait_for_timeout(150);recovery=stats();assert recovery['visibleRendered']>0 and recovery['labelOverlap']==0 and not page.get_by_test_id('lod-empty-recovery').is_visible(),(mode,name,recovery)
   page.get_by_test_id('lod-reset').click();page.wait_for_timeout(100);again=stats();assert again['camera']==recovery['camera'],(name,mode,recovery,again)
   query='demo.double.v1' if mode=='actual_graph' else 'AGENT';s=page.get_by_test_id('lod-search');s.fill(query);page.wait_for_timeout(50);assert page.get_by_test_id('lod-results').is_visible();s.press('Enter');page.wait_for_timeout(1000);assert query.lower() in page.get_by_test_id('lod-breadcrumb').inner_text().lower(),page.get_by_test_id('lod-breadcrumb').inner_text();focus=stats();assert focus['labelOverlap']==0
   if mode=='actual_graph':assert focus['visibleRealNodes']>0
   page.screenshot(path=str(artifact/f'after-{mode}-{name}-focus.png'))
   page.get_by_test_id('lod-reset').click();page.wait_for_timeout(100);assert stats()['visibleRendered']>0
   assert not errors,errors
   out[f'{mode}-{name}']=dict(rect=rect,overview=overview,detail=detail,wheel_anchor_world_error=anchor_error,empty=empty,recovery=recovery,focus=focus,errors=errors)
   page.close()
 browser.close()
srv.shutdown();(artifact/'after.json').write_text(json.dumps(out,indent=2),encoding='utf8')
for k,v in out.items():print(k,json.dumps(dict(overview_draw_ms=v['overview']['drawMs'],detail_draw_median=statistics.median(z['drawMs'] for z in v['detail']),detail_visited_median=statistics.median(z['visitedPoints'] for z in v['detail']),source_nodes=v['overview']['sourceNodes'],anchor_error=v['wheel_anchor_world_error'],empty_points=v['empty']['visibleRendered'],recovered_points=v['recovery']['visibleRendered'],recovered_labels=v['recovery']['labelsDrawn'],focus=v['focus']['visibleRealNodes'],errors=v['errors'])))