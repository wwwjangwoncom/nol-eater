"""Prospective HTTP acceptance. Missing fabric is a failure, never a skip."""
import ast
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

IDE = Path(__file__).resolve().parents[1] / "src/ide"
sys.path.insert(0, str(IDE))
from server import Server

MARK = "privateCanary76321"
FILE = "private76321.txt"
SCRIPT = "probe76321.py"
TEST = "test_probe76321.py"
SOURCE = "print('execution76321')\n"
GET = "tree file search language lsp diagnostics terminal/poll terminal/capabilities session-state"
POST = "file terminal/start terminal/cancel"
GROUPS = {
    "project-snapshot": "build search refresh verify clear",
    "project": "search preview apply undo",
    "project-tests": "discover run poll cancel",
    "debugger": "describe launch poll",
    "extensions": "list connect verify run disconnect",
    "innovation": "ai-capture ai-reuse design impact",
}
ACTIONS = {
    "git": "status stage unstage diff staged_diff commit switch branch branch-create",
    "debugger/command": "continue step_in step_over stop",
    "session-state": "save clear",
    "language": "format definition",
    "lsp": "status definition references completion diagnostics rename_preview refresh format_preview",
}
READ = "GET file"
WRITE = "POST file"


def inventory():
    ops = {"GET " + p for p in GET.split()} | {"POST " + p for p in POST.split()}
    ops.update(f"POST {p}/{a}" for p, group in GROUPS.items() for a in group.split())
    ops.update(f"POST {p} {a}" for p, group in ACTIONS.items() for a in group.split())
    return ops | {"POST ai-capture", "POST ai-reuse"}


def syntax(name):
    return list(ast.walk(ast.parse((IDE / name).read_text(encoding="utf-8-sig"))))


def test_source_inventory():
    nodes = syntax("server.py")
    routes = {n.value[5:] for n in nodes if isinstance(n, ast.Constant)
              and isinstance(n.value, str) and n.value.startswith("/api/") and not n.value.endswith("/")}
    snapshots = next(ast.literal_eval(n.comparators[0]) for n in nodes if isinstance(n, ast.Compare)
                     and isinstance(n.left, ast.Name) and n.left.id == "action"
                     and isinstance(n.ops[0], ast.NotIn) and isinstance(n.comparators[0], ast.Set))
    routes.update("project-snapshot/" + a for a in snapshots)
    assert routes - {"session", "fabric"} == {op.split()[1] for op in inventory()}
    commands = next(n.value for n in syntax("workspace.py") if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "commands" for t in n.targets))
    assert {k.value for k in commands.keys} == {a.removesuffix("-create") for a in ACTIONS["git"].split()}
    for route, module in (("language", nodes), ("session-state", nodes), ("lsp", syntax("lsp_client.py"))):
        assert set(ACTIONS[route].split()) <= {n.value for n in module if isinstance(n, ast.Constant)}


