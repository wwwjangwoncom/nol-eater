"""Actual .nol syntax/diagnostics/format from the verified local IDE browser."""
import hashlib,json,os,subprocess,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src'/'ide'))
from server import Server

def run():
    original=(ROOT/'examples/nol-ref/selfhost.nol').read_bytes()
    lines=original.decode('utf-8').splitlines();i=next(i for i,x in enumerate(lines) if x.startswith('node '))
    lines[i]=lines[i][:-64]+'0'*64
    with tempfile.TemporaryDirectory(prefix='nol-ref-browser-') as d:
        root=Path(d).resolve()/'nol-ref-demo';root.mkdir()
        subprocess.run(['git','init','--quiet',str(root)],check=True,capture_output=True)
        (root/'selfhost.nol').write_bytes(original)
        (root/'broken.nol').write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
        srv=Server(root,0,False);thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                opts={'headless':True,'chromium_sandbox':True}
                if not Path(pw.chromium.executable_path).is_file():
                    exe=next((Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(k) and (Path(os.environ[k])/'Google/Chrome/Application/chrome.exe').is_file()),None)
                    if not exe:raise RuntimeError('browser unavailable')
                    opts['executable_path']=str(exe)
                b=pw.chromium.launch(**opts)
                try:
                    page=b.new_page(viewport={'width':1440,'height':900});page.goto(srv.origin+'/#session='+srv.token);page.wait_for_function('!location.hash')
                    page.locator('#open-workspace').click()
                    page.locator('[data-path="selfhost.nol"]').first.click()
                    expect(page.locator('#active-file')).to_contain_text('selfhost.nol')
                    expect(page.locator('#language-status')).to_contain_text('nol:locked-reference',timeout=10000)
                    assert page.evaluate("async()=> (await import('/vendor/editor.bundle.js')).languageNameFor('selfhost.nol')")=='NOL locked references'
                    # Actual editor bundle recognizes @R lexical tokens; authoritative gate remains server compiler.
                    assert page.locator('.cm-line').count()>1
                    page.locator('#open-palette').click()
                    page.get_by_text('Format document',exact=True).first.click()
                    expect(page.locator('#status-message')).to_contain_text('Format applied to buffer',timeout=10000)
                    assert (root/'selfhost.nol').read_bytes()==original
                    page.locator('[data-path="broken.nol"]').first.click()
                    expect(page.locator('#diagnostics-list')).to_contain_text('E_SHA',timeout=10000)
                    page.locator('#diagnostics-list button').first.click()
                    page.wait_for_function("(expected)=>document.querySelector('.cm-activeLine')?.textContent===expected",arg=lines[i],timeout=10000)
                    print(json.dumps({'status':'PASS','language':'NOL locked references','canonical_format_buffer_only':True,'invalid_sha_diagnostic_line':i+1,'editor_jump_exact':True,'source_sha256_unchanged':hashlib.sha256(original).hexdigest()}))
                finally:b.close()
        finally:
            srv.debugger.close();srv.terminal.close();srv.shutdown();srv.server_close();srv.state.cleanup();thread.join(5)
if __name__=='__main__':run()
