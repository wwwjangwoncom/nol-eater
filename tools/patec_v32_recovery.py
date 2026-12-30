from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    import patec_v31_recovery as v31
except ImportError:
    from . import patec_v31_recovery as v31

VERSION = "patec.v32.recovery.v1"

_ALLOWED_POLICY_KINDS = frozenset(
    {"newline_pairs", "equal_duplicate", "newline_equal_duplicate"}
)
_REGISTRY_KEYS = frozenset({"version", "source_sha256", "policies"})


def _sha256_file(path: Path) -> str:
    if path.is_symlink():
        raise ValueError(f"source file must not be a symlink: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _v3_source_path() -> Path:
    old_mod = getattr(v31, "old", None)
    old_file = getattr(old_mod, "__file__", None) if old_mod is not None else None
    if isinstance(old_file, str) and old_file:
        return Path(old_file).resolve()
    return Path(__file__).resolve().with_name("patec_v3_recovery.py")


def source_pin() -> str:
    self_path = Path(__file__).resolve()
    v3_path = _v3_source_path()
    old_pin = v31.source_pin()
    v3_sha = _sha256_file(v3_path)
    if old_pin != "ec7c711e473c65fce3d7eec130f0cbb4f130e51f4f1a7c042bb5024dc2733252" or v3_sha != "219405416129125c7dd43349de077cdcea2a1dc005fff61a95c30c6d80fb80c2":
        raise ValueError("pinned V3.1 dependency changed")
    payload = {
        "version": VERSION,
        "self_sha256": _sha256_file(self_path),
        "v31_source_pin": old_pin,
        "v3_sha256": v3_sha,
    }
    return v31.digest(payload)


def _validate_path(path: str | os.PathLike[str], label: str) -> Path:
    if isinstance(path, bool) or not isinstance(path, (str, os.PathLike)):
        raise TypeError(f"{label} must be a path-like object")
    p = Path(path)
    if not str(p):
        raise ValueError(f"{label} must not be empty")
    if p == Path("."):
        raise ValueError(f"{label} must name a file")
    return p


def _reject_symlink(path: Path, label: str) -> None:
    if os.path.islink(path):
        raise ValueError(f"{label} must not be a symlink: {path}")
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"{label} must not be a symlink: {path}")


def _validate_records(records: Any) -> list[dict[str, Any]]:
    if not isinstance(records, list) or len(records)>100000:
        raise TypeError("records must be a list of at most 100000 dicts")
    out: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise TypeError(f"record at index {idx} must be a dict")
        out.append(rec)
    return out


def _validate_policy(policy_sha256: Any, policy: Any) -> None:
    if not isinstance(policy_sha256, str) or not policy_sha256 or policy_sha256.strip() != policy_sha256:
        raise ValueError("policy_sha256 must be a non-empty string")
    if not isinstance(policy, dict) or set(policy)!={"task","kind"} or policy_sha256!=v31.digest(policy):
        raise ValueError(f"policy for {policy_sha256!r} must be a dict")
    kind = policy.get("kind")
    if not isinstance(kind, str) or kind not in _ALLOWED_POLICY_KINDS:
        raise ValueError(f"unsupported policy kind: {kind!r}")
    task = policy.get("task")
    if not isinstance(task, str) or task not in v31.strict.CONTRACT:
        raise ValueError(f"unsupported policy task: {task!r}")


