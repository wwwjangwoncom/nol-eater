import json,pathlib,os
from reviewed_browser_fixture import ReviewedBrowserFixture
from playwright.sync_api import sync_playwright
R=pathlib.Path(__file__).resolve().parents[1]
fixture=ReviewedBrowserFixture(R)
with sync_playwright() as p:
 explicit=os.environ.get('NOL_CHROMIUM');installed=pathlib.Path(p.chromium.executable_path);system=pathlib.Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe')
 opts={'headless':True,'args':['--disable-background-networking','--disable-sync']}
 if explicit:
  assert pathlib.Path(explicit).is_file(),'explicit Chromium executable unavailable';opts['executable_path']=explicit
 elif installed.is_file():opts['executable_path']=str(installed)
 elif system.is_file():opts['executable_path']=str(system)
 b=p.chromium.launch(**opts)
 pg,blocked=fixture.page(b,viewport={'width':1440,'height':900});errs=[];pg.on('pageerror',lambda e:errs.append(str(e)));pg.set_default_timeout(6000);pg.goto(fixture.entry);pg.wait_for_function('() => window.demoV2Ready === true',timeout=30000);pg.locator('#btnOpenOwn').wait_for();pg.locator('#btnOpenOwn').click()
 pg.get_by_role('button',name='+ Number',exact=True).click();pg.get_by_role('button',name='+ Number',exact=True).click();pg.get_by_role('button',name='+ Add',exact=True).click();pg.locator('#ws-fit').click()
 ids=pg.evaluate("demoV3.liveRunner.getState().nodes.map(n=>n.uid)")
 for uid,val in zip(ids[:2],['7','11']):
  body=pg.locator(f'.wire-node[data-uid="{uid}"] > rect');assert body.count()==1
  body.click(position={'x':16,'y':8});pg.locator('[data-param="value"]').wait_for(state='visible');pg.locator('[data-param="value"]').fill(val);pg.locator('#ws-apply-params').click();pg.wait_for_timeout(80)
 a,bid,c=ids;pg.locator(f'.wire-port.port-in[data-uid="{c}"][data-port-name="left"]').click();pg.locator(f'.wire-port.port-out[data-uid="{a}"]').click();pg.locator(f'.wire-port.port-out[data-uid="{bid}"]').click();pg.locator(f'.wire-port.port-in[data-uid="{c}"][data-port-name="right"]').click()
 pg.locator('#btnRunWire').click();run=pg.evaluate('demoV3.liveRunner.getState().lastRun');assert run['status']=='PASS',run;assert run['outputs'][c]==18,run['outputs']
 pg.wait_for_timeout(400);stored=pg.evaluate("JSON.parse(localStorage.getItem('nol.demo.workspace.v1'))");assert {n['params']['value'] for n in stored['nodes'] if n['defId']=='value.number.v1'}=={7,11};assert {e['toPort'] for e in stored['edges']}=={'left','right'}
 pg.reload();pg.wait_for_function('() => window.demoV2Ready === true',timeout=30000);pg.locator('#btnOpenOwn').wait_for();pg.locator('#btnLiveWire').click();pg.wait_for_timeout(150);run2=pg.evaluate('demoV3.liveRunner.getState().lastRun');assert run2['outputs'][c]==18 and run2['result_sha256']==run['result_sha256'],run2
 assert not errs and not blocked,(errs,blocked)
 print(json.dumps({'own_numeric_graph':'PASS','named_ports':['left','right'],'input_values':[7,11],'actual_output':18,'receipt_sha256':run['result_sha256'],'restored_same_sha':True,'page_errors':len(errs),'runtime_llm_calls':run['runtime_llm_calls']}))