class Acceptance(unittest.TestCase):
    _observed_roles=set()
    _registered_roles=set()
    @classmethod
    def tearDownClass(cls):
        print(json.dumps({"registered_roles":len(cls._registered_roles),"actual_observed_roles":len(cls._observed_roles),"unexercised_in_this_http_suite":sorted(cls._registered_roles-cls._observed_roles)}))
        if os.getenv("NOL_REQUIRE_ACTUAL_FABRIC_TOOLS")=="1":
            if cls._observed_roles!=cls._registered_roles:raise AssertionError("incomplete observed fabric role inventory")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(tempfile.gettempdir()).resolve(strict=True))
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.file = self.root / FILE
        self.file.write_bytes(MARK.encode())
        shell = self._testMethodName in {"test_processes", "test_debugger"}
        self.rustfmt=None
        if self._testMethodName=="test_actual_rustfmt_preview_or_explicit_hold" and shutil.which("rustup"):
            probe=subprocess.run(["rustup","which","rustfmt"],capture_output=True,text=True,timeout=10)
            if probe.returncode==0 and Path(probe.stdout.strip()).is_file():self.rustfmt=probe.stdout.strip()
        self.pyright=None
        if self._testMethodName=="test_actual_lsp_provider_roles":
            tar=Path(os.getenv("NOL_LSP_PYRIGHT_TARBALL",str(Path.home()/"nol-lsp-tools-pyright-1.1.414"/"pyright-1.1.414.tgz")))
            node=shutil.which("node")
            if node and tar.is_file():self.pyright=(node,str(tar.resolve(strict=True)))
        if os.getenv("NOL_REQUIRE_ACTUAL_FABRIC_TOOLS")=="1":
            if self._testMethodName=="test_actual_rustfmt_preview_or_explicit_hold":self.assertIsNotNone(self.rustfmt,"actual pinned Rustfmt required")
            if self._testMethodName=="test_actual_lsp_provider_roles":self.assertIsNotNone(self.pyright,"actual pinned Pyright required")
        options=(None,None,None,None,self.rustfmt) if self.rustfmt else ((self.pyright[0],self.pyright[1],None,None,None) if self.pyright else None)
        s = self.server = Server(self.root, 0, allow_shell=shell,lsp_options=options)
        s.terminal.timeout_s = 12
        self.addCleanup(s.state.cleanup)
        self.addCleanup(s.server_close)
        self.addCleanup(s.terminal.close)
        self.addCleanup(lambda: s.lsp.close() if s.lsp else None)
        thread = threading.Thread(target=s.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(s.shutdown)
        self.wait(lambda: not s.indexing)
        self.private = [s.token, str(self.root), self.root.name, MARK, FILE, SCRIPT, TEST,
                        "execution76321", "replacement76321", "broken76321.nol", "commit76321"]

    def wait(self, check):
        end = time.monotonic() + 25
        while time.monotonic() < end:
            if result := check():
                return result
            time.sleep(.1)
        self.fail("bounded operation timed out")

    def http(self, route, body=None, *, node=None, connection=None, auth=True, foreign=False, codes=(200,)):
        s = self.server
        headers = {"Origin": "http://localhost" if foreign else s.origin, "Content-Type": "application/json"}
        if auth:
            headers["X-NOL-Session"] = s.token
        if node:
            headers["X-NOL-Node"] = node
        if connection:
            headers["X-NOL-Connection"] = connection
        conn = http.client.HTTPConnection(*s.server_address, timeout=25)
        try:
            conn.request("GET" if body is None else "POST", "/api/" + route,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            self.assertIn(response.status, codes, "unexpected HTTP status %d" % response.status)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return json.loads(response.read())
        finally:
            conn.close()

    def graph(self):
        data = self.http("fabric")
        serialized = json.dumps(data, ensure_ascii=False).replace("\\\\", "\\")
        self.assertFalse(any(secret in serialized for secret in self.private), "private graph leak")
        registry = {}
        self.assertEqual(data["nodes"], data["manifest"])
        for row in data["nodes"]:
            key = " ".join(filter(None, (row["method"], row["route"].removeprefix("/api/"), row.get("variant"))))
            self.assertNotIn(key, registry)
            self.assertTrue(bool(re.fullmatch(r"[\w.-]+@1\.0\.0#[0-9a-f]{64}", row["address"])))
            self.assertEqual(row["address"].split("@")[0],row["node_id"])
            contract={k:v for k,v in row.items() if k!="address"}
            digest=hashlib.sha256(json.dumps(contract,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")).hexdigest()
            self.assertEqual(row["address"],row["node_id"]+"@1.0.0#"+digest)
            for file,pin in row["sources"].items():
                self.assertEqual(hashlib.sha256((IDE/file).read_bytes()).hexdigest(),pin)
            self.assertIsInstance(row["inputs"],dict);self.assertIn("http_status",row["outputs"])
            registry[key] = (row["address"], row["effect"])
        # Aliases deliberately share canonical operation nodes, not duplicate nodes.
        for alias in ("ai-capture", "ai-reuse"):
            registry["POST " + alias]=registry["POST innovation/"+alias]
        self.assertEqual(set(registry),inventory())
        edges=data["edges"]
        type(self)._registered_roles.update(n["node_id"] for n in data["nodes"])
        type(self)._observed_roles.update(e["node_id"] for e in edges)
        self.assertEqual(data["counts"]["registered"],len(data["nodes"]))
        self.assertEqual(data["counts"]["retained"],len(edges));self.assertEqual(data["counts"]["edges"],len(edges))
        self.assertEqual(data["counts"]["invoked"],data["counts"]["retained"]+data["counts"]["evicted"])
        self.assertEqual(len({e["sequence"] for e in edges}),len(edges))
        for e in edges:
            self.assertEqual(e["relation"],"invoked") # observed operation, not inferred dataflow
            self.assertEqual(e["session"],data["session"])
            self.assertIn((e["address"],e["effect"]),registry.values())
            self.assertRegex(e["input_commitment"],r"^[0-9a-f]{64}$")
            if e["output_commitment"] is not None:self.assertRegex(e["output_commitment"],r"^[0-9a-f]{64}$")
        return registry, edges, edges

    def witnessed(self, *ops):
        registry, events, _ = self.graph()
        for op in ops:
            self.assertTrue(any(e["address"] == registry[op][0] for e in events), "missing invocation edge for " + op)
        return registry, events

    def test_actual_rustfmt_preview_or_explicit_hold(self):
        p=self.root/"format_probe76321.rs";source="fn main(){let a=1;}\n"
        p.write_bytes(source.encode());self.private.extend([p.name,source])
        reg,_,_=self.graph();address=reg["POST lsp format_preview"][0]
        r=self.http("lsp",dict(action="format_preview",path=p.name,text=source),node=address)
        if self.rustfmt:
            self.assertEqual(r["status"],"OK")
            self.assertTrue(r["preview_only"])
            self.assertNotEqual(r["text"],source)
            self.assertEqual(p.read_bytes(),source.encode())
            print(json.dumps({"actual_rustfmt_preview":"PASS","file_mutated":False}))
        else:
            self.assertEqual(r["status"],"HOLD")
            print(json.dumps({"actual_rustfmt_preview":"HOLD_EXTERNAL","reason":"explicit installed rustfmt unavailable"}))
        self.witnessed("POST lsp format_preview")

    def test_static_source_inventory(self):
        test_source_inventory()
        from node_fabric import NodeFabric
        first=self.http("fabric");second=NodeFabric(IDE).view()
        self.assertEqual(first["nodes"],second["nodes"])
        self.assertNotEqual(first["session"],second["session"])
        self.assertEqual(second["edges"],[])

    def test_source_pin_drift_rejects_before_dispatch(self):
        from node_fabric import NodeFabric
        import shutil
        with tempfile.TemporaryDirectory(prefix="nol-fabric-source-copy-") as td:
            copy_root=Path(td).resolve(strict=True)
            for file in IDE.glob("*.py"):
                shutil.copyfile(file,copy_root/file.name)
            f=NodeFabric(copy_root);row=next(n for n in f.view()["nodes"] if n["node_id"]=="ide.post.file.v1")
            body={"path":FILE,"text":MARK,"expected_sha256":"0"*64}
            ticket=f.begin("POST","/api/file",body,{},row["address"])
            # No fake operation success: abandon the unused test ticket. Only
            # actual HTTP operations elsewhere are asserted as invocation edges.
            del ticket
            target=copy_root/"workspace.py";target.write_bytes(target.read_bytes()+b" ")
            with self.assertRaises(ValueError):f.begin("POST","/api/file",body,{},row["address"])
            self.assertEqual(f.view()["edges"],[])

    def test_registry_and_reads(self):
        reg, before, _ = self.graph()
        roles = [READ, WRITE, "GET terminal/poll", "POST terminal/start"]
        self.assertEqual(len({reg[k][1] for k in roles}), 4)
        canonical = {k for k in reg if not k.startswith("POST ai-")}
        self.assertEqual(len({reg[k][0].split("@")[0] for k in canonical}), len(canonical))
        for alias in ("ai-capture", "ai-reuse"):
            self.assertTrue(reg["POST " + alias] == reg["POST innovation/" + alias])
        route = "file?path=" + FILE
        for header in (None, reg[READ][0]):
            result = self.http(route, node=header)
            self.assertTrue(result["text"] == MARK)
        after, events = self.witnessed(READ)
        self.assertTrue(after == reg)
        old = {e["sequence"] for e in before}
        reads = [e for e in events if e["address"] == reg[READ][0] and e["sequence"] not in old]
        self.assertEqual(len(reads), 2)
        self.assertEqual(reads[0]["input_commitment"],reads[1]["input_commitment"])
        digest = reads[0]["output_commitment"]
        self.assertTrue(bool(re.fullmatch("[0-9a-f]{64}", digest)) and reads[1]["output_commitment"] == digest)
        body = dict(path=FILE, text="replacement76321", expected_sha256=result["sha256"])
        for header in (reg[READ][0], "unknown@1.0.0#" + "0"*64, reg[WRITE][0].split("#")[0] + "#" + "0"*64):
            self.http("file", body, node=header, codes=(400, 403, 409))
            self.assertTrue(self.file.read_bytes() == MARK.encode())
        after_reject=self.graph()[1];self.assertEqual(len(after_reject),len(events))
        self.http("file",{**body,"text":123},codes=(400,403));self.assertEqual(self.file.read_bytes(),MARK.encode())
        self.assertEqual(len(self.graph()[1]),len(after_reject),"typed invalid request must reject before invocation")
        self.http("file?path="+FILE+"&path=other.txt",codes=(400,403))
        self.assertEqual(len(self.graph()[1]),len(after_reject),"ambiguous query must reject before invocation")
        self.http("file", body, node=reg[WRITE][0])
        self.assertTrue(self.file.read_bytes() == body["text"].encode())
        self.http(route)
        stable, events = self.witnessed(READ, WRITE)
        self.assertTrue(stable == reg)
        self.assertTrue(any(e["address"] == reg[READ][0] and e["output_commitment"] != digest for e in events))

    def test_guard(self):
        for route in ("fabric", "file?path=" + FILE):
            self.http(route, auth=False, codes=(401, 403))
            self.http(route, foreign=True, codes=(403,))
        self.http("file?path=..%2Foutside", codes=(400, 403))
        body = dict(path=FILE, text="", expected_sha256=hashlib.sha256(MARK.encode()).hexdigest())
        self.http("file", body, foreign=True, codes=(403,))
        self.http("file", body, auth=False, codes=(401, 403))
        self.assertTrue(self.file.read_bytes() == MARK.encode())
        self.http("unknown", {}, codes=(400, 404))
        for route in ACTIONS:
            self.http(route, {"action": "unknown"}, codes=(400, 404))

    def test_project(self):
        snap = self.http("project-snapshot/build", dict(trusted_workspace=True))
        query = dict(query=MARK, snapshot_id=snap["snapshot_id"])
        hits = self.http("project-snapshot/search", query)["matches"]
        self.assertTrue(len(hits) == 1 and hits[0]["path"] == FILE)
        self.assertEqual(self.http("project-snapshot/verify", dict(query, hit=hits[0]))["status"], "OK")
        found = self.http("project/search", dict(query=MARK))
        self.assertTrue(found["complete"] and len(found["matches"]) == 1)
        preview = self.http("project/preview", dict(query=MARK, replacement="replacement76321"))
        plan = dict(approved=True, plan_sha256=preview["plan_sha256"])
        self.assertTrue(self.file.read_bytes() == MARK.encode())
        for operation, content in (("apply", "replacement76321"), ("undo", MARK)):
            self.assertEqual(self.http("project/" + operation, plan)["status"], "OK")
            self.assertTrue(self.file.read_bytes() == content.encode())
        refreshed=self.http("project-snapshot/refresh",dict(snapshot_id=snap["snapshot_id"],changed_paths=[FILE]))
        self.assertEqual(refreshed["status"],"OK")
        self.witnessed("POST project-snapshot/refresh",*("POST " + p for p in ("project-snapshot/build", "project-snapshot/search",
                       "project-snapshot/verify", "project/search", "project/preview", "project/apply", "project/undo")))

    def test_connected_snapshot_actual_edges_and_revocation(self):
        from urllib.parse import urlencode
        def candidate():
            snap=self.http("project-snapshot/build",dict(trusted_workspace=True))
            result=self.http("project-snapshot/search",dict(snapshot_id=snap["snapshot_id"],query=MARK))
            self.assertEqual(len(result["matches"]),1)
            token=result["fabric_connections"][0];self.private.append(token)
            return dict(snapshot_id=snap["snapshot_id"],query=MARK,hit=result["matches"][0]),token
        body,token=candidate();hit=body["hit"]
        self.http("project-snapshot/verify",{**body,"hit":{**hit,"column":hit["column"]+1}},connection=token,codes=(400,))
        verified=self.http("project-snapshot/verify",body,connection=token)
        self.assertEqual(verified["status"],"OK")
        self.http("project-snapshot/verify",body,connection=token,codes=(400,))
        cap=verified["fabric_open_connection"];self.private.append(cap)
        q=lambda h:"file?"+urlencode({k:h[k] for k in ("path","line","column")})
        self.http(q({**hit,"column":hit["column"]+1}),connection=cap,codes=(400,))
        result=self.http(q(hit),connection=cap);self.assertEqual(result["sha256"],verified["sha256"])
        self.assertEqual(result["text"],MARK)
        self.http(q(hit),connection=cap,codes=(400,))
        graph=self.http("fabric");edges=graph["connections"];plan=graph["flow_plans"][0]
        self.assertEqual([e["type"] for e in edges],["snapshot_hit.v1","verified_source_position.v1"])
        plan_body={k:v for k,v in plan.items() if k!="address"}
        self.assertEqual(plan["address"],hashlib.sha256(json.dumps(plan_body,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest())
        actual={e["sequence"]:e["address"] for e in graph["edges"]}
        for i,edge in enumerate(edges):
            self.assertEqual(edge["relation"],"connected");self.assertEqual(edge["status"],"VERIFIED")
            self.assertEqual((edge["from_address"],edge["to_address"]),(plan["nodes"][i],plan["nodes"][i+1]))
            self.assertEqual(edge["from_address"],actual[edge["from_sequence"]]);self.assertEqual(edge["to_address"],actual[edge["to_sequence"]])
            self.assertRegex(edge["binding_commitment"],r"^[0-9a-f]{64}$")
        # Actually changed file after exact verification cannot be opened via cap.
        body,token=candidate();verified=self.http("project-snapshot/verify",body,connection=token)
        cap=verified["fabric_open_connection"];self.private.append(cap)
        self.file.write_text(MARK+" changed",encoding="utf8")
        self.http(q(body["hit"]),connection=cap,codes=(400,));self.assertEqual(len(self.http("fabric")["connections"]),3)
        # Active search clear invalidates unused connection capability.
        body,token=candidate();self.http("project-snapshot/clear",{})
        self.http("project-snapshot/verify",body,connection=token,codes=(400,))
        self.assertEqual(len(self.http("fabric")["connections"]),3)
        self.graph() # privacy scan includes both one-use capability tokens
        print(json.dumps({"actual_verified_connections":3,"successful_flow_paths":1,"flow_sha256":plan["address"],"failed_or_consumed_replays_rejected":True}))

    def test_processes(self):
        (self.root / SCRIPT).write_bytes(SOURCE.encode())
        (self.root / TEST).write_bytes(b"import unittest\nclass Probe(unittest.TestCase):\n def test_ok(self): pass\n")
        args = [sys.executable, "-I", "-B", SCRIPT]
        command = subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)
        self.private.extend([command, sys.executable])
        self.assertTrue(self.http("terminal/capabilities")["enabled"])
        job = self.http("terminal/start", dict(command=command))
        def finished(route, body=None):
            r = self.http(route, body)
            return r if r["done"] else None
        result = self.wait(lambda: finished("terminal/poll?id=" + job["id"]))
        self.assertTrue(result["exit_code"] == 0 and result["output"].strip() == "execution76321")
        tests = self.http("project-tests/discover", {})["tests"]
        self.assertTrue(any(t["path"] == TEST and t["name"] == "Probe.test_ok" for t in tests))
        run = self.http("project-tests/run", dict(path=TEST, approved=True))
        done = self.wait(lambda: finished("project-tests/poll", dict(id=run["id"], cursor=0)))
        self.assertEqual(done["status"], "PASS")
        # Actual cancellation of only this test-owned harmless subprocess/run.
        (self.root/SCRIPT).write_bytes(b"import time\ntime.sleep(10)\n")
        job=self.http("terminal/start",dict(command=command));self.http("terminal/cancel",dict(id=job["id"]))
        stopped=self.wait(lambda:finished("terminal/poll?id="+job["id"]));self.assertNotEqual(stopped["exit_code"],0)
        (self.root/TEST).write_bytes(b"import unittest,time\nclass Probe(unittest.TestCase):\n def test_wait(self): time.sleep(10)\n")
        run=self.http("project-tests/run",dict(path=TEST,approved=True));self.http("project-tests/cancel",dict(id=run["id"]))
        cancelled=self.wait(lambda:finished("project-tests/poll",dict(id=run["id"],cursor=0)))
        self.assertEqual(cancelled["status"],"CANCELLED")
        self.witnessed("POST terminal/start", "GET terminal/poll", "POST project-tests/discover",
                       "POST project-tests/run", "POST project-tests/poll","POST terminal/cancel","POST project-tests/cancel")

    def test_git(self):
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for args in (("init", "--template="), ("config", "user.name", "Fixture"),
                     ("config", "user.email", "fixture@example.invalid")):
            self.assertEqual(subprocess.run(["git", *args], cwd=self.root, env=env,
                                            capture_output=True, timeout=10).returncode, 0)
        def git(action, **extra):
            r = self.http("git", dict(action=action, **extra))
            self.assertEqual(r["exit_code"], 0)
            return r["output"]
        self.assertTrue(FILE in git("status", paths=[FILE]))
        git("stage", paths=[FILE])
        self.assertTrue(MARK in git("staged_diff", paths=[FILE]))
        git("commit", paths=[FILE], message="commit76321")
        self.assertFalse(git("status", paths=[FILE]))
        self.file.write_bytes(b"replacement76321")
        self.assertTrue(MARK in git("diff", paths=[FILE]))
        git("stage",paths=[FILE]);git("unstage",paths=[FILE]);self.assertTrue(FILE in git("status",paths=[FILE]))
        self.file.write_bytes(MARK.encode())
        git("branch", branch="probe76321")
        self.assertTrue("probe76321" in git("branch"));git("switch",branch="probe76321")
        self.assertTrue("probe76321" in git("branch"))
        self.witnessed(*("POST git " + a for a in "status stage staged_diff commit diff branch-create branch switch unstage".split()))

    def test_extension(self):
        listed=self.http("extensions/list",{});self.assertEqual(listed["status"],"OK");self.assertGreaterEqual(len(listed["extensions"]),2)
        base = dict(extension_id="ext.sha_only", pin="471b705f391b92be249525c5d1121db2b28f64c5dfe68465fbbdba862d4d24f3")
        consent = dict(base, approved=True, grants=["local.text_sha256.v1"])
        for action, body in (("connect", consent), ("verify", base), ("run", dict(consent, input_text=MARK)),
                             ("disconnect", dict(base, approved=True))):
            r = self.http("extensions/" + action, body)
            self.assertEqual(r["status"], "OK")
            if action == "run":
                self.assertTrue(hashlib.sha256(MARK.encode()).hexdigest() in r["output"])
                self.assertEqual((r["external_network_calls"], r["extra_llm_calls"]), (0, 0))
        self.witnessed(*("POST extensions/" + a for a in ("list", "connect", "verify", "run", "disconnect")))

    def test_debugger(self):
        (self.root / SCRIPT).write_bytes(SOURCE.encode())
        desc = self.http("debugger/describe", dict(path=SCRIPT))
        self.assertTrue(desc["ok"])
        launch = dict(path=SCRIPT, source_sha256=desc["source_sha256"], breakpoints=[1], approved=False)
        self.assertEqual(self.http("debugger/launch", launch)["status"], "HOLD")
        sid = self.http("debugger/launch", dict(launch, approved=True))["session_id"]
        self.wait(lambda: self.http("debugger/poll", dict(session_id=sid))["status"] == "paused")
        self.http("debugger/command",dict(session_id=sid,command="continue"))
        self.wait(lambda: self.http("debugger/poll", dict(session_id=sid))["status"] == "finished")
        sample="def add(a):\n    intermediate = a + 1\n    return intermediate\n\nx = 3\ny = add(x)\nz = y * 2\nassert z == 8\n"
        (self.root/SCRIPT).write_bytes(sample.encode())
        desc=self.http("debugger/describe",dict(path=SCRIPT));start=self.http("debugger/launch",dict(path=SCRIPT,source_sha256=desc["source_sha256"],approved=True,breakpoints=[6]));sid=start["session_id"]
        def paused():return self.wait(lambda:self.http("debugger/poll",dict(session_id=sid))["status"]=="paused")
        paused();self.http("debugger/command",dict(session_id=sid,command="step_in"));paused()
        self.http("debugger/command",dict(session_id=sid,command="step_over"));paused()
        self.http("debugger/command",dict(session_id=sid,command="stop"));self.wait(lambda:self.http("debugger/poll",dict(session_id=sid))["status"]=="stopped")
        self.witnessed("POST debugger/describe", "POST debugger/launch", "POST debugger/poll", "POST debugger/command continue","POST debugger/command step_in","POST debugger/command step_over","POST debugger/command stop")

    def test_language_and_denials(self):
        (self.root / "broken76321.nol").write_bytes(MARK.encode())
        self.http("debugger/launch",dict(path="broken76321.nol",source_sha256="0"*64,approved=True,breakpoints=[]),codes=(403,))
        for route in ("ai-capture", "innovation/ai-capture"):
            denied = self.http(route, dict(task_id="mail-triage", approved=False, overage_disabled_confirmed=False))
            self.assertIn(denied["status"], ("HOLD", "REJECT"))
            self.assertEqual(denied["runtime_llm_calls"], 0)
        reuse=self.http("innovation/ai-reuse",dict(capture_id="0"*64));self.assertIn(reuse["status"],("HOLD","REJECT"));self.assertEqual(reuse["runtime_llm_calls"],0)
        self.assertEqual(self.http("lsp")["status"], "HOLD")
        self.assertEqual(self.http("lsp", dict(action="definition",path="broken76321.nol",line=1,column=1))["status"], "HOLD")
        self.http("language?path=broken76321.nol")
        diag = self.http("diagnostics?path=broken76321.nol")
        self.assertTrue(diag["status"] == "ERROR" and diag["diagnostics"])
        _, events=self.witnessed("GET language", "GET diagnostics", "GET lsp", "POST lsp definition", "POST ai-capture","POST innovation/ai-reuse")
        self.assertEqual(len({e["address"] for e in events if e["node_id"]=="ide.post.innovation.ai-capture.v1"}),1)

    def test_tree_search_session_and_local_language(self):
        tree=self.http("tree");self.assertTrue(any(x["name"]==FILE for x in tree["entries"]))
        r=self.http("search?q=private76321");self.assertTrue(any(x["path"]==FILE for x in r["results"]))
        session=self.http("session-state");self.assertEqual(session["status"],"missing")
        state={"schema":"nol.ide-session.v1","tabs":[{"path":FILE,"original_sha256":hashlib.sha256(MARK.encode()).hexdigest(),"selection":[{"anchor":0,"head":0}],"scrollTop":0,"scrollLeft":0}],"active":FILE,"layout":{"sidebar":"medium","terminal":"small","explorer":True,"git":False,"terminalOpen":False,"innovations":False,"theme":"dark","autosave":False}}
        saved=self.http("session-state",dict(action="save",expected_revision=session["revision"],state=state));self.assertEqual(saved["status"],"saved")
        loaded=self.http("session-state");self.assertEqual(loaded["revision"],saved["revision"])
        cleared=self.http("session-state",dict(action="clear",expected_revision=saved["revision"]));self.assertEqual(cleared["status"],"cleared")
        source=(IDE.parents[1]/"examples/nol-ref/selfhost.nol").read_text(encoding="utf8")
        name="format76321.nol";self.private.append(name);(self.root/name).write_bytes(source.encode())
        formatted=self.http("language",dict(action="format",path=name,text=source));self.assertEqual(formatted["status"],"OK")
        py="def add(v):\n    return v + 1\nresult = add(2)\n";name="def76321.py";self.private.append(name);(self.root/name).write_bytes(py.encode())
        definition=self.http("language",dict(action="definition",path=name,text=py,line=3,column=11));self.assertEqual(definition["status"],"OK");self.assertTrue(definition["definitions"])
        self.witnessed("GET tree","GET search","GET session-state","POST session-state save","POST session-state clear","POST language format","POST language definition")

    def test_actual_lsp_provider_roles(self):
        a='def greet(name: str) -> str:\n    return "Hi " + name\n';b='from a import greet\nvalue = greet(42)\n'
        (self.root/"a.py").write_bytes(a.encode());(self.root/"b.py").write_bytes(b.encode())
        self.http("lsp",dict(action="status"))
        payload=dict(path="b.py",text=b,line=2,column=10)
        calls={}
        for action,extra in (("definition",{}),("references",{}),("diagnostics",{}),("rename_preview",{"new_name":"welcome"}),("completion",{"line":3,"column":4,"text":b+"gre"})):
            args={**payload,**extra};calls[action]=self.http("lsp",dict(action=action,**args))
        if self.pyright:
            self.assertTrue(all(r["status"]=="OK" for r in calls.values()))
            self.assertTrue(any(x["path"]=="a.py" for x in calls["definition"]["locations"]))
            self.assertGreaterEqual(len(calls["references"]["locations"]),3)
            self.assertTrue(calls["diagnostics"]["diagnostics"])
            self.assertTrue(calls["rename_preview"]["preview_only"])
            self.assertTrue(any(x.get("label")=="greet" for x in calls["completion"]["items"]))
            print(json.dumps({"actual_pyright_roles":"PASS","definition":True,"references":True,"diagnostics":True,"rename_preview":True,"completion":True}))
        else:
            self.assertTrue(all(r["status"]=="HOLD" for r in calls.values()))
            print(json.dumps({"actual_pyright_roles":"HOLD_EXTERNAL","reason":"pinned preinstalled provider unavailable"}))
        refreshed=self.http("lsp",dict(action="refresh"));self.assertEqual(refreshed["status"],"OK" if self.pyright else "HOLD")
        self.assertEqual((self.root/"a.py").read_bytes(),a.encode());self.assertEqual((self.root/"b.py").read_bytes(),b.encode())
        self.witnessed(*("POST lsp "+action for action in ("status","definition","references","diagnostics","rename_preview","completion","refresh")))

    def test_design_and_impact(self):
        samples=IDE.parents[1]/"examples"/"ide-v1-sample"
        import shutil
        for name in ("index.html","styles.css"):
            shutil.copyfile(samples/name,self.root/name)
        design=self.http("innovation/design",dict(path="index.html",style_paths=["styles.css"]))
        self.assertEqual(design["status"],"PASS_STATIC")
        self.assertEqual(design["runtime_llm_calls"],0)
        sys.path.insert(0,str(IDE.parent/"cli"))
        from repo_dag import make_source
        (self.root/"a.py").write_bytes(make_source("python",1,[]).encode("utf8"))
        impact=self.http("innovation/impact",dict(paths=["a.py"]))
        self.assertEqual(impact["status"],"PASS")
        self.witnessed("POST innovation/design","POST innovation/impact")

if __name__=="__main__":unittest.main(verbosity=2)
