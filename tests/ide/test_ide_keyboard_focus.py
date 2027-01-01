"""Actual CodeMirror keyboard focus and escape path after NOL diagnostic navigation."""
import json,os,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'/'ide'))
from server import Server

def run():
    source=(ROOT/'examples/nol-ref/selfhost.nol').read_bytes()
    lines=source.decode('utf-8').splitlines();i=next(i for i,x in enumerate(lines) if x.startswith('node '));lines[i]=lines[i][:-64]+'0'*64
    broken=('\n'.join(lines)+'\n').encode(); rows=[]
    with tempfile.TemporaryDirectory(prefix='nol-focus-') as td:
        ws=Path(td).resolve()/'fixture';ws.mkdir();(ws/'broken.nol').write_bytes(broken)
        srv=Server(ws,0,False);thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                opts={'headless':True,'chromium_sandbox':True}
                if not Path(pw.chromium.executable_path).is_file():
                    exe=next((Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(k) and (Path(os.environ[k])/'Google/Chrome/Application/chrome.exe').is_file()),None)
                    if not exe:raise RuntimeError('browser unavailable')
                    opts['executable_path']=str(exe)
                browser=pw.chromium.launch(**opts)
                try:
                    for w,theme in ((390,'light'),(1440,'dark')):
                        page=browser.new_page(viewport={'width':w,'height':900},color_scheme=theme);external=[];errors=[]
                        page.on('pageerror',lambda e:errors.append(str(e)))
                        def route(r):
                            if r.request.url.startswith(srv.origin+'/'):r.continue_()
                            else:external.append('blocked');r.abort()
                        page.route('**/*',route);page.goto(srv.origin+'/#session='+srv.token);page.wait_for_function('!location.hash');page.locator('#open-workspace').click()
                        page.locator('[data-path="broken.nol"]').first.click();expect(page.locator('#diagnostics-list')).to_contain_text('E_SHA',timeout=10000)
                        page.locator('#diagnostics-list button').first.click();page.wait_for_function('(expected)=>document.querySelector(".cm-activeLine")?.textContent===expected',arg=lines[i])
                        expect(page.locator('#editor-keyboard-hint')).to_be_visible();expect(page.locator('.cm-content')).to_have_attribute('aria-describedby','editor-keyboard-hint')
                        focus=page.evaluate("() => {const e=document.activeElement,w=e.closest('.cm-editor'),s=getComputedStyle(w);return {editor:e.matches('.cm-content'),visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth),color:s.outlineColor}}")
                        assert focus['editor'] and focus['visible'] and focus['outline']=='solid' and focus['width']>=1,(w,focus)
                        text=page.locator('.cm-content').inner_text();page.keyboard.press('Tab');assert page.locator('.cm-content').inner_text()!=text and page.evaluate("document.activeElement.matches('.cm-content')")
                        page.keyboard.press('Meta+z' if sys.platform=='darwin' else 'Control+z');assert page.locator('.cm-content').inner_text()==text
                        page.keyboard.press('Escape');page.keyboard.press('Tab')
                        assert not page.evaluate("document.activeElement.matches('.cm-content')")
                        if page.evaluate("document.activeElement===document.body"):page.keyboard.press('Tab')
                        next_focus=page.evaluate("() => {const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}")
                        assert next_focus['tag']!='BODY' and next_focus['visible'] and next_focus['outline']=='solid' and next_focus['width']>=1,(w,next_focus)
                        assert page.evaluate("document.activeElement.id==='exit-editor'")
                        rect=page.locator('#exit-editor').bounding_box();assert min(rect['width'],rect['height'])>=24
                        page.keyboard.press('Enter');assert page.evaluate("document.activeElement.matches('#diagnostics-list button[data-line]')")
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth') and not external and not errors and (ws/'broken.nol').read_bytes()==broken
                        rows.append({'viewport':w,'theme':theme,'editor_focus':focus,'next_focus':next_focus,'tab_indent_undo':True,'escape_tab_exit':True,'overflow':0,'runtime_llm_calls':0});page.close()
                finally:browser.close()
        finally:
            srv.debugger.close();srv.terminal.close();srv.shutdown();srv.server_close();srv.state.cleanup();thread.join(5)
    print(json.dumps({'status':'PASS','rows':rows}))
if __name__=='__main__':run()
