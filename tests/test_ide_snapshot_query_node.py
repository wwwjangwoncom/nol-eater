import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/ide"))
from project_search_snapshot import ProjectSearchSnapshot, QUERY_PIN, _load_query
from workspace import Workspace

NODE = "search.snapshot_query.v1"
Q = "\ud55c\uae00"


def row(path, text):
    return dict(path=path, text=text, sha256=hashlib.sha256(text.encode()).hexdigest())


class QueryNodeTests(unittest.TestCase):
    def cli(self, *args, data=None):
        proc = subprocess.run([sys.executable, "-B", "nol.py", *args], cwd=ROOT,
                              input=json.dumps(data, ensure_ascii=False).encode(),
                              capture_output=True, check=True)
        return json.loads(proc.stdout)

    def test_cli_and_ide(self):
        info = self.cli("inspect", NODE)
        self.assertEqual(info["source_sha256"], QUERY_PIN)
        self.assertEqual(info["supported_backends"], ["python"])
        self.assertEqual(info["extra_llm_calls"], 0)
        rows = [row("z.txt", "hidden\n" + Q), row("a.txt", "\U0001f600" + Q * 2)]
        def run(files):
            return self.cli("run", NODE, "--input", "-", data=dict(query=Q, files=files))
        receipt = run(rows)
        self.assertEqual(receipt["backend"], "python-automation")
        self.assertEqual(receipt["extra_llm_calls"], 0)
        value = receipt["result"]["value"]
        canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertNotIn("hidden", canonical)
        self.assertNotIn(Q, canonical)
        self.assertTrue(value["candidate_snapshot"])
        self.assertIs(value["live_complete"], False)
        sha = hashlib.sha256(canonical.encode()).hexdigest()
        self.assertEqual(receipt["result_sha256"], sha)
        self.assertEqual(run(rows[::-1])["result_sha256"], sha)
        print("result_sha256", sha)
        self.assertEqual([(m["path"], m["line"], m["column"]) for m in value["matches"]],
                         [("a.txt", 1, 2), ("a.txt", 1, 4), ("z.txt", 2, 1)])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for item in rows:
                (root / item["path"]).write_bytes(item["text"].encode())
            snap = ProjectSearchSnapshot(Workspace(root), trusted_workspace=True)
            snap.rebuild()
            with patch.object(Path, "read_bytes", side_effect=AssertionError):
                result = snap.search(Q)
            self.assertEqual(value, {k: result[k] for k in value})

    def test_pin_before_execution(self):
        with patch.object(Path, "read_bytes", return_value=b"raise AssertionError"):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                ProjectSearchSnapshot(None, trusted_workspace=True)

    def test_invalid(self):
        kernel = _load_query()
        item = row("a", Q)
        def reject(files, query=Q, **extra):
            with self.assertRaises(ValueError):
                kernel.run(NODE, dict(files=files, query=query, **extra))
        reject([], extra=True)
        reject([dict(item, extra=True)])
        reject([item, item])
        reject([item, dict(item, path="A")])
        reject([dict(item, sha256="0"*64)])
        reject([dict(item, text="\ud800")])
        reject([row("a", "\0")])
        reject([item] * 1001)
        reject([row("a", Q * 2001)])
        reject([], "")
        reject([], "x"*4097)
        for path in ("", "../a", "a/./b", "a//b", "/a", "C:a", "a\\b", "nul.txt",
                     "a.", ".env", "private/x", "build/x", "node_modules/x", "e\u0301", "a\0", "a"*256):
            reject([dict(item, path=path)])
        with patch.object(kernel, "MAX_FILE_BYTES", 5):
            reject([item])
        with patch.object(kernel, "MAX_BYTES", 11):
            reject([item, dict(item, path="b")])


if __name__ == "__main__":
    unittest.main()
