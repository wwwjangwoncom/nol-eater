"""Provider-dependent actual C++/CodeLLDB browser proof; no tool installs."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, threading, unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/ide'))
from server import Server

@unittest.skipUnless(os.environ.get('NOL_DAP_EXTERNAL_TRANSPORT')=='codelldb-reverse' and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER') and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER_SHA256'),'verified operator CodeLLDB configuration required')
class CppBrowser(unittest.TestCase):
    def test_breakpoint_next_finish(self):
        with tempfile.TemporaryDirectory(prefix='nol-cpp-browser-') as temp:
            root=pathlib.Path(temp).resolve();source=root/'demo.cpp';binary=root/('demo.exe' if os.name=='nt' else 'demo')
            source.write_bytes(b'int main() {\n    int n = 41;\n    n += 1;\n    volatile int v = n;\n    return v == 42 ? 0 : 1;\n}\n')
            if os.name=='nt':
                vswhere=pathlib.Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)'))/'Microsoft Visual Studio/Installer/vswhere.exe'
                if not vswhere.is_file():self.skipTest('MSVC discovery unavailable')
                found=subprocess.check_output([str(vswhere),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],encoding='utf8').strip()
                if not found:self.skipTest('MSVC x64 unavailable')
                vcvars=pathlib.Path(found)/'VC/Auxiliary/Build/vcvars64.bat'
                if not vcvars.is_file():self.skipTest('MSVC environment unavailable')
                # Fixed trusted installer path, fixed source name, disposable cwd.
                if any(c in str(vcvars) for c in '"\r\n'):self.skipTest('Unsupported compiler path')
                (root/'compile.cmd').write_text('@call "'+str(vcvars)+'" >nul\n@if errorlevel 1 exit /b 1\n@cl /nologo /Zi /Od /EHsc demo.cpp /Fe:demo.exe\n@exit /b %errorlevel%\n',encoding='utf8')
                command=[os.environ.get('COMSPEC','cmd.exe'),'/d','/c','compile.cmd']
            else:
                compiler=shutil.which('c++')
                if not compiler:self.skipTest('Trusted fixture C++ compiler unavailable')
                command=[compiler,'-g','-O0',str(source),'-o',str(binary)]
            build=subprocess.run(command,cwd=root,capture_output=True,timeout=120)
            self.assertEqual(build.returncode,0,'synthetic C++ compile failed');self.assertTrue(binary.is_file())
            with patch.dict(os.environ,{'NOL_DAP_EXTERNAL_PROGRAM':str(binary),'NOL_DAP_EXTERNAL_PROGRAM_SHA256':hashlib.sha256(binary.read_bytes()).hexdigest()}):
                server=Server(root,0,True);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    with sync_playwright() as pw:
                        opts={'headless':True,'args':['--disable-background-networking','--disable-sync']}
                        chrome=pathlib.Path(os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
                        if chrome.is_file():opts['executable_path']=str(chrome)
                        browser=pw.chromium.launch(**opts)
                        try:
                            page=browser.new_page(viewport={'width':1440,'height':900});errors=[];external=[]
                            page.on('pageerror',lambda e:errors.append(str(e)))
                            def route(r):
                                if r.request.url.startswith(server.origin+'/'):r.continue_()
                                else:external.append('blocked');r.abort()
                            page.route('**/*',route);page.goto(server.origin+'/#session='+server.token);page.wait_for_function('!location.hash');page.locator('#open-workspace').click();page.locator('#debugger-open').click();panel=page.locator('#debugger-panel')
                            panel.get_by_label('Script path',exact=True).fill('demo.cpp');panel.get_by_label('Breakpoint lines (comma separated positive integers)').fill('3');panel.get_by_role('button',name='Describe',exact=True).click();expect(panel.locator('.nol-pin')).to_contain_text('CodeLLDB');panel.get_by_role('checkbox').check();panel.get_by_role('button',name='Launch with approval').click()
                            expect(panel.get_by_role('status')).to_contain_text('paused',timeout=20000);expect(panel.get_by_text('demo.cpp:3',exact=True).first).to_be_visible();expect(panel.locator('.nol-locals').first).to_contain_text('41')
                            panel.get_by_role('button',name='Step over',exact=True).click();expect(panel.get_by_text('demo.cpp:4',exact=True).first).to_be_visible(timeout=20000);expect(panel.locator('.nol-locals').first).to_contain_text('42')
                            panel.get_by_role('button',name='Continue',exact=True).click();expect(panel.get_by_role('status')).to_contain_text('finished',timeout=20000);expect(panel.get_by_text('Cleanup confirmed:',exact=False).first).to_be_visible();self.assertFalse(errors);self.assertFalse(external)
                            print(json.dumps({'status':'PASS_SCOPED','language':'C++','compiler':'MSVC x64' if os.name=='nt' else 'host c++','adapter':'CodeLLDB','breakpoint_line':3,'locals_before':41,'next_line':4,'locals_after':42,'actual_exit0':True,'cleanup_confirmed':True,'browser_errors':0,'external_requests':0,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest()}))
                        finally:browser.close()
                finally:server.shutdown();server.server_close();server.terminal.close();server.state.cleanup();thread.join(5)
if __name__=='__main__':unittest.main(verbosity=2)
