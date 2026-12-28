import json,pathlib,threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
R=pathlib.Path(__file__).resolve().parents[1]
class H(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
s=ThreadingHTTPServer(('127.0.0.1',0),partial(H,directory=str(R/'docs')));threading.Thread(target=s.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{s.server_address[1]}'
try:
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True,args=['--disable-background-networking','--disable-sync'])
  pg=b.new_page(viewport={'width':1440,'height':900});errs=[];pg.on('pageerror',lambda e:errs.append(str(e)));pg.set_default_timeout(6000);pg.goto(base+'/demo/index.html');pg.locator('#btnOpenOwn').wait_for();pg.locator('#btnOpenOwn').click()
  pg.get_by_role('button',name='+ Number',exact=True).click();pg.get_by_role('button',name='+ Number',exact=True).click();pg.get_by_role('button',name='+ Add',exact=True).click();pg.locator('#ws-fit').click()
  ids=pg.evaluate("demoV3.liveRunner.getState().nodes.map(n=>n.uid)")
  for uid,val in zip(ids[:2],['7','11']):
   pg.locator(f'.wire-node[data-uid="{uid}"] rect').click();pg.locator('[data-param="value"]').fill(val);pg.locator('#ws-apply-params').click();pg.wait_for_timeout(80)
  a,bid,c=ids;pg.locator(f'.wire-port.port-in[data-uid="{c}"][data-port-name="left"]').click();pg.locator(f'.wire-port.port-out[data-uid="{a}"]').click();pg.locator(f'.wire-port.port-out[data-uid="{bid}"]').click();pg.locator(f'.wire-port.port-in[data-uid="{c}"][data-port-name="right"]').click()
  pg.locator('#btnRunWire').click();run=pg.evaluate('demoV3.liveRunner.getState().lastRun');assert run['status']=='PASS',run;assert run['outputs'][c]==18,run['outputs']
  pg.wait_for_timeout(400);stored=pg.evaluate("JSON.parse(localStorage.getItem('nol.demo.workspace.v1'))");assert {n['params']['value'] for n in stored['nodes'] if n['defId']=='value.number.v1'}=={7,11};assert {e['toPort'] for e in stored['edges']}=={'left','right'}
  pg.reload();pg.locator('#btnOpenOwn').wait_for();pg.locator('#btnLiveWire').click();pg.wait_for_timeout(150);run2=pg.evaluate('demoV3.liveRunner.getState().lastRun');assert run2['outputs'][c]==18 and run2['result_sha256']==run['result_sha256'],run2
  assert not errs,errs
  print(json.dumps({'own_numeric_graph':'PASS','named_ports':['left','right'],'input_values':[7,11],'actual_output':18,'receipt_sha256':run['result_sha256'],'restored_same_sha':True,'page_errors':len(errs),'runtime_llm_calls':run['runtime_llm_calls']}))
finally:s.shutdown()
