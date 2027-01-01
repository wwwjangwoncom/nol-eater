"""Opt-in local session recovery for the NOL IDE.

Only construct a ``SessionStore`` after the user has explicitly opted in.

Security model (deliberately conservative, fail closed):

* State lives outside the workspace, under the real per-user LocalAppData
  (Windows, resolved with SHGetKnownFolderPath, not environment variables) or
  the account home data directory (POSIX, resolved with ``pwd``).  A state
  directory inside the workspace is refused.
* Each workspace maps to a key derived from the SHA-256 of its canonical root.
  No absolute path is ever stored; tabs are workspace-relative paths only.
* Windows: the whole serialized JSON is encrypted with DPAPI (CurrentUser,
  bound to the workspace key through optional entropy).  If DPAPI is not
  available the store refuses to work.  POSIX: private 0700 directories and
  0600 files owned by the current user; links, hard links and non-regular
  files are refused.
* Writes are atomic (O_EXCL temp file, fsync, replace) and guarded by a
  per-workspace OS lock (msvcrt.locking / fcntl.flock) that the OS releases
  when a process dies, so a killed process cannot leave a stale lock.  Every
  write or clear is a compare-and-swap on the current revision.
* Drafts are stored only as proposals.  This module never writes workspace
  files.  Tabs whose path, file content or draft look like credentials are
  dropped.  Pattern matching can NOT detect every secret: it is a best-effort
  filter, not a guarantee.  Reports name only validated relative paths and
  reason codes, never file or draft text.
"""
import hashlib
import json
import math
import os
import re
import secrets
import stat
import threading
import time
from contextlib import contextmanager
from pathlib import Path

__all__ = ["SessionStore", "SCHEMA"]

SCHEMA = "nol.ide-session.v1"
_FORMAT = "nol.ide-session-store.v1"
MAX_TABS = 32
MAX_DRAFT_TOTAL = 1024 * 1024
MAX_DRAFT_TAB = 256 * 1024
MAX_PATH = 1024
MAX_SELECTIONS = 64
MAX_OFFSET = 2 ** 31 - 1
MAX_SCROLL = 1e9
MAX_PLAIN = 8 * 1024 * 1024
MAX_FILE = MAX_PLAIN + 64 * 1024
_MAGIC_DPAPI = b"NOLSESS1D\n"
_MAGIC_PLAIN = b"NOLSESS1P\n"
_REPARSE = 0x400
_NT = os.name == "nt"

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX32 = re.compile(r"[0-9a-f]{32}")
_SIZES = frozenset({"small", "medium", "large"})
_LAYOUT_ENUM = {"sidebar": _SIZES, "terminal": _SIZES, "theme": frozenset({"light", "dark"})}
_LAYOUT_BOOL = frozenset({"explorer", "git", "terminalOpen", "innovations", "autosave"})
_LAYOUT_KEYS = frozenset(_LAYOUT_ENUM) | _LAYOUT_BOOL
_STATE_KEYS = frozenset({"schema", "tabs", "active", "layout"})
_TAB_REQUIRED = frozenset({"path", "original_sha256", "selection", "scrollTop", "scrollLeft"})
_TAB_ALLOWED = _TAB_REQUIRED | {"draft_text"}

