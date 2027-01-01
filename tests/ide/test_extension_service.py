"""Real plugin-host tests for the Extension Center. No network, no model calls."""
import hashlib, json, pathlib, subprocess, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.ide import extensions
from src.ide.extensions import ExtensionService, CATALOG, SHARED_TOOL_SHA
from unittest.mock import patch

A, B = "ext.json_sha", "ext.sha_only"


class ExtensionServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nol-ext-test-")
        self.base = pathlib.Path(self.temp.name).resolve()
        self.s = ExtensionService(self.base / "state")

    def tearDown(self):
        self.temp.cleanup()

    def p(self, eid, **kw):
        c = CATALOG[eid]
        d = {"extension_id": eid, "pin": c["pin"], "grants": list(c["grants"]), "approved": True}
        d.update(kw)
        return d

    def connect(self, eid):
        r = self.s.dispatch("connect", self.p(eid))
        self.assertEqual(r["status"], "OK", r)
        return r

    def test_catalog_shares_identical_descriptor_distinct_nodes(self):
        ids = [n["id"] for c in CATALOG.values() for n in c["manifest"]["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        hashes = [n["tool_sha256"] for c in CATALOG.values() for n in c["manifest"]["nodes"] if n["tool_id"] == "local.text_sha256.v1"]
        self.assertEqual(hashes, [SHARED_TOOL_SHA] * 2)
        self.assertEqual(len(CATALOG[A]["manifest"]["nodes"]), 2)
        self.assertEqual(len(CATALOG[B]["manifest"]["nodes"]), 1)

    def test_lifecycle_and_shared_descriptor(self):
        self.assertEqual({e["state"] for e in self.s.dispatch("list", {})["extensions"]}, {"absent"})
        self.assertEqual(self.connect(A)["result"], "attached")
        self.assertEqual(self.connect(B)["result"], "attached")
        v = self.s.dispatch("verify", {"extension_id": A, "pin": CATALOG[A]["pin"]})
        self.assertEqual((v["status"], v["attached"]), ("OK", True))
        r = self.s.dispatch("run", self.p(A, input_text='{"a": 1}'))
        self.assertEqual(r["status"], "OK", r)
        formatted = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","-m","json.tool"],input=b'{"a": 1}',capture_output=True,check=True).stdout
        self.assertEqual(r["output"], hashlib.sha256(formatted).hexdigest())
        self.assertEqual(len(r["receipts"]), 2)
        d = self.s.dispatch("disconnect", {"extension_id": A, "pin": CATALOG[A]["pin"], "approved": True})
        self.assertEqual((d["status"], d["result"], d["retained"]), ("OK", "detached", True))
        self.assertEqual(self.s.dispatch("run", self.p(A, input_text="{}"))["status"], "REJECT")
        rb = self.s.dispatch("run", self.p(B, input_text="abc"))
        self.assertEqual(rb["output"], hashlib.sha256(b"abc").hexdigest())
        states = {e["extension_id"]: e["state"] for e in self.s.dispatch("list", {})["extensions"]}
        self.assertEqual(states, {A: "detached", B: "attached"})
        self.assertEqual(self.connect(A)["result"], "reused")

    def test_negative_pin_permission_approval(self):
        bad = [
            self.p(A, pin="0" * 64), self.p(A, approved=False), self.p(A, approved="true"),
            self.p(A, grants=["local.text_sha256.v1"]), self.p(A, grants=[*CATALOG[A]["grants"], "local.text_sha256.v1"]),
            self.p(A, grants=["net.fetch"]), self.p(A, extension_id="../x"), self.p(A, extra=1),
            {k: v for k, v in self.p(A).items() if k != "approved"}, self.p(A, manifest_path="C:/x.json"),
        ]
        for d in bad:
            self.assertEqual(self.s.dispatch("connect", d)["status"], "REJECT", d)
        self.assertEqual(self.s.dispatch("bogus", {})["status"], "REJECT")
        self.assertEqual(self.s.dispatch("list", {"x": 1})["status"], "REJECT")
        self.connect(A)
        for d in (self.p(A, input_text="{}", approved=False), self.p(A, input_text="{}", pin="f" * 64),
                  self.p(A, input_text="{}", grants=[]), self.p(A, input_text=5), self.p(A, input_text="x" * 16385),
                  self.p(A, input_text="{}", url="http://x")):
            self.assertEqual(self.s.dispatch("run", d)["status"], "REJECT", d)
        self.assertEqual(self.s.dispatch("run", self.p(A, input_text="not json"))["status"], "REJECT")
        self.assertEqual(self.s.dispatch("disconnect", {"extension_id": A, "pin": CATALOG[A]["pin"], "approved": False})["status"], "REJECT")
        self.assertEqual(self.s.dispatch("verify", {"extension_id": A, "pin": "1" * 64})["status"], "REJECT")

    def test_actual_child_private_input_and_pins(self):
        self.connect(B)
        canary="SYNTHETIC_INPUT_NOT_ON_ARGV_91"
        with patch.object(extensions.subprocess,"run",wraps=subprocess.run) as spy:
            r=self.s.dispatch("run",self.p(B,input_text=canary))
        self.assertEqual(r["output"],hashlib.sha256(canary.encode()).hexdigest())
        call=spy.call_args
        self.assertNotIn(canary," ".join(call.args[0]))
        self.assertIn(canary.encode(),call.kwargs["input"])
        self.assertEqual(call.kwargs["timeout"],30)
        self.assertFalse(call.kwargs["shell"])
        self.assertNotIn("OPENAI_API_KEY",call.kwargs["env"])
        bad_host=self.base/"bad-host.py";bad_host.write_bytes(b"print('do not execute')")
        with patch.object(extensions,"HOST",bad_host):
            with patch.object(extensions.subprocess,"run",wraps=subprocess.run) as spy:
                self.assertEqual(self.s.dispatch("list",{})["status"],"REJECT")
                spy.assert_not_called()

    def test_resealed_mismatched_bundled_pin_denied(self):
        self.connect(B)
        store=self.base/"state"/"extension-host"/"node-clusters.json"
        doc=json.loads(store.read_text(encoding="utf8"))
        original=CATALOG[B]["manifest"]
        manifest=json.loads(json.dumps(original));manifest["nodes"][0]["id"]="ext.sha_only.other"
        trust={"mode":"unsigned-local-pinned","manifest_sha256":extensions._m.sha(extensions._m.payload(manifest)),"public_key":None}
        r,_=extensions._host_module.record(manifest,trust,CATALOG[B]["grants"])
        doc["clusters"][B]=r;store.write_bytes(extensions._m.canonical(doc))
        self.assertEqual(self.s.dispatch("list",{})["status"],"REJECT")
        self.assertEqual(self.s.dispatch("run",self.p(B,input_text="x"))["status"],"REJECT")

    def test_tamper_rejected_and_no_paths_in_receipts(self):
        r = self.connect(B)
        out = json.dumps([r, self.s.dispatch("list", {}), self.s.dispatch("run", self.p(B, input_text="z"))])
        self.assertNotIn(str(self.base), out)
        self.assertNotIn(self.base.name, out)
        store = self.base / "state" / "extension-host" / "node-clusters.json"
        doc = json.loads(store.read_text(encoding="utf-8"))
        doc["clusters"][B]["grants"] = ["local.json_format.v1", "local.text_sha256.v1"]
        store.write_text(json.dumps(doc), encoding="utf-8")
        for a, d in (("verify", {"extension_id": B, "pin": CATALOG[B]["pin"]}), ("run", self.p(B, input_text="z")), ("list", {})):
            self.assertEqual(self.s.dispatch(a, d)["status"], "REJECT", a)


if __name__ == "__main__":
    unittest.main()
