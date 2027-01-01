"""Pure deterministic Rust module/file graph and impact analysis nodes.

Scope: module-declaration and explicit module-path dependencies only.
Inputs are pre-extracted AST facts supplied by a trusted local host;
this module does not read the filesystem, access the network, run eval,
or authenticate external facts.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

GRAPH_ID = "rust.module_file_graph.v1"
IMPACT_ID = "rust.module_impact.v1"
SCHEMA_VERSION = "rust.module_file_graph.schema.v1"

MAX_FILES = 1500
MAX_ROOTS = 256
MAX_MODULES_PER_FILE = 512
MAX_PATHS_PER_FILE = 2048
MAX_ISSUES_PER_FILE = 512
MAX_SEGMENTS = 64
MAX_STR_LEN = 256

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_REASON_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


def _canon_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,allow_nan=False)


def _sha256_obj(obj: Any) -> str:
    return hashlib.sha256(_canon_json(obj).encode("utf-8")).hexdigest()


def _is_valid_rel_rs_path(path: Any) -> bool:
    if not isinstance(path, str) or not path or len(path) > MAX_STR_LEN:
        return False
    if "\\" in path or ":" in path or path.startswith("/") or path.endswith("/") or not path.endswith(".rs"):
        return False
    parts = path.split("/")
    for p in parts:
        if not p or p in (".", "..") or p.endswith(".") or p.endswith(" ") or any(ord(c) < 32 or c in '<>:"|?*' for c in p):
            return False
    return True


def _is_valid_ident(name: Any) -> bool:
    return isinstance(name, str) and len(name) <= MAX_STR_LEN and bool(_IDENT_RE.fullmatch(name))


def _sanitize_reason(reason: Any) -> str:
    if isinstance(reason, str) and _REASON_RE.fullmatch(reason):
        return reason
    return "ast_issue_unspecified"


def _dirname(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[1] if "/" in path else path


def _join_rel(*parts: str) -> str:
    return "/".join(p for p in parts if p)


def _normalize_override(base_dir: str, override: str) -> str | None:
    if not _is_valid_rel_rs_path(override):
        return None
    return _join_rel(base_dir, override) if base_dir else override


def _with_result_envelope(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out["full_semantic_impact_status"]="HOLD"
    out["runtime_llm_calls"] = 0
    out["external_actions"] = 0
    out["result_sha256"] = _sha256_obj(out)
    return out


def _validate_observations(observations: Any, roots: Any) -> tuple[dict[str, dict[str, Any]], list[str], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    if not isinstance(observations, list) or len(observations) > MAX_FILES:
        issues.append({"kind": "invalid_input", "path": "", "line": 0, "reason": "observations_invalid_or_exceeds_max_files"})
        return {}, [], issues
    if not isinstance(roots, list) or not roots or len(roots) > MAX_ROOTS:
        issues.append({"kind": "invalid_input", "path": "", "line": 0, "reason": "roots_invalid_or_empty"})
        return {}, [], issues

    norm_roots: list[str] = []
    seen_roots: set[str] = set()
    for r in roots:
        if not _is_valid_rel_rs_path(r):
            issues.append({"kind": "invalid_root", "path": "", "line": 0, "reason": "root_path_invalid"})
            continue
        if r in seen_roots:
            issues.append({"kind": "duplicate_root", "path": r, "line": 0, "reason": "duplicate_root"})
            continue
        seen_roots.add(r)
        norm_roots.append(r)

    obs_map: dict[str, dict[str, Any]] = {}
    seen_fold=set()
    for entry in observations:
        if type(entry) is not dict or set(entry)!={"path","source_sha256","modules","paths","issues"}:
            issues.append({"kind": "invalid_observation", "path": "", "line": 0, "reason": "observation_not_object"})
            continue
        path = entry.get("path")
        sha = entry.get("source_sha256")
        if not _is_valid_rel_rs_path(path):
            issues.append({"kind": "invalid_path", "path": "", "line": 0, "reason": "observation_path_invalid"})
            continue
        if not isinstance(sha, str) or not _HEX64_RE.fullmatch(sha):
            issues.append({"kind": "invalid_digest", "path": path, "line": 0, "reason": "source_sha256_invalid"})
            continue
        if path.casefold() in seen_fold:
            issues.append({"kind": "duplicate_file", "path": path, "line": 0, "reason": "duplicate_observation_path"})
            continue

        seen_fold.add(path.casefold())
        mods = entry.get("modules", [])
        paths = entry.get("paths", [])
        file_issues = entry.get("issues", [])
        if (
            not isinstance(mods, list)
            or len(mods) > MAX_MODULES_PER_FILE
            or not isinstance(paths, list)
            or len(paths) > MAX_PATHS_PER_FILE
            or not isinstance(file_issues, list)
            or len(file_issues) > MAX_ISSUES_PER_FILE
        ):
            issues.append({"kind": "bounds_exceeded", "path": path, "line": 0, "reason": "file_facts_invalid_or_exceed_bounds"})
            # Keep file identity (and bounded available facts), never drop a
            # real path silently when a semantic observation exceeds its budget.
            mods=mods[:MAX_MODULES_PER_FILE] if type(mods) is list else []
            paths=paths[:MAX_PATHS_PER_FILE] if type(paths) is list else []
            file_issues=file_issues[:MAX_ISSUES_PER_FILE] if type(file_issues) is list else []

        norm_mods: list[dict[str, Any]] = []
        for m in mods:
            if not isinstance(m, dict):
                issues.append({"kind": "invalid_module_fact", "path": path, "line": 0, "reason": "module_fact_not_object"})
                continue
            ctx = m.get("context", [])
            name = m.get("name")
            external = m.get("external")
            override = m.get("path_override")
            line = m.get("line", 0)
            if (
                not isinstance(ctx, list)
                or len(ctx) > MAX_SEGMENTS
                or not all(_is_valid_ident(c) for c in ctx)
                or not _is_valid_ident(name)
                or not isinstance(external, bool)
                or (override is not None and not isinstance(override, str))
                or not isinstance(line, int)
                or isinstance(line, bool)
                or line < 0
            ):
                issues.append({"kind": "invalid_module_fact", "path": path, "line": 0, "reason": "module_fact_schema_invalid"})
                continue
            norm_mods.append({
                "context": list(ctx),
                "name": name,
                "external": external,
                "path_override": override,
                "line": line,
            })

        norm_paths: list[dict[str, Any]] = []
        for p in paths:
            if not isinstance(p, dict):
                issues.append({"kind": "invalid_path_fact", "path": path, "line": 0, "reason": "path_fact_not_object"})
                continue
            ctx = p.get("context", [])
            segs = p.get("segments", [])
            kind = p.get("kind")
            line = p.get("line", 0)
            if (
                not isinstance(ctx, list)
                or len(ctx) > MAX_SEGMENTS
                or not all(_is_valid_ident(c) for c in ctx)
                or not isinstance(segs, list)
                or not segs
                or len(segs) > MAX_SEGMENTS
                or not all(_is_valid_ident(s) for s in segs)
                or kind not in ("use", "qualified")
                or not isinstance(line, int)
                or isinstance(line, bool)
                or line < 0
            ):
                issues.append({"kind": "invalid_path_fact", "path": path, "line": 0, "reason": "path_fact_schema_invalid"})
                continue
            norm_paths.append({
                "context": list(ctx),
                "segments": list(segs),
                "kind": kind,
                "line": line,
            })

        norm_file_issues: list[dict[str, Any]] = []
        for iss in file_issues:
            if not isinstance(iss, dict):
                issues.append({"kind": "ast_issue", "path": path, "line": 0, "reason": "ast_issue_not_object"})
                continue
            line = iss.get("line", 0)
            if not isinstance(line, int) or isinstance(line, bool) or line < 0:
                line = 0
            reason = _sanitize_reason(iss.get("reason"))
            norm_file_issues.append({"kind": "ast_issue", "path": path, "line": line, "reason": reason})

        obs_map[path] = {
            "path": path,
            "source_sha256": sha,
            "modules": sorted(norm_mods, key=lambda x: (x["line"], x["context"], x["name"], x["external"], x["path_override"] or "")),
            "paths": sorted(norm_paths, key=lambda x: (x["line"], x["kind"], x["context"], x["segments"])),
            "issues": sorted(norm_file_issues, key=lambda x: (x["line"], x["reason"])),
        }

    return obs_map, sorted(norm_roots), issues


def _resolve_child_file(
    owner_file: str,
    is_root: bool,
    context: list[str],
    mod_name: str,
    path_override: str | None,
    obs_map: dict[str, dict[str, Any]],
) -> tuple[str | None, str | None]:
    owner_dir = _dirname(owner_file)
    base_name = _basename(owner_file)

    if path_override is not None:
        if context:
            return None, "inline_path_override_unsupported"
        target = _normalize_override(owner_dir, path_override)
        if target is None:
            return None, "unsafe_path_override"
        if target not in obs_map:
            return None, "missing_path_override_target"
        return target, None

    if is_root or base_name=="mod.rs":
        search_dir = _join_rel(owner_dir, *context)
    else:
        stem = base_name[:-3]
        search_dir = _join_rel(owner_dir, stem, *context)

    cand_file = _join_rel(search_dir, f"{mod_name}.rs")
    cand_mod = _join_rel(search_dir, mod_name, "mod.rs")
    matches = [c for c in (cand_file, cand_mod) if c in obs_map]
    if len(matches) == 0:
        return None, "missing_module_file"
    if len(matches) > 1:
        return None, "ambiguous_module_file"
    return matches[0], None


def graph(observations: list[dict[str, Any]], roots: list[str], configuration=None) -> dict[str, Any]:
    """Build deterministic Rust module/file graph from pre-extracted AST observations."""
    obs_map, norm_roots, issues = _validate_observations(observations, roots)
    configuration={"manifest_sha256":None,"issues":[]} if configuration is None else configuration
    if type(configuration) is not dict or set(configuration)!={"manifest_sha256","issues"} or (configuration["manifest_sha256"] is not None and (type(configuration["manifest_sha256"]) is not str or not _HEX64_RE.fullmatch(configuration["manifest_sha256"]))) or type(configuration["issues"]) is not list or len(configuration["issues"])>256 or not all(type(x) is str and _REASON_RE.fullmatch(x) for x in configuration["issues"]):raise ValueError("invalid project configuration")
    configuration={"manifest_sha256":configuration["manifest_sha256"],"issues":sorted(set(configuration["issues"]))}
    for reason in configuration["issues"]:issues.append({"kind":"manifest_scope","path":"","line":0,"reason":reason})

    for path in sorted(obs_map):
        issues.extend(obs_map[path]["issues"])

    edges_set: set[tuple[str, str, str, str, str]] = set()
    file_roots: dict[str, set[str]] = {p: set() for p in obs_map}
    file_addrs: dict[str, set[str]] = {p: set() for p in obs_map}
    root_trees: dict[str, dict[str, str]] = {}

    for root in norm_roots:
        if root not in obs_map:
            issues.append({"kind": "missing_root", "path": root, "line": 0, "reason": "root_file_missing"})
            continue

        # module_addr_tuple -> file_path
        mod_map: dict[tuple[str, ...], str] = {(): root}
        file_roots[root].add(root)
        file_addrs[root].add(f"{root}::crate")

        # DFS stack: (file_path, mod_addr_tuple, is_root, active_ancestors)
        visited_in_root: dict[str, tuple[str, ...]] = {root: ()}

        def walk(curr_file: str, curr_addr: tuple[str, ...], is_root_file: bool, stack: set[str]) -> None:
            if len(stack)>64:
                issues.append({"kind":"module_depth","path":curr_file,"line":0,"reason":"module_depth_bound"})
                return
            for m in obs_map[curr_file]["modules"]:
                ctx = tuple(m["context"])
                child_addr = curr_addr + ctx + (m["name"],)
                if len(child_addr)>MAX_SEGMENTS:
                    issues.append({"kind":"module_depth","path":curr_file,"line":m["line"],"reason":"logical_module_address_bound"});continue
                if child_addr in mod_map:
                    issues.append({
                        "kind": "duplicate_module",
                        "path": curr_file,
                        "line": m["line"],
                        "reason": "duplicate_module_declaration",
                    })
                    continue

                if not m["external"]:
                    if m["path_override"] is not None:
                        issues.append({
                            "kind": "inline_override",
                            "path": curr_file,
                            "line": m["line"],
                            "reason": "inline_module_path_override_unsupported",
                        })
                        continue
                    mod_map[child_addr] = curr_file
                    file_addrs[curr_file].add(f"{root}::" + "::".join(("crate",) + child_addr))
                    continue

                target, err = _resolve_child_file(
                    curr_file,
                    is_root_file,
                    m["context"],
                    m["name"],
                    m["path_override"],
                    obs_map,
                )
                if err is not None or target is None:
                    issues.append({
                        "kind": "module_resolution",
                        "path": curr_file,
                        "line": m["line"],
                        "reason": err or "module_resolution_failed",
                    })
                    continue

                if target in stack:
                    issues.append({
                        "kind": "declaration_cycle",
                        "path": curr_file,
                        "line": m["line"],
                        "reason": "module_declaration_cycle",
                    })
                    continue

                if target in visited_in_root:
                    issues.append({
                        "kind": "duplicate_file_inclusion",
                        "path": curr_file,
                        "line": m["line"],
                        "reason": "file_declared_multiple_times_in_root",
                    })
                    continue

                mod_map[child_addr] = target
                visited_in_root[target] = child_addr
                file_roots[target].add(root)
                addr_str = f"{root}::" + "::".join(("crate",) + child_addr)
                file_addrs[target].add(addr_str)
                edges_set.add((curr_file, target, "mod", root, addr_str))

                stack.add(target)
                if m["path_override"] is not None and obs_map[target]["modules"]:
                    issues.append({"kind":"module_resolution","path":target,"line":0,"reason":"nested_modules_after_path_override_unverified"})
                else:walk(target, child_addr, False, stack)
                stack.remove(target)

        walk(root, (), True, {root})
        root_trees[root] = {
            "::".join(("crate",) + k): v for k, v in sorted(mod_map.items())
        }

        # Resolve explicit crate/self/super and relative known module path dependencies.
        for owner_file, owner_addr in sorted(visited_in_root.items()):
            for p in obs_map[owner_file]["paths"]:
                segs = p["segments"]
                base_addr = owner_addr + tuple(p["context"])
                if len(base_addr)>MAX_SEGMENTS:
                    issues.append({"kind":"module_depth","path":owner_file,"line":p["line"],"reason":"logical_module_address_bound"});continue
                first = segs[0]

                if first == "crate":
                    rem = segs[1:]
                    start_addr: tuple[str, ...] = ()
                elif first == "self":
                    rem = segs[1:]
                    start_addr = base_addr
                elif first == "super":
                    idx = 0
                    cur = list(base_addr)
                    underflow = False
                    while idx < len(segs) and segs[idx] == "super":
                        if not cur:
                            underflow = True
                            break
                        cur.pop()
                        idx += 1
                    if underflow:
                        issues.append({
                            "kind": "unresolved_path",
                            "path": owner_file,
                            "line": p["line"],
                            "reason": "super_exceeds_crate_root",
                        })
                        continue
                    start_addr = tuple(cur)
                    rem = segs[idx:]
                else:
                    # Relative to current module scope first, else unresolved/external.
                    start_addr = base_addr
                    rem = segs

                if not rem:
                    target_file = mod_map.get(start_addr)
                    if target_file is None:
                        issues.append({
                            "kind": "unresolved_path",
                            "path": owner_file,
                            "line": p["line"],
                            "reason": f"unresolved_{p['kind']}_path",
                        })
                    elif target_file != owner_file:
                        addr_str = f"{root}::" + "::".join(("crate",) + start_addr)
                        edges_set.add((owner_file, target_file, p["kind"], root, addr_str))
                    continue

                matched_addr: tuple[str, ...] | None = None
                for k in range(len(rem), 0, -1):
                    cand = start_addr + tuple(rem[:k])
                    if cand in mod_map:
                        matched_addr = cand
                        break

                if matched_addr is None and first not in ("crate", "self", "super"):
                    # Also allow crate-root-relative known module prefix.
                    for k in range(len(rem), 0, -1):
                        cand = tuple(rem[:k])
                        if cand in mod_map:
                            matched_addr = cand
                            break

                if matched_addr is None:
                    reason = (
                        f"unresolved_{p['kind']}_external_or_unknown"
                        if first not in ("crate", "self", "super")
                        else f"unresolved_{p['kind']}_module_path"
                    )
                    issues.append({
                        "kind": "unresolved_path",
                        "path": owner_file,
                        "line": p["line"],
                        "reason": reason,
                    })
                    continue

                if first not in ("crate","self","super"):
                    issues.append({"kind":"unresolved_path","path":owner_file,"line":p["line"],"reason":"relative_module_path_semantics_unverified"})
                if len(matched_addr) < len(start_addr)+len(rem):
                    issues.append({"kind":"unresolved_path","path":owner_file,"line":p["line"],"reason":"module_item_or_reexport_semantics_unverified"})
                target_file = mod_map[matched_addr]
                if target_file != owner_file:
                    addr_str = f"{root}::" + "::".join(("crate",) + matched_addr)
                    edges_set.add((owner_file, target_file, p["kind"], root, addr_str))

    nodes: list[dict[str, Any]] = []
    for path in sorted(obs_map):
        entry = obs_map[path]
        r_list = sorted(file_roots[path])
        a_list = sorted(file_addrs[path])
        semantic_digest = _sha256_obj({
            "path": path,
            "source_sha256": entry["source_sha256"],
            "roots": r_list,
            "module_addresses": a_list,
        })
        nodes.append({
            "id": path,
            "source_sha256": entry["source_sha256"],
            "file_address_sha256": semantic_digest,
            "roots": r_list,
            "module_addresses": a_list,
            "orphan": len(r_list) == 0,
        })

    edges = [
        {"from": u, "to": v, "kind": k, "root": r, "module_address": addr}
        for (u, v, k, r, addr) in sorted(edges_set)
    ]
    sorted_issues = sorted(
        issues,
        key=lambda x: (x["kind"], x["path"], x["line"], x["reason"]),
    )

    status = "READY_MODULE_SCOPE" if not sorted_issues else "HOLD"
    graph_obj: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "scope": "module_file_only",
        "graph_complete": status == "READY_MODULE_SCOPE",
        "fact_authentication": "unverified_host_ast_facts",
        "configuration":configuration,
        "roots": norm_roots,
        "module_trees": {r: root_trees[r] for r in sorted(root_trees)},
        "nodes": nodes,
        "edges": edges,
        "issues": sorted_issues,
    }
    graph_sha256 = _sha256_obj(graph_obj)

    return _with_result_envelope({
        "status": status,
        "graph": graph_obj,
        "graph_sha256": graph_sha256,
    })


def _valid_manifest_records(g):
    if g.get("fact_authentication")!="unverified_host_ast_facts":return False
    if type(g["module_trees"]) is not dict:return False
    roots=g["roots"]
    if not all(_is_valid_rel_rs_path(x) for x in roots) or roots!=sorted(set(roots)):return False
    config=g["configuration"]
    if (type(config) is not dict or set(config)!={"manifest_sha256","issues"} or
        (config["manifest_sha256"] is not None and (type(config["manifest_sha256"]) is not str or not _HEX64_RE.fullmatch(config["manifest_sha256"]))) or
        type(config["issues"]) is not list or len(config["issues"])>256 or not all(type(x) is str and _REASON_RE.fullmatch(x) for x in config["issues"]) or config["issues"]!=sorted(set(config["issues"]))):return False
    ids=[]
    for n in g["nodes"]:
        if type(n) is not dict or set(n)!={"id","source_sha256","file_address_sha256","roots","module_addresses","orphan"}:return False
        if not _is_valid_rel_rs_path(n["id"]) or not all(type(n[k]) is str and _HEX64_RE.fullmatch(n[k]) for k in ("source_sha256","file_address_sha256")):return False
        if type(n["roots"]) is not list or type(n["module_addresses"]) is not list or not all(type(x) is str for x in n["roots"]+n["module_addresses"]):return False
        if n["roots"]!=sorted(set(n["roots"])) or not set(n["roots"])<=set(roots) or n["module_addresses"]!=sorted(set(n["module_addresses"])):return False
        if type(n["orphan"]) is not bool or n["orphan"]!=(not n["roots"]):return False
        expected=_sha256_obj({"path":n["id"],"source_sha256":n["source_sha256"],"roots":n["roots"],"module_addresses":n["module_addresses"]})
        if n["file_address_sha256"]!=expected:return False
        ids.append(n["id"])
    if ids!=sorted(set(ids)) or len({x.casefold() for x in ids})!=len(ids):return False
    idset=set(ids);edges=[]
    for root,mapping in g["module_trees"].items():
        if root not in roots or type(mapping) is not dict or mapping.get("crate")!=root:return False
        if not all(type(k) is str and type(v) is str and v in idset for k,v in mapping.items()):return False
    for e in g["edges"]:
        if type(e) is not dict or set(e)!={"from","to","kind","root","module_address"} or not all(type(v) is str for v in e.values()):return False
        if e["from"] not in idset or e["to"] not in idset or e["kind"] not in {"mod","use","qualified"} or e["root"] not in g["module_trees"]:return False
        prefix=e["root"]+"::"
        if not e["module_address"].startswith(prefix) or g["module_trees"][e["root"]].get(e["module_address"][len(prefix):])!=e["to"]:return False
        edges.append((e["from"],e["to"],e["kind"],e["root"],e["module_address"]))
    if edges!=sorted(set(edges)):return False
    for issue in g["issues"]:
        if type(issue) is not dict or set(issue)!={"kind","path","line","reason"} or type(issue["line"]) is not int or issue["line"]<0 or not all(type(issue[k]) is str for k in ("kind","path","reason")):return False
    return True

def _validate_graph_manifest(bundle: Any, label: str) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    if not isinstance(bundle, dict):
        return None, [f"{label}_not_object"]

    minimal={"status","graph","graph_sha256"}
    full=minimal|{"full_semantic_impact_status","runtime_llm_calls","external_actions","result_sha256"}
    if set(bundle)==full:
        if (bundle["full_semantic_impact_status"]!="HOLD" or any(type(bundle[k]) is not int or bundle[k]!=0 for k in ("runtime_llm_calls","external_actions")) or bundle["result_sha256"]!=_sha256_obj({k:v for k,v in bundle.items() if k!="result_sha256"})):
            return None,[f"{label}_invalid_result_envelope"]
    elif set(bundle)!=minimal:return None,[f"{label}_invalid_bundle_keys"]
    if "graph" in bundle and "graph_sha256" in bundle:
        g = bundle.get("graph")
        claimed = bundle.get("graph_sha256")
        status = bundle.get("status")
        if status not in ("READY_MODULE_SCOPE", "HOLD"):
            reasons.append(f"{label}_invalid_status")
    else:
        return None, [f"{label}_missing_graph_or_hash"]

    if not isinstance(g, dict) or not isinstance(claimed, str) or not _HEX64_RE.fullmatch(claimed):
        return None, [f"{label}_invalid_graph_or_hash"]

    expected_keys = {
        "schema",
        "scope",
        "graph_complete",
        "fact_authentication",
        "configuration",
        "roots",
        "module_trees",
        "nodes",
        "edges",
        "issues",
    }
    if set(g.keys()) != expected_keys:
        return None, [f"{label}_schema_keys_mismatch"]
    if g["schema"] != SCHEMA_VERSION or g["scope"] != "module_file_only":
        return None, [f"{label}_schema_version_or_scope_mismatch"]
    if not isinstance(g["graph_complete"], bool):
        return None, [f"{label}_graph_complete_invalid"]
    if not isinstance(g["roots"], list) or not isinstance(g["nodes"], list) or not isinstance(g["edges"], list) or not isinstance(g["issues"], list):
        return None, [f"{label}_collections_invalid"]
    if len(g["nodes"]) > MAX_FILES:
        return None, [f"{label}_exceeds_max_files"]

    if not _valid_manifest_records(g):return None,[f"{label}_manifest_records_invalid"]
    actual = _sha256_obj(g)
    if actual != claimed:
        return None, [f"{label}_graph_sha256_mismatch"]

    if not g["graph_complete"] or g["issues"] or bundle.get("status") != "READY_MODULE_SCOPE":
        reasons.append(f"{label}_graph_incomplete_or_hold")

    return g, reasons


def _reverse_closure(seeds: set[str], graphs: list[dict[str, Any]]) -> set[str]:
    rev_adj: dict[str, set[str]] = {}
    for g in graphs:
        for e in g["edges"]:
            u = e.get("from")
            v = e.get("to")
            if isinstance(u, str) and isinstance(v, str):
                rev_adj.setdefault(v, set()).add(u)

    visited: set[str] = set()
    stack = list(sorted(seeds))
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for nxt in sorted(rev_adj.get(cur, ())):
            if nxt not in visited:
                stack.append(nxt)
    return visited


def impact(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compute reverse impact closure across before/after canonical graph manifests."""
    g_before, r_before = _validate_graph_manifest(before, "before")
    g_after, r_after = _validate_graph_manifest(after, "after")
    reasons = sorted(set(r_before + r_after))

    if g_before is None or g_after is None:
        all_files: set[str] = set()
        for g in (g_before, g_after):
            if g is not None:
                all_files.update(n["id"] for n in g["nodes"] if isinstance(n, dict) and isinstance(n.get("id"), str))
        safe = sorted(all_files)
        core = {
            "status": "HOLD","coverage_known":False,
            "known_affected": [],
            "safe_affected": safe,
            "unchanged": [],
            "reasons": reasons,
        }
        return _with_result_envelope({**core, "impact_sha256": _sha256_obj(core)})

    before_nodes = {n["id"]: n["file_address_sha256"] for n in g_before["nodes"]}
    after_nodes = {n["id"]: n["file_address_sha256"] for n in g_after["nodes"]}
    all_files = set(before_nodes) | set(after_nodes)

    seeds: set[str] = set()
    for f in all_files:
        if before_nodes.get(f) != after_nodes.get(f):
            seeds.add(f)

    before_edges = {(e["from"], e["to"], e["kind"], e["root"], e["module_address"]) for e in g_before["edges"]}
    after_edges = {(e["from"], e["to"], e["kind"], e["root"], e["module_address"]) for e in g_after["edges"]}
    for (u, v, _, _, _) in before_edges ^ after_edges:
        seeds.add(u)
        seeds.add(v)

    before_roots = set(g_before["roots"])
    after_roots = set(g_after["roots"])
    if g_before["configuration"]!=g_after["configuration"]:
        seeds.update(all_files); reasons.append("configuration_changed_full_impact_required")
    if before_roots != after_roots:
        for r in before_roots ^ after_roots:
            seeds.add(r)

    known_set = _reverse_closure(seeds, [g_before, g_after]) & all_files
    known_affected = sorted(known_set)

    reasons=sorted(set(reasons))
    status = "READY_MODULE_SCOPE" if not reasons else "HOLD"
    safe_affected = sorted(all_files) if status == "HOLD" else known_affected
    safe_set = set(safe_affected)
    unchanged = sorted(f for f in after_nodes if f not in safe_set)

    core = {
        "status": status,"coverage_known":True,
        "known_affected": known_affected,
        "safe_affected": safe_affected,
        "unchanged": unchanged,
        "reasons": reasons,
    }
    return _with_result_envelope({
        **core,
        "impact_sha256": _sha256_obj(core),
    })


