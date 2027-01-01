"""Synthetic real loopback server + browser user interaction, no mocked debugger."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
from urllib import request,error

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'/'ide'))
from server import Server
from playwright.sync_api import sync_playwright,expect

SOURCE='def add(a):\n    interim = a + 1\n    return interim\n\nx = 3\ny = add(x)\nz = y * 2\nassert z == 8\n'
def run(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='nol-browser-debugger-') as tmp:
        workspace=Path(tmp).resolve()/'debug-demo';workspace.mkdir()
        subprocess.run(['git','init','--quiet',str(workspace)],check=True,capture_output=True)
        (workspace/'sample.py').write_text(SOURCE,encoding='utf-8',newline='\n')
        (workspace/'error.py').write_text('x=3\ny=x/0\n',encoding='utf-8',newline='\n')
        (workspace/'loop.py').write_text('x=0\nwhile True:\n    x+=1\n',encoding='utf-8',newline='\n')
        disabled=Server(workspace,0,False);dt=threading.Thread(target=disabled.serve_forever,daemon=True);dt.start()
        try:
            body=json.dumps({'path':'sample.py','source_sha256':hashlib.sha256((workspace/'sample.py').read_bytes()).hexdigest(),'approved':True,'breakpoints':[6]}).encode()
            req=request.Request(disabled.origin+'/api/debugger/launch',data=body,headers={'Origin':disabled.origin,'Content-Type':'application/json','X-NOL-Session':disabled.token},method='POST')
            try:request.urlopen(req,timeout=2)
            except error.HTTPError as e:assert e.code==403
            else:raise AssertionError('Debugger launch permitted without --allow-shell')
            assert disabled.debugger.session is None
        finally:disabled.debugger.close();disabled.terminal.close();disabled.shutdown();disabled.server_close();disabled.state.cleanup();dt.join(5)
        server=Server(workspace,0,True);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        screenshots={};results=[]
        try:
            unauth=request.Request(server.origin+'/api/debugger/describe',data=b'{"path":"sample.py"}',headers={'Origin':server.origin,'Content-Type':'application/json'},method='POST')
            try:request.urlopen(unauth,timeout=2)
            except error.HTTPError as e:assert e.code==403
            else:raise AssertionError('unauthenticated debugger route accepted')
            with sync_playwright() as pw:
                opts={'headless':True,'chromium_sandbox':True}
                if not Path(pw.chromium.executable_path).is_file():
                    paths=[Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(k)]
                    exe=next((str(p) for p in paths if p.is_file()),None)
                    if not exe:raise RuntimeError('Chromium unavailable')
                    opts['executable_path']=exe
                browser=pw.chromium.launch(**opts)
                context=browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1,service_workers='block')
                try:
                    page=context.new_page();page.goto(server.origin+'/#session='+server.token);page.wait_for_function('!location.hash')
                    page.locator('#open-workspace').click()
                    page.locator('#debugger-panel').wait_for(state='attached',timeout=10000)
                    page.locator('#debugger-open').click()
                    panel=page.locator('#debugger-panel');expect(panel).to_be_visible()
                    status=panel.get_by_role('status')
                    path=panel.get_by_label('Script path')
                    bp=panel.get_by_label('Breakpoint lines (comma separated positive integers)')
                    trust=panel.get_by_role('checkbox')
                    launch=panel.get_by_role('button',name='Launch with approval')
                    def init(name,line):
                        path.fill(name);bp.fill(str(line))
                        with page.expect_response(lambda r:r.url.endswith('/api/debugger/describe') and r.ok) as response:panel.get_by_role('button',name='Describe').click()
                        data=response.value.json();assert data['source_sha256']==hashlib.sha256((workspace/name).read_bytes()).hexdigest()
                        expect(launch).to_be_disabled();trust.check();expect(launch).to_be_enabled()
                        with page.expect_response(lambda r:r.url.endswith('/api/debugger/launch') and r.ok) as launched:launch.click()
                        assert launched.value.json()['ok'] is True
                        expect(status).to_contain_text('paused',timeout=10000)
                    def click(name):
                        with page.expect_response(lambda r:r.url.endswith('/api/debugger/command') and r.ok) as r:panel.get_by_role('button',name=name,exact=True).click()
                        assert r.value.json()['ok'] is True
                    def capture(name):
                        # Save screenshots only after URL token removed, synthetic workspace only.
                        assert not page.evaluate('location.hash')
                        panel.locator('.nol-event').first.scroll_into_view_if_needed()
                        data=page.screenshot(path=str(out/(name+'.png')))
                        screenshots[name]=hashlib.sha256(data).hexdigest()
                    init('sample.py',6)
                    expect(panel.get_by_text('sample.py:6',exact=True).first).to_be_visible()
                    page.wait_for_function("document.querySelector('.cm-activeLine')?.textContent==='y = add(x)'",timeout=8000)
                    expect(panel.locator('.nol-locals').first).to_contain_text('x')
                    expect(panel.locator('.nol-locals').first).to_contain_text('3')
                    capture('01-breakpoint')
                    click('Step in')
                    expect(panel.get_by_text('sample.py:2',exact=True).first).to_be_visible(timeout=10000)
                    expect(panel.locator('.nol-locals').first).to_contain_text('a')
                    click('Step over')
                    expect(panel.get_by_text('sample.py:3',exact=True).first).to_be_visible(timeout=10000)
                    page.wait_for_function("document.querySelector('.cm-activeLine')?.textContent.trim()==='return interim'",timeout=8000)
                    expect(panel.locator('.nol-locals').first).to_contain_text('interim')
                    expect(panel.locator('.nol-locals').first).to_contain_text('4')
                    capture('02-step-locals')
                    click('Continue');expect(status).to_contain_text('finished',timeout=10000)
                    results.append('actual breakpoint 6 to step-in 2 to step-over 3; locals 3 and 4; completed')
                    init('error.py',1);click('Continue');expect(panel.get_by_text('ZeroDivisionError',exact=False).first).to_be_visible(timeout=10000)
                    expect(status).to_contain_text('failed',timeout=10000)
                    panel.get_by_role('button',name='Open error.py at line 2').first.click()
                    page.wait_for_function("""() => { const s=getSelection(); const n=s?.anchorNode; const t=n?.nodeType===3?n.parentElement:n; return t?.closest('.cm-line')?.textContent==='y=x/0' || document.querySelector('.cm-activeLine')?.textContent==='y=x/0'; }""",timeout=8000)
                    capture('03-error-line-jump');results.append('actual ZeroDivisionError and editor selection line 2')
                    init('loop.py',1);click('Continue');click('Stop')
                    expect(status).to_contain_text('stopped',timeout=10000)
                    capture('04-stop');results.append('real running process stopped')
                    page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200)
                    actual=page.evaluate('({width:innerWidth,scroll:document.documentElement.scrollWidth})');assert actual['scroll']<=actual['width'],actual
                    assert panel.locator('button').first.is_visible()
                    capture('05-mobile');results.append('mobile390 no horizontal overflow')
                    viewport_checks=[]
                    for light in (True,False):
                        page.locator('#theme-toggle').set_checked(light)
                        for width in (1440,1024,800,480,390):
                            page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(40)
                            measurement=panel.evaluate("e=>({overflow:document.documentElement.scrollWidth>innerWidth,small:[...e.querySelectorAll('button,input,summary')].filter(x=>x.getClientRects().length&&Math.min(x.getBoundingClientRect().width,x.getBoundingClientRect().height)<24).length})")
                            assert not measurement['overflow'] and measurement['small']==0,(light,width,measurement)
                            viewport_checks.append({'light':light,'width':width,**measurement})
                    assert len(set(screenshots.values()))==len(screenshots),screenshots
                    print(json.dumps({'status':'PASS','tests':results,'unauthenticated_http':403,'disabled_shell_http':403,'viewport_checks':viewport_checks,'screenshots_sha256':screenshots},ensure_ascii=True))
                finally:context.close();browser.close()
        finally:server.debugger.close();server.terminal.close();server.shutdown();server.server_close();server.state.cleanup();thread.join(5)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);run(ap.parse_args().out)
