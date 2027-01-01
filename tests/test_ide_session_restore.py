"""Synthetic tests for opt-in IDE session recovery.

All data is synthetic and lives in temporary directories; the state directory
is always a sibling of (never inside) the workspace.  Credential-looking
strings are assembled at runtime and are not real credentials.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "ide"
sys.path.insert(0, str(SRC))
from workspace import Workspace  # noqa: E402
import session_restore  # noqa: E402
from session_restore import SessionStore  # noqa: E402

FAKE_PEM = "-----BEGIN " + "PRIVATE KEY-----\nSYNTHETICNOTAKEY\n"
FAKE_TOKEN = "gh" + "p_" + "Q" * 36


def layout(**kw):
    base = {"sidebar": "medium", "terminal": "small", "explorer": True, "git": False,
            "terminalOpen": False, "innovations": False, "theme": "dark", "autosave": False}
    base.update(kw)
    return base


def tab(path, sha, draft=None, **kw):
    t = {"path": path, "original_sha256": sha, "selection": [{"anchor": 0, "head": 3}],
         "scrollTop": 10, "scrollLeft": 0}
    if draft is not None:
        t["draft_text"] = draft
    t.update(kw)
    return t


def state(*tabs, active=""):
    return {"schema": "nol.ide-session.v1", "tabs": list(tabs), "active": active, "layout": layout()}


class SessionRestoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="nolsess")
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.wsdir = self.base / "ws"
        self.wsdir.mkdir()
        self.statedir = self.base / "state"
        self.content = b"print(1)\n"
        (self.wsdir / "a.py").write_bytes(self.content)
        self.sha = hashlib.sha256(self.content).hexdigest()

    def store(self, wsdir=None):
        return SessionStore(Workspace(wsdir or self.wsdir), state_dir=str(self.statedir))

    def state_files(self):
        return [p for p in self.statedir.iterdir() if p.name.endswith(".session")]

    def snapshot(self):
        return {str(p.relative_to(self.wsdir)): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in sorted(self.wsdir.rglob("*"))}

    # ---------------------------------------------------------------- basics
    def test_missing_then_roundtrip_across_restart(self):
        s = self.store()
        first = s.load()
        self.assertEqual(first, {"status": "missing", "revision": None, "state": None,
                                 "skipped": [], "conflicts": []})
        st = state(tab("a.py", self.sha, draft="print(2)\n", scrollTop=12.5), active="a.py")
        saved = s.save(st, None)
        self.assertEqual(saved["status"], "saved")
        self.assertRegex(saved["revision"], r"^[0-9a-f]{64}$")
        self.assertEqual(saved["skipped"], [])
        del s  # simulate restart by recreating every object
        loaded = self.store().load()
        self.assertEqual(loaded["status"], "ok")
        self.assertEqual(loaded["revision"], saved["revision"])
        self.assertEqual(loaded["state"], st)
        self.assertEqual(loaded["conflicts"], [])
        self.assertEqual(len(self.state_files()), 1)

    def test_killed_process_state_and_lock_recover(self):
        st = state(tab("a.py", self.sha, draft="print(3)\n"), active="a.py")
        code = textwrap.dedent("""
            import json, os, sys
            sys.path.insert(0, sys.argv[1])
            from workspace import Workspace
            from session_restore import SessionStore
            s = SessionStore(Workspace(sys.argv[2]), state_dir=sys.argv[3])
            r = s.save(json.loads(sys.argv[4]), None)
            print(r["revision"], flush=True)
            with s._locked():
                os._exit(0)  # die while holding the lock; no cleanup runs
        """)
        p = subprocess.run([sys.executable, "-B", "-c", code, str(SRC), str(self.wsdir),
                            str(self.statedir), json.dumps(st)],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        rev = p.stdout.strip()
        s = self.store()
        loaded = s.load()
        self.assertEqual((loaded["status"], loaded["revision"], loaded["state"]), ("ok", rev, st))
        self.assertEqual(s.save(state(), rev)["status"], "saved")

    def test_workspaces_are_isolated_by_key(self):
        other = self.base / "ws2"
        other.mkdir()
        (other / "a.py").write_bytes(self.content)
        self.store().save(state(tab("a.py", self.sha, draft="one")), None)
        self.assertEqual(self.store(other).load()["status"], "missing")
        self.assertEqual(len(self.state_files()), 1)

    # ------------------------------------------------------------------- CAS
    def test_stale_revision_conflicts(self):
        s1, s2 = self.store(), self.store()
        r1 = s1.save(state(tab("a.py", self.sha, draft="v1")), None)["revision"]
        r2 = s2.save(state(tab("a.py", self.sha, draft="v2")), r1)
        self.assertEqual(r2["status"], "saved")
        stale = s1.save(state(tab("a.py", self.sha, draft="v3")), r1)
        self.assertEqual(stale["status"], "conflict")
        self.assertEqual(stale["revision"], r2["revision"])
        self.assertEqual(s1.save(state(), None)["status"], "conflict")
        self.assertEqual(self.store().load()["state"]["tabs"][0]["draft_text"], "v2")
        with self.assertRaises(ValueError):
            s1.save(state(), "not-a-revision")

    def test_identical_state_gets_fresh_revision(self):
        s = self.store()
        r1 = s.save(state(), None)["revision"]
        r2 = s.save(state(), r1)["revision"]
        self.assertNotEqual(r1, r2)

    def test_lock_contention_fails_closed(self):
        s1, s2 = self.store(), self.store()
        s2.lock_timeout = 0.2
        with s1._locked():
            with self.assertRaises(TimeoutError):
                s2.save(state(), None)
        self.assertEqual(s2.save(state(), None)["status"], "saved")

    def test_clear(self):
        s = self.store()
        self.assertEqual(s.clear(None), {"status": "missing", "revision": None})
        rev = s.save(state(tab("a.py", self.sha, draft="x")), None)["revision"]
        self.assertEqual(s.clear("0" * 64)["status"], "conflict")
        self.assertEqual(s.clear(None)["status"], "conflict")
        cleared=s.clear(rev)
        self.assertEqual(cleared["status"],"cleared")
        self.assertNotEqual(cleared["revision"],rev)
        self.assertIsNotNone(cleared["revision"])
        after=self.store().load()
        self.assertEqual(after["status"],"missing")
        self.assertIsNone(after["state"])
        self.assertEqual(after["revision"],cleared["revision"])
        self.assertEqual(s.save(state(),None)["status"],"conflict") # null ABA
        self.assertEqual(s.save(state(),rev)["status"],"conflict") # stale prior writer
        self.assertEqual(s.save(state(),cleared["revision"])["status"],"saved")


    # ------------------------------------------------------------ validation
    def test_forbidden_paths_skipped_without_echo(self):
        bad = ["../x.py", "/etc/passwd", "C:/Windows/win.ini", "sub\\a.py", ".env",
               "config/secrets.yaml", "NUL.txt", "id_rsa", "a.py/../a.py", ".git/config",
               str(self.wsdir / "a.py").replace("\\", "/")]
        st = state(tab("a.py", self.sha), *[tab(p, self.sha, draft="d") for p in bad],
                   active=bad[1])
        r = self.store().save(st, None)
        self.assertEqual(r["status"], "saved")
        self.assertEqual(r["skipped"], [{"path": None, "reason": "forbidden_path"}] * len(bad))
        dumped = json.dumps(r)
        for p in bad:
            self.assertNotIn(p, dumped)
        loaded = self.store().load()["state"]
        self.assertEqual([t["path"] for t in loaded["tabs"]], ["a.py"])
        self.assertEqual(loaded["active"], "")
        raw = self.state_files()[0].read_bytes()
        self.assertNotIn(str(self.base).encode(), raw)
        self.assertNotIn(str(self.base).replace("\\", "\\\\").encode(), raw)

    def test_state_dir_inside_workspace_rejected(self):
        with self.assertRaises(PermissionError):
            SessionStore(Workspace(self.wsdir), state_dir=str(self.wsdir / "state"))
        with self.assertRaises(PermissionError):
            SessionStore(Workspace(self.wsdir), state_dir=str(self.wsdir))
        with self.assertRaises(ValueError):
            SessionStore(Workspace(self.wsdir), state_dir="relative/state")
        self.assertFalse((self.wsdir / "state").exists())

    def test_default_base_is_absolute_user_location(self):
        base = session_restore._default_base()
        self.assertTrue(os.path.isabs(base))
        self.assertFalse(session_restore._inside(base, self.wsdir))

    def test_unknown_keys_and_bounds_rejected(self):
        s = self.store()
        secret = FAKE_TOKEN
        cases = [
            {**state(), "credentials": secret},
            state(tab("a.py", self.sha, token=secret)),
            {**state(), "layout": layout(apiKey=secret)},
            {**state(), "schema": "other"},
            {**state(), "layout": layout(theme="neon")},
            {**state(), "layout": layout(explorer=1)},
            state(tab("a.py", self.sha, scrollTop=float("nan"))),
            state(tab("a.py", self.sha, selection=[{"anchor": True, "head": 0}])),
            state(tab("a.py", self.sha, selection=[{"anchor": -1, "head": 0}])),
            state(tab("a.py", "A" * 64)),
            state(*[tab("a.py", self.sha) for _ in range(33)]),
            state(tab("a.py", self.sha, draft="x" * (256 * 1024 + 1))),
            state(tab("a.py", self.sha, draft="\u00e9" * (128 * 1024 + 1))),
            state(*[tab("a.py", self.sha, draft="x" * (250 * 1024)) for _ in range(5)]),
            state(tab("a.py", self.sha, draft="\ud800")),
        ]
        for bad in cases:
            with self.assertRaises(ValueError) as cm:
                s.save(bad, None)
            self.assertNotIn(secret, str(cm.exception))
        self.assertEqual(s.load()["status"], "missing")

    def test_credential_draft_and_content_skipped(self):
        (self.wsdir / "cfg.py").write_text('API = "' + FAKE_TOKEN + '"\n', encoding="utf-8")
        (self.wsdir / "b.py").write_bytes(b"x = 1\n")
        bsha = hashlib.sha256(b"x = 1\n").hexdigest()
        st = state(tab("a.py", self.sha, draft="ok = 1\n" + FAKE_PEM),
                   tab("cfg.py", self.sha),
                   tab("b.py", bsha, draft="password = 'hunter2hunter2'\n"),
                   active="a.py")
        r = self.store().save(st, None)
        self.assertEqual(r["skipped"], [{"path": "a.py", "reason": "credential_draft"},
                                        {"path": "cfg.py", "reason": "credential_content"},
                                        {"path": "b.py", "reason": "credential_draft"}])
        dumped = json.dumps(r)
        for s in (FAKE_TOKEN, "PRIVATE KEY", "hunter2"):
            self.assertNotIn(s, dumped)
        loaded = self.store().load()
        self.assertEqual(loaded["state"]["tabs"], [])
        self.assertEqual(loaded["state"]["active"], "")
        self.assertNotIn(FAKE_TOKEN, json.dumps(loaded))
        raw = self.state_files()[0].read_bytes()
        self.assertNotIn(b"PRIVATE KEY", raw)
        self.assertNotIn(FAKE_TOKEN.encode(), raw)

    def test_binary_unreadable_duplicate_skipped(self):
        (self.wsdir / "img.bin").write_bytes(b"\x89PNG\x00\xff\xfe")
        (self.wsdir / "nul-byte.txt").write_bytes(b"a\x00b")
        st = state(tab("a.py", self.sha), tab("a.py", self.sha), tab("img.bin", self.sha),
                   tab("nul-byte.txt", self.sha), tab("gone.py", self.sha), tab("a.py", self.sha, draft="\x00"))
        r = self.store().save(st, None)
        self.assertEqual(r["skipped"], [{"path": "a.py", "reason": "duplicate"},
                                        {"path": "img.bin", "reason": "binary"},
                                        {"path": "nul-byte.txt", "reason": "binary"},
                                        {"path": "gone.py", "reason": "missing"},
                                        {"path": "a.py", "reason": "duplicate"}])

    # ------------------------------------------------- conflicts / no writes
    def test_external_change_reported_and_workspace_never_written(self):
        s = self.store()
        rev = s.save(state(tab("a.py", self.sha, draft="draft\n"), active="a.py"), None)["revision"]
        (self.wsdir / "a.py").write_bytes(b"print('external')\n")
        before = self.snapshot()
        loaded = self.store().load()
        self.assertEqual(loaded["status"], "ok")
        self.assertEqual(loaded["state"]["tabs"][0]["draft_text"], "draft\n")
        self.assertEqual(loaded["state"]["tabs"][0]["original_sha256"], self.sha)
        self.assertEqual(loaded["conflicts"], [{
            "path": "a.py", "reason": "changed",
            "current_sha256": hashlib.sha256(b"print('external')\n").hexdigest()}])
        rev = self.store().save(loaded["state"], rev)["revision"]
        self.store().clear(rev)
        self.assertEqual(self.snapshot(), before)

    def test_deleted_file_with_draft_is_conflict_not_loss(self):
        s = self.store()
        s.save(state(tab("a.py", self.sha, draft="keep\n")), None)
        (self.wsdir / "a.py").unlink()
        loaded = s.load()
        self.assertEqual(loaded["conflicts"], [{"path": "a.py", "reason": "missing"}])
        self.assertEqual(loaded["state"]["tabs"][0]["draft_text"], "keep\n")
        self.assertEqual(list(self.wsdir.iterdir()), [])

    # -------------------------------------------------------- corrupt data
    def test_corrupt_data_fails_closed(self):
        s = self.store()
        s.save(state(tab("a.py", self.sha, draft="x")), None)
        f = self.state_files()[0]
        good = f.read_bytes()
        variants = [b"garbage", good[:-7], good[:12], b""]
        if os.name == "nt":
            flipped = bytearray(good)
            flipped[len(good) // 2] ^= 0xFF
            variants.append(bytes(flipped))
        else:
            magic = b"NOLSESS1P\n"
            body = json.loads(good[len(magic):])
            body["state"]["tabs"][0]["token"] = "x"
            variants.append(magic + json.dumps(body).encode())
            body = json.loads(good[len(magic):])
            body["key"] = "0" * 64
            variants.append(magic + json.dumps(body).encode())
        for data in variants:
            f.write_bytes(data)
            r = self.store().load()
            self.assertEqual(r["status"], "corrupt")
            self.assertIsNone(r["state"])
            self.assertRegex(r["revision"], r"^[0-9a-f]{64}$")
            self.assertEqual(s.save(state(), None)["status"], "conflict")
        self.assertEqual(s.clear(r["revision"])["status"], "cleared")
        self.assertEqual(s.load()["status"], "missing")

    def test_state_file_bound_to_workspace_key(self):
        other = self.base / "ws2"
        other.mkdir()
        (other / "a.py").write_bytes(self.content)
        self.store().save(state(tab("a.py", self.sha, draft="secretless")), None)
        src = self.state_files()[0]
        target = self.statedir / self.store(other)._state_name
        target.write_bytes(src.read_bytes())
        if os.name != "nt":
            os.chmod(target, 0o600)
        self.assertEqual(self.store(other).load()["status"], "corrupt")

    # ----------------------------------------------------- platform storage
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_windows_state_is_dpapi_encrypted(self):
        self.store().save(state(tab("a.py", self.sha, draft="VISIBLE-MARKER-123")), None)
        raw = self.state_files()[0].read_bytes()
        self.assertNotIn(b"VISIBLE-MARKER-123", raw)
        self.assertNotIn(b"nol.ide-session.v1", raw)
        self.assertNotIn(b"a.py", raw)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_posix_permissions_and_links(self):
        s = self.store()
        s.save(state(tab("a.py", self.sha, draft="x")), None)
        self.assertEqual(self.statedir.stat().st_mode & 0o777, 0o700)
        f = self.state_files()[0]
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        link = self.base / "hard"
        os.link(f, link)
        with self.assertRaises(PermissionError):
            s.load()
        os.unlink(link)
        self.assertEqual(s.load()["status"], "ok")
        os.chmod(f, 0o644)
        with self.assertRaises(PermissionError):
            s.load()
        os.chmod(f, 0o600)
        decoy = self.base / "decoy"
        decoy.write_bytes(f.read_bytes())
        os.chmod(decoy, 0o600)
        f.unlink()
        os.symlink(decoy, f)
        with self.assertRaises(PermissionError):
            s.load()
        with self.assertRaises(PermissionError):
            s.clear(None)
        f.unlink()
        os.chmod(self.statedir, 0o755)
        with self.assertRaises(PermissionError):
            s.load()
        os.chmod(self.statedir, 0o700)
        linked = self.base / "linked-state"
        os.symlink(self.statedir, linked)
        s2 = SessionStore(Workspace(self.wsdir), state_dir=str(linked))  # canonicalized
        self.assertEqual(s2.load()["status"], "missing")


if __name__ == "__main__":
    unittest.main()
