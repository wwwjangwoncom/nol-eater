"""Real local-browser SVG keyboard and edge hit-region regression (no external requests)."""
import json, os, pathlib, threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'docs')))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_address[1]}/'
results=[]
try:
    with sync_playwright() as pw:
        chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
        opts={'headless':True,'args':['--disable-background-networking','--disable-sync','--disable-extensions']}
        if pathlib.Path(chrome).is_file():opts['executable_path']=chrome
        browser=pw.chromium.launch(**opts)
        for width in [390,768,800,1280,1440]:
            page=browser.new_page(viewport={'width':width,'height':844 if width<900 else 900},has_touch=width==390)
            errors=[];external=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def route(r):
                if r.request.url.startswith(base):r.continue_()
                else:external.append('blocked');r.abort()
            page.route('**/*',route)
            page.goto(base+'demo/index.html')
            for _ in range(100):
                if page.evaluate('() => window.demoV2Ready === true'):break
                page.wait_for_timeout(100)
            else:raise AssertionError('app not ready')
            if width>=1280:
                domain=page.locator('g.domain').first
                assert domain.get_attribute('aria-label'), 'domain must expose full action name'
                domain.press('Space')
                for _ in range(100):
                    if page.evaluate("() => window.demoState.mode !== 'constellations'"):break
                    page.wait_for_timeout(100)
                else:raise AssertionError("domain did not enter")
            domain_routes=0
            if width in (390,1440):
                picker=page.locator('.domain-access-actions');picker.locator('summary').click()
                native_domain=picker.locator('select');button=picker.get_by_role('button',name='Open domain / 열기')
                opts=native_domain.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')
                assert len(opts)==38 and len(set(opts))==38,opts
                assert all(min(x)>=24 for x in picker.locator('summary,select,button').evaluate_all('(es)=>es.map(e=>[e.getBoundingClientRect().width,e.getBoundingClientRect().height])'))
                native_domain.press('Home')
                assert native_domain.input_value()==opts[0]
                for id in opts:
                    native_domain.select_option(id);button.press('Space')
                    assert page.locator('#graph').get_attribute('data-active-domain-id')==id,id
                    assert page.evaluate('window.demoState.count')>0,id
                    domain_routes+=1
                assert page.evaluate('document.documentElement.scrollWidth===innerWidth')
                picker.locator('summary').click()
            page.locator('#btnLiveWire').click();page.locator('#btnResetWire').click()
            page.locator('#wireSvg').scroll_into_view_if_needed()
            evidence=page.evaluate('''() => [...document.querySelectorAll('#wireSvg .wire-edge')].map(p=>{
              const id=p.dataset.edgeId, len=p.getTotalLength(), c=p.getScreenCTM(), samples=[];
              for(const f of [.3,.5,.7]){const t=len*f,a=p.getPointAtLength(Math.max(0,t-1)).matrixTransform(c),b=p.getPointAtLength(Math.min(len,t+1)).matrixTransform(c),m=p.getPointAtLength(t).matrixTransform(c),l=Math.hypot(b.x-a.x,b.y-a.y);if(l===0)continue;
                for(const off of [-10,0,10]){const x=m.x-(b.y-a.y)/l*off,y=m.y+(b.x-a.x)/l*off,hit=document.elementFromPoint(x,y);samples.push({x,y,off,inViewport:x>=0&&y>=0&&x<innerWidth&&y<innerHeight,hit:hit===p})}}
              const st=getComputedStyle(p),v=p.nextElementSibling;return {id,solid:st.strokeDasharray==='none',width:st.strokeWidth,vector:st.vectorEffect,decorative:getComputedStyle(v).pointerEvents==='none'&&v.getAttribute('aria-hidden')==='true',samples};
            })''')
            assert evidence and all(x['solid'] and x['width']=='24px' and x['vector']=='non-scaling-stroke' and x['decorative'] for x in evidence),evidence
            matches=[x for p in evidence for x in p['samples'] if x['inViewport'] and x['hit'] and abs(x['off'])==10]
            assert matches, 'no actual off-center hit target'
            m=matches[0]
            page.mouse.click(m['x'],m['y']);assert page.evaluate('window.demoV3.liveRunner.getState().edgeCount')==2
            page.locator('#btnResetWire').click();page.locator('#wireSvg .wire-edge').first.press('Space');assert page.evaluate('window.demoV3.liveRunner.getState().edgeCount')==2
            page.locator('#btnResetWire').click();page.locator('#wireSvg .wire-edge').first.press('Enter');assert page.evaluate('window.demoV3.liveRunner.getState().edgeCount')==2
            page.locator('#btnResetWire').click();page.locator('#wireSvg .wn-del').first.press('Space');assert page.evaluate('window.demoV3.liveRunner.getState().nodeCount')==3
            page.locator('#btnResetWire').click();page.locator('#wireSvg .wn-del').first.press('Enter');assert page.evaluate('window.demoV3.liveRunner.getState().nodeCount')==3
            page.locator('#btnResetWire').click()
            page.locator('.wire-access-actions summary').click()
            native=page.locator('.wire-access-panel')
            assert native.is_visible()
            targets=native.locator('select,button').evaluate_all('(els)=>els.map(e=>{const b=e.getBoundingClientRect();return [b.width,b.height]})')
            assert all(min(x)>=24 for x in targets),targets
            choices=native.locator('select')
            choices.nth(2).select_option('e1')
            native.get_by_role('button',name='Detach / 연결 해제').click();assert page.evaluate('window.demoV3.liveRunner.getState().edgeCount')==2
            choices.nth(0).select_option('n1')
            vals=choices.nth(1).locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')
            target=next(x for x in vals if json.loads(x)[0]=='n2')
            choices.nth(1).select_option(target)
            native.get_by_role('button',name='Connect / 연결').click();assert page.evaluate('window.demoV3.liveRunner.getState().edgeCount')==3
            choices.nth(3).select_option('n4');native.get_by_role('button',name='Remove / 제거').click();assert page.evaluate('window.demoV3.liveRunner.getState().nodeCount')==3
            assert page.evaluate('document.documentElement.scrollWidth===innerWidth')
            assert not errors,errors
            results.append({'width':width,'edge_samples':sum(len(x['samples']) for x in evidence),'hit_samples':sum(sum(x['inViewport'] and x['hit'] for x in p['samples']) for p in evidence),'off_center_hits':len(matches),'keyboard_edge_enter_space':True,'keyboard_delete_enter_space':True,'domain_space':width>=1280,'native_domain_routes':domain_routes,'native_actions_targets':targets,'native_detach_connect_remove':True,'blocked_external_requests':len(external)})
            page.close()
        browser.close()
finally:server.shutdown()
print(json.dumps({'status':'PASS_SCOPED','widths':results,'limitations':'Only sampled edge hits; overlaps, dense ports/domains and physical mobile remain unverified. No universal target-size certification.'},sort_keys=True))