_BAD_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$)(?:\..*)?$", re.I)
# Mirrors (and is stricter than) the Workspace private-name filter.
_NAME_SECRET = re.compile(r"""(?ix)
    (?:^|[._-])(?:secrets?|credentials?|creds?|passwords?|passwd|passphrases?|
        tokens?|api[_-]?keys?|access[_-]?keys?|private[_-]?keys?|client[_-]?secrets?|
        service[_-]?accounts?|htpasswd|pgpass|kubeconfig|keystores?|keychains?|
        wallets?|shadow)(?:$|[._-])
  | ^\.(?:git|ssh|aws|azure|gnupg|kube|docker|config|gcloud|npmrc|pypirc|netrc|
        pgpass|git-credentials|env|envrc|bash_history|zsh_history|python_history|
        psql_history|mysql_history)(?:$|[._-])
  | ^(?:id_[a-z0-9]+|known_hosts|authorized_keys)(?:$|\.)
  | \.(?:pem|key|p12|pfx|p8|ppk|jks|kdbx|keystore|asc|gpg|pgp|ovpn|tfstate|
        tfvars|sqlite3?|db)(?:$|\.)
""")
_CONTENT_SECRET = re.compile(r"""(?x)
    -----BEGIN[ A-Z0-9]*PRIVATE[ ]KEY(?:[ ]BLOCK)?-----
  | -----BEGIN[ ](?:OPENSSH|RSA|DSA|EC|PGP|ENCRYPTED)[ A-Z]*-----
  | \b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|AIPA)[0-9A-Z]{16}\b
  | \bgh[pousr]_[A-Za-z0-9]{30,}
  | \bgithub_pat_[A-Za-z0-9_]{20,}
  | \bglpat-[A-Za-z0-9_-]{20,}
  | \bxox[abposr]-[A-Za-z0-9-]{10,}
  | \bAIza[0-9A-Za-z_-]{35}
  | \b(?:sk|rk|pk)_(?:live|test)_[0-9A-Za-z]{16,}
  | \bsk-[A-Za-z0-9_-]{20,}
  | \bnpm_[A-Za-z0-9]{36}
  | \beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}
  | [A-Za-z][A-Za-z0-9+.-]*://[^/\s:@'"]+:[^/\s@'"]+@
  | (?i:\bauthorization\s*[:=]\s*["']?(?:bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,})
  | (?i:(?:password|passwd|pwd|passphrase|secret|token|api[_-]?key|access[_-]?key|
        private[_-]?key|client[_-]?secret|auth[_-]?token|credential)s?["']?\s*
        (?:=>|[:=])\s*["'][^"'\s]{6,}["'])
  | (?m:^[ \t]*(?:export[ \t]+)?[A-Za-z0-9_]*(?i:password|passwd|secret|token|
        api_?key|access_?key|private_?key|credential)[A-Za-z0-9_]*[ \t]*=[ \t]*
        [^\s\#'"]{6,})
""")


class _Corrupt(Exception):
    pass


def _fail(message):
    raise ValueError(message)


