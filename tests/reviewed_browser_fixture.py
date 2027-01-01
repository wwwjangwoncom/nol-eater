"""Real Chromium, exact reviewed demo bytes, independent of host TCP/MIME state."""
import pathlib
import sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from design_dynamic_replay import ENTRY, ORIGIN, load_snapshot, routed_asset

class ReviewedBrowserFixture:
    def __init__(self,root=ROOT):
        self.profile,self.snapshot=load_snapshot(root)
        self.base=ORIGIN+"/"
        self.entry=self.base+ENTRY

    def page(self,browser,**options):
        page=browser.new_page(**options,service_workers="block",accept_downloads=False)
        blocked=[]
        def route(r):
            asset=routed_asset(self.snapshot,r.request.method,r.request.url)
            if asset is None:
                blocked.append("blocked_request");r.abort("blockedbyclient");return
            data,ctype=asset
            r.fulfill(status=200,body=data,headers={"Content-Type":ctype,"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer"})
        page.route("**/*",route)
        def websocket(ws):
            blocked.append("blocked_websocket");ws.close(code=1008,reason="blocked")
        page.context.route_web_socket("**/*",websocket)
        return page,blocked
