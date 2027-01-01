from __future__ import annotations

import hashlib
import json
import os
import posixpath
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from . import rust_ast_facts,rust_module_graph
from src.ide.lsp_rust_provider import rust_executable,RUST_ANALYZER_SHA256

MAX_FILES = 1500
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_FILE_BYTES = 256 * 1024
MAX_STDOUT_BYTES = 32 * 1024 * 1024
PARSE_TIMEOUT_SECONDS = 15.0
GRAPH_NODE_ID = "rust.module_file_graph.v1"
_WINDOWS_SHARING_WINERRORS = (32, 33)
_CLEANUP_MAX_ATTEMPTS = 8
_CLEANUP_DEADLINE_SECONDS = 1.0
_CLEANUP_INITIAL_BACKOFF_SECONDS = 0.01




class RustImportHostError(RuntimeError):
    """Fail-closed host error without leaking raw source, AST, or stderr."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _canonical_json_sha256(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return _sha256_bytes(payload)


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze_value(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_value(v) for v in value)
    if isinstance(value, tuple):
        return tuple(_freeze_value(v) for v in value)
    return value


def _thaw_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _thaw_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw_value(v) for v in value]
    return value


def _validate_canonical_rs_path(raw_path: Any) -> str:
    if not rust_module_graph._is_valid_rel_rs_path(raw_path):
        raise RustImportHostError("Invalid path: expected non-empty string")
    if "\\" in raw_path or "\x00" in raw_path:
        raise RustImportHostError("Invalid path: non-canonical separator or NUL byte")
    if raw_path.startswith("/") or (len(raw_path) >= 2 and raw_path[1] == ":"):
        raise RustImportHostError("Invalid path: must be relative")
    parts = raw_path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise RustImportHostError("Invalid path: traversal or empty segment")
    normalized = posixpath.normpath(raw_path)
    if normalized != raw_path:
        raise RustImportHostError("Invalid path: not in canonical form")
    pure = PurePosixPath(raw_path)
    if pure.suffix != ".rs":
        raise RustImportHostError("Invalid path: expected .rs file")
    return raw_path


def _validate_roots(roots: Iterable[Any]) -> tuple[str, ...]:
    if type(roots) not in (list,tuple) or not roots or len(roots)>256:raise RustImportHostError("Invalid root list")
    validated: list[str] = []
    seen_lower: set[str] = set()
    for root in roots:
        if not rust_module_graph._is_valid_rel_rs_path(root):
            raise RustImportHostError("Invalid root: expected non-empty string")
        if "\\" in root or "\x00" in root or root.startswith("/"):
            raise RustImportHostError("Invalid root: non-canonical format")
        parts = root.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise RustImportHostError("Invalid root: traversal or empty segment")
        if posixpath.normpath(root) != root:
            raise RustImportHostError("Invalid root: not in canonical form")
        lowered = root.lower()
        if lowered in seen_lower:
            raise RustImportHostError("Invalid root: case-aliased duplicate")
        seen_lower.add(lowered)
        validated.append(root)
    return tuple(validated)


def _sanitized_env(private_dir: Path) -> dict[str, str]:
    private_str = str(private_dir)
    env: dict[str, str] = {
        "HOME": private_str,
        "TEMP": private_str,
        "TMP": private_str,
        "PATH": str(private_dir),
    }
    if os.name=="nt":
        for key in ("SYSTEMROOT","WINDIR"):
            if key in os.environ:env[key]=os.environ[key]
    return env


class RustImportSession:
    """Isolated, fail-closed host session for Rust AST fact extraction and module graph building."""

    def __init__(
        self,
        parser_artifact: str | Path,
        workspace_root: str | Path | None = None,
    ) -> None:
        artifact_path = Path(parser_artifact)
        if not artifact_path.is_absolute():
            raise RustImportHostError("parser_artifact must be an absolute path")

        resolved_workspace: Path | None = None
        if workspace_root is not None:
            ws_path = Path(workspace_root)
            if not ws_path.is_absolute():
                raise RustImportHostError("workspace_root must be an absolute path when supplied")
            resolved_workspace = ws_path.resolve()
            if artifact_path.resolve().is_relative_to(resolved_workspace):
                raise RustImportHostError("parser_artifact must be outside workspace_root")

        self._temp_dir_obj = tempfile.TemporaryDirectory(prefix="rust_import_host_")
        self._closed = False
        self._cache={}
        self._graph_history={}
        try:
            self._private_dir = Path(self._temp_dir_obj.name).resolve()
            self._exe_path = Path(
                rust_executable(artifact_path, resolved_workspace or self._private_dir, self._private_dir)
            ).resolve()
            if not self._exe_path.is_file():
                raise RustImportHostError("Pinned rust parser executable not found after extraction")
            self._exe_sha256 = _sha256_file(self._exe_path)
            if os.name=="nt" and self._exe_sha256!=RUST_ANALYZER_SHA256:raise RustImportHostError("pinned executable digest mismatch")
            self._env = _sanitized_env(self._private_dir)
            import nol
            loaded=nol.automation_registry()
            catalog=nol.ref_modules()["nol_ref_catalog"].catalog(loaded)
            ids=(rust_module_graph.GRAPH_ID,rust_module_graph.IMPACT_ID)
            _,self._verify_nodes=nol.ref_session_runner(loaded,{n:catalog[n] for n in ids})
            self._registered_graph_module=loaded[ids[0]][0]
        except Exception:
            self.close()
            raise

    def __enter__(self) -> RustImportSession:
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close session, clear state, and remove private directory."""
        self._closed = True
        cache = getattr(self, "_cache", None)
        if cache is not None:
            cache.clear()
        graph_history = getattr(self, "_graph_history", None)
        if graph_history is not None:
            graph_history.clear()

        temp_dir_obj = getattr(self, "_temp_dir_obj", None)
        if temp_dir_obj is None:
            return

        private_dir = getattr(self, "_private_dir", None)
        exe_path = getattr(self, "_exe_path", None)
        # The already-pinned resolved exe and the original TemporaryDirectory
        # spelling may differ on Windows (e.g. RUNNER~1 versus long username).
        # Compare both known lexical paths; never open the locked file to resolve.
        def path_key(path):return os.path.normcase(os.path.abspath(os.fsdecode(path)))
        expected_exes=({path_key(exe_path),path_key(Path(temp_dir_obj.name)/Path(exe_path).name)}
                       if exe_path is not None else set())
        target_dir=Path(private_dir) if private_dir is not None else Path(temp_dir_obj.name)

        deadline = time.monotonic() + _CLEANUP_DEADLINE_SECONDS
        delay = _CLEANUP_INITIAL_BACKOFF_SECONDS

        for attempt in range(_CLEANUP_MAX_ATTEMPTS):
            try:
                temp_dir_obj.cleanup()
            except OSError as exc:
                is_retryable_win_sharing = (
                    os.name == "nt"
                    and getattr(exc, "winerror", None) in _WINDOWS_SHARING_WINERRORS
                    and exc.filename is not None
                    and path_key(exc.filename) in expected_exes
                )
                if not is_retryable_win_sharing:
                    raise
                remaining = deadline - time.monotonic()
                if attempt + 1 >= _CLEANUP_MAX_ATTEMPTS or remaining <= 0:
                    raise
                time.sleep(min(delay, remaining))
                delay *= 2
            else:
                if target_dir.exists():
                    raise OSError("Private parser directory still exists after cleanup")
                self._temp_dir_obj = None
                return

    def _run_parser(self, source_bytes: bytes) -> dict[str, Any]:
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")

        with tempfile.TemporaryFile() as stdout_tmp:
            try:
                proc = subprocess.run(
                    [str(self._exe_path), "parse", "--json"],
                    input=source_bytes,
                    stdout=stdout_tmp,
                    stderr=subprocess.DEVNULL,
                    cwd=str(self._private_dir),
                    env=self._env,
                    shell=False,
                    timeout=PARSE_TIMEOUT_SECONDS,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise RustImportHostError("Rust parser timed out") from exc
            except OSError as exc:
                raise RustImportHostError("Failed to execute rust parser") from exc

            if proc.returncode != 0:
                raise RustImportHostError(f"Rust parser exited with status {proc.returncode}")

            stdout_tmp.seek(0, os.SEEK_END)
            size = stdout_tmp.tell()
            if size > MAX_STDOUT_BYTES:
                raise RustImportHostError("Rust parser output exceeded 32 MiB cap")
            stdout_tmp.seek(0)
            raw_out = stdout_tmp.read()

        try:
            parsed = json.loads(raw_out.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RustImportHostError("Rust parser produced invalid JSON output") from exc

        if type(parsed) is not dict or parsed.get("kind")!="SOURCE_FILE" or type(parsed.get("end")) is not list or not parsed["end"] or parsed["end"][0]!=len(source_bytes):
            raise RustImportHostError("Rust parser output must be a JSON object")
        return parsed,_sha256_bytes(raw_out)

    def index(
        self,
        records: Sequence[Mapping[str, Any]],
        roots: Iterable[str],
        configuration=None,
    ) -> dict[str, Any]:
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")

        if _sha256_file(self._exe_path)!=self._exe_sha256:raise RustImportHostError("parser private identity changed")
        t0 = time.perf_counter()
        validated_roots = _validate_roots(roots)

        if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
            raise RustImportHostError("records must be a sequence")
        if len(records) > MAX_FILES:
            raise RustImportHostError(f"records count exceeds limit of {MAX_FILES}")

        normalized_records: list[tuple[str, bytes, str]] = []
        seen_paths_lower: set[str] = set()
        total_bytes = 0

        for rec in records:
            if type(rec) is not dict or set(rec)!={"path","source"}:
                raise RustImportHostError("Each record must be a mapping")
            path = _validate_canonical_rs_path(rec.get("path"))
            lowered = path.lower()
            if lowered in seen_paths_lower:
                raise RustImportHostError("Duplicate or case-aliased path in records")
            seen_paths_lower.add(lowered)

            source = rec.get("source")
            if not isinstance(source, str):
                raise RustImportHostError("Record source must be a UTF-8 string")
            source_bytes = source.encode("utf-8")
            file_len = len(source_bytes)
            if file_len > MAX_FILE_BYTES:
                raise RustImportHostError("File source exceeds 256 KiB limit")
            total_bytes += file_len
            if total_bytes > MAX_TOTAL_BYTES:
                raise RustImportHostError("Total source size exceeds 16 MiB limit")

            source_sha256 = _sha256_bytes(source_bytes)
            normalized_records.append((path, source_bytes, source_sha256))

        staged_cache: dict[tuple[str, str], Any] = {}
        observations: list[dict[str, Any]] = []
        parsed_paths: list[str] = []
        reused_paths: list[str] = []
        parse_evidence=[]

        for path, source_bytes, source_sha256 in sorted(normalized_records):
            cache_key = (path, source_sha256)
            if cache_key in self._cache:
                frozen_obs,ast_sha=self._cache[cache_key]
                observations.append(_thaw_value(frozen_obs))
                staged_cache[cache_key]=(frozen_obs,ast_sha)
                parse_evidence.append({"path":path,"source_sha256":source_sha256,"ast_output_sha256":ast_sha})
                reused_paths.append(path)
                continue

            raw_ast,ast_sha = self._run_parser(source_bytes)
            extracted = rust_ast_facts.extract(raw_ast)
            if not isinstance(extracted, dict):
                raise RustImportHostError("rust_ast_facts.extract must return a dict")
            extracted_obs = dict(extracted)
            extracted_obs["path"] = path
            extracted_obs["source_sha256"] = source_sha256

            staged_cache[cache_key] = (_freeze_value(extracted_obs),ast_sha)
            parse_evidence.append({"path":path,"source_sha256":source_sha256,"ast_output_sha256":ast_sha})
            observations.append(extracted_obs)
            parsed_paths.append(path)

        # Atomic cache update only after all records succeed.

        self._verify_nodes()
        graph_result = self._registered_graph_module.run(
            GRAPH_NODE_ID,
            {
                "observations": observations,
                "roots": list(validated_roots),
                "configuration":configuration if configuration is not None else {"manifest_sha256":None,"issues":[]},
            },
        )
        if (type(graph_result) is not dict or set(graph_result)!={"status","graph","graph_sha256","full_semantic_impact_status","runtime_llm_calls","external_actions","result_sha256"}
            or type(graph_result["graph"]) is not dict or graph_result["status"] not in {"READY_MODULE_SCOPE","HOLD"}
            or graph_result["full_semantic_impact_status"]!="HOLD"
            or any(type(graph_result[k]) is not int or graph_result[k]!=0 for k in ("runtime_llm_calls","external_actions"))):
            raise RustImportHostError("rust_module_graph.run returned invalid result")
        graph=graph_result["graph"]
        graph_sha256=_canonical_json_sha256(graph)
        if graph_sha256!=graph_result["graph_sha256"] or _canonical_json_sha256({k:v for k,v in graph_result.items() if k!="result_sha256"})!=graph_result["result_sha256"]:
            raise RustImportHostError("registered Rust graph receipt digest mismatch")
        stable_output = {
            **graph_result,
            "parsed_paths": parsed_paths,
            "reused_paths": reused_paths,
            "parse_count": len(parsed_paths),
            "parser_exe_sha256": self._exe_sha256,
            "execution_backend":"source_pinned_registered_leaf_host",
        }
        evidence={"parser_exe_sha256":self._exe_sha256,"files":parse_evidence}
        grouped={}
        for issue in graph["issues"]:
            key=(issue["kind"],issue["reason"]);grouped[key]=grouped.get(key,0)+1
        group_rows=[{"kind":k,"reason":reason,"count":count} for (k,reason),count in sorted(grouped.items())]
        sealed=_freeze_value(graph_result)
        # Only publish cache/history after actual receipt integrity is checked.
        self._cache=staged_cache
        self._graph_history[graph_sha256]=sealed
        while len(self._graph_history)>16:self._graph_history.pop(next(iter(self._graph_history)))
        output_sha256 = graph_result["result_sha256"]

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            **stable_output,
            "graph_sha256": graph_sha256,
            "output_sha256": output_sha256,
            "parse_evidence":evidence,"parse_evidence_sha256":_canonical_json_sha256(evidence),
            "issue_summary":group_rows,
            "volatile": {
                "elapsed_ms": elapsed_ms,
            },
        }

    def export_cache(self) -> dict[str, Any]:
        """Export local trusted-cache entries for portability across fresh sessions.

        Status: portability helper only; not a security proof or provenance guarantee.
        Next index() always reads/hashes current source and runs pure graph validation,
        reusing facts only on exact (path, source_sha256) match.
        """
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")
        logic_parts = []
        for mod_file in (rust_ast_facts.__file__, rust_module_graph.__file__, __file__):
            raw = Path(mod_file).read_bytes().replace(b"\r\n", b"\n")
            logic_parts.append(_sha256_bytes(raw))
        logic_sha256 = _sha256_bytes(":".join(logic_parts).encode("utf-8"))
        records = []
        for (path, source_sha256), (frozen_obs, ast_sha) in sorted(self._cache.items()):
            records.append(
                {
                    "path": path,
                    "source_sha256": source_sha256,
                    "ast_output_sha256": ast_sha,
                    "facts": _thaw_value(frozen_obs),
                }
            )
        if len(records) > MAX_FILES:
            raise RustImportHostError(f"cache records count exceeds limit of {MAX_FILES}")
        cache = {
            "schema_version": "rust_import_cache.v1",
            "parser_exe_sha256": self._exe_sha256,
            "logic_sha256": logic_sha256,
            "records": records,
        }
        payload = json.dumps(cache, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
        if len(payload) > 32 * 1024 * 1024:
            raise RustImportHostError("serialized cache exceeds 32 MiB limit")
        return cache

    def load_cache(self, cache: Mapping[str, Any], expected_sha256: str) -> None:
        """Load a previously exported local trusted cache into an empty fresh session.

        Status: portability helper only; not a security proof or provenance guarantee.
        Next index() always reads/hashes current source and runs pure graph validation,
        reusing facts only on exact (path, source_sha256) match.
        """
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")
        if self._cache or self._graph_history:
            raise RustImportHostError("load_cache is only allowed on an empty fresh session")
        hex_chars = frozenset("0123456789abcdef")
        if type(expected_sha256) is not str or len(expected_sha256) != 64 or not all(c in hex_chars for c in expected_sha256):
            raise RustImportHostError("expected_sha256 must be a 64-character lowercase hex string")
        if type(cache) is not dict:
            raise RustImportHostError("cache must be a dict")
        expected_top_keys = {"schema_version", "parser_exe_sha256", "logic_sha256", "records"}
        if set(cache.keys()) != expected_top_keys:
            raise RustImportHostError("cache must contain exact required top-level keys")
        try:
            payload = json.dumps(cache, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise RustImportHostError("cache is not canonically JSON serializable") from exc
        if len(payload) > 32 * 1024 * 1024:
            raise RustImportHostError("serialized cache exceeds 32 MiB limit")
        if _sha256_bytes(payload) != expected_sha256:
            raise RustImportHostError("cache digest mismatch")
        if cache["schema_version"] != "rust_import_cache.v1":
            raise RustImportHostError("incompatible cache schema_version")
        if cache["parser_exe_sha256"] != self._exe_sha256:
            raise RustImportHostError("incompatible cache parser_exe_sha256")
        logic_parts = []
        for mod_file in (rust_ast_facts.__file__, rust_module_graph.__file__, __file__):
            raw = Path(mod_file).read_bytes().replace(b"\r\n", b"\n")
            logic_parts.append(_sha256_bytes(raw))
        expected_logic_sha256 = _sha256_bytes(":".join(logic_parts).encode("utf-8"))
        if cache["logic_sha256"] != expected_logic_sha256:
            raise RustImportHostError("incompatible cache logic_sha256")
        records = cache["records"]
        if type(records) is not list:
            raise RustImportHostError("cache records must be a list")
        if len(records) > MAX_FILES:
            raise RustImportHostError(f"cache records count exceeds limit of {MAX_FILES}")
        expected_rec_keys = {"path", "source_sha256", "ast_output_sha256", "facts"}
        staged_cache: dict[tuple[str, str], Any] = {}
        seen_paths_lower: set[str] = set()
        for rec in records:
            if type(rec) is not dict or set(rec.keys()) != expected_rec_keys:
                raise RustImportHostError("each cache record must be a dict with exact required keys")
            path = _validate_canonical_rs_path(rec["path"])
            lowered = path.lower()
            if lowered in seen_paths_lower:
                raise RustImportHostError("duplicate or case-aliased path in cache records")
            seen_paths_lower.add(lowered)
            source_sha256 = rec["source_sha256"]
            ast_output_sha256 = rec["ast_output_sha256"]
            if type(source_sha256) is not str or len(source_sha256) != 64 or not all(c in hex_chars for c in source_sha256):
                raise RustImportHostError("invalid record source_sha256")
            if type(ast_output_sha256) is not str or len(ast_output_sha256) != 64 or not all(c in hex_chars for c in ast_output_sha256):
                raise RustImportHostError("invalid record ast_output_sha256")
            facts = rec["facts"]
            if type(facts) is not dict or set(facts)!={"path","source_sha256","modules","paths","issues"}:
                raise RustImportHostError("record facts must be a dict")
            if "source" in facts:
                raise RustImportHostError("cache record facts must not include raw source")
            if facts.get("path") != path or facts.get("source_sha256") != source_sha256:
                raise RustImportHostError("record facts path or source_sha256 mismatch")
            # Use the same graph validator, reject malformed facts rather than caching
            # normalized partial observations. Explicit AST HOLD issue rows remain valid.
            keys={"modules":{"context","name","external","path_override","line"},
                  "paths":{"context","segments","kind","line"},"issues":{"reason","line"}}
            for field,required in keys.items():
                if type(facts[field]) is not list or any(type(x) is not dict or set(x)!=required for x in facts[field]):
                    raise RustImportHostError("invalid cached nested facts")
            if any(type(x["line"]) is not int or x["line"]<0 or type(x["reason"]) is not str for x in facts["issues"]):
                raise RustImportHostError("invalid cached AST issue")
            _,_,invalid=rust_module_graph._validate_observations([facts],[path])
            if invalid:raise RustImportHostError("cached AST observations violate schema")
            staged_cache[(path, source_sha256)] = (_freeze_value(facts), ast_output_sha256)
        self._cache = staged_cache

    def index_project(self,root,crate_roots=None):
        from .rust_project_snapshot import project_snapshot
        snapshot=project_snapshot(root)
        roots=snapshot["roots"] if crate_roots is None else crate_roots
        if not roots:raise RustImportHostError("no supported Rust crate roots; explicit root selection required")
        configuration={"manifest_sha256":snapshot["manifest_sha256"],"issues":snapshot["manifest_issues"]}
        return self.index(snapshot["records"],roots,configuration)

    def impact(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
        if self._closed:
            raise RustImportHostError("RustImportSession is closed")
        for bundle in (before,after):
            prior=self._graph_history.get(bundle.get("graph_sha256"))
            if prior is None or _thaw_value(prior)["graph"]!=bundle.get("graph") or _thaw_value(prior)["status"]!=bundle.get("status"):
                raise RustImportHostError("impact requires exact locally observed session graph")
        self._verify_nodes()
        return self._registered_graph_module.run(
            rust_module_graph.IMPACT_ID,
            {
                "before": {k:before[k] for k in ("status","graph","graph_sha256")},
                "after": {k:after[k] for k in ("status","graph","graph_sha256")},
            },
        )
