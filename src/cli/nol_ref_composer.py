from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable

MAX_IO = 64
MAX_NODES = 128
MAX_SEARCH_STEPS = 1024

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_NODE_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_TYPE_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.\[\]]{0,63}$")
_TOKEN_RE = re.compile(r"^[a-zA-Z0-9_./:-]{1,64}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_sha(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,allow_nan=False)
    return _sha256_text(payload)


def _hold(reason: str, **extra: Any) -> dict[str, Any]:
    out = {
        "status": "HOLD",
        "reason": reason,
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }
    out.update(extra)
    return out


def _proposed(missing: list[dict[str, Any]], semantic_contract_sha256: str) -> dict[str, Any]:
    return {
        "status": "PROPOSED",
        "missing": missing,
        "semantic_contract_sha256": semantic_contract_sha256,
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }


def _is_triple_dict(val: Any) -> bool:
    if not isinstance(val, dict) or set(val.keys()) != {"type", "unit", "role"}:
        return False
    t, u, r = val["type"], val["unit"], val["role"]
    return (
        isinstance(t, str) and t in {"object","array","string","number","bool","sha256","epoch_ms"}
        and isinstance(u, str) and bool(_TOKEN_RE.fullmatch(u))
        and isinstance(r, str) and bool(_TOKEN_RE.fullmatch(r))
    )


def _triple(val: dict[str, Any]) -> tuple[str, str, str]:
    return (val["type"], val["unit"], val["role"])


def _validate_request(request: Any) -> tuple[str, dict[str, tuple[str, str, str]], dict[str, tuple[str, str, str]]] | str:
    if not isinstance(request, dict) or set(request.keys()) != {"name", "inputs", "outputs"}:
        return "invalid_request_keys"
    name = request["name"]
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        return "invalid_request_name"
    inputs = request["inputs"]
    outputs = request["outputs"]
    if not isinstance(inputs, dict) or not isinstance(outputs, dict):
        return "invalid_request_io"
    if len(inputs) > MAX_IO or len(outputs) > MAX_IO or len(outputs) == 0:
        return "request_io_bounds_exceeded"
    in_map: dict[str, tuple[str, str, str]] = {}
    for k, v in inputs.items():
        if not isinstance(k, str) or k in {"constructor","prototype","__proto__"} or not _NAME_RE.fullmatch(k) or not _is_triple_dict(v):
            return f"invalid_request_input:{k}"
        in_map[k] = _triple(v)
    out_map: dict[str, tuple[str, str, str]] = {}
    for k, v in outputs.items():
        if not isinstance(k, str) or k in {"constructor","prototype","__proto__"} or not _NAME_RE.fullmatch(k) or not _is_triple_dict(v):
            return f"invalid_request_output:{k}"
        out_map[k] = _triple(v)
    return name, in_map, out_map


def _validate_catalog_and_roles(
    catalog: Any, port_roles: Any
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str, str], list[tuple[str, str]]]] | str:
    if not isinstance(catalog, dict) or not isinstance(port_roles, dict):
        return "invalid_catalog_or_port_roles"
    if len(catalog) > MAX_NODES:
        return "catalog_bounds_exceeded"
    if not all(type(k) is str for k in catalog) or not all(type(k) is str for k in port_roles):return "invalid_catalog_key"
    if set(catalog.keys()) != set(port_roles.keys()):
        return "port_roles_node_key_mismatch"

    normalized: dict[str, dict[str, Any]] = {}
    producers: dict[tuple[str, str, str], list[tuple[str, str]]] = {}

    for node_id in sorted(catalog.keys()):
        if not isinstance(node_id, str) or not _NODE_ID_RE.fullmatch(node_id):
            return f"invalid_node_id:{node_id}"
        spec = catalog[node_id]
        roles = port_roles[node_id]
        if not isinstance(spec, dict) or set(spec.keys()) != {
            "version", "source_sha256", "effect", "inputs", "outputs"
        }:
            return f"invalid_catalog_entry:{node_id}"
        if not isinstance(roles, dict) or set(roles.keys()) != {"inputs", "outputs"}:
            return f"invalid_port_roles_entry:{node_id}"

        version = spec["version"]
        sha = spec["source_sha256"]
        effect = spec["effect"]
        if not isinstance(version, str) or not _TOKEN_RE.fullmatch(version):
            return f"invalid_node_version:{node_id}"
        if not isinstance(sha, str) or not _SHA256_RE.fullmatch(sha):
            return f"invalid_node_sha256:{node_id}"
        if effect != "pure_det":
            return f"non_pure_effect:{node_id}"

        in_types, out_types = spec["inputs"], spec["outputs"]
        in_roles, out_roles = roles["inputs"], roles["outputs"]
        if (
            not isinstance(in_types, dict) or not isinstance(out_types, dict)
            or not isinstance(in_roles, dict) or not isinstance(out_roles, dict)
        ):
            return f"invalid_port_maps:{node_id}"
        if not all(type(k) is str for k in (*in_types,*out_types,*in_roles,*out_roles)):return "invalid_port_key"
        if set(in_types.keys()) != set(in_roles.keys()):
            return f"input_port_roles_mismatch:{node_id}"
        if set(out_types.keys()) != set(out_roles.keys()):
            return f"output_port_roles_mismatch:{node_id}"
        if len(in_types) > MAX_IO or len(out_types) > MAX_IO:
            return f"node_io_bounds_exceeded:{node_id}"

        norm_in: dict[str, tuple[str, str, str]] = {}
        for port in sorted(in_types.keys()):
            t = in_types[port]
            ur = in_roles[port]
            if (
                not isinstance(port, str) or not _NAME_RE.fullmatch(port)
                or not isinstance(t, str) or not _TYPE_RE.fullmatch(t)
                or not isinstance(ur, (list, tuple)) or len(ur) != 2
                or not isinstance(ur[0], str) or not _TOKEN_RE.fullmatch(ur[0])
                or not isinstance(ur[1], str) or not _TOKEN_RE.fullmatch(ur[1])
            ):
                return f"invalid_input_port:{node_id}.{port}"
            norm_in[port] = (t, ur[0], ur[1])

        norm_out: dict[str, tuple[str, str, str]] = {}
        for port in sorted(out_types.keys()):
            t = out_types[port]
            ur = out_roles[port]
            if (
                not isinstance(port, str) or not _NAME_RE.fullmatch(port)
                or not isinstance(t, str) or not _TYPE_RE.fullmatch(t)
                or not isinstance(ur, (list, tuple)) or len(ur) != 2
                or not isinstance(ur[0], str) or not _TOKEN_RE.fullmatch(ur[0])
                or not isinstance(ur[1], str) or not _TOKEN_RE.fullmatch(ur[1])
            ):
                return f"invalid_output_port:{node_id}.{port}"
            triple = (t, ur[0], ur[1])
            norm_out[port] = triple
            producers.setdefault(triple, []).append((node_id, port))

        normalized[node_id] = {
            "version": version,
            "source_sha256": sha,
            "effect": effect,
            "inputs": norm_in,
            "outputs": norm_out,
        }

    return normalized, producers


