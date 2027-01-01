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
            self.assertEqual(result["status"], "HOLD" if race else "ROLLED_BACK")
            self.assertEqual(self.ws.read("a")["text"], "external" if race else self.original)
            self.assertEqual(self.ws.read("b")["text"], self.original)

    def test_limits(self):
        with patch("project_search.MAX_MATCHES", 3), self.assertRaises(ValueError):
            self.preview()
        with patch("project_search.MAX_PLAN_BYTES", 10), self.assertRaises(ValueError):
            self.preview()

if __name__ == "__main__":
    unittest.main()
