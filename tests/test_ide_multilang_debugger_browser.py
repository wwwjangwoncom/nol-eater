"""Actual local Chromium and Node integration; no downloads or external traffic."""
import os
import hashlib
import subprocess
from unittest.mock import patch
from pathlib import Path
import sys
import tempfile
import threading
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/ide'))
from server import Server
from playwright.sync_api import sync_playwright, expect

class MultilangBrowser(unittest.TestCase):
    def test_node_breakpoint_next_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/'sample.js').write_text('let value = 3;\nvalue += 2;\nvalue += 4;\nsetInterval(() => {}, 1000);\n',encoding='utf-8')
            server=Server(root,0,True)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                desc=server.dispatch_debugger('describe',{'path':'sample.js'})
                if not desc.get('provider_ready'):self.skipTest('Node provider HOLD: '+str(desc.get('provider_hold')))
                (root/'sample.py').write_text('value=1\n',encoding='utf-8')
                self.assertEqual(server.dispatch_debugger('describe',{'path':'sample.py'})['backend'],'python')
                with sync_playwright() as pw:
                    opts={'headless':True}
                    if not Path(pw.chromium.executable_path).is_file():
                        candidates=[Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if k in os.environ]
                        exe=next((p for p in candidates if p.is_file()),None)
                        if exe is None:self.skipTest('Local Chromium unavailable')
                        opts['executable_path']=str(exe)
                    browser=pw.chromium.launch(**opts)
                    try:
                        page=browser.new_page()
                        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(server.origin+'/') else route.abort())
                        page.goto(server.origin+'/#session='+server.token)
                        page.wait_for_function('!location.hash')
                        page.locator('#open-workspace').click();page.locator('#debugger-open').click()
                        panel=page.locator('#debugger-panel')
                        panel.get_by_label('Script path',exact=True).fill('sample.js')
                        panel.get_by_label('Breakpoint lines (comma separated positive integers)').fill('2')
                        panel.get_by_role('button',name='Describe',exact=True).click()
                        expect(panel.locator('.nol-pin')).to_contain_text('Node Inspector DAP')
                        panel.get_by_role('checkbox').check()
                        panel.get_by_role('button',name='Launch with approval').click()
                        expect(panel.get_by_role('status')).to_contain_text('paused',timeout=15000)
                        sid=server.multi_debugger.session.id
                        self.assertIs(server.debugger_sessions[sid],server.multi_debugger)
                        self.assertEqual(server.dispatch_debugger('poll',{'session_id':'unknown'})['error'],'unknown_session')
                        self.assertEqual(server.dispatch_debugger('launch',{'path':'sample.py'})['error'],'closed_or_busy')
                        expect(panel.locator('.nol-locals').first).to_contain_text('value')
                        expect(panel.locator('.nol-locals').first).to_contain_text('3')
                        panel.get_by_role('button',name='Step over',exact=True).click()
                        expect(panel.get_by_text('sample.js:3',exact=True).first).to_be_visible(timeout=15000)
                        panel.get_by_role('button',name='Stop',exact=True).click()
                        expect(panel.get_by_role('status')).to_contain_text('stopped',timeout=15000)
                    finally:browser.close()
            finally:
                server.shutdown();server.server_close();server.terminal.close();server.state.cleanup();thread.join(5)

    @unittest.skipUnless(os.environ.get('NOL_DAP_EXTERNAL_TRANSPORT')=='codelldb-reverse' and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER') and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER_SHA256'),'verified operator CodeLLDB configuration required')
    def test_rust_breakpoint_next_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();source=root/'main.rs';binary=root/('main.exe' if os.name=='nt' else 'main')
            source.write_bytes(b'fn main() {\n    let mut n = 41i32;\n    n += 1;\n    std::hint::black_box(n);\n}\n')
            build=subprocess.run(['rustc','-g','-C','opt-level=0',str(source),'-o',str(binary)],cwd=root,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,'synthetic Rust compile failed')
            with patch.dict(os.environ,{'NOL_DAP_EXTERNAL_PROGRAM':str(binary),'NOL_DAP_EXTERNAL_PROGRAM_SHA256':hashlib.sha256(binary.read_bytes()).hexdigest()}):
                server=Server(root,0,True);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    desc=server.dispatch_debugger('describe',{'path':'main.rs'});self.assertTrue(desc.get('provider_ready'),desc)
                    with sync_playwright() as pw:
                        opts={'headless':True}
                        if not Path(pw.chromium.executable_path).is_file():
                            candidates=[Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if k in os.environ]
                            exe=next((p for p in candidates if p.is_file()),None)
                            if exe is None:self.skipTest('Local Chromium unavailable')
                            opts['executable_path']=str(exe)
                        browser=pw.chromium.launch(**opts)
                        try:
                            page=browser.new_page(viewport={'width':1440,'height':900});errors=[];external=[]
                            page.on('pageerror',lambda e:errors.append(str(e)))
                            def route(r):
                                if r.request.url.startswith(server.origin+'/'):r.continue_()
                                else:external.append('blocked');r.abort()
                            page.route('**/*',route);page.goto(server.origin+'/#session='+server.token);page.wait_for_function('!location.hash')
                            page.locator('#open-workspace').click();page.locator('#debugger-open').click();panel=page.locator('#debugger-panel')
                            panel.get_by_label('Script path',exact=True).fill('main.rs');panel.get_by_label('Breakpoint lines (comma separated positive integers)').fill('3');panel.get_by_role('button',name='Describe',exact=True).click()
                            expect(panel.locator('.nol-pin')).to_contain_text('CodeLLDB');panel.get_by_role('checkbox').check();panel.get_by_role('button',name='Launch with approval').click()
                            expect(panel.get_by_role('status')).to_contain_text('paused',timeout=20000);expect(panel.get_by_text('main.rs:3',exact=True).first).to_be_visible();expect(panel.locator('.nol-locals').first).to_contain_text('41')
                            panel.get_by_role('button',name='Step over',exact=True).click();expect(panel.get_by_text('main.rs:4',exact=True).first).to_be_visible(timeout=20000);expect(panel.locator('.nol-locals').first).to_contain_text('42')
                            panel.get_by_role('button',name='Continue',exact=True).click();expect(panel.get_by_role('status')).to_contain_text('finished',timeout=20000);expect(panel.get_by_text('Cleanup confirmed:',exact=False).first).to_be_visible();self.assertFalse(errors);self.assertFalse(external)
                        finally:browser.close()
                finally:server.shutdown();server.server_close();server.terminal.close();server.state.cleanup();thread.join(5)

if __name__=='__main__':unittest.main(verbosity=2)
