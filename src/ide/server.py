"""Local authenticated IDE HTTP host. Loopback only; shell needs explicit launch opt-in."""
import argparse, json, os, pathlib, re, secrets, subprocess, sys, threading, time, mimetypes, hmac, tempfile, signal, stat
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from socketserver import TCPServer
from urllib.parse import urlsplit, parse_qs, unquote
from workspace import Workspace
from node_fabric import NodeFabric

WEB=pathlib.Path(__file__).resolve().parent/"web"
MAX=2_000_000
# Trusted isolated wrapper will not spawn the user command before the Job assignment gate.
WIN_GATE="import json,subprocess,sys; d=json.loads(sys.stdin.readline()); sys.exit(subprocess.call(d[0],executable=d[1],stdin=subprocess.DEVNULL,shell=False))"
def env():
    return {k:os.environ[k] for k in ("PATH","SystemRoot","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","LANG","LC_ALL") if k in os.environ}
class Terminal:
    def __init__(self,root,enabled,timeout_s=120):
        self.root=root;self.enabled=enabled;self.timeout_s=timeout_s;self.jobs={};self.lock=threading.Lock()
        if os.name=="nt":
            sysroot=pathlib.Path(os.environ.get("SystemRoot",r"C:\Windows"))
            self.shells={"cmd":sysroot/"System32/cmd.exe","powershell":sysroot/"System32/WindowsPowerShell/v1.0/powershell.exe","pwsh":pathlib.Path(r"C:\Program Files\PowerShell\7\pwsh.exe"),"bash":pathlib.Path(r"C:\Program Files\Git\bin\bash.exe")}
        else:self.shells={"sh":pathlib.Path("/bin/sh"),"bash":pathlib.Path("/bin/bash"),"zsh":pathlib.Path("/bin/zsh")}
        self.shells={k:v for k,v in self.shells.items() if v.is_file()};self.default="cmd" if os.name=="nt" else "sh"
    def capabilities(self):return {"shells":sorted(self.shells),"default":self.default,"enabled":self.enabled}
    def cancel(self,key):
        with self.lock:job=self.jobs.get(key)
        if not job:raise ValueError("Unknown terminal")
        if not job["done"]:self._kill(job)
        return {"id":key,"cancel_requested":True,"done":job["done"]}
    def start(self,command,shell=None):
        if not self.enabled:raise PermissionError("Launch with --allow-shell to enable local commands")
        if type(command)is not str or not command.strip() or len(command)>4096 or "\x00" in command:raise ValueError("Invalid command")
        with self.lock:
            if sum(not x["done"] for x in self.jobs.values())>=4:raise ValueError("Terminal busy")
            if len(self.jobs)>=32:
                for k in list(self.jobs):
                    if self.jobs[k]["done"]:del self.jobs[k];break
                else:raise ValueError("Terminal full")
            child_env=env();child_env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
            shell=shell or self.default
            if shell not in self.shells:raise ValueError("Requested shell unavailable")
            exe=str(self.shells[shell])
            if shell=="cmd":argv=f'"{exe}" /d /s /c "{command}"'
            elif shell in {"powershell","pwsh"}:argv=[exe,"-NoProfile","-NonInteractive","-Command",command]
            else:argv=[exe,"-c",command]
            container=None
            if os.name=="nt":
                from win_job import Job
                container=Job()
                # Child is blocked on stdin; no user shell starts until assignment succeeds.
                try:
                    p=subprocess.Popen([sys.executable,"-I","-S","-B","-c",WIN_GATE],cwd=self.root,env=child_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.PIPE,shell=False)
                    try:container.assign(p)
                    except BaseException:p.kill();p.wait();p.stdin.close();p.stdout.close();raise
                    p.stdin.write((json.dumps([argv,exe])+"\n").encode("ascii"));p.stdin.close()
                except BaseException:container.close();raise
            else:
                p=subprocess.Popen(argv,executable=exe,cwd=self.root,env=child_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,shell=False,start_new_session=True)
            key=secrets.token_hex(16);job={"text":"","done":False,"exit_code":None,"diagnostics":[],"process":p,"container":container,"finished":threading.Event(),"kill_lock":threading.Lock()}
            self.jobs[key]=job
            threading.Thread(target=self._read,args=(p,job),daemon=True).start()
            threading.Thread(target=self._timeout,args=(job,),daemon=True).start()
            return {"id":key}
    def _kill(self,job):
        p=job["process"]
        with job["kill_lock"]:
            if job["finished"].is_set():return
            if job["container"] is not None:
                job["container"].terminate()
            else:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
    def _timeout(self,job):
        if not job["finished"].wait(self.timeout_s):
            try:self._kill(job)
            except OSError:pass # poll remains not-done; never falsely report cancellation
    def close(self):
        with self.lock:jobs=[j for j in self.jobs.values() if not j["done"]]
        for job in jobs:
            try:self._kill(job)
            except OSError:pass
    def _read(self,p,job):
        import codecs
        decoder=codecs.getincrementaldecoder("utf-8")("replace")
        try:
            for b in iter(lambda:p.stdout.read1(4096),b""):
                with self.lock:
                    if len(job["text"])<MAX:job["text"]+=decoder.decode(b)[:MAX-len(job["text"])]
            rc=p.wait()
            with self.lock:
                job["text"]+=decoder.decode(b"",final=True)
                for line in job["text"].splitlines():
                    m=re.search(r'File "([^"]+)", line (\d+)',line) or re.match(r"(.+?):(\d+)(?::\d+)?:",line)
                    if m:
                        q=pathlib.Path(m[1]);q=(self.root/q).resolve()
                        if q.is_relative_to(self.root):job["diagnostics"].append({"path":q.relative_to(self.root).as_posix(),"line":int(m[2]),"column":1,"message":line[:500]})
                job["exit_code"]=rc
        finally:
            with job["kill_lock"]:
                if job["container"] is not None:job["container"].close()
                else:
                    try:os.killpg(p.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                job["finished"].set()
            with self.lock:job["done"]=True
            p.stdout.close()
    def poll(self,key,cursor):
        with self.lock:
            j=self.jobs.get(key)
            if j is None or not 0<=cursor<=len(j["text"]):raise ValueError("Invalid terminal cursor")
            return {"output":j["text"][cursor:],"cursor":len(j["text"]),"done":j["done"],"exit_code":j["exit_code"],"diagnostics":j["diagnostics"]}
class Server(ThreadingHTTPServer):
    daemon_threads=True
    # Browser module/asset and API bursts can saturate the inherited queue of five.
    # Bound the loopback listen backlog without altering request authorization.
    request_queue_size=128
    def server_bind(self):
        # Bind and retain the actual ephemeral port without a blocking reverse DNS lookup.
        TCPServer.server_bind(self)
        host,port=self.server_address[:2]
        if host!="127.0.0.1":raise PermissionError("Loopback bind required")
        self.server_name=host;self.server_port=port
    def __init__(self,root,port,allow_shell,lsp_options=None):
        super().__init__(("127.0.0.1",port),Handler)
        self.workspace=Workspace(root);self.root=pathlib.Path(root).resolve()
        self.token=secrets.token_urlsafe(32);self.origin=f"http://127.0.0.1:{self.server_port}"
        self.terminal=Terminal(self.root,allow_shell)
        from debugger import DebuggerService
        self.debugger=DebuggerService(self.root);self.debugger_enabled=allow_shell
        from multi_dap import MultiDAPService
        self.multi_debugger=MultiDAPService(self.root)
        self.debugger_lock=threading.RLock();self.debugger_sessions={}
        self.innovation=None;self.innovation_lock=threading.RLock()
        # Only the process-owned freshly created temp path is canonicalized; never user workspace paths.
        try:
            temp_parent=pathlib.Path(tempfile.gettempdir()).resolve(strict=True)
            if not temp_parent.is_dir():raise PermissionError("Invalid state parent")
            if os.name!="nt":
                st=temp_parent.stat()
                if st.st_uid not in (os.getuid(),0) or (st.st_mode & (stat.S_IWGRP|stat.S_IWOTH) and not st.st_mode & stat.S_ISVTX):raise PermissionError("Unsafe state parent")
            self.state=tempfile.TemporaryDirectory(prefix="nol-ide-state-",dir=temp_parent)
            self.state_root=pathlib.Path(self.state.name)
            if os.name!="nt":
                st=self.state_root.stat()
                if st.st_uid!=os.getuid() or st.st_mode & 0o077:self.state.cleanup();raise PermissionError("Private state permissions required")
        except BaseException:
            self.server_close();raise
        self.session_recovery=None;self.session_recovery_lock=threading.RLock()
        self.project_search=None;self.project_snapshot=None;self.project_tests=None;self.project_tools_lock=threading.RLock()
        self.extension=None;self.extension_lock=threading.RLock()
        self.lsp_options=lsp_options;self.lsp=None;self.lsp_lock=threading.RLock()
        self.fabric=NodeFabric(pathlib.Path(__file__).resolve().parent)
        self.indexing=True
        threading.Thread(target=self._build_index,daemon=True).start()
    def session_store(self):
        from session_restore import SessionStore
        with self.session_recovery_lock:
            if self.session_recovery is None:self.session_recovery=SessionStore(self.workspace)
            return self.session_recovery
    def _build_index(self):
        try:self.workspace.rescan()
        finally:self.indexing=False
    def dispatch_debugger(self,action,body):
        with self.debugger_lock:
            if action in {'describe','launch'}:
                suffix=pathlib.Path(body.get('path','')).suffix.lower()
                service=self.debugger if suffix=='.py' else self.multi_debugger
                if action=='launch':
                    for candidate in (self.debugger,self.multi_debugger):
                        with candidate.lock:
                            session=candidate.session
                            if session and (not session.done or session.state in {'HOLD','stopping'}):
                                return {'ok':False,'status':'REJECT','error':'closed_or_busy'}
            else:
                service=self.debugger_sessions.get(body.get('session_id'))
                if service is None:return {'ok':False,'status':'REJECT','error':'unknown_session'}
            result=service.dispatch(action,body)
            if action=='launch' and result.get('ok') and result.get('session_id'):
                # Only the current session per service remains addressable.
                self.debugger_sessions={sid:owner for sid,owner in self.debugger_sessions.items() if owner is not service}
                self.debugger_sessions[result['session_id']]=service
            if service is self.debugger:result.setdefault('backend','python')
            return result
    def server_close(self):
        try:
            if getattr(self,'debugger',None):self.debugger.close()
        finally:
            try:
                if getattr(self,'multi_debugger',None):self.multi_debugger.close()
            finally:super().server_close()

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15);super().setup()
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
        def unique(rows):
            d={}
            for k,v in rows:
                if k in d:raise ValueError("Duplicate JSON field")
                d[k]=v
            return d
        return json.loads(self.rfile.read(n),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("Non-finite JSON")))
    def project_snapshot(self, action, body):
        from project_search_snapshot import ProjectSearchSnapshot, VERSION

        snapshot = self.server.project_snapshot
        if action == "clear":
            self.server.project_snapshot = None
            return {"status": "OK", "snapshot_id": None, "node_id": "ide.search.snapshot.clear.v1"}
        if action == "build":
            snapshot = ProjectSearchSnapshot(self.server.workspace,
                                             trusted_workspace=body.get("trusted_workspace"))
            snapshot.rebuild()
            self.server.project_snapshot = snapshot
            result = {}
        elif action == "verify":
            result = (snapshot.verify(body["hit"], body["query"], snapshot_id=body["snapshot_id"])
                      if snapshot else {"status": "HOLD", "reason": "stale_snapshot"})
        else:
            if snapshot is None or body.get("snapshot_id") != snapshot.snapshot_id:
                raise ValueError("Current snapshot ID required")
            if action == "refresh":
                paths = body.get("changed_paths")
                if not paths:
                    raise ValueError("Explicit changed paths required")
                snapshot.refresh(paths)
                result = {}
            else:
                result = snapshot.search(body["query"])

        # The project-tools lock covers dispatch and the immutable state receipt.
        state = snapshot._state if snapshot else None
        now = time.monotonic()
        role = "query" if action == "search" else action
        return {
            "status": "OK", "version": VERSION, "freshness": "unknown",
            "live_complete": False, "candidate_snapshot": True, "node_id": "search.snapshot_query.v1" if action == "search" else f"ide.search.snapshot.{role}.v1",
            "snapshot_id": state.snapshot_id if state else None,
            "age_ms": int((now - state.published) * 1000) if state else None,
            "oldest_file_age_ms": int((now - min(
                (entry.validated for entry in state.files.values()), default=state.published
            )) * 1000) if state else None,
            "skipped": [{"path": path, "reason": reason}
                        for path, reason in sorted(state.skipped.items())] if state else [],
            **result,
        }

    def run(self,post):
        ticket=None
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
            self.guard(post,False);w=self.server.workspace
            if bootstrap:return self.respond(200,{"token":self.server.token,"workspace":str(self.server.root)})
            if path=="/api/fabric" and not post:
                if self.headers.get("X-NOL-Node") is not None:raise ValueError("Operation address mismatch")
                return self.respond(200,self.server.fabric.view())
            b=self.json_body() if post else None
            try:ticket=self.server.fabric.begin('POST' if post else 'GET',path,b,qs,self.headers.get('X-NOL-Node'),self.headers.get('X-NOL-Connection'))
            except ValueError as e:
                if str(e)=='Unknown API operation':return self.respond(404,{'error':'Unknown API'})
                raise
            if not post:
                if path=="/api/tree":result=w.tree(q("path"))
                elif path=="/api/file":result=w.read(q("path"))
                elif path=="/api/search":result={"results":[],"indexed":0,"indexing":True} if self.server.indexing else w.search(q("q"))
                elif path=="/api/language":result=w.language(q("path"))
                elif path=="/api/lsp":result=self.server.lsp.dispatch("status") if self.server.lsp else {"status":"HOLD" if not self.server.lsp_options else "OK","enabled":bool(self.server.lsp_options),"started":False}
                elif path=="/api/diagnostics":result=w.diagnostics(q("path"))
                elif path=="/api/terminal/poll":result=self.server.terminal.poll(q("id"),int(q("cursor","0")))
                elif path=="/api/terminal/capabilities":result=self.server.terminal.capabilities()
                elif path=="/api/session-state":result=self.server.session_store().load()
                else:return self.respond(404,{"error":"Unknown API"})
            else:
                if path=="/api/file":result=w.write(b["path"],b["text"],b["expected_sha256"])
                elif path=="/api/terminal/start":result=self.server.terminal.start(b["command"],b.get("shell"))
                elif path=="/api/terminal/cancel":result=self.server.terminal.cancel(b["id"])
                elif path=="/api/session-state":
                    if type(b)is not dict:raise ValueError("Invalid session action")
                    store=self.server.session_store()
                    if b.get("action")=="save" and set(b)=={"action","expected_revision","state"}:
                        result=store.save(b["state"],b["expected_revision"])
                    elif b.get("action")=="clear" and set(b)=={"action","expected_revision"}:
                        result=store.clear(b["expected_revision"])
                    else:raise ValueError("Invalid session action")
                elif path=="/api/lsp":
                    if not self.server.lsp_options:result={"status":"HOLD","reason":"Explicit LSP trust and pinned tools required at launch"}
                    else:
                        from lsp_client import MultiLanguageLSP
                        with self.server.lsp_lock:
                            if self.server.lsp is None:
                                self.server.lsp=MultiLanguageLSP(w,self.server.state_root,*self.server.lsp_options)
                            action=b.get("action");payload={k:v for k,v in b.items() if k!="action"}
                            result=self.server.lsp.dispatch(action,payload)
                elif path=="/api/language":
                    from languages import format_text, definition
                    w.read(b["path"]); txt=b["text"]
                    if type(txt) is not str or len(txt)>MAX:raise ValueError("Invalid text")
                    if b["action"]=="format":result=format_text(b["path"],txt)
                    elif b["action"]=="definition":result=definition(b["path"],txt,b["line"],b["column"])
                    else:raise ValueError("Unknown language action")
                elif path=="/api/git":result=w.git(b["action"],b.get("paths"),b.get("message"),b.get("branch"))
                elif path.startswith("/api/project-snapshot/"):
                    action = path.rsplit("/", 1)[-1]
                    if path != f"/api/project-snapshot/{action}" or action not in {"build", "search", "refresh", "verify", "clear"}:
                        return self.respond(404, {"error": "Unknown API"})
                    with self.server.project_tools_lock:
                        result = self.project_snapshot(action, b)
                elif path in {"/api/project/search","/api/project/preview","/api/project/apply","/api/project/undo","/api/project-tests/discover","/api/project-tests/run","/api/project-tests/poll","/api/project-tests/cancel"}:
                    with self.server.project_tools_lock:
                        if path.startswith("/api/project-tests/"):
                            from project_tests import ProjectTests
                            if self.server.project_tests is None:self.server.project_tests=ProjectTests(w,self.server.terminal)
                            result=self.server.project_tests.dispatch(path.rsplit("/",1)[-1],b)
                        else:
                            from project_search import ProjectSearch
                            if self.server.project_search is None:self.server.project_search=ProjectSearch(w)
                            result=self.server.project_search.dispatch(path.rsplit("/",1)[-1],b)
                elif path in {"/api/debugger/describe","/api/debugger/launch","/api/debugger/poll","/api/debugger/command"}:
                    action=path.rsplit("/",1)[-1]
                    if action=="launch" and not self.server.debugger_enabled:raise PermissionError("Debugger launch requires --allow-shell and explicit trusted-script approval")
                    result=self.server.dispatch_debugger(action,b)
                elif path in {"/api/extensions/list","/api/extensions/connect","/api/extensions/verify","/api/extensions/run","/api/extensions/disconnect"}:
                    from extensions import ExtensionService
                    with self.server.extension_lock:
                        if self.server.state_root.resolve().is_relative_to(self.server.root):raise PermissionError("Private state cannot be inside workspace")
                        if self.server.extension is None:self.server.extension=ExtensionService(self.server.state_root)
                        result=self.server.extension.dispatch(path.rsplit("/",1)[-1],b)
                elif path in {"/api/innovation/ai-capture","/api/innovation/ai-reuse","/api/innovation/design","/api/innovation/impact","/api/ai-capture","/api/ai-reuse"}:
                    from innovations import InnovationService
                    with self.server.innovation_lock:
                        if self.server.state_root.resolve().is_relative_to(self.server.root):raise PermissionError("Private state cannot be inside workspace")
                        if self.server.innovation is None:self.server.innovation=InnovationService(self.server.root,self.server.state_root)
                        result=self.server.innovation.dispatch(path.rsplit("/",1)[-1],b)
                else:return self.respond(404,{"error":"Unknown API"})
            code=409 if path=="/api/session-state" and result.get("status")=="conflict" else 200
            result=self.server.fabric.finish(ticket,result,code,b,qs);ticket=None
            self.respond(code,result)
        except PermissionError as e:
            if ticket is not None:self.server.fabric.fail(ticket,403)
            self.respond(403,{"error":str(e)})
        except (ValueError,KeyError,TypeError,OSError,RuntimeError) as e:
            if ticket is not None:self.server.fabric.fail(ticket,400)
            self.respond(400,{"error":str(e)[:200]})
        except ImportError:
            if ticket is not None:self.server.fabric.fail(ticket,503)
            self.respond(503,{"error":"Optional capability unavailable"})
    def do_GET(self):self.run(False)
    def do_POST(self):self.run(True)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("workspace_pos",nargs="?");ap.add_argument("--workspace");ap.add_argument("--port",type=int,default=0);ap.add_argument("--allow-shell",action="store_true");browser=ap.add_mutually_exclusive_group();browser.add_argument("--no-browser",action="store_true");browser.add_argument("--open-browser",action="store_true")
    ap.add_argument("--allow-lsp",action="store_true",help="Trust source-only local language server snapshot (no automatic package download)")
    ap.add_argument("--lsp-node");ap.add_argument("--lsp-pyright-tarball");ap.add_argument("--lsp-web-tools");ap.add_argument("--lsp-rust-analyzer");ap.add_argument("--lsp-rustfmt")
    a=ap.parse_args();target=a.workspace or a.workspace_pos
    tools=(a.lsp_pyright_tarball,a.lsp_web_tools,a.lsp_rust_analyzer,a.lsp_rustfmt)
    if (a.allow_lsp!=bool(any(tools))) or (not a.allow_lsp and a.lsp_node) or ((a.lsp_pyright_tarball or a.lsp_web_tools) and not a.lsp_node):ap.error("LSP requires explicit --allow-lsp and pinned provider tools; Node for Python/web providers")
    if not target or (a.workspace and a.workspace_pos):ap.error("Supply one workspace path")
    root=pathlib.Path(target).absolute()
    if not root.is_dir() or root.is_symlink():raise SystemExit("Workspace must be an existing directory")
    s=Server(root,a.port,a.allow_shell,(a.lsp_node,a.lsp_pyright_tarball,a.lsp_web_tools,a.lsp_rust_analyzer,a.lsp_rustfmt) if a.allow_lsp else None)
    launch={"url":s.origin,"workspace":str(s.root)}
    private_url=s.origin+"/#session="+s.token
    if a.no_browser:launch.update(launch_url=private_url,token=s.token)
    else:
        import webbrowser
        opened=webbrowser.open(private_url)
        launch["browser_opened"]=bool(opened)
        if not opened:launch["launch_url"]=private_url
    print(json.dumps(launch),flush=True)
    try:s.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        if s.lsp:s.lsp.close()
        s.debugger.close();s.terminal.close();s.server_close();s.state.cleanup()
if __name__=="__main__":main()
