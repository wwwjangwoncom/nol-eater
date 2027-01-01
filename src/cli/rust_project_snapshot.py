from __future__ import annotations

import hashlib
import os
import stat
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any

from src.ide.workspace import Workspace

MAX_RS_FILES = 1500
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
SKIP_DIRS = frozenset({".git", "target", "node_modules", "vendor"})


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction is not None and isjunction(path):
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse and (getattr(st, "st_file_attributes", 0) & reparse))


def _canonical_project_root(root: str | os.PathLike[str]) -> Path:
    raw = Path(root)
    if not raw.is_absolute():
        raise ValueError("project root must be an explicit absolute path")
    for ancestor in (raw, *raw.parents):
        if _is_link_or_junction(ancestor):
            raise ValueError(f"symlink or junction ancestor rejected: {ancestor}")
    canon = raw.resolve(strict=True)
    if not canon.is_dir():
        raise ValueError("project root must be an existing directory")
    if str(raw) != str(canon):
        raise ValueError("project root must be canonical")
    return canon


def _safe_rel_posix(rel: str) -> str | None:
    if type(rel) is not str or not rel or "\\" in rel or ":" in rel or "\x00" in rel:
        return None
    p = PurePosixPath(rel)
    if p.is_absolute() or any(part in ("", ".", "..") for part in p.parts):
        return None
    return rel if p.as_posix()==rel else None


def _ws_read_exact(ws: Workspace, rel: str) -> tuple[str, str]:
    res = ws.read(rel)
    if isinstance(res, dict):
        text, sha = res["text"], res["sha256"]
    elif isinstance(res, tuple) and len(res) == 2:
        text, sha = res
    else:
        text, sha = res.text, res.sha256
    if not isinstance(text, str) or not isinstance(sha, str):
        raise ValueError(f"invalid Workspace.read result for {rel}")
    actual_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if actual_sha != sha.lower():
        raise ValueError(f"source sha256 mismatch (newline normalization or mutation): {rel}")
    return text, actual_sha


def _checked_child(canon_root: Path, rel: str) -> Path | None:
    full = canon_root.joinpath(*PurePosixPath(rel).parts)
    if _is_link_or_junction(full):
        return None
    try:
        resolved = full.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(canon_root):
        raise ValueError(f"path escapes project root: {rel}")
    return resolved


