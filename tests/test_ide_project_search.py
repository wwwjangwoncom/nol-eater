import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/ide"))
from workspace import Workspace
from project_search import ProjectSearch


class SearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ws = Workspace(self.root)
        self.dispatch = ProjectSearch(self.ws).dispatch
        self.original = "🙂한.*\r\n한.*"
        for name in ("b", "a"):
            self.ws.write(name, self.original, None)
        self.request = dict(query="한.*", replacement="서울")

    def preview(self):
        result = self.dispatch("preview", self.request)
        return dict(plan_sha256=result["plan_sha256"], approved=True)

    def test_unicode_and_skips(self):
        for name in (".git", "Private", "build", "node_modules", ".cache", "__pycache__"):
            folder = self.root / name
            folder.mkdir()
            (folder / "x").write_bytes(self.original.encode())
        (self.root / "binary").write_bytes(b"\xff")
        result = self.dispatch("search", {"query": "한.*"})
        self.assertEqual(result["matches"], [
            dict(path=p, line=line, column=col)
            for p in ("a", "b") for line, col in ((1, 2), (2, 1))])

    def test_partial_scan(self):
        (self.root / "binary").write_bytes(b"\xff")
        (self.root / "large").write_bytes(b"x" * (self.ws.max_bytes + 1))
        (self.root / "zero-byte").write_bytes(b"x\0")
        (self.root / "blocked").touch()
        read = self.ws.read

        def restricted(path):
            if path == "blocked":
                raise PermissionError(path)
            return read(path)

        with patch.object(self.ws, "read", restricted):
            for action in ("search", "preview"):
                result = self.dispatch(action, self.request)
                self.assertFalse(result["complete"])
                self.assertEqual(result["skipped"], [
                    dict(path="binary", reason="non_utf8"),
                    dict(path="blocked", reason="unreadable"),
                    dict(path="large", reason="oversized"),
                    dict(path="zero-byte", reason="nul")])
        row = result["changes"][0]
        self.assertEqual((row["before"], row["after"]), (self.original, "🙂서울\r\n한.*"))
        applied = self.dispatch("apply", dict(approved=True, plan_sha256=result["plan_sha256"]))
        self.assertFalse(applied["complete"])
        self.assertEqual(applied["skipped"], result["skipped"])

    def test_round_trip(self):
        with patch.object(self.ws, "write") as write:
            plan = self.preview()
            write.assert_not_called()
        for action, expected in (("apply", "🙂서울\r\n서울"), ("undo", self.original)):
            with self.assertRaises(PermissionError):
                self.dispatch(action, dict(plan, approved=1))
            self.assertEqual(self.dispatch(action, plan)["status"], "OK")
            for path in ("a", "b"):
                self.assertEqual(self.ws.read(path)["text"], expected)
            with self.assertRaises(ValueError):
                self.dispatch(action, plan)

    def test_preflight(self):
        plan = self.preview()
        (self.root / "b").write_bytes(b"changed")
        with patch.object(self.ws, "write") as write, self.assertRaises(ValueError):
            self.dispatch("apply", plan)
        write.assert_not_called()

    def test_undo_conflict(self):
        plan = self.preview()
        self.dispatch("apply", plan)
        (self.root / "b").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.dispatch("undo", plan)
        self.assertEqual(self.ws.read("a")["text"], "🙂서울\r\n서울")
        (self.root / "b").write_bytes((self.root / "a").read_bytes())
        self.assertEqual(self.dispatch("undo", plan)["status"], "OK")

    def test_competing_identical_write_during_undo(self):
        real = self.ws.write
        for ambiguous in (False, True):
            plan = self.preview()
            self.dispatch("apply", plan)
            applied = (self.root / "b").read_bytes()

            def compete(path, text, expected):
                if path == "b" and text == self.original:
                    real(path, text, expected)
                    if ambiguous:
                        raise OSError("missing receipt")
                return real(path, text, expected)

            with patch.object(self.ws, "write", compete):
                result = self.dispatch("undo", plan)
            self.assertEqual(result["status"], "HOLD" if ambiguous else "ROLLED_BACK")
            self.assertEqual(result["uncertain"], ["b"] if ambiguous else [])
            self.assertEqual((self.root / "a").read_bytes(), applied)
            self.assertEqual((self.root / "b").read_bytes(), self.original.encode())
            (self.root / "b").write_bytes(applied)
            if ambiguous:
                with self.assertRaisesRegex(ValueError, "consumed"):
                    self.dispatch("undo", plan)
            else:
                self.assertEqual(self.dispatch("undo", plan)["status"], "OK")

    def test_rollback(self):
        real = self.ws.write

        def fail(path, text, expected):
            if path == "b":
                if race:
                    (self.root / "a").write_bytes(b"external")
                raise OSError("injected")
            return real(path, text, expected)

        for race in (False, True):
            with patch.object(self.ws, "write", fail):
                result = self.dispatch("apply", self.preview())
            self.assertEqual(result["status"], "HOLD")
            self.assertCountEqual(result["uncertain"], ["a", "b"] if race else ["b"])
            self.assertEqual(self.ws.read("a")["text"], "external" if race else self.original)
            self.assertEqual(self.ws.read("b")["text"], self.original)

    def test_ordered_reads_match_serial_preview(self):
        (self.root / "c").write_bytes(b"\xff")
        (self.root / "d").write_bytes(b"x\0")
        (self.root / "e").write_bytes(self.original.encode())
        with patch("project_search.READ_WINDOW", 1):
            serial = self.dispatch("preview", self.request)
        parallel = self.dispatch("preview", self.request)
        for result in (serial, parallel):
            result.pop("plan_sha256")
        self.assertEqual(serial, parallel)

    def test_scan_budget_stops_submission(self):
        with patch("project_search.MAX_BYTES", 1), patch.object(
                self.ws, "read", wraps=self.ws.read) as read:
            with self.assertRaisesRegex(ValueError, "Scan limit exceeded"):
                self.dispatch("search", self.request)
            read.assert_called_once_with("a")

    def test_hardlink_after_enumeration(self):
        search = ProjectSearch(self.ws)
        paths = search._paths()
        (self.root / "alias").hardlink_to(self.root / "a")
        with patch.object(search, "_paths", return_value=paths):
            result = search.dispatch("search", self.request)
        self.assertEqual(result["skipped"], [dict(path="a", reason="unreadable")])
        self.assertEqual([row["path"] for row in result["matches"]], ["b", "b"])

    def test_limits(self):
        with patch("project_search.MAX_MATCHES", 3), self.assertRaises(ValueError):
            self.preview()
        with patch("project_search.MAX_PLAN_BYTES", 10), self.assertRaises(ValueError):
            self.preview()

if __name__ == "__main__":
    unittest.main()