# ---------------------------------------------------------------- validation
def _check_text(value, limit):
    if type(value) is not str or len(value) > limit:
        _fail("Invalid session string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        _fail("Invalid session string")


def _normalize(state):
    """Strict structural validation; returns a fresh copy with known keys only."""
    if type(state) is not dict or set(state) != _STATE_KEYS:
        _fail("Invalid session state keys")
    if state["schema"] != SCHEMA:
        _fail("Unsupported session schema")
    tabs = state["tabs"]
    if type(tabs) is not list or len(tabs) > MAX_TABS:
        _fail("Invalid or too many tabs")
    out, total = [], 0
    for tab in tabs:
        if type(tab) is not dict or not _TAB_REQUIRED <= set(tab) or not set(tab) <= _TAB_ALLOWED:
            _fail("Invalid tab keys")
        _check_text(tab["path"], MAX_PATH)
        if not tab["path"]:
            _fail("Invalid tab path")
        sha = tab["original_sha256"]
        if type(sha) is not str or not _HEX64.fullmatch(sha):
            _fail("Invalid original_sha256")
        clean = {"path": tab["path"], "original_sha256": sha}
        if "draft_text" in tab:
            draft = tab["draft_text"]
            if type(draft) is not str or len(draft) > MAX_DRAFT_TAB:
                _fail("Invalid or oversized draft")
            try:
                size = len(draft.encode("utf-8"))
            except UnicodeEncodeError:
                _fail("Invalid draft encoding")
            if size > MAX_DRAFT_TAB:
                _fail("Oversized draft")
            total += size
            clean["draft_text"] = draft
        selection = tab["selection"]
        if type(selection) is not list or len(selection) > MAX_SELECTIONS:
            _fail("Invalid selection")
        ranges = []
        for item in selection:
            if type(item) is not dict or set(item) != {"anchor", "head"}:
                _fail("Invalid selection range")
            for k in ("anchor", "head"):
                if type(item[k]) is not int or not 0 <= item[k] <= MAX_OFFSET:
                    _fail("Invalid selection offset")
            ranges.append({"anchor": item["anchor"], "head": item["head"]})
        clean["selection"] = ranges
        for k in ("scrollTop", "scrollLeft"):
            v = tab[k]
            if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= MAX_SCROLL:
                _fail("Invalid scroll offset")
            clean[k] = v
        out.append(clean)
    if total > MAX_DRAFT_TOTAL:
        _fail("Drafts exceed total size limit")
    _check_text(state["active"], MAX_PATH)
    layout = state["layout"]
    if type(layout) is not dict or set(layout) != _LAYOUT_KEYS:
        _fail("Invalid layout keys")
    for k, allowed in _LAYOUT_ENUM.items():
        if type(layout[k]) is not str or layout[k] not in allowed:
            _fail("Invalid layout value")
    for k in _LAYOUT_BOOL:
        if type(layout[k]) is not bool:
            _fail("Invalid layout flag")
    return {"schema": SCHEMA, "tabs": out, "active": state["active"],
            "layout": {k: layout[k] for k in sorted(_LAYOUT_KEYS)}}


def _safe_rel(path):
    """Workspace-relative, forward-slash, no credential-like component."""
    if type(path) is not str or not 0 < len(path) <= MAX_PATH:
        return False
    if path.startswith("/") or "\\" in path or ":" in path:
        return False
    for name in path.split("/"):
        if (name in ("", ".", "..") or len(name) > 255 or name.endswith((" ", "."))
                or _BAD_CHARS.search(name) or _DEVICE.fullmatch(name)
                or re.search(r"~[0-9]", name) or name.startswith(".workspace-tmp-")
                or _NAME_SECRET.search(name)):
            return False
    return True


def _looks_secret(text):
    return bool(_CONTENT_SECRET.search(text))


def _check_revision(rev):
    if rev is not None and (type(rev) is not str or not _HEX64.fullmatch(rev)):
        _fail("Invalid expected_revision")


def _revision(blob):
    return hashlib.sha256(b"nol.ide-session.rev\x00" + blob).hexdigest()


def _strict_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("Duplicate key")
        out[k] = v
    return out


def _reject_constant(_):
    raise ValueError("Non-finite number")


# ------------------------------------------------------------ platform bits
class _DPAPI:
    """CryptProtectData / CryptUnprotectData, CurrentUser scope, via ctypes."""
    _UI_FORBIDDEN = 0x1

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

        self._c, self._Blob = ctypes, Blob
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        pblob = ctypes.POINTER(Blob)
        self._protect = crypt32.CryptProtectData
        self._protect.argtypes = [pblob, wintypes.LPCWSTR, pblob, ctypes.c_void_p,
                                  ctypes.c_void_p, wintypes.DWORD, pblob]
        self._protect.restype = wintypes.BOOL
        self._unprotect = crypt32.CryptUnprotectData
        self._unprotect.argtypes = [pblob, ctypes.POINTER(wintypes.LPWSTR), pblob, ctypes.c_void_p,
                                    ctypes.c_void_p, wintypes.DWORD, pblob]
        self._unprotect.restype = wintypes.BOOL
        self._free = kernel32.LocalFree
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = ctypes.c_void_p

    def _blob(self, data):
        c = self._c
        buf = (c.c_ubyte * len(data)).from_buffer_copy(data)
        return self._Blob(len(data), c.cast(buf, c.POINTER(c.c_ubyte))), buf

    def _call(self, fn, data, entropy):
        c = self._c
        if not data or not entropy:
            raise OSError("DPAPI input must not be empty")
        inp, _keep1 = self._blob(data)
        ent, _keep2 = self._blob(entropy)
        out = self._Blob()
        if not fn(c.byref(inp), None, c.byref(ent), None, None, self._UI_FORBIDDEN, c.byref(out)):
            raise OSError(c.get_last_error(), "DPAPI operation failed")
        try:
            return c.string_at(out.pbData, out.cbData)
        finally:
            if out.pbData:
                self._free(c.cast(out.pbData, c.c_void_p))

    def protect(self, data, entropy):
        return self._call(self._protect, data, entropy)

    def unprotect(self, data, entropy):
        return self._call(self._unprotect, data, entropy)


def _default_base():
    """Real per-user data directory (not derived from spoofable env vars)."""
    if _NT:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                        ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

        local_app_data = GUID(0xF1B32785, 0x6FBA, 0x4FCF,
                              (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91))
        fn = ctypes.WinDLL("shell32").SHGetKnownFolderPath
        fn.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                       ctypes.POINTER(ctypes.c_void_p)]
        fn.restype = ctypes.c_long
        free = ctypes.WinDLL("ole32").CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = None
        out = ctypes.c_void_p()
        hr = fn(ctypes.byref(local_app_data), 0, None, ctypes.byref(out))
        try:
            if hr != 0 or not out.value:
                raise PermissionError("LocalAppData is unavailable")
            base = ctypes.wstring_at(out.value)
        finally:
            if out.value:
                free(out.value)
    else:
        import pwd
        base = os.path.join(pwd.getpwuid(os.geteuid()).pw_dir, ".local", "share")
    if not os.path.isabs(base):
        raise PermissionError("User data directory is not absolute")
    return base


