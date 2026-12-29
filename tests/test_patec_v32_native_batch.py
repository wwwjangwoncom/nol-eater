
"""V3.2 native batch contract, integrity and real entry-point tests."""
import hashlib,json,pathlib,subprocess,sys,tempfile,threading,time,unittest
from unittest import mock
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
NODE="p_bench.patec_3way.v1"

def canonical(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(v):return hashlib.sha256(v).hexdigest()
def labels(r):return [x["result"]["value"]["label"] for x in r["rows"]]
def process(args,data):
    p=subprocess.run(args,input=canonical(data)+b"\n",capture_output=True,cwd=ROOT,timeout=90)
    return p,json.loads(p.stdout)

class TestPatecV32NativeBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture=ROOT/"fixtures/patec_1000.jsonl";gold=ROOT/"fixtures/gold.jsonl"
        assert digest(fixture.read_bytes())=="172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"
        assert digest(gold.read_bytes())=="ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"
        records=[json.loads(x) for x in fixture.read_text(encoding="utf8").splitlines()]
        cls.cases=[{"task":x["task"],"text":x["text"]} for x in records]
        cls.expected=[json.loads(x)["label"] for x in gold.read_text(encoding="utf8").splitlines()]
        cls.expected_sha=digest(b"".join(canonical({"label":x})+b"\n" for x in cls.expected))
        assert len(cls.cases)==len(cls.expected)==1000 and len(set(cls.expected))>4
        cls.adapter,_=nol._load_patec_adapter()
    def tearDown(self):
        self.adapter.close()
    def assert_result(self,r,expected):
        self.assertEqual(labels(r),expected)
        self.assertEqual(r["count"],len(expected))
        self.assertEqual(r["extra_llm_calls"],0)
        for row,label in zip(r["rows"],expected):
            self.assertEqual(row["result_sha256"],digest(canonical({"label":label})))
        self.assertEqual(r["result_sha256"],digest(b"".join(canonical({"label":x})+b"\n" for x in expected)))
    def test_1000_native_python_and_single(self):
        py=nol.run_patec_batch(NODE,self.cases,"python")
        native=nol.run_patec_batch(NODE,self.cases,"rust")
        self.assertEqual(native["backend"],"rust-ffi")
        self.assert_result(py,self.expected);self.assert_result(native,self.expected)
        self.assertEqual(native["result_sha256"],self.expected_sha)
        self.assert_result(nol.run_patec_batch(NODE,self.cases,"rust"),self.expected)
        ref=nol.automation_registry()[NODE]
        for i in range(20):
            one=nol.run_patec_native(NODE,self.cases[i],ref,"rust")
            self.assertEqual(one["result_sha256"],native["rows"][i]["result_sha256"])
    def test_actual_cli_js_mcp_1000(self):
        for args in ([sys.executable,"-B","nol.py","run-batch",NODE,"--input","-","--backend","python"],
                     [sys.executable,"-B","nol.py","run-batch",NODE,"--input","-","--backend","rust"],
                     ["node","nol.mjs","run-batch",NODE,"--input","-","--backend","rust"]):
            cp,r=process(args,self.cases)
            self.assertEqual(cp.returncode,0,cp.stderr.decode(errors="replace")); self.assert_result(r,self.expected)
        request={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"nol_run_batch","arguments":{"node_id":NODE,"items":self.cases,"backend":"rust"}}}
        cp,r=process(["node","nol-mcp.mjs"],request)
        self.assertEqual(cp.returncode,0)
        self.assertFalse(r["result"]["isError"],r)
        self.assert_result(r["result"]["structuredContent"],self.expected)
    def test_public_single_snapshot_legacy_shape_and_no_registry_execution(self):
        item=self.cases[0]
        expected_label=self.expected[0]
        expected_sha=digest(canonical({"label":expected_label}))
        original_fields={"node_id","result","result_sha256","duration_ms","backend","extra_llm_calls"}
        native_fields={"requested_backend","actual_backend","native_source_sha256","binary_sha256",
                       "reference_source_sha256","cold_start","load_mode","init_ms","execution_ms","fallback_reason"}
        with mock.patch.object(nol,"automation_registry",side_effect=AssertionError("unrelated modules must stay dormant")):
            py=nol.run(NODE,item,"python");native=nol.run(NODE,item,"rust")
            self.assertEqual(set(py),original_fields)
            self.assertEqual(set(native),original_fields|{"native_receipt"})
            self.assertEqual(set(native["native_receipt"]),native_fields)
            for r in (py,native):
                self.assertEqual(r["result_sha256"],expected_sha)
                self.assertEqual(r["result"],{"type":"object","value":{"label":expected_label}})
                self.assertEqual(r["extra_llm_calls"],0)
            self.assertEqual(nol.run(NODE,{"task":"lead","text":object()},"python")["result"]["value"],{"label":"HOLD"})
            with self.assertRaises(nol.CLIError):nol.run(NODE,{"task":"lead","text":"a","extra":1},"rust")
        original=pathlib.Path.read_bytes
        target=ROOT/"src/cli/notion_chat_room.py"
        def changed(p):
            raw=original(p)
            return raw+b"tampered" if p==target else raw
        with mock.patch.object(pathlib.Path,"read_bytes",changed):
            with self.assertRaises(nol.CLIError) as e:nol.run(NODE,item,"rust")
            self.assertEqual(e.exception.code,"INTEGRITY")
    def test_single_task_default_and_invalid_types(self):
        cases=[{"text":x["text"]} for x in self.cases[:40]]+[{"text":None}]
        a=nol.run_patec_batch("p_bench.lead_extract.v1",cases)
        b=nol.run_patec_batch("p_bench.lead_extract.v1",cases,"rust")
        self.assertEqual(a["backend"],"python-automation");self.assert_result(b,labels(a))
        self.assertEqual(labels(b)[-1],"HOLD")
    def test_schema_scope_and_duplicate_key(self):
        bad=[("demo.echo.v1",self.cases[:2],"python"),(NODE,[],"python"),(NODE,self.cases[:1]*10001,"python"),
             (NODE,[self.cases[0],{"text":"missing"}],"rust"),(NODE,self.cases[:1],"cpp")]
        for n,items,backend in bad:
            with self.subTest(items=len(items),backend=backend),mock.patch.object(nol,"_load_patec_adapter",side_effect=AssertionError("must not execute")):
                with self.assertRaises(nol.CLIError):nol.run_patec_batch(n,items,backend)
        for args in ([sys.executable,"-B","nol.py"],["node","nol.mjs"]):
            cp=subprocess.run(args+["run-batch",NODE,"--input","-"],input=b'[{"task":"lead","task":"quote","text":"a"}]\n',capture_output=True,cwd=ROOT)
            self.assertNotEqual(cp.returncode,0); self.assertIn("error",json.loads(cp.stdout))
    def test_midbatch_changed_paths(self):
        self.assertEqual(nol.run_patec_batch(NODE,self.cases[:2],"rust")["backend"],"rust-ffi")
        orig_read=pathlib.Path.read_bytes; orig_label=self.adapter._engine.label
        targets=[ROOT/"src/cli/patec_3way.py",ROOT/"src/cli/patec_native_dispatch.py",
                 ROOT/"src/cli/notion_chat_room.py",self.adapter.LOCK,self.adapter.SRC,
                 self.adapter._engine.binary_path]
        if self.adapter._engine.prebuilt_path is not None:targets.append(self.adapter._engine.prebuilt_path)
        for target in targets:
            changed=False
            def alter_after_label(task,text):
                nonlocal changed
                out=orig_label(task,text);changed=True;return out
            def read(p):
                raw=orig_read(p)
                return raw+b"tamper" if changed and p==target else raw
            with self.subTest(path=target.name),mock.patch.object(pathlib.Path,"read_bytes",read),mock.patch.object(self.adapter._engine,"label",side_effect=alter_after_label):
                with self.assertRaises(nol.CLIError) as e:nol.run_patec_batch(NODE,self.cases[:3],"rust")
                self.assertEqual(e.exception.code,"INTEGRITY")
    def test_real_temp_extra_pin_mutation(self):
        pin=nol.AUTOMATION_PINS["patec_3way.py"]
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/"tracked";p.write_bytes(b"original")
            with self.adapter.VerifiedNativeBatch(NODE,pin,nol.PATEC_NATIVE_LOCK_PIN,"rust",extra_pins={p:digest(b"original")}) as b:
                orig=self.adapter._engine.label
                def label(task,text):
                    p.write_bytes(b"tampered");return orig(task,text)
                with mock.patch.object(self.adapter._engine,"label",side_effect=label):
                    with self.assertRaises(self.adapter.NativeIntegrity):b.run_batch(self.cases[:3])
    def test_no_integrity_fallback_or_sourcebuilt_auto(self):
        with mock.patch.object(self.adapter,"VerifiedNativeBatch",side_effect=self.adapter.NativeIntegrity("tampered")):
            with self.assertRaises(nol.CLIError) as e:nol.run_patec_batch(NODE,self.cases[:3],"native-auto")
            self.assertEqual(e.exception.code,"INTEGRITY")
        with mock.patch.object(self.adapter,"VerifiedNativeBatch",side_effect=self.adapter.NativeUnavailable("no_bin")):
            with self.assertRaises(nol.CLIError):nol.run_patec_batch(NODE,self.cases[:3],"rust")
            r=nol.run_patec_batch(NODE,self.cases[:3],"native-auto")
            self.assertEqual(r["backend"],"python-automation");self.assertEqual(r["native_receipt"]["fallback_reason"],"no_bin")
        with mock.patch("platform.machine",return_value="unsupported-test"):
            r=nol.run_patec_batch(NODE,self.cases[:3],"rust")
            self.assertEqual(r["native_receipt"]["load_mode"],"verified-source-build")
            r=nol.run_patec_batch(NODE,self.cases[:3],"native-auto")
            self.assertEqual(r["backend"],"python-automation")
    def test_malformed_lock_and_changed_identity(self):
        pin=nol.AUTOMATION_PINS["patec_3way.py"]
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/"lock.json"
            for bad in ([],{"verified_prebuilt":[]},{"verified_prebuilt":None}):
                raw=canonical(bad);p.write_bytes(raw)
                with mock.patch.object(self.adapter,"LOCK",p):
                    with self.assertRaises(self.adapter.NativeIntegrity):self.adapter.snapshot_native_pins(pin,digest(raw))
            orig=nol.run_patec_batch(NODE,self.cases[:1],"rust")
            old=self.adapter._engine
            obj=json.loads(self.adapter.LOCK.read_text(encoding="utf8"));obj["version"]="test-rekey"
            raw=canonical(obj);p.write_bytes(raw)
            with mock.patch.object(self.adapter,"LOCK",p):
                value,receipt=self.adapter.run(NODE,self.cases[0],pin,digest(raw),"rust")
                self.assertEqual(value,orig["rows"][0]["result"]["value"])
                self.assertTrue(receipt["cold_start"]);self.assertIsNot(self.adapter._engine,old)
    def test_close_waits_for_running_batch(self):
        nol.run_patec_batch(NODE,self.cases[:1],"rust")
        orig=self.adapter._engine.label;entered=threading.Event();release=threading.Event();closed=threading.Event()
        results=[];errors=[]
        def label(task,text):
            entered.set()
            if not release.wait(8):raise RuntimeError("test wait timed out")
            return orig(task,text)
        def run():
            try:results.append(nol.run_patec_batch(NODE,self.cases[:2],"rust"))
            except BaseException as e:errors.append(e)
        def close():
            self.adapter.close();closed.set()
        with mock.patch.object(self.adapter._engine,"label",side_effect=label):
            a=threading.Thread(target=run);b=threading.Thread(target=close);a.start()
            try:
                self.assertTrue(entered.wait(8));b.start();self.assertFalse(closed.wait(.05))
            finally:
                release.set();a.join(10)
                if b.ident:b.join(10)
        self.assertFalse(a.is_alive() or b.is_alive());self.assertEqual(errors,[])
        self.assertTrue(closed.is_set());self.assert_result(results[0],self.expected[:2])
if __name__=="__main__":unittest.main()

