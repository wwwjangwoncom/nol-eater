from .host import *
IDS=["prompt.codex_4lang_pack.v1","demo.visual_gate.v1","community.engage_checklist.v1","deploy.pages_safe.v1"]
def run(args):
    x=parse(sys.stdin.buffer.read(2000001))
    check(args[0] in IDS and 'op' not in x)
    if args[0]==IDS[0]:
        for k in ('contracts','protected'):
            check(isinstance(x[k],list) and x[k])
            for v in x[k]:check(isinstance(v,str) and v.strip() and len(v.splitlines())==1)
        for k in ('base','branch','db'):check(isinstance(x[k],str) and x[k].strip() and len(x[k].splitlines())==1)
    if args[0]==IDS[3]:
        check(isinstance(x['changed_files'],list) and isinstance(x['allowed_paths'],list))
        for p in x['changed_files']:
            check(not p.lower().startswith(('src/grader/','frontend/','nol_task/','03b/')),'PROTECTED_PATH_TOUCHED')
        if len(args)>1:
            check(args[1:]==['--fetch'])
            from urllib.request import build_opener,HTTPRedirectHandler,ProxyHandler
            from urllib.parse import urlsplit
            u=urlsplit(x['live_url'])
            check(u.scheme=='https' and u.hostname=='wwwjangwoncom.github.io' and u.port in (None,443) and not u.username)
            class Direct(HTTPRedirectHandler):
                def redirect_request(self,*a):return None
            try:
                with build_opener(ProxyHandler({}),Direct()).open(x['live_url'],timeout=10) as r:
                    x.update(status=r.status,body=r.read(2000000).decode())
            except Exception:x.update(status=0,body='')
    return dict(ok=True,value=call(args[0],**x))
