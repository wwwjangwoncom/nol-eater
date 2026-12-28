"""Pure NOL node: agent.assignment_coverage.v1.

Advisory-only coverage, routing, diversity-first replanning, and verified
implementation accounting built by loading pinned sibling NOL modules.
"""
from __future__ import annotations

import copy
import hashlib
import math
from pathlib import Path
import types
from typing import Any

NODE = "agent.assignment_coverage.v1"
IDS = {NODE: "Verified assignment coverage and diversity advisory"}

_PINS = {
    "agent_execution_dag.py": "29c407b67408933e01a60273868ba36e00bd7fb9e6cea54cdf7bd62dacc52e21",
    "agent_cli_route.py": "76076f4f775ac958afec640e34662f0b8459adeeaae1afb688476b4dddcd5614",
    "agent_implementation_evidence_gate.py": "0fbf09270b02315094da15bdb565ce54d7e7e276e87ac07c9241dd1613ccd3d9",
}

_REQUIRED_INPUT_KEYS = frozenset({"dag_input", "routes", "implementation_evidence"})
_REQUIRED_DAG_KEYS = frozenset({"as_of", "catalog", "availability", "capacity", "tasks", "receipts"})
_REQUIRED_ROUTE_KEYS = frozenset({"task_id", "input"})
_ALLOWED_ROUTES = frozenset({"NOL_NODE", "DIRECT_DOT", "OFFICIAL_CLI", "HOLD"})
_MAX_ITEMS = 512
_LOADED_DEPS: dict[str, types.ModuleType] = {}


def _load_pinned_sibling(filename: str) -> types.ModuleType:
    expected = _PINS[filename]
    cached = _LOADED_DEPS.get(filename)
    base_dir = Path(__file__).resolve().parent
    candidate = base_dir / filename
    path = candidate.resolve()
    if candidate.is_symlink() or path.parent != base_dir or not path.is_file():
        raise ValueError(f"Pinned sibling missing or outside module directory: {filename}")
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        raise ValueError(
            f"Pinned module SHA-256 mismatch for {filename}: expected {expected}, got {actual}"
        )
    if cached is not None:
        return cached
    mod_name = f"_pinned_{filename[:-3]}"
    module = types.ModuleType(mod_name)
    module.__file__ = str(path)
    code = compile(raw, str(path), "exec")
    exec(code, module.__dict__)
    _LOADED_DEPS[filename] = module
    return module


def _deps() -> tuple[types.ModuleType, types.ModuleType, types.ModuleType]:
    return (
        _load_pinned_sibling("agent_execution_dag.py"),
        _load_pinned_sibling("agent_cli_route.py"),
        _load_pinned_sibling("agent_implementation_evidence_gate.py"),
    )


def _exact_keys(obj: Any, required: frozenset[str], label: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ValueError(f"{label} must be an object")
    keys = frozenset(obj.keys())
    if keys != required:
        missing = sorted(required - keys)
        extra = sorted(keys - required)
        raise ValueError(f"{label} keys mismatch: missing={missing}, extra={extra}")
    return obj


def _non_empty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"{label} must be a trimmed non-empty string")
    return value


def _normalize_integral(value: Any) -> Any:
    """Normalize integral floats (e.g. 1.0 -> 1) recursively while rejecting NaN/Inf."""
    if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite float is not allowed")
        if value.is_integer():
            return int(value)
        return value
    if isinstance(value, list):
        return [_normalize_integral(v) for v in value]
    if isinstance(value, tuple):
        return [_normalize_integral(v) for v in value]
    if isinstance(value, dict):
        return {k: _normalize_integral(v) for k, v in value.items()}
    raise ValueError(f"Unsupported value type: {type(value).__name__}")