def _check_dir_stat(st, strict):
    if (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE
            or not stat.S_ISDIR(st.st_mode)):
        raise PermissionError("Unsafe state directory (link, reparse point or not a directory)")
    if not _NT:
        uid = os.geteuid()
        if strict:
            if st.st_uid != uid or st.st_mode & 0o077:
                raise PermissionError("State directory must be 0700 and owned by the current user")
        elif st.st_uid not in (uid, 0) or (st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX):
            raise PermissionError("Unsafe state directory ancestor")


def _check_file_stat(st):
    if (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE
            or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
        raise PermissionError("Unsafe session file (link, hard link or non-regular)")
    if not _NT and (st.st_uid != os.geteuid() or st.st_mode & 0o077):
        raise PermissionError("Session file must be 0600 and owned by the current user")


def _inside(child, parent):
    c, p = os.path.normcase(str(child)), os.path.normcase(str(parent))
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:
        return False


class _PosixDir:
    """Directory handle reached component-wise with O_NOFOLLOW; ops use dir_fd."""

    def __init__(self, path):
        fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in path.parts[1:]:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = nxt
            _check_dir_stat(os.fstat(fd), True)
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd

    def lstat(self, name):
        return os.stat(name, dir_fd=self.fd, follow_symlinks=False)

    def open(self, name, flags, mode=0o600):
        return os.open(name, flags | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), mode, dir_fd=self.fd)

    def replace(self, src, dst):
        os.replace(src, dst, src_dir_fd=self.fd, dst_dir_fd=self.fd)

    def unlink(self, name):
        os.unlink(name, dir_fd=self.fd)

    def names(self):
        return os.listdir(self.fd)

    def sync(self):
        os.fsync(self.fd)

    def close(self):
        os.close(self.fd)


class _WinDir:
    """Path based; every open is verified by lstat/fstat identity."""

    def __init__(self, path, verify):
        verify()
        self.path = path

    def lstat(self, name):
        return os.lstat(self.path / name)

    def open(self, name, flags, mode=0o600):
        return os.open(self.path / name, flags | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0), mode)

    def replace(self, src, dst):
        os.replace(self.path / src, self.path / dst)

    def unlink(self, name):
        os.unlink(self.path / name)

    def names(self):
        return os.listdir(self.path)

    def sync(self):
        pass

    def close(self):
        pass


def _open_checked(d, name, flags):
    pre = None
    try:
        pre = d.lstat(name)
    except FileNotFoundError:
        if not flags & os.O_CREAT:
            raise
    if pre is not None:
        _check_file_stat(pre)
    fd = d.open(name, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        _check_file_stat(st)
        post = d.lstat(name)
        _check_file_stat(post)
        ident = (st.st_dev, st.st_ino)
        if (post.st_dev, post.st_ino) != ident or (pre is not None and (pre.st_dev, pre.st_ino) != ident):
            raise PermissionError("Session file identity changed")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _lock_fd(fd):
    if _NT:
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd):
    if _NT:
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


