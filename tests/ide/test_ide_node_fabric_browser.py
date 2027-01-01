"""Actual browser interactions must create genuine node-fabric invocation receipts."""
import json,os,pathlib,shutil,sys,tempfile,threading,unittest
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/ide"))
from server import Server

class NodeFabricBrowser(unittest.TestCase):
    def test_actual_file_ui_and_fabric_inspection(self):
        with tempfile.TemporaryDirectory(prefix="nol-fabric-browser-") as td:
            ws=pathlib.Path(td).resolve(strict=True)/"workspace"
            shutil.copytree(ROOT/"examples/ide-v1-sample",ws)
            path=ws/"fabric_canary_8841.py"
            original="value = 'FABRIC_PRIVATE_SYNTHETIC_8841'\n"
            replacement="value = 'FABRIC_PRIVATE_SYNTHETIC_CHANGED_8841'\n"
            path.write_text(original,encoding="utf8",newline="\n")
            srv=Server(ws,0,False)
            worker=threading.Thread(target=srv.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    chrome=os.getenv("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                    opts={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"]}
                    if pathlib.Path(chrome).is_file():opts["executable_path"]=chrome
                    browser=pw.chromium.launch(**opts)
                    try:
                        page=browser.new_page(viewport={"width":1440,"height":900})
                        page.goto(srv.origin+"/#session="+srv.token,wait_until="domcontentloaded")
                        page.locator("#open-workspace").click()
                        with page.expect_response(lambda r:"/api/file?" in r.url and r.request.method=="GET") as loaded:
                            page.locator('#file-tree [data-path="fabric_canary_8841.py"]').click()
                        self.assertEqual(loaded.value.status,200)
                        editor=page.locator('[data-testid="editor-content"]')
                        editor.wait_for();self.assertIn("FABRIC_PRIVATE_SYNTHETIC_8841",editor.inner_text())
                        with page.expect_response(lambda r:r.url.endswith("/api/file") and r.request.method=="POST") as saved:
                            editor.click();editor.press("ControlOrMeta+a");page.keyboard.insert_text(replacement)
                            page.locator("#save-file").click()
                        self.assertEqual(saved.value.status,200)
                        self.assertEqual(path.read_text(encoding="utf8"),replacement)
                        page.locator("#innovations-toggle").click()
                        page.locator("#node-fabric-panel").wait_for(state="visible")
                        with page.expect_response(lambda r:r.url.endswith("/api/fabric") and r.request.method=="GET") as observed:
                            page.locator("#node-fabric-refresh").click()
                        self.assertEqual(observed.value.status,200)
                        graph=observed.value.json()
                        edges=graph["edges"]
                        records=[edge for edge in edges if edge["node_id"] in {"ide.get.file.v1","ide.post.file.v1"} and edge["http_status"]==200]
                        self.assertEqual({r["node_id"] for r in records},{"ide.get.file.v1","ide.post.file.v1"})
                        self.assertGreater(graph["counts"]["registered"],0)
                        self.assertGreaterEqual(graph["counts"]["invoked"],2)
                        rendered=page.locator("#node-fabric-edges").text_content()
                        self.assertIn("ide.get.file.v1",rendered)
                        self.assertIn("ide.post.file.v1",rendered)
                        raw=json.dumps(graph,ensure_ascii=False)
                        for canary in ("FABRIC_PRIVATE_SYNTHETIC_8841","FABRIC_PRIVATE_SYNTHETIC_CHANGED_8841","fabric_canary_8841.py",srv.token,str(ws)):
                            self.assertNotIn(canary,raw);self.assertNotIn(canary,rendered)
                        self.assertEqual(page.evaluate("location.hash"),"")
                        print(json.dumps({"actual_ui_file_read_write":True,"registered":graph["counts"]["registered"],"invoked":graph["counts"]["invoked"],"matching_receipts":len(records),"private_canary_leaks":0}))
                    finally:browser.close()
            finally:
                srv.shutdown();worker.join(5);srv.server_close();srv.state.cleanup()
if __name__=="__main__":unittest.main(verbosity=2)
