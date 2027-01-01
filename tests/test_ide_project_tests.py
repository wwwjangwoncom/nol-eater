import pathlib, sys, tempfile, time, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/ide"))
from server import Terminal
from workspace import Workspace
from project_tests import ProjectTests

FAIL = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n\n    def test_bad(self):\n        self.assertEqual(1, 2)\n"
PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
SLEEP = "import time, unittest\nclass T(unittest.TestCase):\n    def test_sleep(self):\n        time.sleep(30)\n"


class ProjectTestsCase(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._d.name).resolve()
        self.term = Terminal(self.root, True, timeout_s=60)
        self.pt = ProjectTests(Workspace(self.root), self.term)

    def tearDown(self):
        self.term.close()
        time.sleep(0.2)
        self._d.cleanup()

    def w(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf8")

    def wait(self, rid):
        end = time.monotonic() + 30
        while time.monotonic() < end:
            r = self.pt.dispatch("poll", {"id": rid, "cursor": 0})
            if r["done"]:
                return r
            time.sleep(0.05)
        self.fail("timeout")

    def test_discover_never_executes_and_is_deterministic(self):
        self.w("test_side.py", "import pathlib\npathlib.Path('EXECUTED').write_text('x')\nimport unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n")
        self.w("pkg/test_py.py", "def test_f(): pass\nclass TestX:\n    def test_m(self): pass\n")
        self.w("node_modules/test_skip.py", PASS)
        self.w("build/test_skip.py", PASS)
        self.w("private/test_skip.py", PASS)
        self.w("test_broken.py", "def (:\n")
        self.w("test_latin.py", "x='é'")
        (self.root / "test_latin.py").write_bytes(b"\xff\xfe bad")
        a = self.pt.dispatch("discover", {})
        self.assertFalse((self.root / "EXECUTED").exists())
        self.assertEqual(a, self.pt.dispatch("discover", {}))
        paths = {t["path"] for t in a["tests"]}
        self.assertEqual(paths, {"test_side.py", "pkg/test_py.py"})
        side = [t for t in a["tests"] if t["path"] == "test_side.py"][0]
        self.assertEqual((side["name"], side["line"], side["framework"]), ("A.test_a", 5, "unittest"))
        self.assertEqual({s["path"] for s in a["skipped"]}, {"test_broken.py", "test_latin.py"})
        self.assertIn("unittest", a["supported"])
        hold = [f for f in a["files"] if f["path"] == "pkg/test_py.py"][0]
        self.assertFalse(hold["runnable"])

    def test_approval_and_enablement_and_paths(self):
        self.w("test_a.py", PASS)
        with self.assertRaises(PermissionError):
            self.pt.dispatch("run", {"path": "test_a.py"})
        with self.assertRaises(PermissionError):
            self.pt.dispatch("run", {"path": "test_a.py", "approved": "yes"})
        for bad in ("test_a.py & calc", "../test_a.py", "test a.py", "x.py", 'test_"a.py', "test_a.py;x", "nope/test_q.py"):
            with self.assertRaises((ValueError, PermissionError)):
                self.pt.dispatch("run", {"path": bad, "approved": True})
        off = ProjectTests(Workspace(self.root), Terminal(self.root, False))
        with self.assertRaises(PermissionError):
            off.dispatch("run", {"path": "test_a.py", "approved": True})

    def test_excluded_path_cannot_run_directly(self):
        self.w("build/test_skip.py", PASS)
        with self.assertRaises(ValueError):
            self.pt.dispatch("run", {"path": "build/test_skip.py", "approved": True})
        self.assertEqual(self.term.jobs, {})

    def test_pytest_only_is_hold(self):
        self.w("test_p.py", "def test_f(): assert True\n")
        r = self.pt.dispatch("run", {"path": "test_p.py", "approved": True})
        self.assertEqual(r["status"], "HOLD")
        self.assertEqual(self.term.jobs, {})

    def test_run_pass(self):
        self.w("test_ok.py", PASS)
        r = self.pt.dispatch("run", {"path": "test_ok.py", "approved": True})
        self.assertEqual(r["status"], "STARTED")
        res = self.wait(r["id"])
        self.assertEqual((res["status"], res["exit_code"], res["tests_run"]), ("PASS", 0, 1))

    def test_run_failure_reports_file_and_line(self):
        self.w("sub/__init__.py", "")
        self.w("sub/test_fail.py", FAIL)
        r = self.pt.dispatch("run", {"path": "sub/test_fail.py", "approved": True})
        res = self.wait(r["id"])
        self.assertEqual(res["status"], "FAIL")
        self.assertNotEqual(res["exit_code"], 0)
        self.assertIn("FAIL: test_bad", res["output"])
        self.assertTrue(any(d["path"] == "sub/test_fail.py" and d["line"] == next(i for i, line in enumerate(FAIL.splitlines(), 1) if "self.assertEqual(1, 2)" in line) for d in res["diagnostics"]), res["diagnostics"])
        part = self.pt.dispatch("poll", {"id": r["id"], "cursor": 5})
        self.assertEqual(part["cursor"], len(res["output"]))

    def test_cancel(self):
        self.w("test_slow.py", SLEEP)
        r = self.pt.dispatch("run", {"path": "test_slow.py", "approved": True})
        time.sleep(1)
        self.assertEqual(self.pt.dispatch("poll", {"id": r["id"], "cursor": 0})["status"], "RUNNING")
        self.assertTrue(self.pt.dispatch("cancel", {"id": r["id"]})["cancel_requested"])
        res = self.wait(r["id"])
        self.assertEqual(res["status"], "CANCELLED")

    def test_shadow_unittest_py_is_not_imported(self):
        self.w("unittest.py", "raise RuntimeError('SHADOW IMPORTED')\n")
        self.w("test_shadow.py", PASS)
        r = self.pt.dispatch("run", {"path": "test_shadow.py", "approved": True})
        res = self.wait(r["id"])
        self.assertEqual((res["status"], res["exit_code"]), ("PASS", 0), res["output"])
        self.assertNotIn("SHADOW", res["output"])

    def test_nested_path_without_package_runs_exact_file(self):
        self.w("a/b/test_deep.py", PASS + "    def test_file(self):\n        import pathlib\n        self.assertEqual(pathlib.Path(__file__).resolve(), pathlib.Path(r'%s').resolve())\n" % (self.root / "a/b/test_deep.py"))
        r = self.pt.dispatch("run", {"path": "a/b/test_deep.py", "approved": True})
        res = self.wait(r["id"])
        self.assertEqual((res["status"], res["tests_run"]), ("PASS", 2), res["output"])

    def test_all_skipped_is_not_pass(self):
        self.w("test_skip.py", "import unittest\nclass T(unittest.TestCase):\n    @unittest.skip('x')\n    def test_a(self): pass\n")
        r = self.pt.dispatch("run", {"path": "test_skip.py", "approved": True})
        res = self.wait(r["id"])
        self.assertEqual(res["status"], "SKIPPED")
        self.assertEqual((res["tests_run"], res["tests_skipped"], res["tests_executed"]), (1, 1, 0))

    def test_partial_skip_reported_separately(self):
        self.w("test_mix.py", "import unittest\nclass T(unittest.TestCase):\n    @unittest.skip('x')\n    def test_a(self): pass\n    def test_b(self): pass\n")
        r = self.pt.dispatch("run", {"path": "test_mix.py", "approved": True})
        res = self.wait(r["id"])
        self.assertEqual((res["status"], res["tests_skipped"], res["tests_executed"]), ("PASS", 1, 1))

    def test_cancel_after_failed_run_does_not_relabel(self):
        self.w("test_f.py", FAIL)
        r = self.pt.dispatch("run", {"path": "test_f.py", "approved": True})
        self.assertEqual(self.wait(r["id"])["status"], "FAIL")
        c = self.pt.dispatch("cancel", {"id": r["id"]})
        self.assertFalse(c["cancel_requested"])
        self.assertEqual(self.pt.dispatch("poll", {"id": r["id"], "cursor": 0})["status"], "FAIL")

    def test_cancel_failure_not_marked_cancelled(self):
        self.w("test_slow.py", SLEEP)
        r = self.pt.dispatch("run", {"path": "test_slow.py", "approved": True})
        orig = self.term.cancel
        self.term.cancel = lambda k: (_ for _ in ()).throw(OSError("boom"))
        with self.assertRaises(OSError):
            self.pt.dispatch("cancel", {"id": r["id"]})
        self.term.cancel = orig
        self.assertFalse(self.pt._runs[r["id"]]["cancelled"])
        self.pt.dispatch("cancel", {"id": r["id"]})
        self.assertEqual(self.wait(r["id"])["status"], "CANCELLED")

    def test_unknown_ids_and_actions(self):
        for a, p in (("poll", {"id": "x"}), ("cancel", {"id": "x"}), ("bogus", {})):
            with self.assertRaises(ValueError):
                self.pt.dispatch(a, p)


if __name__ == "__main__":
    unittest.main()