def compose(
    request: dict[str, Any],
    catalog: dict[str, dict[str, Any]],
    port_roles: dict[str, dict[str, dict[str, list[str]]]],
    compile_source: Callable[[str], Any],
    format_graph: Callable[[Any], str],
    *, direct_compile=None, direct_export=None,
) -> dict[str, Any]:
    req_res = _validate_request(request)
    if isinstance(req_res, str):
        return _hold(req_res)
    req_name, req_inputs, req_outputs = req_res

    cat_res = _validate_catalog_and_roles(catalog, port_roles)
    if isinstance(cat_res,str):return _hold(cat_res)
    norm_catalog,producers=cat_res
    try:
        semantic_contract_sha256=_canonical_sha({"schema":"nol.first-build.contract.v1","catalog":norm_catalog,
            "name":req_name,"inputs":req_inputs,"outputs":req_outputs})
    except (TypeError,ValueError,OverflowError,RecursionError):return _hold("invalid_contract_payload")

    inputs_by_triple: dict[tuple[str, str, str], list[str]] = {}
    for in_name, triple in sorted(req_inputs.items()):
        inputs_by_triple.setdefault(triple, []).append(in_name)

    used_nodes: set[str] = set()
    used_inputs: set[str] = set()
    wires: set[tuple[str, str, str]] = set()
    output_sources: dict[str, tuple[str, str]] = {}
    missing: list[dict[str, Any]] = []
    visiting: set[str] = set()
    visited: set[str] = set()
    steps = 0

    def _resolve_node(node_id: str) -> str | None:
        nonlocal steps
        if node_id in visited:
            used_nodes.add(node_id)
            return None
        if node_id in visiting:
            return f"cycle_detected:{node_id}"
        steps += 1
        if steps > MAX_SEARCH_STEPS:
            return "search_step_limit_exceeded"

        visiting.add(node_id)
        used_nodes.add(node_id)
        spec = norm_catalog[node_id]

        for port, triple in sorted(spec["inputs"].items()):
            ext_matches = inputs_by_triple.get(triple, [])
            prod_matches = producers.get(triple, [])
            if ext_matches and prod_matches:
                visiting.remove(node_id)
                return f"ambiguous_source:{node_id}.{port}"
            if len(ext_matches) > 1:
                visiting.remove(node_id)
                return f"ambiguous_input:{node_id}.{port}:{ext_matches}"
            if len(ext_matches) == 1:
                in_name = ext_matches[0]
                used_inputs.add(in_name)
                wires.add((f"${in_name}", node_id, port))
                continue

            prod_matches = producers.get(triple, [])
            if len(prod_matches) > 1:
                visiting.remove(node_id)
                return f"ambiguous_producer:{node_id}.{port}:{prod_matches}"
            if len(prod_matches) == 0:
                if any(k[2]==triple[2] and k!=triple for k in (*inputs_by_triple,*producers)):
                    visiting.remove(node_id)
                    return f"contract_type_or_unit_mismatch:{node_id}.{port}"
                missing.append(
                    {
                        "consuming_port": f"{node_id}.{port}",
                        "contract": {"type": triple[0], "unit": triple[1], "role": triple[2]},
                    }
                )
                continue

            src_node, src_port = prod_matches[0]
            err = _resolve_node(src_node)
            if err is not None:
                visiting.remove(node_id)
                return err
            wires.add((f"{src_node}.{src_port}", node_id, port))

        visiting.remove(node_id)
        visited.add(node_id)
        return None

    for out_name, triple in sorted(req_outputs.items()):
        prod_matches = producers.get(triple, [])
        if len(prod_matches) > 1:
            return _hold(
                f"ambiguous_output_producer:{out_name}:{prod_matches}",
                semantic_contract_sha256=semantic_contract_sha256,
            )
        if len(prod_matches) == 0:
            if any(k[2]==triple[2] and k!=triple for k in producers):
                return _hold(f"contract_type_or_unit_mismatch:emit.{out_name}",semantic_contract_sha256=semantic_contract_sha256)
            missing.append(
                {
                    "consuming_port": f"emit.{out_name}",
                    "contract": {"type": triple[0], "unit": triple[1], "role": triple[2]},
                }
            )
            continue

        src_node, src_port = prod_matches[0]
        err = _resolve_node(src_node)
        if err is not None:
            return _hold(err, semantic_contract_sha256=semantic_contract_sha256)
        output_sources[out_name] = (src_node, src_port)

    if missing:
        missing_sorted = sorted(
            missing,
            key=lambda m: (
                m["consuming_port"],
                m["contract"]["type"],
                m["contract"]["unit"],
                m["contract"]["role"],
            ),
        )
        return _proposed(missing_sorted, semantic_contract_sha256)

    sorted_nodes = sorted(used_nodes)
    width = max(2, len(str(len(sorted_nodes))))
    aliases = {node_id: f"n{idx:0{width}d}" for idx, node_id in enumerate(sorted_nodes, start=1)}

    def _alias_src(src: str) -> str:
        if src.startswith("$"):
            return src
        nid, port = src.rsplit(".", 1)
        return f"{aliases[nid]}.{port}"

    if direct_compile is not None:
        body = {
            "schema": "nol.ref-graph.v1",
            "name": req_name,
            "inputs": {in_name: req_inputs[in_name][0] for in_name in sorted(used_inputs)},
            "nodes": {
                aliases[node_id]: {
                    "node_id": node_id,
                    "version": norm_catalog[node_id]["version"],
                    "source_sha256": norm_catalog[node_id]["source_sha256"],
                }
                for node_id in sorted_nodes
            },
            "wires": sorted(
                (
                    {"source": _alias_src(src), "to": f"{aliases[dst_node]}.{dst_port}", "guard": None}
                    for src, dst_node, dst_port in wires
                ),
                key=lambda w: (w["source"], w["to"]),
            ),
            "outputs": {
                out_name: f"{aliases[src_node]}.{src_port}"
                for out_name, (src_node, src_port) in sorted(output_sources.items())
            },
        }
        try:
            graph = direct_compile(body)
            formatted = direct_export(graph) if direct_export is not None else ""
        except Exception:
            return _hold("compiler_roundtrip_error", semantic_contract_sha256=semantic_contract_sha256)

        if type(graph) is not dict or type(graph.get("graph_sha256")) is not str or not _SHA256_RE.fullmatch(graph["graph_sha256"]):
            return _hold("roundtrip_mismatch", semantic_contract_sha256=semantic_contract_sha256)
    else:
        lines: list[str] = [f"@R 1 {req_name}"]
        for in_name in sorted(used_inputs):
            lines.append(f"in {in_name}:{req_inputs[in_name][0]}")
        for node_id in sorted_nodes:
            spec = norm_catalog[node_id]
            lines.append(f"node {aliases[node_id]}={node_id}@{spec['version']}#{spec['source_sha256']}")

        edges = sorted(
            (f"{_alias_src(src)}>{aliases[dst_node]}.{dst_port}" for src, dst_node, dst_port in wires)
        )
        lines.extend(edges)

        for out_name in sorted(output_sources.keys()):
            src_node, src_port = output_sources[out_name]
            lines.append(f"emit {out_name}={aliases[src_node]}.{src_port}")

        source = "\n".join(lines) + "\n"

        try:
            graph = compile_source(source)
            formatted = format_graph(graph)
            recompiled = compile_source(formatted)
            reformatted = format_graph(recompiled)
        except Exception:
            return _hold("compiler_roundtrip_error", semantic_contract_sha256=semantic_contract_sha256)

        if type(graph) is not dict or type(graph.get("graph_sha256")) is not str or not _SHA256_RE.fullmatch(graph["graph_sha256"]) or recompiled != graph or reformatted != formatted:
            return _hold("roundtrip_mismatch", semantic_contract_sha256=semantic_contract_sha256)

    unused_inputs = sorted(set(req_inputs.keys()) - used_inputs)
    return {
        "status": "COMPOSED",
        "graph":graph,"graph_sha256":graph["graph_sha256"],
        "source": formatted,"authoring_mode":"DIRECT_GRAPH_IR" if direct_compile is not None else "LEGACY_COMPAT",
        "source_sha256": _sha256_text(formatted),
        "semantic_contract_sha256": semantic_contract_sha256,
        "nodes":[{"alias":alias,**pin} for alias,pin in sorted(graph["nodes"].items())],
        "edges":[w["source"]+">"+w["to"] for w in graph["wires"]],
        "unused_inputs": unused_inputs,
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }

# Semantic units/roles are curated exact mappings for the already source-pinned
# port contracts. No inference from names, types or arbitrary generated source.
ROLE_BINDINGS = {
 "rust.module_file_graph.v1":{"inputs":{"observations":["rust_ast_facts.v1","rust.ast.facts"],"roots":["rust_crate_roots.v1","rust.crate.roots"],"configuration":["rust_configuration.v1","rust.project.configuration"]},"outputs":{"status":["status.v1","rust.module.graph.status"],"graph":["rust_module_graph.v1","rust.module.graph"],"graph_sha256":["sha256","rust.module.graph.sha"],"full_semantic_impact_status":["status.v1","rust.module.semantic_hold"]}},
 "rust.module_impact.v1":{"inputs":{"before":["rust_module_bundle.v1","rust.module.before_manifest"],"after":["rust_module_bundle.v1","rust.module.after_manifest"]},"outputs":{"status":["status.v1","rust.module.impact.status"],"coverage_known":["bool","rust.module.impact.coverage_known"],"known_affected":["rust_paths.v1","rust.module.impact.declared_affected"],"safe_affected":["rust_paths.v1","rust.module.impact.conservative_affected"],"unchanged":["rust_paths.v1","rust.module.impact.unchanged"],"impact_sha256":["sha256","rust.module.impact.sha"],"full_semantic_impact_status":["status.v1","rust.module.impact.semantic_hold"]}},
 'primitive.order_select_text.v1':{'inputs': {'order': ['order.enum.v1', 'primitive.compare.order'], 'lower': ['text.label.v1', 'primitive.select.lower'], 'equal': ['text.label.v1', 'primitive.select.equal'], 'higher': ['text.label.v1', 'primitive.select.higher']}, 'outputs': {'outcome': ['text.label.v1', 'primitive.selected_text']}},
 'primitive.u32_compare.v1':{'inputs': {'left': ['u32.dimensionless.v1', 'primitive.compare.left'], 'right': ['u32.dimensionless.v1', 'primitive.compare.right']}, 'outputs': {'order': ['order.enum.v1', 'primitive.compare.order']}},
 'primitive.u32_increment.v1':{'inputs': {'value': ['u32.dimensionless.v1', 'primitive.increment.value']}, 'outputs': {'incremented': ['u32.dimensionless.v1', 'primitive.incremented']}},
 'primitive.u32_multiply.v1':{'inputs': {'left': ['u32.dimensionless.v1', 'primitive.incremented'], 'right': ['u32.dimensionless.v1', 'primitive.multiply.right']}, 'outputs': {'product': ['u32.dimensionless.v1', 'primitive.product']}},
 "agent.catalog_refresh_diff.v1":{"inputs":{"as_of":["epoch_ms","catalog.as_of"],"prior":["provider_snapshot.v1","catalog.before"],"current":["provider_snapshot.v1","catalog.after"]},"outputs":{"providers":["provider_diff.v1","catalog.diff"],"result_sha256":["sha256","catalog.diff.sha"]}},
 "repo.graph_index.v1":{"inputs":{"files":["source_snapshot.v1","repo.snapshot.after"]},"outputs":{"status":["status.v1","repo.index.status"],"graph_sha256":["sha256","repo.graph.sha"],"files":["indexed_sources.v1","repo.index.files"]}},
 "repo.snapshot_delta.v1":{"inputs":{"prior":["source_snapshot.v1","repo.snapshot.before"],"prior_sha256":["sha256","repo.snapshot.before.sha"],"event_status":["status.v1","repo.events.status"],"events":["repo_events.v1","repo.events"]},"outputs":{"status":["status.v1","repo.delta.status"],"snapshot":["source_snapshot.v1","repo.snapshot.after"],"snapshot_sha256":["sha256","repo.snapshot.after.sha"]}},
 "build.incremental_dag.v1":{"inputs":{"before":["source_snapshot.v1","repo.snapshot.before"],"after":["source_snapshot.v1","repo.snapshot.after"]},"outputs":{"status":["status.v1","build.status"],"incremental":["build_receipt.v1","build.incremental"],"fresh":["build_receipt.v1","build.fresh"],"parity":["bool","build.parity"]}},
 "dev.test_selection.v1":{"inputs":{"before":["manifest_sha.v1","tests.manifest.before"],"after":["manifest_sha.v1","tests.manifest.after"],"tests":["test_cases.v1","tests.cases"]},"outputs":{"status":["status.v1","tests.selection.status"],"selected_cases":["selected_cases.v1","tests.selected"],"unaffected_cases":["unaffected_cases.v1","tests.unaffected"]}},
 "qa.test_result_aggregate.v1":{"inputs":{"expected":["qa_expected.v1","qa.expected"],"observed":["qa_observed.v1","qa.observed"]},"outputs":{"totals":["qa_totals.v1","qa.totals"],"cases":["qa_results.v1","qa.cases"],"evidence_summary_sha256":["sha256","qa.evidence.sha"]}},
 "task.eta_progress.v1":{"inputs":{"stages":["eta_stages.v1","task.eta.stages"]},"outputs":{"status":["status.v1","task.eta.status"],"stage_count":["count.records.v1","task.eta.stage_count"],"progress_basis_points":["basis_points.v1","task.eta.progress"],"stages":["eta_stage_results.v1","task.eta.results"],"result_sha256":["sha256","task.eta.sha"]}},
 "launch.post_monitor.v1":{"inputs":{"previous":["launch_observation.v1","launch.monitor.previous"],"current":["launch_observation.v1","launch.monitor.current"]},"outputs":{"status":["status.v1","launch.monitor.status"],"elapsed_ms":["duration_ms.v1","launch.monitor.elapsed"],"should_report":["bool","launch.monitor.should_report"],"observations_incomplete":["bool","launch.monitor.incomplete"],"scheduled":["bool","launch.monitor.scheduled"],"result_sha256":["sha256","launch.monitor.sha"]}},
 "search.snapshot_query.v1":{"inputs":{"files":["search_files.v1","search.files"],"query":["search_query.v1","search.query"]},"outputs":{"matches":["search_matches.v1","search.matches"],"files":["count.records.v1","search.files.count"],"snapshot_id":["sha256","search.snapshot.id"],"candidate_snapshot":["bool","search.candidate"],"live_complete":["bool","search.live_complete"],"freshness":["snapshot_freshness.v1","search.freshness"],"version":["schema_version.v1","search.version"]}},
}
PROMOTED_ROLE = {"inputs":{"selected_cases":["selected_cases.v1","tests.selected"],"selection_status":["status.v1","tests.selection.status"]},"outputs":{"count":["count.records.v1","tests.selected.count"]}}