# --------------------------------------------------------------------- store
class SessionStore:
    """Per-workspace, opt-in recovery of IDE tabs, drafts and layout.

    load()  -> {status: ok|missing|corrupt, revision, state, skipped, conflicts}
    save(state, expected_revision) -> {status: saved|conflict, revision, skipped}
    clear(expected_revision) -> {status: cleared|missing|conflict, revision}
    Clear replaces the prior state with a content-free revision tombstone to prevent ABA.

    ``save`` raises ValueError for structurally invalid state (unknown keys,
    bounds, types).  Unsafe storage raises PermissionError; a busy lock raises
    TimeoutError.  Messages never contain state values.
    """
    lock_timeout = 5.0

    def __init__(self, workspace, state_dir=None):
        root = getattr(workspace, "root", None)
        if not isinstance(root, (str, os.PathLike)) or not callable(getattr(workspace, "read", None)):
            raise TypeError("Expected a Workspace")
        self._ws = workspace
        ws_root = os.path.realpath(os.fspath(root))
        canonical = os.path.normcase(ws_root)
        self._key = hashlib.sha256(("nol.ide-session.v1\x00" + canonical).encode("utf-8", "surrogatepass")).hexdigest()
        self._entropy = ("nol.ide-session.v1:" + self._key).encode("ascii")
        if state_dir is None:
            session_dir, strict = Path(os.path.realpath(_default_base())) / "nol-ide" / "sessions-v1", 2
        else:
            if not isinstance(state_dir, (str, os.PathLike)) or not os.path.isabs(os.fspath(state_dir)):
                raise ValueError("state_dir must be an absolute path")
            session_dir, strict = Path(os.path.realpath(os.fspath(state_dir))), 1
        if _inside(session_dir, ws_root) or _inside(ws_root, session_dir):
            raise PermissionError("Session state must be stored outside the workspace")
        self._dpapi = None
        if _NT:
            try:
                self._dpapi = _DPAPI()
            except (OSError, AttributeError) as exc:
                raise RuntimeError("Windows DPAPI unavailable; session recovery disabled") from exc
        self._dir = session_dir
        self._strict = strict
        self._prepare()
        self._state_name = self._key + ".session"
        self._lock_name = self._key + ".lock"
        self._tmp_prefix = "." + self._key + "."
        self._tlock = threading.Lock()

    # -- directories
    def _chain(self):
        return [*reversed(self._dir.parents), self._dir]

    def _prepare(self):
        chain = self._chain()
        first_strict = len(chain) - self._strict
        for i, p in enumerate(chain):
            created = False
            try:
                st = os.lstat(p)
            except FileNotFoundError:
                if i == 0:
                    raise PermissionError("State directory root missing")
                try:
                    os.mkdir(p, 0o700)
                    created = True
                except FileExistsError:
                    pass
                st = os.lstat(p)
            _check_dir_stat(st, i >= first_strict or created)

    def _verify(self):
        chain = self._chain()
        first_strict = len(chain) - self._strict
        for i, p in enumerate(chain):
            _check_dir_stat(os.lstat(p), i >= first_strict)

    def _open_dir(self):
        return _WinDir(self._dir, self._verify) if _NT else _PosixDir(self._dir)

    @contextmanager
    def _locked(self):
        with self._tlock:
            d = self._open_dir()
            try:
                fd = _open_checked(d, self._lock_name, os.O_RDWR | os.O_CREAT)
                try:
                    deadline = time.monotonic() + self.lock_timeout
                    while True:
                        try:
                            _lock_fd(fd)
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                raise TimeoutError("Session store is locked by another process") from None
                            time.sleep(0.02)
                    try:
                        yield d
                    finally:
                        _unlock_fd(fd)
                finally:
                    os.close(fd)
            finally:
                d.close()

    # -- file primitives (call under lock)
    def _read_current(self, d):
        try:
            fd = _open_checked(d, self._state_name, os.O_RDONLY)
        except FileNotFoundError:
            return None
        try:
            chunks, size = [], 0
            while size <= MAX_FILE:
                chunk = os.read(fd, min(1 << 20, MAX_FILE + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def _cleanup(self, d):
        try:
            names = d.names()
        except OSError:
            return
        for name in names:
            if name.startswith(self._tmp_prefix) and name.endswith(".tmp"):
                try:
                    st = d.lstat(name)
                    if stat.S_ISREG(st.st_mode) and not getattr(st, "st_file_attributes", 0) & _REPARSE:
                        d.unlink(name)
                except OSError:
                    pass

    def _write(self, d, blob):
        tmp = self._tmp_prefix + secrets.token_hex(8) + ".tmp"
        fd = d.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            try:
                _check_file_stat(os.fstat(fd))
                view = memoryview(blob)
                while view:
                    view = view[os.write(fd, view):]
                os.fsync(fd)
            finally:
                os.close(fd)
            d.replace(tmp, self._state_name)
            d.sync()
        except BaseException:
            try:
                d.unlink(tmp)
            except OSError:
                pass
            raise

    # -- serialization
    def _encode(self, state):
        payload = {"format": _FORMAT, "key": self._key, "nonce": secrets.token_hex(16), "state": state}
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                         allow_nan=False).encode("utf-8")
        if len(raw) > MAX_PLAIN:
            _fail("Session state too large")
        if _NT:
            return _MAGIC_DPAPI + self._dpapi.protect(raw, self._entropy)
        return _MAGIC_PLAIN + raw

    def _decode(self, data):
        magic = _MAGIC_DPAPI if _NT else _MAGIC_PLAIN
        if len(data) > MAX_FILE or not data.startswith(magic):
            raise _Corrupt()
        body = data[len(magic):]
        if _NT:
            try:
                body = self._dpapi.unprotect(body, self._entropy)
            except OSError:
                raise _Corrupt() from None
        if len(body) > MAX_PLAIN:
            raise _Corrupt()
        try:
            payload = json.loads(body.decode("utf-8"), object_pairs_hook=_strict_pairs,
                                 parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            raise _Corrupt() from None
        if (type(payload) is not dict or set(payload) != {"format", "key", "nonce", "state"}
                or payload["format"] != _FORMAT or payload["key"] != self._key
                or type(payload["nonce"]) is not str or not _HEX32.fullmatch(payload["nonce"])):
            raise _Corrupt()
        if payload["state"] is None:
            return None  # content-free clear tombstone, still revision-bound
        try:
            return _normalize(payload["state"])
        except (ValueError, TypeError):
            raise _Corrupt() from None

    # -- workspace screening (read-only)
    def _screen(self, state, for_load):
        kept, skipped, conflicts, seen = [], [], [], set()
        for tab in state["tabs"]:
            path = tab["path"]
            if not _safe_rel(path):
                skipped.append({"path": None, "reason": "forbidden_path"})
                continue
            ident = path.casefold() if _NT else path
            if ident in seen:
                skipped.append({"path": path, "reason": "duplicate"})
                continue
            draft = tab.get("draft_text")
            if draft is not None:
                if "\x00" in draft:
                    skipped.append({"path": path, "reason": "binary_draft"})
                    continue
                if _looks_secret(draft):
                    skipped.append({"path": path, "reason": "credential_draft"})
                    continue
            try:
                current = self._ws.read(path)
                text, sha = current["text"], current["sha256"]
                if type(text) is not str or type(sha) is not str:
                    raise ValueError("Unexpected read result")
            except FileNotFoundError:
                if for_load and draft is not None:
                    seen.add(ident)
                    kept.append(tab)
                    conflicts.append({"path": path, "reason": "missing"})
                else:
                    skipped.append({"path": path, "reason": "missing"})
                continue
            except UnicodeDecodeError:
                skipped.append({"path": path, "reason": "binary"})
                continue
            except (OSError, ValueError, TypeError, KeyError):
                skipped.append({"path": path, "reason": "unreadable"})
                continue
            if "\x00" in text:
                skipped.append({"path": path, "reason": "binary"})
                continue
            if _looks_secret(text):
                skipped.append({"path": path, "reason": "credential_content"})
                continue
            if for_load and sha != tab["original_sha256"]:
                conflicts.append({"path": path, "reason": "changed", "current_sha256": sha})
            seen.add(ident)
            kept.append(tab)
        paths = {t["path"] for t in kept}
        active = state["active"] if state["active"] in paths else ""
        return {**state, "tabs": kept, "active": active}, skipped, conflicts

    # -- public API
    def load(self):
        with self._locked() as d:
            data = self._read_current(d)
        if data is None:
            return {"status": "missing", "revision": None, "state": None, "skipped": [], "conflicts": []}
        rev = _revision(data)
        try:
            state = self._decode(data)
        except _Corrupt:
            return {"status": "corrupt", "revision": rev, "state": None, "skipped": [], "conflicts": []}
        if state is None:
            return {"status": "missing", "revision": rev, "state": None, "skipped": [], "conflicts": []}
        state, skipped, conflicts = self._screen(state, True)
        return {"status": "ok", "revision": rev, "state": state, "skipped": skipped, "conflicts": conflicts}

    def save(self, state, expected_revision):
        _check_revision(expected_revision)
        clean, skipped, _ = self._screen(_normalize(state), False)
        blob = self._encode(clean)
        with self._locked() as d:
            current = self._read_current(d)
            current_rev = None if current is None else _revision(current)
            if current_rev != expected_revision:
                return {"status": "conflict", "revision": current_rev, "skipped": skipped}
            self._cleanup(d)
            self._write(d, blob)
        return {"status": "saved", "revision": _revision(blob), "skipped": skipped}

    def clear(self, expected_revision):
        _check_revision(expected_revision)
        with self._locked() as d:
            current = self._read_current(d)
            if current is None:
                if expected_revision is not None:
                    return {"status": "conflict", "revision": None}
                return {"status": "missing", "revision": None}
            rev = _revision(current)
            if rev != expected_revision:
                return {"status": "conflict", "revision": rev}
            # Remove every prior draft byte from the live record atomically while
            # keeping a new non-content revision so a stale null writer cannot resurrect it.
            tombstone = self._encode(None)
            self._cleanup(d)
            self._write(d, tombstone)
        return {"status": "cleared", "revision": _revision(tombstone)}
