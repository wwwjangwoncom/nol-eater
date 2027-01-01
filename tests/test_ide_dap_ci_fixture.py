import io
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from tools import ide_dap_ci_fixture as fixture


def archive(*items):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z, warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        for item in items:
            if isinstance(item, tuple):
                info = zipfile.ZipInfo(item[0])
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(info, item[1])
            else:
                info = zipfile.ZipInfo(item)
                info.filename = item  # Keep raw backslashes on Windows.
                info.external_attr = (stat.S_IFREG | 0o755) << 16
                z.writestr(info, b"test")
    return data


class FixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root / "out"

    def test_bad_paths(self):
        for items in [("../escape",), ("/absolute",), ("C:/bad",), ("a\\b",),
                      ("a", "a"), ("a", "a/b"), ("a/b", "a"),
                      (("link", "../escape"),), (("link", "/absolute"),),
                      (("link", "a"), "link/b"), ("link/b", ("link", "a"))]:
            with self.subTest(items=items), self.assertRaises(ValueError):
                fixture.extract(archive(*items), self.dest)
            self.assertFalse((self.root / "escape").exists())

    @unittest.skipUnless(os.name == "posix", "Unix links")
    def test_relative_link(self):
        fixture.extract(archive(("dir/link", "../bin"), "bin"), self.dest)
        self.assertTrue(os.access(self.dest / "dir/link", os.X_OK))
        self.assertEqual((self.dest / "dir/link").read_bytes(), b"test")

    def test_archive_mismatch(self):
        file = self.root / "codelldb-linux-x64.vsix"
        with patch.dict(fixture.PINS, {"linux-x64": (4, "0" * 64)}):
            for data in (b"x", b"test", b"extra"):
                file.write_bytes(data)
                with self.assertRaises(ValueError):
                    fixture.verified("linux-x64", file)

    def test_redirects(self):
        for url in ("http://github.com/a", "https://github.com.evil/a",
                    "https://github.com@evil/a"):
            with self.assertRaises(ValueError):
                fixture.Redirect().redirect_request(None, None, 302, "", {}, url)

    @unittest.skipUnless(os.getenv("NOL_DAP_TEST_VSIX"), "operator VSIX")
    def test_operator(self):
        env = self.root / "env"
        source = Path(os.environ["NOL_DAP_TEST_VSIX"])
        with patch.dict(os.environ, {"GITHUB_ENV": str(env)}):
            result = fixture.prepare(self.dest, source, False)
            self.assertFalse(env.exists())
            self.assertEqual(result, fixture.prepare(self.root / "second", source, True))
        values = dict(line.split("=", 1) for line in env.read_text(encoding="utf8").splitlines())
        self.assertEqual(len(values), 5)
        self.assertEqual(values["NOL_DAP_EXTERNAL_TRANSPORT"], "codelldb-reverse")
        for key, suffix in [("NODE", "_EXE"), ("EXTERNAL_ADAPTER", "")]:
            prefix = "NOL_DAP_" + key
            self.assertEqual(fixture.sha(Path(values[prefix + suffix])), values[prefix + "_SHA256"])


if __name__ == "__main__":
    unittest.main()
