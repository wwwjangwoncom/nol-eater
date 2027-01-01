"""Offline integrity verification for locally provisioned npm node_modules."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

MAX_PACKAGES = 300
MAX_FILES = 60_000
MAX_BYTES = 300 * 1024 * 1024
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_link(path: Path) -> bool:
    st = os.lstat(path)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _copy_and_hash(path: Path, destination: Path | None = None) -> tuple[str, int]:
    before=os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or getattr(before,"st_file_attributes",0)&_REPARSE:
        raise ValueError("non-regular or linked tool file")
    flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0)
    fd=os.open(path,flags)
    out=None
    try:
        opened=os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or (before.st_dev,before.st_ino)!=(opened.st_dev,opened.st_ino):
            raise ValueError("tool file identity changed")
        if destination is not None:
            destination.parent.mkdir(parents=True,exist_ok=True)
            out=destination.open("xb")
        h,size=hashlib.sha256(),0
        while chunk:=os.read(fd,65536):
            size+=len(chunk)
            if size>MAX_BYTES:raise ValueError("file cap")
            h.update(chunk)
            if out is not None:out.write(chunk)
        after=os.fstat(fd)
        if (opened.st_size,opened.st_mtime_ns,opened.st_nlink)!=(after.st_size,after.st_mtime_ns,after.st_nlink):
            raise ValueError("tool file changed")
        return h.hexdigest(),size
    finally:
        os.close(fd)
        if out is not None:out.close()


def _sha256_file(path: Path) -> tuple[str,int]:
    return _copy_and_hash(path)


def _safe_rel(raw: str) -> str:
    if "\\" in raw or ":" in raw or raw.startswith("/"):
        raise ValueError(f"Unsafe package path: {raw}")
    parts = PurePosixPath(raw).parts
    if not parts or parts[0] != "node_modules" or ".." in parts or "." in parts:
        raise ValueError(f"Invalid package path: {raw}")
    return "/".join(parts)


def _pkg_digest(pkg_dir: Path,state: list[int],destination: Path | None=None) -> str:
    if _is_link(pkg_dir) or not pkg_dir.is_dir():raise ValueError("invalid package directory")
    h=hashlib.sha256();files=[];estimated=0
    for root,dirs,names in os.walk(pkg_dir,followlinks=False):
        rpath=Path(root);dirs[:]=sorted(d for d in dirs if d!="node_modules")
        for d in dirs:
            if _is_link(rpath/d):raise ValueError("linked package directory")
        for name in sorted(names):
            fp=rpath/name;st=fp.lstat()
            if not stat.S_ISREG(st.st_mode) or _is_link(fp):raise ValueError("nonregular package file")
            files.append(fp);estimated+=st.st_size
            if state[0]+len(files)>MAX_FILES or state[1]+estimated>MAX_BYTES:raise ValueError("package size cap")
    def work(fp):
        rel=fp.relative_to(pkg_dir)
        digest,size=_copy_and_hash(fp,destination/rel if destination else None)
        return f"{rel.as_posix()}|{digest}|{size}\n",size
    # Independent fixed files can be read/copied concurrently while digest order
    # remains canonical and resource limits remain fail-closed.
    entries=[]
    with ThreadPoolExecutor(max_workers=min(8,max(1,len(files)))) as executor:
        for line,size in executor.map(work,files):
            entries.append(line);state[0]+=1;state[1]+=size
            if state[0]>MAX_FILES or state[1]>MAX_BYTES:raise ValueError("package size cap")
    for line in sorted(entries):h.update(line.encode("utf8"))
    return h.hexdigest()


def _scan_node_modules(base: Path, declared: set[str], nm_root: Path) -> None:
    if not nm_root.exists():return
    if _is_link(nm_root) or not nm_root.is_dir():raise ValueError("invalid node_modules")
    for entry in sorted(nm_root.iterdir(), key=lambda p: p.name):
        if entry.name in (".bin", ".package-lock.json"):
            continue
        if _is_link(entry):
            raise ValueError(f"Symlink rejected: {entry}")
        if not entry.is_dir():raise ValueError("undeclared module entry")
        items = sorted(entry.iterdir(), key=lambda p: p.name) if entry.name.startswith("@") else [entry]
        for pkg in items:
            if _is_link(pkg) or not pkg.is_dir():
                raise ValueError(f"Invalid node_modules entry: {pkg}")
            rel = pkg.relative_to(base).as_posix()
            if rel not in declared:
                raise ValueError(f"Undeclared package directory: {rel}")
            _scan_node_modules(base, declared, pkg / "node_modules")


def build_manifest(tool_dir: str | Path) -> dict[str, object]:
    base = Path(tool_dir).resolve()
    lock_path = base / "package-lock.json"
    lock_sha, _ = _sha256_file(lock_path)
    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    raw_pkgs = {_safe_rel(k) for k in lock_data.get("packages", {}) if k}
    if len(raw_pkgs) > MAX_PACKAGES or not raw_pkgs:
        raise ValueError(f"Package count exceeds {MAX_PACKAGES}")
    state = [0, 0]
    packages = {rel: _pkg_digest(base / rel, state) for rel in sorted(raw_pkgs)}
    _scan_node_modules(base, raw_pkgs, base / "node_modules")
    return {"lock_sha256": lock_sha, "packages": packages}


def verify_tools(tool_dir: str | Path, workspace_root: str | Path, expected_manifest_path: str | Path, expected_lock_path: str | Path, private_copy: Path | None=None) -> Path:
    raw=Path(tool_dir)
    if not raw.is_absolute() or _is_link(raw):raise ValueError("explicit trusted tool root required")
    tdir, wroot = raw.resolve(), Path(workspace_root).resolve()
    if tdir == wroot or wroot in tdir.parents:
        raise ValueError("tool_dir must be outside workspace_root")
    exp_manifest = json.loads(Path(expected_manifest_path).resolve().read_text(encoding="utf-8"))
    exp_lock_sha, _ = _sha256_file(Path(expected_lock_path).resolve())
    if exp_manifest.get("lock_sha256") != exp_lock_sha:
        raise ValueError("Expected lock SHA mismatch")
    if private_copy is None:
        if build_manifest(tdir)!=exp_manifest:raise ValueError("Tool directory manifest verification failed")
        return tdir/"node_modules"
    # Copy/hash source bytes in one traversal; independently verify the private copy.
    # Avoid a redundant full source read before copying 5K+ installed module files.
    _scan_node_modules(tdir,set(exp_manifest["packages"]),tdir/"node_modules")
    dest=Path(private_copy);dest.mkdir(mode=0o700,parents=True,exist_ok=False)
    copied_lock,_=_copy_and_hash(tdir/"package-lock.json",dest/"package-lock.json")
    if copied_lock!=exp_lock_sha:raise ValueError("source lock mismatch")
    state=[0,0]
    for rel,expected in exp_manifest["packages"].items():
        if _pkg_digest(tdir/_safe_rel(rel),state,dest/_safe_rel(rel))!=expected:
            raise ValueError("tool package changed while copying")
    if build_manifest(dest)!=exp_manifest:raise ValueError("private tool copy mismatch")
    return dest/"node_modules"
