"""Local authenticated IDE HTTP host. Loopback only; shell needs explicit launch opt-in."""
import argparse, json, os, pathlib, re, secrets, subprocess, sys, threading, time, mimetypes, hmac, tempfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, unquote
from workspace import Workspace

WEB=pathlib.Path(__file__).resolve().parent/"web"
MAX=2_000_000
def env():
    return {k:os.environ[k] for k in ("PATH","SystemRoot","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","LANG","LC_ALL") if k in os.environ}
class Terminal:
    def __init__(self,root,enabled):
        self.root=root;self.enabled=enabled;self.jobs={};self.lock=threading.Lock()
    def start(self,command):
        if not self.enabled:raise PermissionError("Launch with --allow-shell to enable local commands")
        if type(command)is not str or not command.strip() or len(command)>4096 or "\x00" in command:raise ValueError("Invalid command")
        with self.lock:
            if sum(not x["done"] for x in self.jobs.values())>=4:raise ValueError("Terminal busy")
            if len(self.jobs)>=32:
                for k in list(self.jobs):
                    if self.jobs[k]["done"]:del self.jobs[k];break
                else:raise ValueError("Terminal full")
            child_env=env();child_env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
            if os.name=="nt":
                exe=os.path.join(os.environ.get("SystemRoot",r"C:\Windows"),"System32","cmd.exe")
                argv=f'"{exe}" /d /s /c "{command}"'
            else:exe="/bin/sh";argv=[exe,"-c",command]
            p=subprocess.Popen(argv,executable=exe,cwd=self.root,env=child_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,shell=False)
            key=secrets.token_hex(16);job={"text":"","done":False,"exit_code":None,"diagnostics":[]}
            self.jobs[key]=job
            threading.Thread(target=self._read,args=(p,job),daemon=True).start()
            threading.Thread(target=self._timeout,args=(p,),daemon=True).start()
            return {"id":key}
    def _timeout(self,p):
        try:p.wait(timeout=120)
        except subprocess.TimeoutExpired:p.kill()
    def _read(self,p,job):
        import codecs
        decoder=codecs.getincrementaldecoder("utf-8")("replace")
        try:
            for b in iter(lambda:p.stdout.read1(4096),b""):
                with self.lock:
                    if len(job["text"])<MAX:job["text"]+=decoder.decode(b)[:MAX-len(job["text"])]
            with self.lock:
                job["text"]+=decoder.decode(b"",final=True)
                for line in job["text"].splitlines():
                    m=re.search(r'File "([^"]+)", line (\d+)',line) or re.match(r"(.+?):(\d+)(?::\d+)?:",line)
                    if m:
                        q=pathlib.Path(m[1]);q=(self.root/q).resolve()
                        if q.is_relative_to(self.root):job["diagnostics"].append({"path":q.relative_to(self.root).as_posix(),"line":int(m[2]),"column":1,"message":line[:500]})
                job["exit_code"]=p.wait();job["done"]=True
        finally:p.stdout.close()
    def poll(self,key,cursor):
        with self.lock:
            j=self.jobs.get(key)
            if j is None or not 0<=cursor<=len(j["text"]):raise ValueError("Invalid terminal cursor")
            return {"output":j["text"][cursor:],"cursor":len(j["text"]),"done":j["done"],"exit_code":j["exit_code"],"diagnostics":j["diagnostics"]}
