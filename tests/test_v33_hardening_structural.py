"""Hardening controls: env fingerprint, atomic head guard, affected-only eval, UNKNOWN, mutation kills.

Synthetic and local only: no network, credentials, dispatch, or protected files touched.
Mutation checks run temp copies of source snippets in subprocesses; the repo is never modified.
"""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest, time
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from v3 import audit, cli, engine, envfp, transaction, bench

TID = "b" * 32
CANARY = "CANARY-SECRET-VALUE-123"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.env = patch.dict(os.environ, {"NOL_AUDIT_ROOT": str(self.root)})
        self.env.start()
        os.environ.pop("NOL_AUDIT_EXPECTED_HEAD", None)
        self.calls = []
        self.journal = self.root / ".nol-v2/transactions" / (TID + ".json")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def effect(self, *_):
        self.calls.append(1)
        return {"r": "synthetic"}


class EnvFingerprint(Base):  # 15
    def test_allowlist_only_no_secret_and_binds_cache(self):
        with patch.dict(os.environ, {"NOL_TEST_TOKEN": CANARY, "API_KEY": CANARY, "NOL_BACKEND": "python"}):
            fp = envfp.fingerprint()
            self.assertNotIn(CANARY, json.dumps(fp))
            self.assertNotIn(str(self.root), json.dumps(fp))  # root is presence-only
            self.assertEqual(fp, envfp.fingerprint())
            doc={"nodes":[{"id":"a","op":"sha","value":"a","deps":[]}]}
            g=engine.Graph(doc,self.root)
            key=bench.cache_key(doc,g)
            r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
            self.assertEqual(c, 0, r)
            self.assertNotIn(CANARY, self.journal.read_text())
        with patch.dict(os.environ, {"NOL_BACKEND": "rust"}):
            self.assertNotEqual(envfp.fingerprint()["sha256"], fp["sha256"])
            r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
            self.assertNotEqual(key,bench.cache_key(doc,g))
            self.assertTrue(r["duplicate"])
            self.assertEqual(c,0,r)
        self.assertEqual(len(self.calls), 1)

    def test_invalid_backend_value_not_echoed(self):
        with patch.dict(os.environ, {"NOL_BACKEND": "secretabc123"}):
            fp = envfp.fingerprint()
        self.assertNotIn(CANARY, json.dumps(fp))
        self.assertNotIn("secretabc123",json.dumps(fp))
        self.assertEqual(fp["fields"]["NOL_BACKEND"], "INVALID")


class RuntimeCacheBoundary(Base):
    def test_graph_env_change_recomputes_and_receipt_preserves_result(self):
        doc={"nodes":[dict(id="a",op="sha",value="x",deps=[]),dict(id="b",op="sha",value="y",deps=["a"]),dict(id="z",op="sha",value="z",deps=[])]}
        g=engine.Graph(doc,self.root)
        self.assertEqual(len(g.execute()),3)
        old=g.values.copy(); fp=g.last_execution_receipt["environment_sha256"]
        self.assertEqual(g.execute(["b"]),["b"])
        self.assertEqual(g.last_execution_receipt["reused"],2)
        with patch.object(engine,"fingerprint",return_value={"sha256":"c"*64}):
            self.assertEqual(set(g.execute([])),set(g.nodes))
            self.assertEqual(g.last_execution_receipt["environment_sha256"],"c"*64)
            self.assertTrue(g.last_execution_receipt["environment_changed"])
            self.assertEqual(g.values,old)
        self.assertNotEqual(fp,g.last_execution_receipt["environment_sha256"])

    def test_forged_self_sealed_disk_cache_and_unanchored_cache_reexecute(self):
        from v2.host import read, write, call
        path=self.root/"bench-cache.json"; doc={"nodes":[dict(id="a",op="sha",value="a",deps=[])]}
        true=bench.execute(doc,path)
        original=read(path); self.assertEqual(original["environment_sha256"],envfp.fingerprint()["sha256"])
        with patch.object(engine.Graph,"execute",side_effect=AssertionError("warm should not execute")):
            self.assertEqual(bench.execute(doc,path),true)
        forged=dict(original,values={"a":"forged"}); forged["digest"]=call("lock",manifest=forged["values"]);write(path,forged)
        self.assertEqual(bench.execute(doc,path),true);self.assertEqual(read(path),original)
        bench._CACHE_ANCHORS.clear()
        write(path,forged)
        self.assertEqual(bench.execute(doc,path),true);self.assertEqual(read(path),original)

