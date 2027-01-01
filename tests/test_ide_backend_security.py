import json,os,pathlib,subprocess,sys,tempfile,time,unittest,urllib.request,urllib.error
import http.client,threading
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
_CATEGORIES=("PermissionError","ValueError","ModuleNotFoundError","ImportError","SyntaxError","FileNotFoundError","OSError","KeyError","TypeError")
def launch_diagnostic(p,line):
    """Sanitized: exit code and recognized exception category only; never raw output."""
    if p.poll() is None:p.terminate()
    try:_,err=p.communicate(timeout=10)
    except subprocess.TimeoutExpired:p.kill();_,err=p.communicate(timeout=10)
    cat=next((c for c in _CATEGORIES if c in (err or "")),"unrecognized")
    return f"IDE launch line {'blank' if not line.strip() else 'invalid'}; exit_code={p.returncode}; exception_category={cat}"
def read_launch(p):
    line=p.stdout.readline()
    try:return json.loads(line)
    except ValueError:raise AssertionError(launch_diagnostic(p,line)) from None
class NoReverseDNS(unittest.TestCase):
    def test_actual_loopback_bind_without_reverse_dns(self):
        sys.path.insert(0,str(ROOT/"src/ide"))
        from server import Server
        with tempfile.TemporaryDirectory(prefix="nol-loopback-bind-") as d:
            workspace=pathlib.Path(d).resolve(strict=True)
            with patch("socket.getfqdn",side_effect=AssertionError("Unexpected reverse lookup")) as lookup:
                start=time.perf_counter();server=Server(workspace,0,False);elapsed=(time.perf_counter()-start)*1000
                lookup.assert_not_called()
            host,port=server.server_address[:2]
            self.assertEqual(host,"127.0.0.1");self.assertGreater(port,0)
            self.assertEqual(server.server_name,host);self.assertEqual(server.server_port,port)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                connection=http.client.HTTPConnection(host,port,timeout=5)
                try:
                    connection.request("GET","/api/session",headers={"X-NOL-Session":server.token,"Origin":server.origin})
                    response=connection.getresponse();self.assertEqual(response.status,200);self.assertIn("workspace",json.loads(response.read()))
                finally:connection.close()
                print(json.dumps({"loopback_bind_ms":round(elapsed,3),"reverse_dns_calls":lookup.call_count,"authenticated_HTTP":200}))
            finally:server.shutdown();worker.join(5);server.server_close();server.state.cleanup()