IDS: dict[str, dict[str, Any]] = {
    GRAPH_ID: {
        "id": GRAPH_ID,
        "description": "Build canonical Rust module/file graph from pre-extracted AST observations (module/file scope only).",
        "inputs": ["observations", "roots","configuration"],
        "outputs": ["status", "graph", "graph_sha256", "runtime_llm_calls", "external_actions", "result_sha256"],
    },
    IMPACT_ID: {
        "id": IMPACT_ID,
        "description": "Verify before/after Rust module graph manifests and compute reverse impact closure.",
        "inputs": ["before", "after"],
        "outputs": ["status", "known_affected", "safe_affected", "unchanged", "reasons", "impact_sha256", "runtime_llm_calls", "external_actions", "result_sha256"],
    },
}


def describe(node_id: str) -> dict[str, Any]:
    if node_id not in IDS:
        raise KeyError(f"Unknown node ID: {node_id}")
    return dict(IDS[node_id])


def run(node_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if type(data) is not dict:
        raise TypeError("data must be a dict")
    if node_id == GRAPH_ID:
        if set(data)!={"observations","roots","configuration"}:raise ValueError("invalid graph input")
        return graph(data["observations"],data["roots"],data["configuration"])  # type: ignore[arg-type]
    if node_id == IMPACT_ID:
        if set(data)!={"before","after"}:raise ValueError("invalid impact input")
        return impact(data.get("before"), data.get("after"))  # type: ignore[arg-type]
    raise KeyError(f"Unknown node ID: {node_id}")
