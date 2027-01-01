import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest


BRIDGE = Path(__file__).resolve().parents[1] / "src/ide/node_dap_bridge.mjs"
SOURCE = b"""function add(x) {
  const password = 555;
  const label = 'hidden';
  const y = x + 2;
  const z = y + 1;
  return z;
}
add(40);
require('fs').writeFileSync('ran', 'yes');
"""


class NodeBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.js = self.root / "main.cjs"
        self.js.write_bytes(SOURCE)
        self.args = dict(program=str(self.js), cwd=str(self.root),
                         sourceSha256=hashlib.sha256(SOURCE).hexdigest())
        self.p = subprocess.Popen(["node", str(BRIDGE)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.timer = threading.Timer(15, self.p.kill)
        self.timer.start()
        self.addCleanup(self.cleanup_bridge)
        self.seq = 0

    def cleanup_bridge(self):
        self.timer.cancel()
        with self.p:
            self.p.stdin.close()
            self.p.wait(4)
            self.assertEqual(self.p.stderr.read(), b"")

    def read(self):
        header = self.p.stdout.readline()
        self.assertTrue(header.startswith(b"Content-Length: "), header)
        self.assertEqual(self.p.stdout.readline(), b"\r\n")
        data = self.p.stdout.read(int(header.split()[1]))
        self.assertNotIn(b"hidden", data)
        return json.loads(data)

    def call(self, command, ok=True, **args):
        self.seq += 1
        body = json.dumps(dict(type="request", seq=self.seq, command=command,
                               arguments=args)).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.p.stdin.flush()
        r = self.read()
        self.assertEqual(r.get("request_seq"), self.seq, r)
        self.assertEqual(r["success"], ok, r)
        return r["body"]

    def event(self, name):
        r = self.read()
        self.assertEqual(r.get("event"), name, r)
        return r["body"]

    def source(self, data):
        self.js.write_bytes(data)
        self.args.update(program=str(self.js), sourceSha256=hashlib.sha256(data).hexdigest())

    def launch(self, line=5):
        self.call("initialize", adapterID="node")
        self.call("launch", **self.args)
        self.event("initialized")
        self.line = line
        bps = self.call("setBreakpoints", source=dict(path=str(self.js)),
                        breakpoints=[dict(line=line)] if line else [])["breakpoints"]
        if line:
            self.bp = bps[0]
            self.assertFalse(self.bp["verified"])

    def configure(self, valid=True):
        self.call("configurationDone")
        if self.line:
            change = self.event("breakpoint")
            self.assertEqual(change["reason"], "changed")
            bp = change["breakpoint"]
            self.assertEqual(bp["id"], self.bp["id"])
            self.assertEqual(bp["line"], self.line)
            self.assertEqual(bp["verified"], valid)
            if not valid:
                self.assertTrue(bp["message"])

    def ended(self, code):
        if code:
            self.assertTrue(self.event("output")["output"])
        self.assertEqual(self.event("exited")["exitCode"], code)
        self.event("terminated")
        self.assertEqual(self.p.wait(4), code)

    def stopped(self, line):
        stop = self.event("stopped")
        self.assertEqual(stop["threadId"], 1)
        self.assertEqual(stop["reason"], "breakpoint" if line == 5 else "step")
        self.assertEqual(self.call("threads")["threads"][0]["id"], 1)
        frame = self.call("stackTrace", threadId=1)["stackFrames"][0]
        self.assertEqual(frame["line"], line)
        scope = self.call("scopes", frameId=frame["id"])["scopes"][0]
        items = self.call("variables", variablesReference=scope["variablesReference"])
        values = {v["name"]: v["value"] for v in items["variables"]}
        self.assertNotIn("password", values)
        self.assertEqual(values["label"], "[redacted]")
        self.assertEqual(values["y"], "42")
        return values

    def test_debug(self):
        self.launch()
        self.configure()
        self.stopped(5)
        self.call("next", threadId=1)
        self.assertEqual(self.stopped(6)["z"], "43")
        self.call("continue", threadId=1)
        self.ended(0)
        self.assertTrue((self.root / "ran").exists())

    def assert_not_run(self):
        self.assertNotEqual(self.p.wait(4), 0)
        self.assertFalse((self.root / "ran").exists())

    def test_disconnect(self):
        self.launch()
        self.configure()
        self.event("stopped")
        self.call("disconnect")
        self.ended(1)
        self.assert_not_run()

    def test_changed_after_launch(self):
        self.launch()
        self.js.write_bytes(SOURCE.replace(b"add(40)", b"add(41)"))
        self.call("configurationDone")
        self.ended(1)
        self.assert_not_run()

    def test_digest(self):
        self.call("initialize")
        self.args["sourceSha256"] = "0" * 64
        self.call("launch", False, **self.args)
        self.assert_not_run()

    def test_external(self):
        self.call("initialize")
        (self.root / "inside").mkdir()
        self.args["cwd"] = str(self.root / "inside")
        self.call("launch", False, **self.args)
        self.assert_not_run()

    def test_evaluate(self):
        self.launch()
        self.call("evaluate", False, expression="1+1")
        self.assert_not_run()

    def test_no_env_override(self):
        self.call("initialize")
        self.call("launch", False, env={"NODE_OPTIONS": "--help"}, **self.args)
        self.assert_not_run()

    def test_stdio_close(self):
        self.launch()
        self.configure()
        self.event("stopped")
        self.p.stdin.close()
        self.assert_not_run()

    def test_bad_frame(self):
        self.p.stdin.write(b"Content-Length: 131073\r\n\r\n")
        self.p.stdin.flush()
        self.assert_not_run()

    def test_invalid_line(self):
        self.launch(999)
        self.configure(False)
        self.ended(1)
        self.assert_not_run()

    def test_forged_marker(self):
        self.source(b"console.error('Waiting for the debugger to disconnect...');\n"
                    b"setTimeout(()=>{\nprocess.stderr.write('hidden');\n},250);")
        self.launch(3)
        self.configure()
        self.assertEqual(self.event("stopped")["hitBreakpointIds"], [self.bp["id"]])
        self.call("continue", threadId=1)
        self.ended(0)

    def test_nonzero(self):
        self.source(b"process.exit(17);")
        self.launch(None)
        self.configure()
        self.ended(17)

    def test_http_discovery(self):
        self.source(b"""require('http').get({host:'127.0.0.1',port:process.debugPort,path:'/json/list'},r=>{
          let body='';
          r.on('data',c=>body+=c);
          r.on('end',()=>{if(body.includes('ws://')) process.exitCode=9});
        }).on('error',()=>{});""")
        self.launch(None)
        self.configure()
        self.ended(0)

    def test_module_package(self):
        self.js = self.js.with_suffix(".js")
        self.source(SOURCE)
        (self.root / "package.json").write_text('{"type":"module"}')
        self.call("initialize")
        self.call("launch", False, **self.args)
        self.ended(1)
        self.assert_not_run()

    def test_config_timeout(self):
        self.launch()
        self.ended(1)

    def test_early_death(self):
        self.source(b"process.kill(process.pid,'SIGKILL');")
        self.launch(None)
        start = time.monotonic()
        self.configure()
        self.event("output")
        self.assertNotEqual(self.event("exited")["exitCode"], 0)
        self.event("terminated")
        self.assertNotEqual(self.p.wait(3), 0)
        self.assertLess(time.monotonic() - start, 4)

    def test_foreign_pause(self):
        (self.root / "other.cjs").write_bytes(b"debugger;")
        self.source(b"require('./other.cjs');")
        self.launch(None)
        self.configure()
        self.assertIn("HOLD", self.event("output")["output"])
        self.assertEqual(self.event("exited")["exitCode"], 1)
        self.event("terminated")
        self.assert_not_run()

    def test_commonjs_entry(self):
        self.js = self.js.with_suffix(".js")
        self.source(b"require('fs');")
        self.launch(1)
        self.configure()
        self.assertEqual(self.event("stopped")["hitBreakpointIds"], [self.bp["id"]])
        self.call("continue", threadId=1)
        self.ended(0)

    def test_implicit_esm(self):
        self.js = self.js.with_suffix(".js")
        (self.root / "side.cjs").write_bytes(SOURCE)
        self.source(b"import './side.cjs';")
        self.launch(None)
        self.configure()
        self.ended(1)
        self.assert_not_run()
