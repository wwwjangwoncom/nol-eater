import ast
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
INDEX_CAP = 100_000
RESULT_CAP = 100
GIT_TIMEOUT = 15
_SECRET = re.compile(
    r"^(?:\.git|\.ssh|\.aws|\.azure|\.gnupg|\.kube|\.docker|\.config|"
    r"\.npmrc|\.pypirc|\.netrc|\.git-credentials|\.env(?:[._-].*)?|"
    r"id_(?:rsa|dsa|ecdsa|ed25519)(?:\..*)?|"
    r"(?:.*[._-])?(?:secrets?|credentials?|passwords?|tokens?|"
    r"private[_-]?keys?|api[_-]?keys?|service[_-]?accounts?)(?:[._-].*)?|"
    r".*\.(?:pem|key|pfx|p12|jks|keystore|kdbx))$", re.I
)
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.I)
_LANG = {
    ".py": "python", ".pyw": "python", ".rs": "rust", ".js": "javascript",
    ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".html": "html", ".css": "css", ".json": "json", ".md": "markdown",
    ".go": "go", ".java": "java", ".c": "c", ".cpp": "cpp", ".toml": "toml", ".nol":"nol",
}


class Workspace:
    _lock = threading.RLock()
    index_cap = INDEX_CAP
    max_bytes = MAX_BYTES

    def __init__(self, root):
        root = Path(root)
        if ".." in root.parts:
            raise ValueError("Invalid root")
        self.root = root.absolute()
        for p in (*reversed(self.root.parents), self.root):
            if self._kind(p) != "directory" or _SECRET.fullmatch(p.name):
                raise PermissionError("Unsafe workspace root")
        self._index = None
        self._dirs = {}
        self._truncated = False

    @staticmethod
    def _kind(p):
        s = p.lstat()
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            raise PermissionError("Links and reparse points are forbidden")
        if stat.S_ISDIR(s.st_mode):
            return "directory"
        if stat.S_ISREG(s.st_mode) and s.st_nlink == 1:
            return "file"
        raise PermissionError("Unsupported file type")

    @staticmethod
    def _valid(name):
        return (name not in ("", ".", "..") and not name.endswith((" ", "."))
                and not re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
                and not _SECRET.fullmatch(name) and not _DEVICE.fullmatch(name)
                and not re.search(r"~[0-9]",name)
                and not name.startswith(".workspace-tmp-"))

    def _path(self, path, missing=False):
        if not isinstance(path, str):
            raise TypeError("Expected a relative path")
        parts = path.split("/") if path else []
        p = self.root
        for ancestor in (*reversed(p.parents), p):
            if self._kind(ancestor) != "directory":
                raise NotADirectoryError(str(ancestor))
        for i, name in enumerate(parts):
            if not self._valid(name):
                raise PermissionError("Forbidden path")
            p = p / name
            try:
                kind = self._kind(p)
            except FileNotFoundError:
                if missing and i == len(parts) - 1:
                    return p
                raise
            if i < len(parts) - 1 and kind != "directory":
                raise NotADirectoryError(path)
        return p

    def tree(self, path=""):
        p = self._path(path)
        entries = []
        with os.scandir(p) as items:
            for item in items:
                if not self._valid(item.name):
                    continue
                try:
                    kind = self._kind(Path(item.path))
                except OSError:
                    continue
                rel = f"{path}/{item.name}" if path else item.name
                entries.append({"name": item.name, "path": rel, "type": kind})
        entries.sort(key=lambda e: (e["type"], e["name"].casefold(), e["name"]))
        return {"path": path, "entries": entries}

    @contextmanager
    def _parent_fd(self,path):
        """POSIX component-wise no-follow; Windows uses identity checks separately."""
        if os.name=="nt":
            yield None;return
        parts=path.split("/")
        if not parts or any(not self._valid(x) for x in parts):raise PermissionError("Forbidden path")
        # Start at filesystem root and walk workspace + relative parent components.
        fd=os.open(self.root.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            for component in (*self.root.parts[1:],*parts[:-1]):
                nxt=os.open(component,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                os.close(fd);fd=nxt
            yield fd
        finally:os.close(fd)

    @staticmethod
    def _identity(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_nlink)

    def read(self, path):
        p = self._path(path)
        if self._kind(p) != "file":raise IsADirectoryError(path)
        before=p.lstat()
        with self._parent_fd(path) as parent:
            if parent is None:
                fd=os.open(p,os.O_RDONLY|getattr(os,"O_BINARY",0))
            else:fd=os.open(p.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
            try:
                observed=os.fstat(fd)
                if not stat.S_ISREG(observed.st_mode) or self._identity(before)!=self._identity(observed) or observed.st_nlink!=1:raise PermissionError("File identity changed")
                if self._identity(self._path(path).lstat())!=self._identity(observed):raise PermissionError("File path changed")
                with os.fdopen(fd,"rb",closefd=False) as f:data=f.read(MAX_BYTES+1)
                if self._identity(os.fstat(fd))!=self._identity(observed):raise PermissionError("File changed during read")
            finally:os.close(fd)
        if len(data)>MAX_BYTES:raise ValueError("File too large")
        return {"path":path,"text":data.decode("utf-8"),"sha256":hashlib.sha256(data).hexdigest()}

    def write(self, path, text, expected_sha256):
        if not isinstance(text, str) or len(text) > MAX_BYTES:
            raise ValueError("Invalid or oversized text")
        data = text.encode("utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError("File too large")
        with self._lock:
            p = self._path(path, missing=expected_sha256 is None)
            if expected_sha256 is None:
                if p.exists():
                    raise FileExistsError(path)
            elif self.read(path)["sha256"] != expected_sha256:
                raise ValueError("SHA256 conflict")
            parent_before=p.parent.lstat()
            fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".workspace-tmp-")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                if self._identity(parent_before)[:2]!=self._identity(self._path(path,missing=True).parent.lstat())[:2]:raise PermissionError("Parent path changed")
                if expected_sha256 is not None and self.read(path)["sha256"]!=expected_sha256:raise ValueError("SHA256 conflict")
                with self._parent_fd(path) as parent:
                    if parent is not None and self._identity(os.fstat(parent))[:2]!=self._identity(parent_before)[:2]:raise PermissionError("Parent identity changed")
                    if expected_sha256 is None:
                        if parent is None:os.link(tmp,p)
                        else:os.link(Path(tmp).name,p.name,src_dir_fd=parent,dst_dir_fd=parent,follow_symlinks=False)
                        Path(tmp).unlink()
                    else:
                        os.chmod(tmp, stat.S_IMODE(p.stat().st_mode) & 0o777)
                        if parent is None:os.replace(tmp,p)
                        else:os.replace(Path(tmp).name,p.name,src_dir_fd=parent,dst_dir_fd=parent)
                if self._index is not None and path not in self._index and len(self._index)<INDEX_CAP:self._index.append(path)
            finally:
                Path(tmp).unlink(missing_ok=True)
            return {"path": path, "text": text, "sha256": hashlib.sha256(data).hexdigest()}

    def rescan(self):
        with self._lock:
            index,pending,cache=[],[""],{}
            while pending and len(index)<INDEX_CAP:
                rel=pending.pop()
                try:
                    folder=self._path(rel);stamp=folder.stat().st_mtime_ns
                    old=self._dirs.get(rel)
                    entries=old[1] if old and old[0]==stamp else self.tree(rel)["entries"]
                except OSError:continue
                cache[rel]=(stamp,entries)
                pending.extend(e["path"] for e in reversed(entries) if e["type"]=="directory")
                index.extend(e["path"] for e in entries if e["type"]=="file")
            self._truncated=bool(pending or len(index)>INDEX_CAP)
            self._dirs=cache;self._index=index[:INDEX_CAP]
            return len(self._index)

    def search(self, q):
        if not isinstance(q, str) or len(q) > 256:
            raise ValueError("Invalid query")
        with self._lock:
            self.rescan()
            index = self._index
        q, hits = q.casefold(), []
        for path in index:
            s, pos, score = path.casefold(), -1, 0
            for char in q:
                i = s.find(char, pos + 1)
                if i < 0:
                    break
                score += 10 + 8 * (i == pos + 1) + 5 * (i == 0 or s[i-1] in "/._-")
                pos = i
            else:
                hits.append((len(s) + pos - score - 30 * (q in s.rsplit("/", 1)[-1]), path))
        return {"results": [{"path": p, "score": -n} for n, p in sorted(hits)[:RESULT_CAP]],
                "indexed": len(index),"truncated":self._truncated}

    def language(self, path):
        try:
            from languages import analyze
            result=analyze(path,self.read(path)["text"])
            return {**result,"backend":result["engine"]}
        except ImportError:pass
        lang = _LANG.get(self._path(path).suffix.lower(), "plaintext")
        return {"language": lang, "backend": "ast.parse" if lang == "python" else "HOLD"}

    def diagnostics(self, path):
        try:
            from languages import analyze
            result=analyze(path,self.read(path)["text"])
            result["diagnostics"]=[{"path":path,**r} for r in result.get("diagnostics",[])]
            return result
        except ImportError:pass
        if self.language(path)["backend"] == "HOLD":
            return {"diagnostics": [], "status": "HOLD"}
        try:
            ast.parse(self.read(path)["text"], filename=path)
        except SyntaxError as e:
            return {"diagnostics": [{"path": path, "line": e.lineno or 1,
                                     "column": e.offset or 1, "message": e.msg}]}
        return {"diagnostics": []}

    def git(self, action, paths=None, message=None, branch=None):
        with self._lock:return self._git(action,paths,message,branch)

    def _git(self, action, paths=None, message=None, branch=None):
        commands = {"status": ["status", "--short"], "diff": ["diff", "--no-ext-diff", "--no-textconv"],
                    "staged_diff": ["diff", "--cached", "--no-ext-diff", "--no-textconv"],
                    "stage": ["add"], "switch":["switch"], "unstage": ["restore", "--staged"], "branch": ["branch", "--list"],
                    "commit": ["commit", "--no-gpg-sign", "--no-verify"]}
        if action not in commands or self._kind(self._path("") / ".git") != "directory":
            raise ValueError("Invalid action or repository")
        args = commands[action]
        if paths is not None and (not isinstance(paths, list) or len(paths) > 256):
            raise ValueError("Invalid paths")
        if action in ("stage", "unstage","commit") and not paths:
            raise ValueError("Explicit paths required")
        for p in paths or []:
            if not p or p.startswith("-") or self._path(p, True).is_dir():
                raise ValueError("Expected a safe file path")
        if action == "commit":
            if not isinstance(message, str) or not message.strip() or len(message) > 4096:
                raise ValueError("Invalid commit message")
            args += ["-m", message]
        if action=="switch" and branch is None:raise ValueError("Branch required")
        if action in ("branch","switch") and branch is not None:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_/-]{0,127}", branch):
                raise ValueError("Invalid branch")
            args = ["branch", "--no-track", branch] if action=="branch" else ["switch",branch]
        if paths:
            if action in ("branch","switch"):
                raise ValueError("Unexpected paths")
            if action!="commit":args += ["--", *paths]
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP") if k in os.environ}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
                   GIT_LITERAL_PATHSPECS="1", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
        cmd = [shutil.which("git") or "git", "--no-pager", "-c", "core.hooksPath=" + os.devnull,
               "-c", "core.fsmonitor=false", "-c", "submodule.recurse=false", "-c", "gc.auto=0"]
        try:
            # Local repo config may itself register executable filters or commands.
            # Refuse unsafe config rather than invoking external clean/smudge helpers.
            conf=subprocess.run(cmd+["config","--local","--no-includes","--name-only","--list"],cwd=self.root,env=env,capture_output=True,timeout=GIT_TIMEOUT)
            if conf.returncode or any(re.match(r"(?i)(filter\.|include\.|includeif\.|diff\.|core\.sshcommand|core\.worktree|core\.fsmonitor|extensions\.worktreeconfig|credential\.|remote\..*\.uploadpack)",k) for k in conf.stdout.decode("utf8","replace").splitlines()):
                raise PermissionError("Unsafe Git configuration")
            if action=="commit":
                staged=subprocess.run(cmd+["diff","--cached","--name-only","-z","--no-ext-diff","--no-textconv"],cwd=self.root,env=env,capture_output=True,timeout=GIT_TIMEOUT,check=True)
                actual={k for k in staged.stdout.decode("utf8","strict").split("\x00") if k}
                if actual!=set(paths):raise ValueError("Staged set differs from explicitly selected commit files")
            if action in ("diff","staged_diff") and not paths:
                listed=subprocess.run(cmd+["ls-files","-z"],cwd=self.root,env=env,capture_output=True,timeout=GIT_TIMEOUT,check=True)
                safe=[k for k in listed.stdout.decode("utf8","replace").split("\x00") if k and all(self._valid(x) for x in k.split("/"))]
                if not safe:return {"output":"","exit_code":0}
                if len(safe)>1000:raise ValueError("Select explicit files for large Git diff")
                args+=["--",*safe]
            r = subprocess.run(cmd + args, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=GIT_TIMEOUT)
            return {"output": r.stdout.decode("utf-8", "replace"), "exit_code": r.returncode}
        except subprocess.TimeoutExpired:
            return {"output": "Git timed out", "exit_code": 124}