class HTTPProof(unittest.TestCase):
    def test_real_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=pathlib.Path(tmp).resolve();(w/"a.py").write_text("print(1)\n",encoding="utf8")
            def git(*a):return subprocess.run(["git",*a],cwd=w,check=True,capture_output=True,text=True)
            git("init");git("config","user.name","Synthetic");git("config","user.email","synthetic@example.test");git("add","a.py");git("commit","-m","initial")
            p=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide",str(w),"--port","0","--allow-shell","--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf8")
            try:
                launch=read_launch(p);url=launch["url"].rstrip("/")
                def call(path,body=None,token=None,origin=True):
                    headers={}
                    if token:headers["X-NOL-Session"]=token
                    if body is not None: headers["Content-Type"]="application/json"
                    if origin:headers["Origin"]=url
                    r=urllib.request.Request(url+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
                    try:
                        with urllib.request.urlopen(r,timeout=15) as x:return x.status,json.loads(x.read())
                    except urllib.error.HTTPError as x:return x.code,json.loads(x.read())
                self.assertEqual(call("/api/session")[0],403)
                token=launch["token"];code,s=call("/api/session",token=token);self.assertEqual(code,200)
                self.assertGreaterEqual(call("/api/tree")[0],400)
                self.assertEqual(call("/api/tree",token=token)[0],200)
                c,f=call("/api/file?path=a.py",token=token);self.assertEqual(c,200)
                body={"path":"a.py","text":"print(2)\n","expected_sha256":f["sha256"]}
                self.assertGreaterEqual(call("/api/file",body,token,False)[0],400)
                self.assertEqual(call("/api/file",body,token)[0],200)
                self.assertGreaterEqual(call("/api/file",body,token)[0],400)
                self.assertGreaterEqual(call("/api/file?path=../x",token=token)[0],400)
                self.assertGreaterEqual(call("/api/file?path=GIT~1/config",token=token)[0],400)
                self.assertEqual((w/"a.py").read_text(),"print(2)\n")
                self.assertEqual(call("/api/search?q=a.py",token=token)[0],200)
                def g(action,**kw):
                    c,x=call("/api/git",dict(action=action,**kw),token);self.assertEqual(c,200,x);self.assertEqual(x["exit_code"],0,x);return x
                self.assertIn("+print(2)",g("diff",paths=["a.py"])["output"])
                g("stage",paths=["a.py"]);self.assertIn("+print(2)",g("staged_diff",paths=["a.py"])["output"])
                g("unstage",paths=["a.py"]);g("stage",paths=["a.py"]);self.assertGreaterEqual(call("/api/git",{"action":"commit","message":"no selected paths"},token)[0],400)
                (w/"b.py").write_text("pass",encoding="utf8");g("stage",paths=["b.py"])
                self.assertGreaterEqual(call("/api/git",{"action":"commit","message":"wrong staged set","paths":["a.py"]},token)[0],400)
                g("unstage",paths=["b.py"]);g("commit",message="synthetic edit",paths=["a.py"])
                self.assertEqual(git("show","HEAD:a.py").stdout.strip(),"print(2)")
                g("branch",branch="synthetic-branch");g("switch",branch="synthetic-branch")
                self.assertEqual(git("branch","--show-current").stdout.strip(),"synthetic-branch")
                (w/"bad.py").write_text("def invalid(:\n",encoding="utf8")
                c,d=call("/api/diagnostics?path=bad.py",token=token);self.assertEqual(c,200);self.assertEqual(d["diagnostics"][0]["line"],1)
                cmd=f'"{sys.executable}" bad.py'
                c,t=call("/api/terminal/start",{"command":cmd},token);self.assertEqual(c,200,t)
                cursor=0;output=""
                for i in range(100):
                    c,r=call("/api/terminal/poll?id="+t["id"]+"&cursor="+str(cursor),token=token);self.assertEqual(c,200,r);output+=r["output"];cursor=r["cursor"]
                    if r["done"]:break
                    time.sleep(.05)
                self.assertTrue(r["done"]);self.assertNotEqual(r["exit_code"],0);self.assertIn("SyntaxError",output);self.assertEqual(r["diagnostics"][0]["path"],"bad.py")
                c,cap=call("/api/terminal/capabilities",token=token);self.assertEqual(c,200);self.assertIn(cap["default"],cap["shells"])
                self.assertGreaterEqual(call("/api/terminal/start",{"command":"echo unsafe","shell":"unavailable"},token)[0],400)
                c,job=call("/api/terminal/start",{"command":f'"{sys.executable}" -c "import time;time.sleep(20)"'},token);self.assertEqual(c,200,job)
                c,cancel=call("/api/terminal/cancel",{"id":job["id"]},token);self.assertEqual(c,200,cancel)
                for i in range(100):
                    c,r=call("/api/terminal/poll?id="+job["id"]+"&cursor=0",token=token)
                    if r["done"]:break
                    time.sleep(.05)
                self.assertTrue(r["done"],r)
                git("config","filter.untrusted.clean","synthetic-fake-command")
                self.assertEqual(call("/api/git",{"action":"diff","paths":["a.py"]},token)[0],403)
                git("config","--unset","filter.untrusted.clean")
                (w/"new.py").write_text("pass",encoding="utf8");self.assertTrue(any(x["path"]=="new.py" for x in call("/api/search?q=new.py",token=token)[1]["results"]))
            finally:
                p.terminate();p.wait(timeout=10);p.stdout.close();p.stderr.close()
class WorkspaceSymlinkFixture(unittest.TestCase):
    def test_symlink_ancestor_rejected_resolved_owned_temp_accepted(self):
        sys.path.insert(0,str(ROOT))
        try:from src.ide.workspace import Workspace
        finally:sys.path.remove(str(ROOT))
        with tempfile.TemporaryDirectory() as tmp:
            base=pathlib.Path(tmp).resolve();real=base/"real";(real/"sub").mkdir(parents=True)
            link=base/"link"
            try:link.symlink_to(real,target_is_directory=True)
            except (OSError,NotImplementedError):self.skipTest("symlink privilege unavailable")
            with self.assertRaises(PermissionError):Workspace(link/"sub")
            Workspace(real/"sub")
if __name__=="__main__":unittest.main()