def project_snapshot(root: str | os.PathLike[str]) -> dict[str, Any]:
    canon_root = _canonical_project_root(root)
    ws = Workspace(str(canon_root))

    records: list[dict[str, str]] = []
    rs_paths: set[str] = set()
    total_bytes = 0
    has_cargo_toml = False
    has_build_rs = False
    has_src_bin = False

    manifest_issues=[]
    stack = [""]; visited_dirs=0
    while stack:
        rel_dir = stack.pop();visited_dirs+=1
        if visited_dirs>10000:raise ValueError("project directory bound")
        entries = sorted(ws.tree(rel_dir)["entries"], key=lambda e: str(e.get("name", "")))
        subdirs: list[str] = []

        for entry in entries:
            name = str(entry.get("name", ""))
            entry_type = str(entry.get("type", "")).lower()
            raw_rel = str(entry.get("path", ""))
            rel = _safe_rel_posix(raw_rel)
            if rel is None:
                manifest_issues.append("unrecognized_path_skipped");continue

            if entry_type in ("dir", "directory"):
                if name.startswith(".") or name in SKIP_DIRS:
                    continue
                if _checked_child(canon_root, rel) is None:
                    continue
                if rel == "src/bin":
                    has_src_bin = True
                subdirs.append(rel)
                continue

            if entry_type != "file":
                if name.endswith(".rs") or name=="Cargo.toml":manifest_issues.append("unsafe_source_link_skipped")
                continue

            if rel == "Cargo.toml":
                if _checked_child(canon_root, rel) is not None:
                    has_cargo_toml = True
                continue
            if rel == "build.rs":
                if _checked_child(canon_root, rel) is not None:
                    has_build_rs = True
                continue
            if not name.endswith(".rs"):
                continue
            if _checked_child(canon_root, rel) is None:
                continue

            if len(records) >= MAX_RS_FILES:
                raise ValueError(f"exceeded max .rs file cap ({MAX_RS_FILES})")
            text, _ = _ws_read_exact(ws, rel)
            size = len(text.encode("utf-8"))
            if total_bytes + size > MAX_SOURCE_BYTES:
                raise ValueError(f"exceeded max source size cap ({MAX_SOURCE_BYTES} bytes)")
            total_bytes += size
            records.append({"path": rel, "source": text})
            rs_paths.add(rel)

        stack.extend(reversed(subdirs))

    manifest_sha256: str | None = None
    roots: list[str] = []

    def _add_issue(code: str) -> None:
        if code not in manifest_issues:
            manifest_issues.append(code)

    def _add_root(candidate: str) -> None:
        safe = _safe_rel_posix(candidate)
        if safe is None or not safe.endswith(".rs") or safe not in rs_paths:
            _add_issue("invalid_manifest_root_path")
            return
        if safe not in roots:
            roots.append(safe)

    cargo_dir = canon_root / ".cargo"
    if cargo_dir.exists() and not _is_link_or_junction(cargo_dir) and cargo_dir.is_dir():
        for cfg_name in ("config.toml", "config"):
            cfg = cargo_dir / cfg_name
            if cfg.exists() and not _is_link_or_junction(cfg) and cfg.is_file():
                _add_issue("cargo_config_unsupported")
                break

    if has_build_rs:
        _add_issue("build_script_unsupported")
    if has_src_bin:
        _add_issue("nonstandard_target_autodiscovery_unsupported")

    if has_cargo_toml:
        manifest_text, manifest_sha256 = _ws_read_exact(ws, "Cargo.toml")
        if len(manifest_text.encode("utf-8")) > MAX_MANIFEST_BYTES:
            _add_issue("manifest_too_large")
        else:
            try:
                manifest = tomllib.loads(manifest_text)
            except tomllib.TOMLDecodeError:
                manifest = None
                _add_issue("manifest_parse_error")

            if isinstance(manifest, dict):
                if "workspace" in manifest:
                    _add_issue("workspace_members_unsupported")
                if any(manifest.get(k) for k in ("dependencies", "dev-dependencies", "build-dependencies")):
                    _add_issue("dependencies_unsupported")
                if "target" in manifest:
                    _add_issue("target_conditional_unsupported")
                pkg = manifest.get("package")
                if isinstance(pkg, dict):
                    if pkg.get("build") not in (None, False):
                        _add_issue("build_script_unsupported")
                    if any(pkg.get(k) is True for k in ("autobins", "autoexamples", "autotests", "autobenches")):
                        _add_issue("nonstandard_target_autodiscovery_unsupported")
                if any(k in manifest for k in ("example", "test", "bench")):
                    _add_issue("nonstandard_target_autodiscovery_unsupported")

                lib = manifest.get("lib")
                if isinstance(lib, dict):
                    if lib.get("proc-macro") is True:
                        _add_issue("proc_macro_unsupported")
                    lib_path = lib.get("path")
                    if isinstance(lib_path, str):
                        _add_root(lib_path)
                    elif "src/lib.rs" in rs_paths:
                        _add_root("src/lib.rs")

                pkg=manifest.get("package",{}) if type(manifest.get("package",{})) is dict else {}
                if not isinstance(lib,dict) and pkg.get("autolib") is not False and "src/lib.rs" in rs_paths:_add_root("src/lib.rs")
                if pkg.get("autobins") is not False and "src/main.rs" in rs_paths:_add_root("src/main.rs")
                bins = manifest.get("bin")
                if isinstance(bins, list):
                    for entry in bins:
                        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                            _add_root(entry["path"])
                        else:
                            _add_issue("nonstandard_target_autodiscovery_unsupported")

    if not roots:
        for default_root in ("src/lib.rs", "src/main.rs"):
            if default_root in rs_paths:
                roots.append(default_root)

    return {
        "records": records,
        "roots": roots,
        "manifest_issues": sorted(set(manifest_issues)),
        "manifest_sha256": manifest_sha256,
    }