class ReplayEnvironment(Base):
    def test_partial_replay_marks_restored_unverified_values(self):
        from v2.host import write
        from v3.replay import snapshot,replay
        doc={"nodes":[dict(id="a",op="sha",value="a",deps=[]),dict(id="b",op="sha",value="b",deps=[])]}
        src=self.root/'graph.json';write(src,doc);out=snapshot(src,self.root)
        again=replay(self.root/(out['sha256']+'.json'),'a')
        self.assertEqual(again['rerun'],['a']);self.assertEqual(again['values'],out['values'])
        self.assertEqual(again['execution_environment']['reused_unknown_environment'],1)
        self.assertEqual(again['execution_environment']['reused_current_environment'],0)
    def test_windows_path_canary_not_emitted_even_json_escaped(self):
        marker=r'C:\SYNTHETIC\PRIVATE\token'
        with patch.dict(os.environ,{"NOL_AUDIT_ROOT":marker,"NOL_BACKEND":"123secret"}):
            output=json.dumps(envfp.fingerprint())
            self.assertNotIn(marker,output);self.assertNotIn(json.dumps(marker)[1:-1],output);self.assertNotIn('123secret',output)

class AtomicHeadGuard(Base):  # 18
    def test_stale_expected_head_refused_after_winner(self):
        pre = audit.current()["head"]
        winner = audit.record("w", {"n": 1}, expected=pre)
        with self.assertRaises(ValueError):
            audit.record("l", {"n": 2}, expected=pre)
        self.assertEqual(audit.current()["head"], winner)
        self.assertEqual(audit.current()["count"], 1)

    def test_two_real_processes_same_head_exactly_one_commits(self):
        pre = audit.current()["head"]
        code = ("import sys,time,pathlib,os\nfrom v3 import audit\n"
                "d=pathlib.Path(os.environ['NOL_AUDIT_ROOT']); (d/('ready-'+sys.argv[1])).touch()\n"
                "end=time.monotonic()+15\nwhile not (d/'go').exists():\n if time.monotonic()>end: sys.exit(8)\n time.sleep(.01)\n"
                "try:\n audit.record('p',{'n':int(sys.argv[1])},expected=sys.argv[2])\nexcept ValueError:\n sys.exit(7)\n")
        ps = [subprocess.Popen([sys.executable, "-B", "-c", code, str(i), pre], cwd=ROOT, env=os.environ,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in (1, 2)]
        end=time.monotonic()+15
        while not all((self.root/f'ready-{i}').exists() for i in (1,2)):
            if time.monotonic()>end: self.fail('both writers failed to reach barrier')
            time.sleep(.01)
        (self.root/'go').touch()
        rcs = sorted(p.wait(timeout=60) for p in ps)
        for p in ps:
            p.stdout.close(); p.stderr.close()
        self.assertEqual(rcs, [0, 7])
        self.assertEqual(audit.current()["count"], 1)

    def test_transaction_loses_race_is_completed_hold_and_not_redispatched(self):
        def racing(*a):
            self.calls.append(1)
            audit.record("other", {"n": 9})  # concurrent winner advances the head after preflight
            return {"r": "x"}
        r, c = cli.execute("snapshot", ["x"], racing, transaction_id=TID)
        self.assertEqual((r["transaction_status"], r["audit_status"], c), ("COMPLETED", "HOLD", 3))
        r, c = cli.execute("snapshot", ["x"], racing, transaction_id=TID)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(r["retry_safe"])


class AffectedOnly(Base):  # 17
    def test_only_dirty_and_dependents_evaluated(self):
        def n(k, deps=()):
            return dict(id=k, op="join", value=k, deps=list(deps))
        doc = dict(nodes=[n("a"), n("b", ["a"]), n("c", ["a"]), n("d", ["b", "c"]), n("x"), n("y", ["x"])])
        with patch.dict(os.environ, {"NOL_BACKEND": "python"}):
            g = engine.Graph(doc, self.root)
            g.execute()
            seen = []
            real = engine.call
            def spy(op, **kw):
                if op == "eval":
                    seen.append(kw["value"])
                return real(op, **kw)
            with patch.object(engine, "call", spy):
                self.assertEqual(g.execute(["b"]), ["b", "d"])
                self.assertEqual(sorted(seen), ["b", "d"])
                del seen[:]
                self.assertEqual(g.execute(["x"]), ["x", "y"])
                self.assertEqual(sorted(seen), ["x", "y"])
                del seen[:]
                self.assertEqual(g.execute([]), [])
                self.assertEqual(g.execute(["nope"]), [])
                self.assertEqual(seen, [])


class UnknownNegatives(Base):  # 23
    def test_failed_completed_save_is_unknown_and_never_redispatched(self):
        real, n = transaction._save, []
        def flaky(path, row):
            n.append(row["state"])
            if row["state"] == "COMPLETED":
                raise OSError("disk")
            return real(path, row)
        with patch.object(transaction, "_save", flaky):
            r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
        self.assertEqual((r["execution_status"], r["transaction_status"], r["retry_safe"], c),
                         ("COMPLETED", "UNKNOWN", False, 4))
        self.assertEqual(json.loads(self.journal.read_bytes())["state"], "PREPARED")
        r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
        self.assertEqual((r["transaction_status"], r["execution_status"], c), ("UNKNOWN", "UNKNOWN", 4))
        self.assertEqual(len(self.calls), 1)

    def test_base_exception_leaves_prepared_then_unknown(self):
        def boom(*a):
            self.calls.append(1)
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            transaction.execute(TID, "snapshot", ["x"], boom)
        self.assertEqual(json.loads(self.journal.read_bytes())["state"], "PREPARED")
        r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
        self.assertEqual((r["transaction_status"], c), ("UNKNOWN", 4))
        self.assertEqual(len(self.calls), 1)

    def test_completed_not_reconcilable_and_unknown_not_ok(self):
        r, c = cli.execute("snapshot", ["x"], self.effect, transaction_id=TID)
        self.assertEqual(c, 0)
        with self.assertRaises(ValueError):
            transaction.reconcile(TID, "no-effect", "c" * 64)
        self.assertEqual(json.loads(self.journal.read_bytes())["state"], "COMPLETED")


# (name, file relative to ROOT, old text (must occur once), new text, snippet that passes only if unmutated)
START = "import os,sys\n"
def _exec(args, extra=""):
    return ("from v3 import transaction as t\n" + extra +
            "def d(*a): return {'r':1}\nt.execute('a'*32,'snapshot',%r,d)\n" % (args,))
MUTANTS = [
    ("restart", "v3/transaction.py", 'if row["state"]=="PREPARED":', 'if row["state"]=="XPREPARED":',
     "from v3 import transaction as t\n"
     "def d(*a): raise SystemExit\n"
     "try: t.execute('a'*32,'snapshot',['x'],d)\nexcept SystemExit: pass\n"
     "assert t.status('a'*32)['transaction_status']=='UNKNOWN'\n"),
    ("request-conflict", "v3/transaction.py", 'row["op"]==op and row["request_sha256"]==request', 'row["op"]==op',
     _exec(["a"]) + "try: t.execute('a'*32,'snapshot',['b'],d)\nexcept ValueError: sys.exit(0)\nsys.exit(1)\n"),
    ("env-bound-cache", "v3/bench.py", 'h.update(bytes.fromhex(fingerprint()["sha256"]))', 'pass',
     "import pathlib\nfrom v3 import bench,engine\ndoc={'nodes':[{'id':'a','op':'sha','value':'a','deps':[]}]}\n"
     "g=engine.Graph(doc,pathlib.Path('.'))\nos.environ['NOL_BACKEND']='python';a=bench.cache_key(doc,g)\n"
     "os.environ['NOL_BACKEND']='rust';assert a!=bench.cache_key(doc,g)\n"),
    ("env-fingerprint-backend", "v3/envfp.py", '"NOL_BACKEND": backend,', '"NOL_BACKEND": "python",',
     "from v3 import envfp\nos.environ['NOL_BACKEND']='python';a=envfp.fingerprint()['sha256']\n"
     "os.environ['NOL_BACKEND']='rust';assert a!=envfp.fingerprint()['sha256']\n"),
    ("audit-expected-head", "v3/audit.py", 'prev = verify(path, expected)["head"]', 'prev = verify(path, None)["head"]',
     "from v3 import audit\naudit.record('x',{'n':1})\n"
     "try: audit.record('x',{'n':2},expected='0'*64)\nexcept ValueError: sys.exit(0)\nsys.exit(1)\n"),
    ("dirty-closure", "v3/engine.py", "for v in self._dependents.get(u, ()):", "for v in ():",
     "import pathlib\nfrom v3.engine import Graph\n"
     "n=lambda k,d=(): dict(id=k,op='sha',value=k,deps=list(d))\n"
     "g=Graph(dict(nodes=[n('a'),n('b',['a']),n('c',['b']),n('z')]),pathlib.Path('.'))\ng.execute()\n"
     "assert g.execute(['a'])==['a','b','c'],g.execute(['a'])\n"),
    ("plugin-exact-grants", "src/cli/plugin_manifest.py", " and set(grants) == tool_ids,", ",",
     "import copy,plugin_manifest as m\n"
     "a,b='s.json','s.sha'\n"
     "s={'format':'nol-node-cluster/1','id':'s','version':'1.0.0','signature':None,"
     "'nodes':[{'id':n,'tool_id':t,'tool_sha256':m.sha(m.TOOLS[t]),'capabilities':[]} for n,t in ((a,'local.json_format.v1'),(b,'local.text_sha256.v1'))],"
     "'edges':[{'from':a,'to':b}]}\n"
     "tr={'mode':'unsigned-local-pinned','manifest_sha256':m.sha(m.payload(s)),'public_key':None}\n"
     "m.validate(s,tr,sorted(m.TOOLS))\n"
     "try: m.validate(s,tr,['local.json_format.v1'])\nexcept ValueError: sys.exit(0)\nsys.exit(1)\n"),
]


class MutationKills(unittest.TestCase):  # 24
    def run_snippet(self, mutant, mutate):
        name, rel, old, new, snippet = mutant
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "v3").mkdir()
            for p in (ROOT / "v3").glob("*.py"):
                shutil.copy(p, d / "v3" / p.name)
            shutil.copy(ROOT / "src/cli/plugin_manifest.py", d / "plugin_manifest.py")
            target = d / ("plugin_manifest.py" if rel.endswith("plugin_manifest.py") else rel)
            text = target.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1, name)  # mutation site must exist exactly once
            if mutate:
                mutated_source=text.replace(old,new)
                compile(mutated_source, str(target), "exec") # syntax-error mutants do not count
                target.write_text(mutated_source, encoding="utf-8")
            env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE") if k in os.environ}
            env.update(NOL_AUDIT_ROOT=str(d / "audit"), PYTHONPATH=str(ROOT))
            (d / "audit").mkdir()
            wrapper = "import sys,traceback\ntry: exec(compile("+repr(START+snippet)+",'<mutation-case>','exec'))\nexcept (AssertionError,SystemExit) as e:\n t=traceback.extract_tb(e.__traceback__)\n if t and t[-1].filename=='<mutation-case>' and (isinstance(e,AssertionError) or e.code==1):\n  print('SEMANTIC_MUTATION_FAILURE');sys.exit(1)\n raise\n"
            return subprocess.run([sys.executable, "-B", "-c", wrapper], cwd=d, env=env,
                                  capture_output=True, text=True, timeout=120)

    def test_each_mutant_is_killed_and_baseline_passes(self):
        for mutant in MUTANTS:
            with self.subTest(mutant=mutant[0]):
                base = self.run_snippet(mutant, False)
                self.assertEqual(base.returncode, 0, base.stderr[-800:])
                killed = self.run_snippet(mutant, True)
                self.assertEqual(killed.returncode,1,"mutant did not fail semantically: "+mutant[0]+killed.stderr[-500:])
                self.assertIn("SEMANTIC_MUTATION_FAILURE",killed.stdout)
                print("MUTANT_KILLED",mutant[0],"baseline_rc",base.returncode,"mutant_rc",killed.returncode)


if __name__ == "__main__":
    unittest.main(verbosity=2)
