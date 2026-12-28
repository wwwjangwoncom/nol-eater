import json, os, pathlib, tempfile, threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
R=pathlib.Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(R/"docs")));threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_address[1]}"
out={}
try:
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",headless=True,args=['--disable-background-networking','--disable-sync','--disable-extensions'])
  c=b.new_context(viewport={"width":1440,"height":900},accept_downloads=True,permissions=['clipboard-read','clipboard-write'])
  pg=c.new_page();errs=[];external=[];pg.on('pageerror',lambda e:errs.append(str(e)));pg.on('request',lambda q:external.append(q.url) if not q.url.startswith(base) else None)
  pg.goto(base+'/demo/index.html');pg.locator('#btnOpenBroken').wait_for(timeout=15000);pg.locator('#btnOpenBroken').click();pg.wait_for_timeout(300)
  s=pg.evaluate('demoV3.liveRunner.getState()');assert s['lastRun']['status']=='FAULT_LOCALIZED',s['lastRun']['status'];out['fault']=s['lastRun']['status']
  pg.locator('#ws-repair').click();pg.wait_for_timeout(300);s=pg.evaluate('demoV3.liveRunner.getState()');assert s['lastRun']['status']=='PASS',s['lastRun']['status'];out['repair']='PASS'
  group=pg.evaluate("""(()=>{const w=demoV3.workspaceEditor,b=w.extract();w.select(b.nodes.slice(0,2).map(n=>n.uid));w.group();const g=w.getGroups();w.expand();w.reuseGroup();const a=w.extract();return {before:b,after:a,groups:w.getGroups()}})()""")
  assert group['before']['nodes']==group['after']['nodes'];assert group['before']['edges']==group['after']['edges'];assert len(group['groups'])==2;assert group['groups'][0]['version_sha256']==group['groups'][1]['version_sha256'];out['group_ref']='PASS'
  pg.wait_for_timeout(400);stored=pg.evaluate("JSON.parse(localStorage.getItem('nol.demo.workspace.v1'))");assert stored['groups']==group['after']['groups'];out['autosave']='PASS'
  pg.reload();pg.locator('#btnOpenBroken').wait_for(timeout=15000);pg.locator('#btnLiveWire').click();pg.wait_for_timeout(300);after=pg.evaluate('demoV3.workspaceEditor.extract()');assert after['nodes']==stored['nodes'] and after['edges']==stored['edges'] and after['groups']==stored['groups'];out['restore']='PASS'
  before=pg.evaluate('demoV3.workspaceEditor.extract()');pg.evaluate("demoV3.workspaceEditor.select(['n1','n2']);demoV3.workspaceEditor.copy();demoV3.workspaceEditor.paste()");pg.wait_for_timeout(300);assert len(pg.evaluate('demoV3.workspaceEditor.extract().nodes'))==len(before['nodes'])+2
  pg.locator('#ws-undo').click();pg.wait_for_timeout(100);assert pg.evaluate('demoV3.workspaceEditor.extract().nodes')==before['nodes'];pg.locator('#ws-redo').click();pg.wait_for_timeout(100);assert len(pg.evaluate('demoV3.workspaceEditor.extract().nodes'))==len(before['nodes'])+2;out['copy_undo_redo']='PASS'
  pg.locator('#ws-fit').click();a=pg.locator('#wireSvg').get_attribute('viewBox');pg.locator('#btnZoomIn').click();v=pg.locator('#wireSvg').get_attribute('viewBox');assert a!=v;out['camera']='PASS'
  pg.locator('#btnLang').click();assert pg.locator('#ws-fit').inner_text()=='화면 맞춤';out['localized']='PASS'
  pg.locator('#ws-share').click();pg.wait_for_timeout(250);share=pg.evaluate('navigator.clipboard.readText()');assert '#nol1.' in share;out['share']='PASS'
  with pg.expect_download() as d:pg.locator('#ws-export').click()
  path=d.value.path();assert json.loads(path.read_text(encoding='utf-8'))['schema']=='nol.demo.workspace.v1';out['export']='PASS'
  pg.locator('#btnOpenOwn').click();pg.wait_for_timeout(100);assert pg.evaluate('demoV3.liveRunner.getState().nodeCount')==0
  for _ in range(12):pg.locator('.palette-chip').first.click()
  pg.wait_for_timeout(100);assert pg.evaluate('demoV3.liveRunner.getState().nodeCount')==12;out['own12']='PASS'
  pg.set_viewport_size({"width":390,"height":844});pg.wait_for_timeout(300);out['mobile_overflow']=pg.evaluate('document.documentElement.scrollWidth>window.innerWidth')
  assert not errs and not external, (errs,external)
  out['page_errors']=len(errs);out['external_requests']=len(external);print(json.dumps(out,ensure_ascii=False));b.close()
finally:
 server.shutdown()