def _extract_provider_id(item: Any) -> str | None:
    if isinstance(item, str) and item.strip():
        return item.strip()
    if isinstance(item, dict):
        for key in ("provider", "id"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def _extract_source_sha_by_task(dag_input: dict[str, Any], dag_result: dict[str, Any]) -> dict[str, str]:
    sources: dict[str, str] = {}
    for task in dag_input.get("tasks", []):
        if isinstance(task, dict) and isinstance(task.get("id"), str):
            sha_val = task.get("source_sha256")
            if isinstance(sha_val, str) and sha_val:
                sources[task["id"]] = sha_val
    for item in dag_result.get("tasks", []):
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            sha_val = item.get("source_sha256")
            if isinstance(sha_val, str) and sha_val:
                sources[item["id"]] = sha_val
    return sources


def _dag_task_state_map(dag_result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    state_map: dict[str, dict[str, Any]] = {}
    tasks = dag_result.get("tasks", [])
    if isinstance(tasks, list):
        for item in tasks:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                state_map[item["id"]] = item
    elif isinstance(tasks, dict):
        for tid, item in tasks.items():
            if isinstance(tid, str) and isinstance(item, dict):
                state_map[tid] = item
    return state_map


def _is_verified_receipt(receipt: Any) -> bool:
    if not isinstance(receipt, dict):
        return False
    if receipt.get("verified") is not True:
        return False
    for key in ("task_id", "source_sha256", "provider", "model_id", "status", "verification_sha256", "receipt_sha256"):
        val = receipt.get(key)
        if not isinstance(val, str) or not val:
            return False
    attempt = receipt.get("attempt")
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        return False
    return True


def _model_key(provider: str, model_id: str) -> tuple[str, str]:
    return (provider, model_id)


def _normalize_catalog_map(dag: types.ModuleType, dag_input: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    raw_map, _groups = dag.normalized_catalog(dag_input["catalog"], dag_input["as_of"])
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, info in raw_map.items():
        if isinstance(key, tuple) and len(key) == 2 and isinstance(info, dict):
            provider, model_id = str(key[0]), str(key[1])
            groups = info.get("groups", ())
            if isinstance(groups, (set, frozenset, tuple)):
                group_list = [list(g) if isinstance(g,tuple) else g for g in sorted(groups)]
            elif isinstance(groups, list):
                group_list = [list(g) if isinstance(g,tuple) else g for g in sorted(groups)]
            else:
                group_list = []
            out[(provider, model_id)] = {
                "eligible": bool(info.get("eligible", False)),
                "groups": group_list,
                "route": info.get("route"),
            }
    return out


def _cap_availability_for_diversity(
    availability: Any,
    active_counts: dict[tuple[str, str], int],
) -> Any:
    """Return a copy of availability with max_parallel capped to max(1, active_count)."""
    capped = copy.deepcopy(availability)
    if isinstance(capped, list):
        for entry in capped:
            if not isinstance(entry, dict):
                continue
            provider = entry.get("provider")
            model_id = entry.get("model_id")
            if not isinstance(provider, str) or not isinstance(model_id, str):
                continue
            if "max_parallel" in entry and isinstance(entry["max_parallel"], int) and not isinstance(entry["max_parallel"], bool):
                target = max(1, active_counts.get((provider, model_id), 0))
                entry["max_parallel"] = min(entry["max_parallel"], target)
    elif isinstance(capped, dict):
        for key, entry in capped.items():
            if not isinstance(entry, dict):
                continue
            provider = entry.get("provider")
            model_id = entry.get("model_id")
            if not isinstance(provider, str) or not isinstance(model_id, str):
                if isinstance(key, tuple) and len(key) == 2:
                    provider, model_id = str(key[0]), str(key[1])
                elif isinstance(key, str) and ":" in key:
                    provider, model_id = key.split(":", 1)
                else:
                    continue
            if "max_parallel" in entry and isinstance(entry["max_parallel"], int) and not isinstance(entry["max_parallel"], bool):
                target = max(1, active_counts.get((provider, model_id), 0))
                entry["max_parallel"] = min(entry["max_parallel"], target)
    return capped


def _evaluate_routes(
    router: types.ModuleType,
    routes: Any,
    task_ids: set[str],
    as_of_ms: int,
    tasks_by_id: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    if not isinstance(routes, list):
        raise ValueError("routes must be an array")
    if len(routes) > _MAX_ITEMS:
        raise ValueError(f"routes exceeds maximum length {_MAX_ITEMS}")
    decisions: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(routes):
        _exact_keys(entry, _REQUIRED_ROUTE_KEYS, f"routes[{idx}]")
        task_id = _non_empty_str(entry["task_id"], f"routes[{idx}].task_id")
        if task_id in decisions:
            raise ValueError(f"Duplicate route entry for task_id: {task_id}")
        if task_id not in task_ids:
            raise ValueError(f"Route task_id not present in DAG tasks: {task_id}")
        route_input = _normalize_integral(entry["input"])
        if not isinstance(route_input, dict):
            raise ValueError(f"routes[{idx}].input must be an object")
        if route_input.get("as_of") != as_of_ms // 1000 or not 1 <= route_input.get("max_age_seconds", 0) <= 300:
            raise ValueError("Route evidence must use aligned seconds clock and bounded freshness")
        if not set(tasks_by_id[task_id]["capabilities"]) <= set(route_input["task"]["required_capabilities"]):
            raise ValueError("Route capability evidence does not cover DAG task")
        raw_decision = router.choose(route_input)
        if not isinstance(raw_decision, dict):
            raise ValueError(f"agent_cli_route.choose returned non-dict for task {task_id}")
        route = raw_decision.get("route")
        if route not in _ALLOWED_ROUTES:
            raise ValueError(f"Unexpected route '{route}' for task {task_id}")
        selected_provider = _extract_provider_id(raw_decision.get("selected"))
        alternatives_raw = raw_decision.get("alternatives", [])
        alt_providers: list[str] = []
        if isinstance(alternatives_raw, list):
            for alt in alternatives_raw:
                if not isinstance(alt, dict) or alt.get("route") != "OFFICIAL_CLI" or alt.get("eligible") is not True:
                    continue
                pid = _extract_provider_id(alt.get("target"))
                if pid and pid not in alt_providers:
                    alt_providers.append(pid)
        allowed_providers: list[str] = []
        if route == "OFFICIAL_CLI":
            if selected_provider:
                allowed_providers.append(selected_provider)
            for pid in alt_providers:
                if pid not in allowed_providers:
                    allowed_providers.append(pid)
            action = "allow_cli_proposal" if allowed_providers else "hold"
        elif route == "NOL_NODE":
            action = "reuse_nol_node"
        elif route == "DIRECT_DOT":
            action = "reuse_direct_dot"
        else:
            action = "hold"
        decisions[task_id] = {
            "task_id": task_id,
            "route": route,
            "route_result_sha256": raw_decision["result_sha256"],
            "selected_provider": selected_provider,
            "alternative_providers": sorted(alt_providers),
            "allowed_providers": sorted(allowed_providers),
            "action": action,
            "dispatch_authorized": False,
        }
    missing = sorted(task_ids - set(decisions.keys()))
    if missing:
        raise ValueError(f"Missing route entries for DAG tasks: {missing}")
    return decisions


def _filter_ready_batch(
    ready_batch: Any,
    route_decisions: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    allowed: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    if not isinstance(ready_batch, list):
        return allowed, suppressed
    for proposal in ready_batch:
        if not isinstance(proposal, dict):
            continue
        task_id = proposal.get("task_id")
        provider = proposal.get("provider")
        model_id = proposal.get("model_id")
        if not isinstance(task_id, str) or not isinstance(provider, str) or not isinstance(model_id, str):
            continue
        decision = route_decisions.get(task_id)
        if decision is None:
            suppressed.append({
                "task_id": task_id,
                "provider": provider,
                "model_id": model_id,
                "reason": "missing_route_decision",
                "action": "hold",
            })
            continue
        route = decision["route"]
        if route != "OFFICIAL_CLI":
            reason = {
                "NOL_NODE": "route_reuse_nol_node",
                "DIRECT_DOT": "route_reuse_direct_dot",
                "HOLD": "route_hold",
            }.get(route, "route_hold")
            suppressed.append({
                "task_id": task_id,
                "provider": provider,
                "model_id": model_id,
                "route": route,
                "reason": reason,
                "action": decision["action"],
            })
            continue
        if provider not in decision["allowed_providers"]:
            suppressed.append({
                "task_id": task_id,
                "provider": provider,
                "model_id": model_id,
                "route": route,
                "reason": "provider_not_allowed_by_route",
                "action": "hold",
            })
            continue
        allowed.append(copy.deepcopy(proposal))
    allowed.sort(key=lambda p: (p["task_id"], p["provider"], p["model_id"]))
    suppressed.sort(key=lambda p: (p["task_id"], p["provider"], p["model_id"], p["reason"]))
    return allowed, suppressed


def _distinct_models(proposals: list[dict[str, Any]]) -> int:
    return len({(p["provider"], p["model_id"]) for p in proposals})


def _extract_assignment_from_evidence(
    raw_ev: dict[str, Any],
    gate_out: dict[str, Any],
) -> tuple[str | None, str | None, str | None, str | None]:
    sources = [gate_out]
    for container_key in ("assignment", "claim", "receipt", "evidence"):
        nested = gate_out.get(container_key)
        if isinstance(nested, dict):
            sources.append(nested)
    sources.append(raw_ev)
    for container_key in ("assignment", "claim", "receipt", "evidence"):
        nested = raw_ev.get(container_key)
        if isinstance(nested, dict):
            sources.append(nested)

    def _pick(keys: tuple[str, ...]) -> str | None:
        for src in sources:
            for k in keys:
                val = src.get(k)
                if isinstance(val, str) and val:
                    return val
        return None

    return (
        _pick(("task_id",)),
        _pick(("provider",)),
        _pick(("model_id",)),
        _pick(("source_sha256",)),
    )


def _evaluate_implementation_evidence(
    dag: types.ModuleType,
    gate: types.ModuleType,
    raw_evidence_list: Any,
    completed_by_assignment: dict[tuple[str, str, str, str], dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[tuple[str, str, str, str]]]:
    if not isinstance(raw_evidence_list, list):
        raise ValueError("implementation_evidence must be an array")
    if len(raw_evidence_list) > _MAX_ITEMS:
        raise ValueError(f"implementation_evidence exceeds maximum length {_MAX_ITEMS}")
    gate_node = gate.NODE
    verdicts: list[dict[str, Any]] = []
    seen_input_hashes: set[str] = set()
    seen_result_hashes: set[str] = set()
    applied_assignments: set[tuple[str, str, str, str]] = set()

    for idx, raw_item in enumerate(raw_evidence_list):
        if not isinstance(raw_item, dict):
            raise ValueError(f"implementation_evidence[{idx}] must be an object")
        normalized = _normalize_integral(raw_item)
        input_hash = dag.sha(normalized)
        is_dup_input = input_hash in seen_input_hashes
        seen_input_hashes.add(input_hash)

        gate_out = gate.run(gate_node, copy.deepcopy(normalized))
        if not isinstance(gate_out, dict):
            raise ValueError(f"Implementation evidence gate returned non-dict at index {idx}")
        gate_result_hash = gate_out.get("result_sha256")
        if not isinstance(gate_result_hash, str) or not gate_result_hash:
            gate_result_hash = dag.sha(gate_out)
        is_dup_result = gate_result_hash in seen_result_hashes
        seen_result_hashes.add(gate_result_hash)

        verified_cli = gate_out.get("verified_cli_implementation") is True
        assignment = normalized.get("assignment", {})
        task_id, provider, model_id, source_sha = (assignment.get(k) for k in ("task_id","provider","model_id","source_sha256"))
        assignment_key = (
            (task_id, provider, model_id, source_sha)
            if task_id and provider and model_id and source_sha
            else None
        )

        reasons: list[str] = []
        if is_dup_input or is_dup_result:
            raise ValueError("Duplicate implementation evidence; HOLD")
        if not verified_cli:
            reasons.append("gate_not_verified")
        if assignment_key is None:
            reasons.append("incomplete_assignment_identity")
        elif assignment_key in applied_assignments:
            raise ValueError("Duplicate assignment evidence; HOLD")
        elif assignment_key not in completed_by_assignment:
            reasons.append("no_matching_verified_completed_receipt")

        applied = verified_cli and not reasons and assignment_key is not None
        if applied and assignment_key is not None:
            applied_assignments.add(assignment_key)

        verdicts.append({
            "input_sha256": input_hash,
            "gate_result_sha256": gate_result_hash,
            "task_id": task_id,
            "provider": provider,
            "model_id": model_id,
            "source_sha256": source_sha,
            "verified_cli_implementation": verified_cli,
            "applied": applied,
            "status": "APPLIED" if applied else "HOLD",
            "reasons": sorted(reasons),
        })

    verdicts.sort(
        key=lambda v: (
            v["task_id"] or "",
            v["provider"] or "",
            v["model_id"] or "",
            v["input_sha256"],
        )
    )
    return verdicts, applied_assignments


def describe(node_id: str) -> dict[str, Any]:
    if node_id != NODE:
        raise ValueError(f"Unknown node id: {node_id}")
    return {
        "id": NODE,
        "name": "Agent Assignment Coverage",
        "pure": True,
        "advisory_only": True,
        "dispatch_authorized": False,
        "extra_llm_calls": 0,
        "external_actions": 0,
        "input_keys": sorted(_REQUIRED_INPUT_KEYS),
        "pinned_dependencies": dict(_PINS),
    }


def run(node_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if node_id != NODE:
        raise ValueError(f"Unknown node id: {node_id}")
    _exact_keys(data, _REQUIRED_INPUT_KEYS, "input")
    dag_input = _normalize_integral(data["dag_input"])
    _exact_keys(dag_input, _REQUIRED_DAG_KEYS, "dag_input")

    dag, router, gate = _deps()
    dag_node = dag.NODE

    dag_input_norm = dag.normalize_numbers(copy.deepcopy(dag_input))
    task_ids: set[str] = set()
    raw_tasks = dag_input_norm.get("tasks", [])
    if not isinstance(raw_tasks, list) or len(raw_tasks) > _MAX_ITEMS:
        raise ValueError("dag_input.tasks must be a bounded array")
    for idx, task in enumerate(raw_tasks):
        if not isinstance(task, dict) or not isinstance(task.get("id"), str):
            raise ValueError(f"Invalid task entry at index {idx}")
        tid = task["id"]
        if tid in task_ids:
            raise ValueError(f"Duplicate DAG task_id: {tid}")
        task_ids.add(tid)

    # 1. Baseline full-capacity DAG run (preserves graph IDs, deps, source, and safety checks).
    baseline_result = dag.run(dag_node, copy.deepcopy(dag_input_norm))
    if not isinstance(baseline_result, dict):
        raise ValueError("agent_execution_dag.run returned non-dict")
    source_by_task = _extract_source_sha_by_task(dag_input_norm, baseline_result)
    baseline_states = _dag_task_state_map(baseline_result)

    # 2. Evaluate role router decisions (exactly one per DAG task).
    route_decisions = _evaluate_routes(router, data["routes"], task_ids, dag_input_norm["as_of"], {t["id"]:t for t in dag_input_norm["tasks"]})

    # Narrow CLI providers only for undispatched tasks in a planning copy.
    routed_input = copy.deepcopy(dag_input_norm)
    ledger_ids = {r["task_id"] for r in dag_input_norm["receipts"]}
    for task in routed_input["tasks"]:
        decision = route_decisions[task["id"]]
        allowed = sorted(set(task["allowed_providers"]) & set(decision["allowed_providers"]))
        if task["id"] not in ledger_ids and decision["route"] == "OFFICIAL_CLI" and allowed:
            task["allowed_providers"] = allowed
    routed_result = dag.run(dag_node, routed_input)
    # 3. Inspect catalog and verified current receipts.
    catalog_map = _normalize_catalog_map(dag, dag_input_norm)
    stats: dict[tuple[str, str], dict[str, Any]] = {}

    def _ensure_stat(provider: str, model_id: str) -> dict[str, Any]:
        key = _model_key(provider, model_id)
        if key not in stats:
            cat = catalog_map.get(key, {"eligible": False, "groups": [], "route": None})
            stats[key] = {
                "provider": provider,
                "model_id": model_id,
                "eligible": bool(cat["eligible"]),
                "groups": list(cat["groups"]),
                "catalog_route": cat["route"],
                "assigned_count": 0,
                "running_count": 0,
                "completed_count": 0,
                "failed_count": 0,
                "failed_no_turn_count": 0,
                "unknown_count": 0,
                "attempted_execution_count": 0,
                "ready_proposed_count": 0,
                "completed_output_receipts": 0,
                "applied_implementation_count": 0,
                "has_current_verified_receipt": False,
                "status": "idle_unobserved",
                "verified_operational_idle": False,
            }
        return stats[key]

    for provider, model_id in catalog_map:
        _ensure_stat(provider, model_id)

    active_counts: dict[tuple[str, str], int] = {}
    completed_by_assignment: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    receipt_totals = {
        "assigned": 0,
        "running": 0,
        "completed": 0,
        "failed": 0,
        "failed_no_turn": 0,
        "unknown": 0,
        "attempted_execution": 0,
    }

    receipts = dag_input_norm.get("receipts", [])
    if not isinstance(receipts, list):
        raise ValueError("dag_input.receipts must be an array")
    for receipt in receipts:
        if not isinstance(receipt, dict):
            receipt_totals["unknown"] += 1
            continue
        tid = receipt.get("task_id")
        provider = receipt.get("provider")
        model_id = receipt.get("model_id")
        src = receipt.get("source_sha256")
        raw_status = receipt.get("status")
        if not isinstance(provider, str) or not isinstance(model_id, str):
            receipt_totals["unknown"] += 1
            continue
        entry = _ensure_stat(provider, model_id)

        current_source = source_by_task.get(tid) if isinstance(tid, str) else None
        task_state_info = baseline_states.get(tid, {}) if isinstance(tid, str) else {}
        dag_state = task_state_info.get("state")

        if (
            not _is_verified_receipt(receipt)
            or current_source is None
            or src != current_source
        ):
            entry["unknown_count"] += 1
            receipt_totals["unknown"] += 1
            continue

        # Stale running or DAG-downgraded HOLD/UNKNOWN must not count as active execution.
        if raw_status == "running" and dag_state != "RUNNING":
            entry["unknown_count"] += 1
            receipt_totals["unknown"] += 1
            continue

        if baseline_result.get("status") == "HOLD" or raw_status == "assigned" and dag_state == "BLOCKED" or raw_status == "completed" and dag_state != "COMPLETED" or raw_status == "failed" and dag_state not in ("FAILED","READY","HOLD"):
            entry["unknown_count"] += 1
            receipt_totals["unknown"] += 1
            continue
        entry["has_current_verified_receipt"] = True
        if raw_status in ("assigned","running","unknown"):
            active_counts[(provider, model_id)] = active_counts.get((provider, model_id), 0) + 1
        if raw_status == "assigned":
            entry["assigned_count"] += 1
            receipt_totals["assigned"] += 1
        elif raw_status == "running":
            entry["running_count"] += 1
            entry["attempted_execution_count"] += 1
            receipt_totals["running"] += 1
            receipt_totals["attempted_execution"] += 1
        elif raw_status == "completed":
            entry["completed_count"] += 1
            entry["completed_output_receipts"] += 1
            entry["attempted_execution_count"] += 1
            receipt_totals["completed"] += 1
            receipt_totals["attempted_execution"] += 1
            completed_by_assignment[(tid, provider, model_id, src)] = receipt
        elif raw_status == "failed":
            entry["failed_count"] += 1
            receipt_totals["failed"] += 1
            if receipt.get("no_turn_verified") is True:
                entry["failed_no_turn_count"] += 1
                receipt_totals["failed_no_turn"] += 1
            # A failed dispatch without a verified turn is not credited as execution.
        else:
            entry["unknown_count"] += 1
            receipt_totals["unknown"] += 1

    # 4. Optional diversity-first replan (cap each model max_parallel to max(1, active_count)).
    diverse_input = copy.deepcopy(routed_input)
    diverse_input["availability"] = _cap_availability_for_diversity(
        diverse_input["availability"], active_counts
    )
    diverse_result = dag.run(dag_node, diverse_input)
    if not isinstance(diverse_result, dict):
        raise ValueError("agent_execution_dag.run (diversity candidate) returned non-dict")

    base_ready, base_suppressed = _filter_ready_batch(
        routed_result.get("ready_batch", []), route_decisions
    )
    div_ready, div_suppressed = _filter_ready_batch(
        diverse_result.get("ready_batch", []), route_decisions
    )

    use_diverse = (
        len(div_ready) >= len(base_ready)
        and _distinct_models(div_ready) > _distinct_models(base_ready)
    )
    if use_diverse:
        plan_strategy = "diversity_first"
        selected_dag_result = diverse_result
        selected_ready = div_ready
        selected_suppressed = div_suppressed
    else:
        plan_strategy = "baseline"
        selected_dag_result = routed_result
        selected_ready = base_ready
        selected_suppressed = base_suppressed

    for proposal in selected_ready:
        entry = _ensure_stat(proposal["provider"], proposal["model_id"])
        entry["ready_proposed_count"] += 1

    # 5. Evaluate implementation evidence strictly via pinned gate.
    evidence_verdicts, applied_assignments = _evaluate_implementation_evidence(
        dag, gate, data["implementation_evidence"], completed_by_assignment
    )
    for _tid, provider, model_id, _src in applied_assignments:
        entry = _ensure_stat(provider, model_id)
        entry["applied_implementation_count"] += 1

    # 6. Derive per-model status without claiming verified operational idle.
    idle_unobserved_models = 0
    for entry in stats.values():
        if entry["applied_implementation_count"] > 0:
            entry["status"] = "applied_verified"
        elif entry["completed_output_receipts"] > 0:
            entry["status"] = "completed_output_unapplied"
        elif entry["running_count"] > 0:
            entry["status"] = "running_active"
        elif entry["assigned_count"] > 0:
            entry["status"] = "assigned_reserved"
        elif entry["ready_proposed_count"] > 0:
            entry["status"] = "ready_proposed"
        elif entry["failed_count"] > 0:
            entry["status"] = "failed_observed"
        elif entry["unknown_count"] > 0:
            entry["status"] = "unknown_observed"
        else:
            entry["status"] = "idle_unobserved"
            idle_unobserved_models += 1

    model_stats = [stats[k] for k in sorted(stats.keys())]
    sorted_routes = [route_decisions[k] for k in sorted(route_decisions.keys())]
    selected_states = _dag_task_state_map(selected_dag_result)
    proposed_ids = {p["task_id"] for p in selected_ready}
    def reported_state(tid):
        actual = selected_states.get(tid, {}).get("state", "UNKNOWN")
        if actual != "READY": return actual
        route = route_decisions[tid]["route"]
        if route == "NOL_NODE": return "NOL_REUSE_ADVISORY"
        if route == "DIRECT_DOT": return "DIRECT_DOT_REUSE_ADVISORY"
        return "READY" if tid in proposed_ids else "HOLD_ROUTE"
    task_states = [
        {
            "task_id": tid,
            "state": reported_state(tid),
            "route": route_decisions[tid]["route"],
            "route_action": route_decisions[tid]["action"],
        }
        for tid in sorted(task_ids)
    ]

    coverage_counts = {
        "catalog_models": len(catalog_map),
        "eligible_models": sum(1 for v in catalog_map.values() if v["eligible"]),
        "tracked_models": len(model_stats),
        "idle_unobserved_models": idle_unobserved_models,
        "assigned_reserved": receipt_totals["assigned"],
        "running_active": receipt_totals["running"],
        "completed_output_receipts": receipt_totals["completed"],
        "failed": receipt_totals["failed"],
        "failed_no_turn": receipt_totals["failed_no_turn"],
        "unknown_receipts": receipt_totals["unknown"],
        "attempted_execution": receipt_totals["attempted_execution"],
        "ready_proposed": len(selected_ready),
        "suppressed_ready": len(selected_suppressed),
        "distinct_ready_models": _distinct_models(selected_ready),
        "applied_implementations": len(applied_assignments),
        "rejected_evidence": sum(1 for v in evidence_verdicts if not v["applied"]),
    }

    payload = {
        "status": "READY_PROPOSALS" if selected_ready else "HOLD_OR_REUSE",
        "schema": NODE,
        "node": NODE,
        "advisory_only": True,
        "dispatch_authorized": False,
        "extra_llm_calls": 0,
        "external_actions": 0,
        "auto_retry": False,
        "auto_spend": False,
        "no_auto_retry_or_spend": True,
        "plan_strategy": plan_strategy,
        "plan_comparison": {
            "baseline_ready_count": len(base_ready),
            "baseline_distinct_models": _distinct_models(base_ready),
            "diversity_ready_count": len(div_ready),
            "diversity_distinct_models": _distinct_models(div_ready),
            "selected_strategy": plan_strategy,
        },
        "task_states": task_states,
        "model_stats": model_stats,
        "ready_proposals": selected_ready,
        "suppressed_ready": selected_suppressed,
        "route_decisions": sorted_routes,
        "coverage_counts": coverage_counts,
        "evidence_decisions": evidence_verdicts,
        "source_result_hashes": {
            "dag_input_sha256": dag.sha(dag_input_norm),
            "baseline_dag_result_sha256": baseline_result.get("result_sha256", dag.sha(baseline_result)),
            "selected_dag_result_sha256": selected_dag_result.get("result_sha256", dag.sha(selected_dag_result)),
            "routes_sha256": dag.sha(_normalize_integral(data["routes"])),
            "implementation_evidence_sha256": dag.sha(_normalize_integral(data["implementation_evidence"])),
        },
    }
    payload["result_sha256"] = dag.sha(payload)
    return payload
