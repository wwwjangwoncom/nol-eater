"""Offline integrity verification for locally provisioned npm node_modules."""
from __future__ import annotations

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


def _sha256_file(path: Path) -> tuple[str, int]:
    if _is_link(path) or not path.is_file():
        raise ValueError(f"Symlink/reparse rejected: {path}")
    h, size = hashlib.sha256(), 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
            size += len(chunk)
            if size>MAX_BYTES:raise ValueError("file cap")
    return h.hexdigest(), size


def _safe_rel(raw: str) -> str:
    if "\\" in raw or ":" in raw or raw.startswith("/"):
        raise ValueError(f"Unsafe package path: {raw}")
    parts = PurePosixPath(raw).parts
    if not parts or parts[0] != "node_modules" or ".." in parts or "." in parts:
        raise ValueError(f"Invalid package path: {raw}")
    return "/".join(parts)


def _pkg_digest(pkg_dir: Path, state: list[int]) -> str:
    if _is_link(pkg_dir) or not pkg_dir.is_dir():
        raise ValueError(f"Invalid package dir: {pkg_dir}")
    h = hashlib.sha256()
    entries: list[str] = []
    for root, dirs, files in os.walk(pkg_dir, followlinks=False):
        rpath = Path(root)
        dirs[:] = sorted(d for d in dirs if d != "node_modules")
        for d in dirs:
            if _is_link(rpath / d):
                raise ValueError(f"Symlink dir rejected: {rpath / d}")
        for name in sorted(files):
            fp = rpath / name
            digest, size = _sha256_file(fp)
            state[0] += 1
            state[1] += size
            if state[0] > MAX_FILES or state[1] > MAX_BYTES:
                raise ValueError("Package file or byte limit exceeded")
            entries.append(f"{fp.relative_to(pkg_dir).as_posix()}|{digest}|{size}\n")
    for line in sorted(entries):
        h.update(line.encode("utf-8"))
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


def verify_tools(tool_dir: str | Path, workspace_root: str | Path, expected_manifest_path: str | Path, expected_lock_path: str | Path) -> Path:
    raw=Path(tool_dir)
    if not raw.is_absolute() or _is_link(raw):raise ValueError("explicit trusted tool root required")
    tdir, wroot = raw.resolve(), Path(workspace_root).resolve()
    if tdir == wroot or wroot in tdir.parents:
        raise ValueError("tool_dir must be outside workspace_root")
    exp_manifest = json.loads(Path(expected_manifest_path).resolve().read_text(encoding="utf-8"))
    exp_lock_sha, _ = _sha256_file(Path(expected_lock_path).resolve())
    if exp_manifest.get("lock_sha256") != exp_lock_sha:
        raise ValueError("Expected lock SHA mismatch")
    actual = build_manifest(tdir)
    if actual != exp_manifest:
        raise ValueError("Tool directory manifest verification failed")
    return tdir / "node_modules"