def _validate_registry(data: Any, expected_pin: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("registry must be a JSON object")
    if set(data.keys()) != _REGISTRY_KEYS:
        raise ValueError(
            f"registry keys must be {sorted(_REGISTRY_KEYS)}, got {sorted(data.keys())}"
        )
    version = data.get("version")
    if version != VERSION:
        raise ValueError(
            f"unsupported registry version: {version!r}; expected {VERSION!r}"
        )
    reg_source_sha = data.get("source_sha256")
    if not isinstance(reg_source_sha, str) or not hmac.compare_digest(
        reg_source_sha, expected_pin
    ):
        raise ValueError("registry source_sha256 does not match current source_pin")
    policies = data.get("policies")
    if not isinstance(policies, dict):
        raise ValueError("registry policies must be a dict")
    for policy_sha, policy in policies.items():
        _validate_policy(policy_sha, policy)
    return data


def _no_duplicate_keys(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError("duplicate registry key")
        result[key]=value
    return result


def _registry_read(path: str | os.PathLike[str], expected_pin: str) -> dict[str, Any]:
    reg_path = _validate_path(path, "registry path")
    _reject_symlink(reg_path, "registry path")
    if not reg_path.exists():
        return {"version":VERSION,"source_sha256":expected_pin,"policies":{}}
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(os.fspath(reg_path), flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"registry path must be a regular file: {reg_path}")
        with os.fdopen(fd, "r", encoding="utf-8") as fh:
            fd = -1
            raw = json.load(fh, object_pairs_hook=_no_duplicate_keys)
    finally:
        if fd >= 0:
            os.close(fd)
    return _validate_registry(raw, expected_pin)

def registry_read(path):
    pin=source_pin()
    value=_registry_read(path,pin)
    if source_pin()!=pin: raise ValueError("source pin changed during registry read")
    return value


def _row_is_hold(row: dict[str, Any]) -> bool:
    if "label" in row:
        return row["label"] == "HOLD"
    if "new_label" in row:
        return row["new_label"] == "HOLD"
    return row.get("old_label") == "HOLD"


def _verified_candidates(classified, policies=None):
    """Private intra-operation edge, never supplied by an external caller.

    v31.propose already invokes both independent parsers and compares their
    exact fields/canonical values. Repeating both on identical private inputs
    adds no independent evidence. Retain strict contract verification and
    separate strict execution before commit. Public V3.1 stage dry_run remains.
    """
    if policies is not None:
        if not policies: return []
        tasks={p["task"] for p in policies.values()}
        selected=[r for r in classified if isinstance(r["task"],str) and r["task"] in tasks]
    else: selected=classified
    by_id={r["id"]:r for r in selected}; seen=set(); checked=[]
    for p in v31.propose(selected):
        r=by_id.get(p["id"])
        if not r or p["id"] in seen or r["old_label"]!="HOLD" or r["input_sha256"]!=p["input_sha256"]:
            raise ValueError("invalid private candidate linkage")
        seen.add(p["id"]);profile=p["profile"];ph=p["policy_sha256"]
        _validate_policy(ph,profile)
        if profile["task"]!=r["task"]: raise ValueError("candidate task mismatch")
        if policies is not None:
            if ph not in policies: continue
            if policies[ph]!=profile: raise ValueError("locked policy mismatch")
        vals=dict(x.split("=",1) for x in p["canonical"].split(";"))
        if vals!=p["fields"] or set(vals)!=set(v31.strict.CONTRACT[r["task"]]):
            raise ValueError("value conservation gate")
        label=v31.strict.extract(r["task"],p["canonical"])
        if label=="HOLD": raise ValueError("strict contract rejected normalized candidate")
        checked.append({**p,"new_label":label,"result_sha256":v31.digest({"label":label})})
    return checked


def _build_plan(
    classified: list[dict[str, Any]],
    checked: list[dict[str, Any]],
    registry: dict[str, Any] | None,
    pin: str,
) -> dict[str, Any]:
    batch_items = [
        {k: v for k, v in row.items() if k != "old_label"} for row in classified
    ]
    resolved_ids = {
        item["id"] for item in checked if item.get("new_label") != "HOLD"
    }
    unresolved_ids = [
        row["id"]
        for row in classified
        if row.get("old_label") == "HOLD" and row["id"] not in resolved_ids
    ]
    body: dict[str, Any] = {
        "version": VERSION,
        "source_sha256": pin,
        "prior_registry_sha256": v31.digest(registry) if registry is not None else None,
        "batch_sha256": v31.digest(batch_items),
        "n": len(classified),
        "old_holds": sum(1 for row in classified if row.get("old_label") == "HOLD"),
        "recovery_candidates": checked,
        "unresolved_ids": unresolved_ids,
        "runtime_llm_calls": 0,
        "actual_human_seconds": None,
    }
    return {**body, "approval_sha256": v31.digest(body)}


def plan(
    records: list[dict[str, Any]], registry: dict[str, Any] | None = None
) -> dict[str, Any]:
    recs = _validate_records(records)
    pin_before = source_pin()
    validated_registry = _validate_registry(registry if registry is not None else {"version":VERSION,"source_sha256":pin_before,"policies":{}}, pin_before)
    classified = v31.classify(recs)
    checked = _verified_candidates(classified)
    result = _build_plan(classified, checked, validated_registry, pin_before)
    if not hmac.compare_digest(source_pin(), pin_before):
        raise ValueError("source pin changed during plan")
    return result


def _acquire_lock(lock_path: Path) -> int:
    _reject_symlink(lock_path, "lock path")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return os.open(os.fspath(lock_path), flags, 0o600)

def _release_lock(lock_path: Path, fd: int) -> None:
    try:
        os.close(fd)
    finally:
        try:
            os.unlink(lock_path)
        except OSError:
            pass


def _atomic_write_json(target_path: Path, payload: dict[str, Any], pin: str, prior: dict) -> None:
    _reject_symlink(target_path, "registry path")
    fd,tmp=tempfile.mkstemp(dir=target_path.parent,prefix=".v32-",suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf8") as f:
            json.dump(payload,f,sort_keys=True,separators=(",",":"));f.flush();os.fsync(f.fileno())
        _reject_symlink(target_path,"registry path")
        if _registry_read(target_path,pin)!=prior: raise ValueError("registry changed during transaction")
        if source_pin()!=pin: raise ValueError("source pin changed before atomic commit")
        os.replace(tmp,target_path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def relock(
    records: list[dict[str, Any]],
    approval_sha256: str,
    registry_path: str | os.PathLike[str],
) -> dict[str, Any]:
    recs = _validate_records(records)
    if not isinstance(approval_sha256, str) or not approval_sha256:
        raise ValueError("approval_sha256 must be a non-empty string")
    reg_path = _validate_path(registry_path, "registry path")
    _reject_symlink(reg_path, "registry path")

    pin_before = source_pin()
    reg_path.parent.mkdir(parents=True,exist_ok=True)
    lock_path = reg_path.with_name(f"{reg_path.name}.lock")
    lock_fd = _acquire_lock(lock_path)
    try:
        _reject_symlink(reg_path, "registry path")
        prior_registry = _registry_read(reg_path,pin_before)

        classified = v31.classify(recs)
        checked = _verified_candidates(classified)
        plan_obj = _build_plan(classified, checked, prior_registry, pin_before)

        if not hmac.compare_digest(plan_obj["approval_sha256"], approval_sha256):
            raise ValueError(
                f"approval_sha256 mismatch: expected {plan_obj['approval_sha256']}"
            )

        policies: dict[str, Any] = (
            dict(prior_registry["policies"]) if prior_registry is not None else {}
        )
        for cand in checked:
            policy_sha = cand["policy_sha256"]
            profile = cand["profile"]
            _validate_policy(policy_sha, profile)
            if policy_sha in policies and policies[policy_sha] != profile:
                raise ValueError(
                    f"conflicting policy definition for {policy_sha!r}"
                )
            policies[policy_sha] = profile

        new_registry: dict[str, Any] = {
            "version": VERSION,
            "source_sha256": pin_before,
            "policies": policies,
        }
        _validate_registry(new_registry, pin_before)

        rows, reexecuted = v31.selective_reexecute(classified, checked, policies)
        _atomic_write_json(reg_path, new_registry, pin_before, prior_registry)

        return {
            "status": "COMMITTED",
            "plan_sha256": plan_obj["approval_sha256"],
            "registry_sha256": v31.digest(new_registry),
            "rows": rows,
            "reexecuted": reexecuted,
            "cached_unchanged": len(classified) - reexecuted,
            "remaining_holds": sum(1 for row in rows if _row_is_hold(row)),
            "runtime_llm_calls": 0,
        }
    finally:
        _release_lock(lock_path, lock_fd)


def execute_locked(
    records: list[dict[str, Any]], registry_path: str | os.PathLike[str]
) -> dict[str, Any]:
    recs = _validate_records(records)
    reg_path = _validate_path(registry_path, "registry path")
    pin_before = source_pin()
    registry = _registry_read(reg_path,pin_before)
    policies: dict[str, Any] = registry["policies"]

    classified = v31.classify(recs)
    checked = _verified_candidates(classified,policies)
    rows, reexecuted = v31.selective_reexecute(classified, checked, policies)

    if not hmac.compare_digest(source_pin(), pin_before):
        raise ValueError("source pin changed during execute_locked")

    return {
        "status": "LOCKED_REUSE",
        "rows": rows,
        "reexecuted": reexecuted,
        "cached_unchanged": len(classified) - reexecuted,
        "remaining_holds": sum(1 for row in rows if _row_is_hold(row)),
        "runtime_llm_calls": 0,
    }


def _load_records_file(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    in_path = _validate_path(path, "input path")
    raw = [json.loads(line) for line in in_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    return _validate_records(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="PATEC V3.2 recovery adapter CLI"
    )
    parser.add_argument("--input", required=True, help="Path to input records JSONL")
    parser.add_argument("--registry", required=True, help="Path to V3.2 registry JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--approve-sha256",
        dest="approve_sha256",
        help="Commit relock with matching plan approval_sha256",
    )
    mode.add_argument(
        "--reuse-locked",
        action="store_true",
        help="Execute locked reuse against an existing V3.2 registry",
    )
    args = parser.parse_args(argv)

    records = _load_records_file(args.input)

    if args.approve_sha256 is not None:
        if not args.registry:
            parser.error("--registry is required with --approve-sha256")
        result = relock(records, args.approve_sha256, args.registry)
    elif args.reuse_locked:
        if not args.registry:
            parser.error("--registry is required with --reuse-locked")
        result = execute_locked(records, args.registry)
    else:
        result = plan(records, registry_read(args.registry))

    sys.stdout.write(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