class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,root,port,allow_shell):
        super().__init__(("127.0.0.1",port),Handler)
        self.workspace=Workspace(root);self.root=pathlib.Path(root).resolve()
        self.token=secrets.token_urlsafe(32);self.origin=f"http://127.0.0.1:{self.server_port}"
        self.terminal=Terminal(self.root,allow_shell)
        self.innovation=None;self.innovation_lock=threading.RLock();self.state=tempfile.TemporaryDirectory(prefix="nol-ide-state-")
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,code,data,content_type="application/json",nonce=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf8")
        self.send_response(code);self.send_header("Content-Type",content_type);self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'"+(f" 'nonce-{nonce}'" if nonce else "")+"; connect-src 'self'; img-src 'self' data:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers();self.wfile.write(data)
    def guard(self,post=False,bootstrap=False):
        if self.headers.get("Host")!=self.server.origin.removeprefix("http://"):raise PermissionError("Invalid host")
        origin=self.headers.get("Origin")
        if (post and origin!=self.server.origin) or (origin is not None and origin!=self.server.origin):raise PermissionError("Invalid origin")
        if self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"):raise PermissionError("Cross-site blocked")
        if not bootstrap and not hmac.compare_digest(self.headers.get("X-NOL-Session",""),self.server.token):raise PermissionError("Invalid session")
    def json_body(self):
        if self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("JSON required")
        n=int(self.headers.get("Content-Length","0"))
        if not 0<n<=MAX:raise ValueError("Invalid request size")
        return json.loads(self.rfile.read(n))
    def run(self,post):
        try:
            u=urlsplit(self.path);path=u.path;qs=parse_qs(u.query,keep_blank_values=True)
            q=lambda key,default="":qs.get(key,[default])[0]
            if not path.startswith("/api/"):
                self.guard(bootstrap=True)
                if post:raise ValueError("GET required")
                rel=unquote(path).lstrip("/") or "index.html";p=(WEB/rel).resolve()
                if not p.is_relative_to(WEB.resolve()) or not p.is_file():return self.respond(404,{"error":"Not found"})
                data=p.read_bytes();nonce=None
                if p.suffix.lower()==".html":
                    nonce=secrets.token_urlsafe(18);data=data.replace(b"NOL_CSP_NONCE",nonce.encode("ascii"))
                return self.respond(200,data,mimetypes.guess_type(str(p))[0] or "application/octet-stream",nonce)
            bootstrap=path=="/api/session" and not post
            self.guard(post,bootstrap);w=self.server.workspace
            if bootstrap:return self.respond(200,{"token":self.server.token,"workspace":str(self.server.root)})
            if not post:
                if path=="/api/tree":result=w.tree(q("path"))
                elif path=="/api/file":result=w.read(q("path"))
                elif path=="/api/search":result=w.search(q("q"))
                elif path=="/api/language":result=w.language(q("path"))
                elif path=="/api/diagnostics":result=w.diagnostics(q("path"))
                elif path=="/api/terminal/poll":result=self.server.terminal.poll(q("id"),int(q("cursor","0")))
                else:return self.respond(404,{"error":"Unknown API"})
            else:
                b=self.json_body()
                if path=="/api/file":result=w.write(b["path"],b["text"],b["expected_sha256"])
                elif path=="/api/terminal/start":result=self.server.terminal.start(b["command"])
                elif path=="/api/git":result=w.git(b["action"],b.get("paths"),b.get("message"),b.get("branch"))
                elif path in {"/api/innovation/ai-capture","/api/innovation/ai-reuse","/api/innovation/design","/api/innovation/impact","/api/ai-capture","/api/ai-reuse"}:
                    from innovations import InnovationService
                    with self.server.innovation_lock:
                        if self.server.innovation is None:self.server.innovation=InnovationService(self.server.root,pathlib.Path(self.server.state.name))
                        result=self.server.innovation.dispatch(path.rsplit("/",1)[-1],b)
                else:return self.respond(404,{"error":"Unknown API"})
            self.respond(200,result)
        except PermissionError as e:self.respond(403,{"error":str(e)})
        except (ValueError,KeyError,TypeError,OSError,RuntimeError) as e:self.respond(400,{"error":str(e)[:200]})
        except ImportError:self.respond(503,{"error":"Optional capability unavailable"})
    def do_GET(self):self.run(False)
    def do_POST(self):self.run(True)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--workspace",required=True);ap.add_argument("--port",type=int,default=0);ap.add_argument("--allow-shell",action="store_true")
    a=ap.parse_args();root=pathlib.Path(a.workspace)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():raise SystemExit("Workspace must be an existing absolute directory")
    s=Server(root,a.port,a.allow_shell);print(json.dumps({"url":s.origin,"workspace":str(s.root)}),flush=True)
    try:s.serve_forever()
    except KeyboardInterrupt:pass
    finally:s.server_close();s.state.cleanup()
if __name__=="__main__":main()
