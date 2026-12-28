"""Actual local headless browser capture; no synthesized frames."""
import argparse,hashlib,json,re,threading,time,subprocess,sys
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def h(b):return hashlib.sha256(b).hexdigest()
def safe(root,p):
 assert isinstance(p,str) and re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*',p) and all(x not in ('.','..') for x in p.split('/'))
 f=root/p;assert f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root);return f
def run_node(repo,id,v):
 p=subprocess.run([sys.executable,'-B',str(repo/'nol.py'),'run',id,'--input','-'],cwd=repo,input=canon(v),capture_output=True,text=True,encoding='utf-8',timeout=20)
 if p.returncode:raise RuntimeError('NOL receipt rejected')
 return json.loads(p.stdout)['result']['value']
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
def capture(repo,root,entry,manifest,gate,fixture,out,chromium,fps=5):
 from playwright.sync_api import sync_playwright
 repo=repo.resolve();root=root.resolve();assert not out.exists() and 2<=fps<=10
 rows=json.loads(manifest.read_text());assert isinstance(rows,list) and 1<=len(rows)<=100
 for r in rows:assert set(r)=={'path','sha256'} and h(safe(root,r['path']).read_bytes())==r['sha256']
 rows.sort(key=lambda r:r['path']);assert len({r['path'] for r in rows})==len(rows) and entry in {r['path'] for r in rows}
 source=h(canon(rows).encode());g=json.loads(gate.read_text());assert set(g)=={'status','receipt_sha256','ui_commit','ui_source_sha256'} and g['status']=='PASS' and g['ui_source_sha256']==source
 z=run_node(repo,'media.ui_capture_receipt.v1',{'performance_gate':g,'ui_commit':g['ui_commit'],'ui_source_sha256':source,'timeline':None});assert z.get('capture_allowed') is True
 acts=json.loads(fixture.read_text())['actions'];assert 1<=len(acts)<=15
 prev=-1
 for a in acts:
  assert set(a)=={'at_ms','button_id'} and type(a['at_ms']) is int and prev<a['at_ms']<10000 and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',a['button_id']);prev=a['at_ms']
 out.mkdir();frames=out/'frames';frames.mkdir();server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(root)));threading.Thread(target=server.serve_forever,daemon=True).start()
 base=f'http://127.0.0.1:{server.server_address[1]}/';errors=[];external=[];records=[];actions=[]
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=str(chromium),headless=True,args=['--disable-background-networking','--disable-extensions'])
   page=browser.new_page(viewport={'width':1920,'height':1080},device_scale_factor=1);page.on('pageerror',lambda e:errors.append(str(e)))
   def route(r):
    if r.request.url.startswith(base):r.continue_()
    else:external.append(r.request.url);r.abort()
   page.route('**/*',route);page.goto(base+entry,wait_until='load',timeout=15000);page.wait_for_timeout(500)
   started=time.perf_counter();idx=0
   for i in range(fps*10):
    due=i*1000//fps;delay=due/1000-(time.perf_counter()-started)
    if delay>0:time.sleep(delay)
    while idx<len(acts) and acts[idx]['at_ms']<=due:
     a=acts[idx];loc=page.locator('#'+a['button_id']);assert loc.count()==1 and loc.is_visible() and loc.is_enabled();loc.click(timeout=1000);actions.append({'button_id':a['button_id'],'scheduled_ms':a['at_ms'],'observed_ms':round((time.perf_counter()-started)*1000)});idx+=1
    observed=round((time.perf_counter()-started)*1000);png=page.screenshot(path=str(frames/f'frame-{i:03d}.png'),animations='allow',timeout=2000)
    assert png.startswith(b'\x89PNG\r\n\x1a\n');records.append({'index':i,'scheduled_ms':due,'observed_ms':observed,'sha256':h(png),'size':len(png)})
   browser.close()
 finally:server.shutdown()
 assert not errors and not external and idx==len(acts) and all(h(safe(root,r['path']).read_bytes())==r['sha256'] for r in rows)
 tl={'source_sha256':source,'fixture_sha256':h(fixture.read_bytes()),'renderer_source_sha256':h(Path(__file__).read_bytes()),'actual_ui':True,'width':1920,'height':1080,'duration_ms':10000,'fps':fps,'frames':records}
 inputs={'performance_gate':g,'ui_commit':g['ui_commit'],'ui_source_sha256':source,'timeline':tl};z=run_node(repo,'media.ui_capture_receipt.v1',inputs)
 (out/'capture-input.json').write_text(canon(inputs));(out/'capture-receipt.json').write_text(canon(z));(out/'actual-actions.json').write_text(canon(actions))
 print(canon({'status':z['status'],'frames':len(records),'unique_frames':len({x['sha256'] for x in records}),'errors':len(errors),'external_requests':len(external),'result_sha256':z['result_sha256']}))
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for a in ('repo','ui-root','source-manifest','gate','fixture','out','chromium'):p.add_argument('--'+a,required=True,type=Path)
 p.add_argument('--entry',required=True);p.add_argument('--fps',type=int,default=5);a=p.parse_args();capture(a.repo,a.ui_root,a.entry,a.source_manifest,a.gate,a.fixture,a.out,a.chromium,a.fps)
