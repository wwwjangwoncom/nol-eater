"""Deterministic provider-agnostic NOL agent.bridge.v1 reducer (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

NODE_ID = "agent.bridge.v1"
IDS = {NODE_ID: "Provider-agnostic request and receipt bridge (advisory only)"}

_MAX_SAFE_INT = (1 << 53) - 1
_MAX_AGENTS = 256
_MAX_TASKS = 512
_MAX_RECEIPTS = 128
_MAX_ARTIFACTS = 64

_TOKEN_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_AGENT_KINDS = frozenset({"llm_model", "async_assistant", "local_engine"})
_RECEIPT_STATES = frozenset({"accepted", "completed", "failed"})
_TERMINAL_STATES = frozenset({"completed", "failed"})

_ROOT_KEYS = frozenset({"as_of", "agents", "tasks"})
_AGENT_KEYS = frozenset(
    {
        "agent_id",
        "provider_id",
        "kind",
        "interface_id",
        "version_sha256",
        "attached",
        "observed_at",
        "ttl_ms",
        "evidence_sha256",
        "connection_verified",
    }
)
_TASK_KEYS = frozenset(
    {
        "task_id",
        "agent_id",
        "version_sha256",
        "input_sha256",
        "destination_id",
        "destination_approved",
        "created_at",
        "ttl_ms",
        "cancelled",
        "receipts",
    }
)
_RECEIPT_KEYS = frozenset(
    {
        "task_id",
        "agent_id",
        "version_sha256",
        "input_sha256",
        "destination_id",
        "state",
        "observed_at",
        "evidence_sha256",
        "result_sha256",
        "artifact_sha256s",
        "receipt_sha256",
    }
)


def _canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha256(obj: Any) -> str:
    return hashlib.sha256(_canonical_json(obj)).hexdigest()


def _require_dict_keys(obj: Any, expected: frozenset[str], label: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ValueError(f"{label}:expected_object")
    keys = set(obj.keys())
    if keys != expected:
        raise ValueError(f"{label}:exact_keys_mismatch")
    return obj


def _require_bool(val: Any, label: str) -> bool:
    if not isinstance(val, bool):
        raise ValueError(f"{label}:expected_bool")
    return val


def _require_safe_int(val: Any, label: str, *, min_value: int = 0) -> int:
    if isinstance(val, bool):
        raise ValueError(f"{label}:bool_not_int")
    if isinstance(val, float):
        if not math.isfinite(val) or not val.is_integer():
            raise ValueError(f"{label}:non_integral_float")
        out = int(val)
    elif isinstance(val, int):
        out = val
    else:
        raise ValueError(f"{label}:expected_int")
    if out < min_value or abs(out) > _MAX_SAFE_INT:
        raise ValueError(f"{label}:int_out_of_range")
    return out


def _require_token(val: Any, label: str) -> str:
    if not isinstance(val, str) or _TOKEN_RE.fullmatch(val) is None:
        raise ValueError(f"{label}:invalid_token")
    return val


def _require_hex(val: Any, label: str, *, allow_null: bool = False) -> str | None:
    if val is None and allow_null:
        return None
    if not isinstance(val, str) or _HEX64_RE.fullmatch(val) is None:
        raise ValueError(f"{label}:invalid_sha256_hex")
    return val


def _require_list(val: Any, label: str, max_len: int) -> list[Any]:
    if not isinstance(val, list) or len(val) > max_len:
        raise ValueError(f"{label}:invalid_or_unbounded_array")
    return val


def _normalize_agent(raw: Any, idx: int) -> dict[str, Any]:
    p = f"agents[{idx}]"
    d = _require_dict_keys(raw, _AGENT_KEYS, p)
    kind = d["kind"]
    if not isinstance(kind, str) or kind not in _AGENT_KINDS:
        raise ValueError(f"{p}.kind:invalid_kind")
    return {
        "agent_id": _require_token(d["agent_id"], f"{p}.agent_id"),
        "provider_id": _require_token(d["provider_id"], f"{p}.provider_id"),
        "kind": kind,
        "interface_id": _require_token(d["interface_id"], f"{p}.interface_id"),
        "version_sha256": _require_hex(d["version_sha256"], f"{p}.version_sha256"),
        "attached": _require_bool(d["attached"], f"{p}.attached"),
        "observed_at": _require_safe_int(d["observed_at"], f"{p}.observed_at"),
        "ttl_ms": _require_safe_int(d["ttl_ms"], f"{p}.ttl_ms"),
        "evidence_sha256": _require_hex(d["evidence_sha256"], f"{p}.evidence_sha256", allow_null=True),
        "connection_verified": _require_bool(d["connection_verified"], f"{p}.connection_verified"),
    }


def _normalize_receipt(raw: Any, p: str) -> dict[str, Any]:
    d = _require_dict_keys(raw, _RECEIPT_KEYS, p)
    state = d["state"]
    if not isinstance(state, str) or state not in _RECEIPT_STATES:
        raise ValueError(f"{p}.state:invalid_state")
    raw_artifacts = _require_list(d["artifact_sha256s"], f"{p}.artifact_sha256s", _MAX_ARTIFACTS)
    artifacts = [_require_hex(a, f"{p}.artifact_sha256s[{i}]") for i, a in enumerate(raw_artifacts)]
    norm = {
        "task_id": _require_token(d["task_id"], f"{p}.task_id"),
        "agent_id": _require_token(d["agent_id"], f"{p}.agent_id"),
        "version_sha256": _require_hex(d["version_sha256"], f"{p}.version_sha256"),
        "input_sha256": _require_hex(d["input_sha256"], f"{p}.input_sha256"),
        "destination_id": _require_token(d["destination_id"], f"{p}.destination_id"),
        "state": state,
        "observed_at": _require_safe_int(d["observed_at"], f"{p}.observed_at"),
        "evidence_sha256": _require_hex(d["evidence_sha256"], f"{p}.evidence_sha256"),
        "result_sha256": _require_hex(d["result_sha256"], f"{p}.result_sha256", allow_null=True),
        "artifact_sha256s": artifacts,
    }
    if len(set(artifacts)) != len(artifacts) or (state == "accepted" and (norm["result_sha256"] is not None or artifacts)) or (state == "completed" and norm["result_sha256"] is None):
        raise ValueError(f"{p}:invalid_result_shape")
    claimed_hash = _require_hex(d["receipt_sha256"], f"{p}.receipt_sha256")
    computed_hash = _sha256(norm)
    if claimed_hash != computed_hash:
        raise ValueError(f"{p}.receipt_sha256:hash_mismatch")
    norm["receipt_sha256"] = claimed_hash
    return norm


def _normalize_task(raw: Any, idx: int) -> dict[str, Any]:
    p = f"tasks[{idx}]"
    d = _require_dict_keys(raw, _TASK_KEYS, p)
    raw_receipts = _require_list(d["receipts"], f"{p}.receipts", _MAX_RECEIPTS)
    receipts = [_normalize_receipt(r, f"{p}.receipts[{i}]") for i, r in enumerate(raw_receipts)]
    return {
        "task_id": _require_token(d["task_id"], f"{p}.task_id"),
        "agent_id": _require_token(d["agent_id"], f"{p}.agent_id"),
        "version_sha256": _require_hex(d["version_sha256"], f"{p}.version_sha256"),
        "input_sha256": _require_hex(d["input_sha256"], f"{p}.input_sha256"),
        "destination_id": _require_token(d["destination_id"], f"{p}.destination_id"),
        "destination_approved": _require_bool(d["destination_approved"], f"{p}.destination_approved"),
        "created_at": _require_safe_int(d["created_at"], f"{p}.created_at"),
        "ttl_ms": _require_safe_int(d["ttl_ms"], f"{p}.ttl_ms"),
        "cancelled": _require_bool(d["cancelled"], f"{p}.cancelled"),
        "receipts": receipts,
    }


def _agent_is_available(agent: dict[str, Any], as_of: int) -> tuple[bool, str]:
    if not agent["attached"]:
        return False, "agent_detached"
    if not agent["connection_verified"] or agent["evidence_sha256"] is None:
        return False, "agent_unverified"
    if agent["observed_at"] > as_of:
        return False, "agent_future_observation"
    if as_of - agent["observed_at"] > agent["ttl_ms"]:
        return False, "agent_stale"
    return True, "available"


def _hold_payload(node_id: str, reason: str, as_of: int | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "node_id": node_id,
        "status": "HOLD",
        "reason": reason,
        "as_of": as_of,
        "agents": [],
        "tasks": [],
        "realtime_claim": False,
        "external_dispatch_claimed": False,
        "evidence_scope": "supplied receipt integrity only; no independent authentication or transport",
        "extra_llm_calls": 0,
        "external_actions": 0,
    }
    body["result_sha256"] = _sha256(body)
    return body


def _reduce_task(
    task: dict[str, Any],
    as_of: int,
    agent_map: dict[tuple[str, str], dict[str, Any]],
    agent_conflicts: set[tuple[str, str]],
) -> dict[str, Any]:
    task_id = task["task_id"]
    agent_key = (task["agent_id"], task["version_sha256"])
    expires_at = min(_MAX_SAFE_INT, task["created_at"] + task["ttl_ms"])
    expired = as_of > expires_at

    # Deduplicate exact duplicate receipt hashes (idempotent).
    seen_hashes: dict[str, dict[str, Any]] = {}
    duplicate_count = 0
    for rc in task["receipts"]:
        rh = rc["receipt_sha256"]
        if rh in seen_hashes:
            duplicate_count += 1
            continue
        seen_hashes[rh] = rc

    dedup_receipts = sorted(seen_hashes.values(), key=lambda r: (r["observed_at"], r["receipt_sha256"]))

    accepted_receipts: list[dict[str, Any]] = []
    terminal_receipts: list[dict[str, Any]] = []
    receipt_error: str | None = None

    for rc in dedup_receipts:
        if (
            rc["task_id"] != task["task_id"]
            or rc["agent_id"] != task["agent_id"]
            or rc["version_sha256"] != task["version_sha256"]
            or rc["input_sha256"] != task["input_sha256"]
            or rc["destination_id"] != task["destination_id"]
        ):
            receipt_error = "receipt_provenance_mismatch"
            break
        if rc["observed_at"] < task["created_at"] or rc["observed_at"] > expires_at or rc["observed_at"] > as_of:
            receipt_error = "receipt_time_out_of_bounds"
            break
        if rc["state"] == "accepted":
            accepted_receipts.append(rc)
        elif rc["state"] in _TERMINAL_STATES:
            terminal_receipts.append(rc)

    if receipt_error is None:
        if len(accepted_receipts) > 1 or len(terminal_receipts) > 1:
            receipt_error = "receipt_conflict"
        elif terminal_receipts:
            if not accepted_receipts:
                receipt_error = "phantom_terminal_without_accepted"
            elif accepted_receipts[0]["observed_at"] > terminal_receipts[0]["observed_at"]:
                receipt_error = "receipt_out_of_order"

    base: dict[str, Any] = {
        "task_id": task_id,
        "agent_id": task["agent_id"],
        "version_sha256": task["version_sha256"],
        "input_sha256": task["input_sha256"],
        "destination_id": task["destination_id"],
        "dedup_receipt_count": duplicate_count,
        "receipt_hashes": [r["receipt_sha256"] for r in dedup_receipts],
        "cancel_intent": False,
        "tombstone": False,
        "redispatch": False,
        "dispatch_claimed": False,
        "historical_terminal": False,
        "terminal_state": None,
        "historical_result_sha256": None,
        "historical_artifact_sha256s": [],
        "historical_evidence_sha256": None,
        "historical_observed_at": None,
    }

    if receipt_error is not None:
        return {**base, "status": "HOLD", "disposition": "CONFLICT_HOLD", "reason": receipt_error}

    if task["created_at"] > as_of:
        return {**base, "status":"HOLD", "disposition":"FUTURE_TASK", "reason":"task_future_creation"}
    if not task["destination_approved"]:
        return {**base, "status":"HOLD", "disposition":"DESTINATION_UNAPPROVED", "reason":"destination_not_approved"}
    # Hash-matched supplied terminal receipt remains historical even after detach.
    if terminal_receipts:
        term = terminal_receipts[0]
        return {
            **base,
            "status": "HOLD",
            "disposition": "HISTORICAL_TERMINAL",
            "reason": "terminal_replay_no_redispatch",
            "historical_terminal": True,
            "terminal_state": term["state"],
            "historical_result_sha256": term["result_sha256"],
            "historical_artifact_sha256s": term["artifact_sha256s"],
            "historical_evidence_sha256": term["evidence_sha256"],
            "historical_observed_at": term["observed_at"],
        }

    if task["cancelled"] or expired:
        reason = "task_cancelled" if task["cancelled"] else "task_expired"
        return {
            **base,
            "status": "HOLD",
            "disposition": "CANCEL_INTENT",
            "reason": reason,
            "cancel_intent": True,
        }

    if agent_key in agent_conflicts:
        return {
            **base,
            "status": "HOLD",
            "disposition": "TOMBSTONE",
            "reason": "agent_conflict",
            "tombstone": True,
        }

    agent = agent_map.get(agent_key)
    if agent is None:
        return {
            **base,
            "status": "HOLD",
            "disposition": "TOMBSTONE",
            "reason": "missing_pinned_version",
            "tombstone": True,
        }

    avail, avail_reason = _agent_is_available(agent, as_of)
    if not avail:
        return {
            **base,
            "status": "HOLD",
            "disposition": "TOMBSTONE",
            "reason": avail_reason,
            "tombstone": True,
        }

    if not task["destination_approved"]:
        return {
            **base,
            "status": "HOLD",
            "disposition": "DESTINATION_UNAPPROVED",
            "reason": "destination_not_approved",
        }

    if accepted_receipts:
        return {
            **base,
            "status": "HOLD",
            "disposition": "IN_FLIGHT",
            "reason": "accepted_awaiting_terminal",
        }

    return {
        **base,
        "status": "READY_REVIEW_ONLY",
        "disposition": "ELIGIBLE_REVIEW_ONLY",
        "reason": "eligible_review_only",
    }


def describe(id: str) -> dict[str, Any]:
    if id != NODE_ID:
        raise KeyError(f"unknown_node_id:{id}")
    return {
        "id": NODE_ID,
        "kind": "reducer",
        "deterministic": True,
        "provider_agnostic": True,
        "eligible_status": "READY_REVIEW_ONLY",
        "extra_llm_calls": 0,
        "external_actions": 0,
        "realtime_claim": False,
        "external_dispatch_claimed": False,
        "evidence_scope": "supplied receipt integrity only; no independent authentication or transport",
    }


def run(node_id: str, data: Any) -> dict[str, Any]:
    if node_id != NODE_ID:
        return _hold_payload(node_id if isinstance(node_id, str) else "unknown", "unknown_node_id")
    try:
        root = _require_dict_keys(data, _ROOT_KEYS, "root")
        as_of = _require_safe_int(root["as_of"], "root.as_of")
        raw_agents = _require_list(root["agents"], "root.agents", _MAX_AGENTS)
        raw_tasks = _require_list(root["tasks"], "root.tasks", _MAX_TASKS)
        agents = [_normalize_agent(a, i) for i, a in enumerate(raw_agents)]
        tasks = [_normalize_task(t, i) for i, t in enumerate(raw_tasks)]
    except ValueError as exc:
        return _hold_payload(NODE_ID, f"invalid_input:{exc}")

    agent_map: dict[tuple[str, str], dict[str, Any]] = {}
    agent_conflicts: set[tuple[str, str]] = set()
    for ag in agents:
        key = (ag["agent_id"], ag["version_sha256"])
        if key in agent_map:
            if _sha256(agent_map[key]) != _sha256(ag):
                agent_conflicts.add(key)
            continue
        agent_map[key] = ag

    seen_task_ids: set[str] = set()
    task_conflicts: set[str] = set()
    unique_tasks: list[dict[str, Any]] = []
    for t in tasks:
        tid = t["task_id"]
        if tid in seen_task_ids:
            task_conflicts.add(tid)
            continue
        seen_task_ids.add(tid)
        unique_tasks.append(t)

    agent_outputs = []
    for key in sorted(agent_map.keys()):
        ag = agent_map[key]
        avail, reason = (False, "agent_conflict") if key in agent_conflicts else _agent_is_available(ag, as_of)
        agent_outputs.append(
            {
                "agent_id": ag["agent_id"],
                "provider_id": ag["provider_id"],
                "kind": ag["kind"],
                "interface_id": ag["interface_id"],
                "version_sha256": ag["version_sha256"],
                "available": avail,
                "status": "AVAILABLE_REVIEW_ONLY" if avail else "HOLD",
                "reason": reason,
            }
        )

    task_outputs = []
    for t in sorted(unique_tasks, key=lambda x: (x["created_at"], x["task_id"])):
        if t["task_id"] in task_conflicts:
            task_outputs.append(
                {
                    "task_id": t["task_id"],
                    "agent_id": t["agent_id"],
                    "version_sha256": t["version_sha256"],
                    "input_sha256": t["input_sha256"],
                    "destination_id": t["destination_id"],
                    "status": "HOLD",
                    "disposition": "CONFLICT_HOLD",
                    "reason": "duplicate_task_id",
                    "cancel_intent": False,
                    "tombstone": False,
                    "redispatch": False,
                    "dispatch_claimed": False,
                    "historical_terminal": False,
                    "terminal_state": None,
                    "historical_result_sha256": None,
        "historical_artifact_sha256s": [],
        "historical_evidence_sha256": None,
        "historical_observed_at": None,
                }
            )
            continue
        task_outputs.append(_reduce_task(t, as_of, agent_map, agent_conflicts))

    overall_status = (
        "READY_REVIEW_ONLY"
        if task_outputs and all(t["status"] == "READY_REVIEW_ONLY" for t in task_outputs)
        else "HOLD"
    )

    body: dict[str, Any] = {
        "node_id": NODE_ID,
        "status": overall_status,
        "reason": "all_tasks_eligible_review_only" if overall_status == "READY_REVIEW_ONLY" else "hold_present",
        "as_of": as_of,
        "agents": agent_outputs,
        "tasks": task_outputs,
        "realtime_claim": False,
        "external_dispatch_claimed": False,
        "evidence_scope": "supplied receipt integrity only; no independent authentication or transport",
        "extra_llm_calls": 0,
        "external_actions": 0,
    }
    body["result_sha256"] = _sha256(body)
    return body
