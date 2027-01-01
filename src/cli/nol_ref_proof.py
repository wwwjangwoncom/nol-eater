from __future__ import annotations

import hashlib
import heapq
from typing import Any

from .nol_ref_parser import NolDiagnostic, canonical, compile_source, format_graph
from .nol_ref_runtime import _decode, _encode, _requested, _sha, _matches
from .nol_ref_registry import GraphRegistry

import importlib.util
import sys
from graphlib import TopologicalSorter
from pathlib import Path

_HOST_FILE = Path(__file__).resolve().parents[2] / "nol.py"
_ABSENT = object()


def _trusted_session():
    """Trust root: the sibling nol.py checkout.

    Registry callbacks are never used as evidence. Code already running in this
    Python process can monkeypatch modules, closures or this function; such
    tampering is OUTSIDE the trust boundary. Verify in a clean process if the
    caller is hostile.
    """
    host = sys.modules.get("nol")
    candidate = sys.modules.get("__main__")
    if host is None and getattr(candidate, "__file__", None) and Path(candidate.__file__).resolve() == _HOST_FILE:
        host = candidate
    if host is None:
        spec = importlib.util.spec_from_file_location("nol", _HOST_FILE)
        _require(spec is not None and spec.loader is not None, "UNTRUSTED_HOST", "nol host unavailable")
        host = importlib.util.module_from_spec(spec)
        sys.modules["nol"] = host
        try:
            spec.loader.exec_module(host)
        except BaseException:
            sys.modules.pop("nol", None)
            raise
    origin = getattr(host, "__file__", None)
    _require(isinstance(origin, str) and Path(origin).resolve() == _HOST_FILE,
             "UNTRUSTED_HOST", "nol is not the exact sibling checkout")
    return host.ref_proof_session()


def _observe(execute):
    """Snapshot leaf values in memory; never serialized into a certificate."""
    seen = {}
    def run(node_id, payload):
        raw_in = _encode(payload)
        res = execute(node_id, payload)
        _require(_encode(payload) == raw_in, "LEAF_MUTATED_INPUT", "leaf mutated its input")
        result = res.get("result") if type(res) is dict else None
        _require(type(result) is dict and "value" in result and res.get("node_id") == node_id,
                 "BAD_LEAF_RESULT", "malformed trusted leaf result")
        raw_out = _encode(result["value"])
        _require(res.get("result_sha256") == _sha(raw_out), "BAD_LEAF_RESULT", "leaf result hash mismatch")
        _require(seen.setdefault((node_id, _sha(raw_in)), raw_out) == raw_out,
                 "NONDETERMINISTIC_LEAF", "same input produced different results")
        return res
    return run, seen

PROOF_SCHEMA = "nol.graph-proof.v1"
FINITE_PROPERTY_ID = "selected_cases_exact_finite.v1"
_RECEIPT_KEYS = frozenset({
    "graph_sha256", "contract_sha256", "input_sha256", "requested_outputs",
    "output_sha256", "outputs", "executed_aliases", "cached_aliases",
    "dormant_aliases", "node_receipts", "nested_graph_receipts",
    "active_branch_choices", "runtime_llm_calls", "external_actions",
})
_SYNTH_BEFORE = {"a.py": b"a_v0\n", "b.py": b"b_v0\n"}
_SYNTH_CASES = {"A": ["a.py"], "B": ["b.py"], "AB": ["a.py", "b.py"]}
_SYNTH_MASKS = ((), ("a.py",), ("b.py",), ("a.py", "b.py"))


def _require(condition, code, message):
    if not condition:raise NolDiagnostic(code,message)


def _bytes_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_sha(obj: Any) -> str:
    raw = _encode(obj)
    _decode(raw)
    return _sha(raw)


def _is_zero_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val == 0


def _index_children(child_graphs: Any) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_sha: dict[str, dict[str, Any]] = {}
    _require(type(child_graphs) in (list,tuple,dict) and len(child_graphs)<=8,"BAD_CHILD_COUNT","bounded child graph references required")
    items = list(child_graphs.items()) if isinstance(child_graphs, dict) else [(None, g) for g in child_graphs]
    for key, cg in items:
        _require(isinstance(cg, dict) and isinstance(cg.get("name"), str) and isinstance(cg.get("graph_sha256"), str), "BAD_CHILD", "malformed child graph")
        nid = f"graph.{cg['name']}.v1"
        gsha = cg["graph_sha256"]
        if key is not None:
            _require(key in (nid, gsha), "BAD_CHILD_KEY", f"child key {key} mismatches {nid}")
        _require(nid not in by_id and gsha not in by_sha, "AMBIGUOUS_CHILD", f"duplicate child graph {nid}")
        by_id[nid] = cg
        by_sha[gsha] = cg
    return by_id, by_sha


def _resolve_ref(graph: dict[str, Any], catalog: dict[str, Any], ref: Any) -> tuple[str, str | None]:
    _require(isinstance(ref, str) and bool(ref), "BAD_REF", "invalid wire reference")
    if ref.startswith("$"):
        name = ref[1:]
        _require(name in graph["inputs"], "UNKNOWN_INPUT", f"unknown input {ref}")
        return graph["inputs"][name], None
    _require(ref.count(".") == 1, "BAD_REF", f"invalid port reference {ref}")
    alias, port = ref.split(".", 1)
    _require(alias in graph["nodes"], "UNKNOWN_ALIAS", f"unknown node alias {alias}")
    spec = catalog[graph["nodes"][alias]["node_id"]]
    _require(port in spec["outputs"], "UNKNOWN_PORT", f"unknown output port {ref}")
    return spec["outputs"][port], alias


def _verify_static(graph: dict[str, Any], catalog: dict[str, Any], child_by_id: dict[str, dict[str, Any]], requested_outputs: Any, stack: frozenset[str]) -> tuple[dict[str, Any], dict[str, Any], list[str], set[str]]:
    _require(isinstance(graph, dict), "BAD_GRAPH", "graph must be dict")
    for k in ("schema", "name", "inputs", "nodes", "wires", "outputs", "graph_sha256", "contract_sha256"):
        _require(k in graph, "BAD_GRAPH", f"missing graph field {k}")
    gsha = graph["graph_sha256"]
    _require(gsha not in stack, "GRAPH_CYCLE", f"cyclic child graph {graph['name']}")
    req = list(_requested(graph["outputs"], requested_outputs))
    _require(len(req) == len(set(req)), "DUPLICATE_OUTPUT", "duplicate requested outputs")
    used_cat: dict[str, Any] = {}
    node_proofs: dict[str, Any] = {}
    graph_refs: dict[str, Any] = {}
    for alias, nd in sorted(graph["nodes"].items()):
        nid = nd["node_id"]
        _require(nid in catalog, "UNKNOWN_NODE", f"node {nid} not in catalog")
        spec = catalog[nid]
        _require(spec["version"] == nd["version"], "PIN_VERSION", f"version mismatch for {alias}")
        _require(spec["source_sha256"] == nd["source_sha256"], "PIN_SHA", f"source_sha256 mismatch for {alias}")
        _require(spec.get("effect") == "pure_det", "FORBIDDEN_EFFECT", f"non-pure effect on {alias}")
        used_cat[nid] = {k: spec[k] for k in ("version", "source_sha256", "effect", "inputs", "outputs")}
        node_proofs[alias] = {"node_id": nid, **used_cat[nid]}
        if nid.startswith("graph.") or nid in child_by_id:
            _require(nid in child_by_id, "MISSING_CHILD", f"missing child graph {nid}")
            cg = child_by_id[nid]
            _require(cg["graph_sha256"] == nd["source_sha256"], "CHILD_PIN", f"child sha mismatch for {nid}")
            _require(cg["inputs"] == spec["inputs"], "CHILD_INPUT_TYPE", f"child inputs mismatch for {nid}")
            _require(not any(pin["node_id"].startswith("graph.") for pin in cg["nodes"].values()),"UNSUPPORTED_CHILD_LEVEL","existing registry supports one child graph level")
            base={k:v for k,v in catalog.items() if not k.startswith('graph.')}
            rebuilt=compile_source(format_graph(cg),base)
            _require(_encode(rebuilt)==_encode(cg),'CHILD_GRAPH_INTEGRITY','child graph differs from recompiled trusted graph')
            c_static, c_cat, _, _ = _verify_static(cg, catalog, child_by_id, None, stack | {gsha})
            _require(c_static["output_types"] == spec["outputs"], "CHILD_OUTPUT_TYPE", f"child outputs mismatch for {nid}")
            graph_refs[nid] = {"graph_sha256": cg["graph_sha256"], "contract_sha256": cg["contract_sha256"], "used_catalog_sha256": _json_sha(c_cat), "static_proof": c_static}
            used_cat.update(c_cat)
    nodes = sorted(graph["nodes"].keys())
    adj: dict[str, set[str]] = {a: set() for a in nodes}
    rev: dict[str, set[str]] = {a: set() for a in nodes}
    indeg: dict[str, int] = {a: 0 for a in nodes}
    incoming: dict[tuple[str, str], list[str | None]] = {}
    wire_proofs: list[dict[str, Any]] = []
    for w in graph["wires"]:
        src_type, src_alias = _resolve_ref(graph, catalog, w["source"])
        to = w["to"]
        _require(isinstance(to, str) and to.count(".") == 1, "BAD_WIRE_TO", f"invalid wire target {to}")
        to_alias, to_port = to.split(".", 1)
        _require(to_alias in graph["nodes"], "UNKNOWN_ALIAS", f"unknown target alias {to_alias}")
        dst_spec = catalog[graph["nodes"][to_alias]["node_id"]]
        _require(to_port in dst_spec["inputs"], "UNKNOWN_PORT", f"unknown input port {to}")
        dst_type = dst_spec["inputs"][to_port]
        _require(src_type == dst_type, "TYPE_MISMATCH", f"wire type mismatch {w['source']} -> {to}")
        guard = w.get("guard")
        g_alias = None
        if guard is not None:
            _require(isinstance(guard, str) and bool(guard), "BAD_GUARD", "invalid guard")
            g_type, g_alias = _resolve_ref(graph, catalog, guard[1:] if guard.startswith("!") else guard)
            _require(g_type == "bool", "GUARD_TYPE", f"guard {guard} must be bool")
        incoming.setdefault((to_alias, to_port), []).append(guard)
        for dep in (src_alias, g_alias):
            if dep is not None and to_alias not in adj[dep]:
                adj[dep].add(to_alias)
                rev[to_alias].add(dep)
                indeg[to_alias] += 1
        wire_proofs.append({"source": w["source"], "to": to, "guard": guard, "type": src_type})
    for alias in nodes:
        for port in sorted(catalog[graph["nodes"][alias]["node_id"]]["inputs"]):
            gs = incoming.get((alias, port), [])
            _require(len(gs) >= 1, "MISSING_WIRE", f"unwired input {alias}.{port}")
            if len(gs)==1:
                _require(gs[0] is None,'MISSING_WIRE','lone conditional wire cannot provide required input')
            if len(gs) > 1:
                _require(len(gs) == 2 and all(isinstance(g, str) for g in gs), "AMBIGUOUS_INPUT", f"ambiguous input {alias}.{port}")
                bases = {g[1:] if g.startswith("!") else g for g in gs}
                _require(len(bases) == 1 and len(set(gs)) == 2, "AMBIGUOUS_INPUT", f"non-complementary guards on {alias}.{port}")
    ready = [a for a in nodes if indeg[a] == 0]
    heapq.heapify(ready)
    topo: list[str] = []
    while ready:
        u = heapq.heappop(ready)
        topo.append(u)
        for v in sorted(adj[u]):
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(ready, v)
    _require(len(topo) == len(nodes), "CYCLE", "graph contains cycle")
    out_types: dict[str, str] = {}
    out_aliases: dict[str, str | None] = {}
    for lbl, ref in sorted(graph["outputs"].items()):
        out_types[lbl], out_aliases[lbl] = _resolve_ref(graph, catalog, ref)
    closure: set[str] = set()
    work = [out_aliases[lbl] for lbl in req if out_aliases[lbl] is not None]
    while work:
        cur = work.pop()
        if cur not in closure:
            closure.add(cur)
            work.extend(rev[cur] - closure)
    static_proof = {
        "name": graph["name"],
        "graph_sha256": gsha,
        "contract_sha256": graph["contract_sha256"],
        "requested_outputs": req,
        "topo_order": topo,
        "static_requested_ancestors": sorted(closure),
        "nodes": node_proofs,
        "wires": wire_proofs,
        "output_types": out_types,
        "graph_refs": graph_refs,
    }
    return static_proof, used_cat, req, closure


def _normalize_receipt(receipt: Any, graph: dict[str, Any], catalog: dict[str, Any], child_by_id: dict[str, dict[str, Any]], child_by_sha: dict[str, dict[str, Any]], expected_inputs: dict[str, Any] | None, expected_req: list[str] | None, allowed_ancestors: set[str] | None, witness: dict[tuple[str, str], bytes] | None = None) -> dict[str, Any]:
    _require(isinstance(receipt, dict) and _RECEIPT_KEYS <= set(receipt.keys()), "MALFORMED_RECEIPT", "missing receipt fields")
    _require(receipt["graph_sha256"] == graph["graph_sha256"], "RECEIPT_GRAPH_SHA", "receipt graph_sha256 mismatch")
    _require(receipt["contract_sha256"] == graph["contract_sha256"], "RECEIPT_CONTRACT_SHA", "receipt contract_sha256 mismatch")
    if expected_inputs is not None:
        _require(receipt["input_sha256"] == _json_sha(expected_inputs), "RECEIPT_INPUT_SHA", "receipt input_sha256 mismatch")
    _require(type(receipt['requested_outputs']) is list and all(type(x) is str for x in receipt['requested_outputs']),'RECEIPT_REQ_OUTPUTS','requested outputs must be labels')
    req = _requested(graph['outputs'],receipt['requested_outputs'])
    _require(req==receipt['requested_outputs'],'RECEIPT_REQ_OUTPUTS','requested output order mismatch')
    if expected_req is not None:
        _require(req == expected_req, "RECEIPT_REQ_OUTPUTS", "receipt requested_outputs mismatch")
    outputs = receipt["outputs"]
    _require(isinstance(outputs, dict) and sorted(outputs.keys()) == sorted(req), "RECEIPT_OUTPUTS", "receipt outputs mismatch")
    _require(receipt["output_sha256"] == _json_sha(outputs), "RECEIPT_OUTPUT_SHA", "receipt output_sha256 mismatch")
    _require(_is_zero_int(receipt["runtime_llm_calls"]), "NON_PURE_LLM", "runtime_llm_calls must be 0")
    ext = receipt["external_actions"]
    _require(_is_zero_int(ext), "NON_PURE_EXT", "external_actions must be integer zero")
    _require(all(_matches(outputs[label],_resolve_ref(graph,catalog,graph['outputs'][label])[0]) for label in req),'RECEIPT_OUTPUT_TYPE','output type mismatch')
    all_aliases = set(graph["nodes"].keys())
    def checked_aliases(field):
        seq=receipt[field]
        _require(type(seq) is list and all(type(a) is str for a in seq) and seq==sorted(set(seq)),'RECEIPT_ALIASES','malformed/duplicate aliases')
        return set(seq)
    exec_set,cache_set,dorm_set=(checked_aliases(x) for x in ('executed_aliases','cached_aliases','dormant_aliases'))
    demanded_set = exec_set | cache_set
    _require(not exec_set & cache_set,'RECEIPT_ALIASES','executed and cached overlap')
    node_receipts=receipt['node_receipts']
    _require(type(node_receipts) is dict and set(node_receipts)==demanded_set,'RECEIPT_NODES','missing demanded node receipts')
    for alias,row in node_receipts.items():
        pin=graph['nodes'][alias]
        _require(type(row) is dict and all(row.get(k)==v for k,v in pin.items()) and _matches(row.get('input_sha256'),'sha256') and _matches(row.get('result_sha256'),'sha256'),'RECEIPT_NODE_PIN','node receipt pin mismatch')
    _require((demanded_set | dorm_set) == all_aliases and not (demanded_set & dorm_set), "RECEIPT_ALIASES", "invalid alias partition")
    if allowed_ancestors is not None:
        _require(demanded_set <= allowed_ancestors, "RECEIPT_CLOSURE", "demanded alias outside static closure")
    # Independently reconstruct the realized dependency closure from the exact
    # requested outputs and reported choices; verify all source/guard dependencies.
    choices=receipt['active_branch_choices']
    _require(type(choices) is dict,'RECEIPT_BRANCH','invalid branch choice object')
    incoming={}
    for wire in graph['wires']:incoming.setdefault(wire['to'],[]).append(wire)
    observed=set();expected_choices=set();todo=[graph['outputs'][label].split('.')[0] for label in req]
    selected = {}
    while todo:
        alias=todo.pop()
        if alias in observed:continue
        _require(alias in graph['nodes'],'RECEIPT_CLOSURE','unknown realized alias')
        observed.add(alias)
        selected[alias] = {}
        for port in catalog[graph['nodes'][alias]['node_id']]['inputs']:
            key=alias+'.'+port;arms=incoming[key]
            if len(arms)==1:wire=arms[0]
            else:
                expected_choices.add(key);choice=choices.get(key)
                _require(type(choice) is dict and set(choice)=={'guard','selected_source'},'RECEIPT_BRANCH','missing or malformed branch choice')
                matches=[w for w in arms if w['guard']==choice['guard'] and w['source']==choice['selected_source']]
                _require(len(matches)==1,'RECEIPT_BRANCH','branch choice not a declared connection')
                wire=matches[0]
                guard=wire['guard'];neg=guard.startswith('!');ref=guard[1:] if neg else guard
                if ref.startswith('$') and expected_inputs is not None:
                    flag=expected_inputs.get(ref[1:]);_require(type(flag) is bool and flag!=neg,'RECEIPT_BRANCH','guard disagrees with exact input')
                elif not ref.startswith('$'):todo.append(ref.split('.')[0])
            if not wire['source'].startswith('$'):todo.append(wire['source'].split('.')[0])
            selected[alias][port] = wire
    _require(set(choices)==expected_choices,'RECEIPT_BRANCH','extra or missing branch choices')
    _require(observed==demanded_set,'RECEIPT_CLOSURE','realized dependency closure mismatch')
    raw_nested = receipt["nested_graph_receipts"]
    _require(type(raw_nested) is dict, "BAD_NESTED_RECEIPT", "nested receipt must be object")
    _require(set(raw_nested) <= all_aliases, "BAD_NESTED_ALIAS", "unknown nested alias")
    _require(set(raw_nested) == {a for a in demanded_set if graph["nodes"][a]["node_id"].startswith("graph.")},
             "RECEIPT_CHILDREN", "missing or extra nested receipt")
    values = {}
    child_ports = {}

    def read(ref):
        if ref.startswith("$"):
            return _ABSENT if expected_inputs is None else expected_inputs[ref[1:]]
        typ, src = _resolve_ref(graph, catalog, ref)
        row = values[src]
        if row is _ABSENT:
            return _ABSENT
        port = ref.split(".", 1)[1]
        if graph["nodes"][src]["node_id"].startswith("graph."):
            child_ports.setdefault(src,set()).add(port)
        _require(type(row) is dict and port in row and _matches(row[port], typ),
                 "RECEIPT_WITNESS", "producer port missing or wrong type")
        return row[port]

    deps = {a: {r.split(".", 1)[0]
                for w in ports.values()
                for r in (w["source"], (w.get("guard") or "$").removeprefix("!"))
                if not r.startswith("$")}
            for a, ports in selected.items()}
    nested_norm = {}
    for alias in TopologicalSorter(deps).static_order():
        row = node_receipts[alias]
        nid = graph["nodes"][alias]["node_id"]
        data = {}
        for port, wire in selected[alias].items():
            guard = wire.get("guard")
            if guard is not None:
                flag = read(guard.removeprefix("!"))
                _require(flag is not _ABSENT, "RECEIPT_WITNESS", "guard value unavailable")
                _require(type(flag) is bool and flag != guard.startswith("!"),
                         "RECEIPT_BRANCH", "guard disagrees with actual value")
            data[port] = read(wire["source"])
        known = all(v is not _ABSENT for v in data.values())
        _require(known or witness is None, "RECEIPT_WITNESS", "node input unavailable")
        if known:
            _require(_json_sha(data) == row["input_sha256"], "RECEIPT_NODE_INPUT", "node input hash mismatch")
        if nid.startswith("graph."):
            _require(known, "RECEIPT_WITNESS", "exact child input unavailable")
            _require(nid in child_by_id, "MISSING_CHILD", f"missing child graph {nid}")
            cr = raw_nested[alias]
            _require(type(cr) is dict and _RECEIPT_KEYS <= set(cr), "BAD_NESTED_RECEIPT", "malformed nested receipt")
            _require(cr["input_sha256"] == row["input_sha256"] and cr["output_sha256"] == row["result_sha256"],
                     "RECEIPT_CHILD_PIN", "parent child commitment mismatch")
            cg = child_by_id[nid]
            _, _, child_req, child_closure = _verify_static(
                cg, catalog, child_by_id, cr["requested_outputs"], frozenset())
            nested_norm[alias] = _normalize_receipt(
                cr, cg, catalog, child_by_id, child_by_sha, data, child_req, child_closure, witness)
            value = cr["outputs"]
        else:
            raw = None if witness is None else witness.get((nid, row["input_sha256"]))
            _require(raw is not None or witness is None, "RECEIPT_WITNESS", "leaf observation unavailable")
            value = _ABSENT if raw is None else _decode(raw)
        if value is not _ABSENT:
            _require(_json_sha(value) == row["result_sha256"], "RECEIPT_NODE_RESULT", "node result hash mismatch")
        values[alias] = value
    for label in req:
        actual = read(graph["outputs"][label])
        _require(actual is not _ABSENT or witness is None, "RECEIPT_WITNESS", "output value unavailable")
        if actual is not _ABSENT:
            _require(_encode(actual) == _encode(outputs[label]),
                     "RECEIPT_OUTPUT_PROJECTION", "output differs from producer value")
    for alias, cr in raw_nested.items():
        _require(set(cr["requested_outputs"]) == child_ports.get(alias,set()),
                 "RECEIPT_CHILD_DEMAND", "child output request differs from actual parent demand")
    nested_norm = dict(sorted(nested_norm.items()))   # preserve prior ordering
    return {
        "graph_sha256": receipt["graph_sha256"],
        "contract_sha256": receipt["contract_sha256"],
        "input_sha256": receipt["input_sha256"],
        "requested_outputs": req,
        "output_sha256": receipt["output_sha256"],
        "demanded_aliases": sorted(demanded_set),
        "dormant_aliases": sorted(dorm_set),
        "node_receipts": {a:{**graph["nodes"][a],"input_sha256":node_receipts[a]["input_sha256"],"result_sha256":node_receipts[a]["result_sha256"]} for a in sorted(demanded_set)},
        "nested_graph_receipts": nested_norm,
        "active_branch_choices": receipt["active_branch_choices"],
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }


def _run_finite_property(property_id: str | None, property_runner: Any, property_pin: Any) -> dict[str, Any] | None:
    if property_id is None:
        return None
    _require(property_id == FINITE_PROPERTY_ID, "UNKNOWN_PROPERTY", f"unknown property {property_id}")
    _require(callable(property_runner), "MISSING_PROPERTY_RUNNER", "property_runner must be callable")
    before_sha = {k: _bytes_sha(v) for k, v in _SYNTH_BEFORE.items()}
    records: list[dict[str, Any]] = []
    for idx, mask in enumerate(_SYNTH_MASKS):
        after_bytes = {k: (f"{k[0]}_v1\n".encode("utf-8") if k in mask else v) for k, v in _SYNTH_BEFORE.items()}
        after_sha = {k: _bytes_sha(v) for k, v in after_bytes.items()}
        expected = sorted(c for c, deps in _SYNTH_CASES.items() if any(d in mask for d in deps))
        case_in={'before':[{'path':p,'sha256':before_sha[p]} for p in sorted(before_sha)],'after':[{'path':p,'sha256':after_sha[p]} for p in sorted(after_sha)],'tests':[{'case_id':k,'dependency_paths':v} for k,v in sorted(_SYNTH_CASES.items())]}
        res=property_runner('dev.test_selection.v1',case_in)
        value=res.get('result',{}).get('value') if type(res) is dict and type(res.get('result')) is dict else None
        ok=type(value) is dict and res.get('node_id')=='dev.test_selection.v1' and _is_zero_int(res.get('extra_llm_calls')) and res.get('result',{}).get('type')=='object' and res.get('result_sha256')==_json_sha(value)
        ok=ok and value.get('status')=='READY' and _is_zero_int(value.get('runtime_llm_calls')) and _is_zero_int(value.get('external_actions'))
        rows=value.get('selected_cases') if type(value) is dict else None
        obs=[row.get('case_id') for row in rows] if type(rows) is list and all(type(row) is dict for row in rows) else []
        ok=ok and type(rows) is list and all(type(o) is str for o in obs) and len(obs)==len(set(obs)) and sorted(obs)==expected
        _require(ok,'PROPERTY_MISMATCH',f'finite case {idx}')
        records.append({
            "case_index": idx,
            "changed_files": list(mask),
            "before_sha256": before_sha,
            "after_sha256": after_sha,
            "input_sha256": _json_sha(case_in),
            "output_sha256": res["result_sha256"],
            "expected_selected": expected,
            "observed_selected": sorted(obs),
        })
    return {"property_id": FINITE_PROPERTY_ID, "node_id": "dev.test_selection.v1", "node_pin": property_pin, "scope": "finite_exhaustive_4_masks", "source_pin_verification":"trusted host checks actual source before every case; runner receipt binds node ID and result digest", "cases": records, "runtime_llm_calls":0,"external_actions":0}


def issue_certificate(source: str, inputs: dict[str, Any], registry: Any, child_graphs: Any = (), requested_outputs: Any = None, property_id: str | None = None) -> dict[str, Any]:
    _require(isinstance(source, str) and isinstance(inputs, dict), "BAD_INPUT", "source must be str and inputs must be dict")
    _require(type(registry) is GraphRegistry and callable(registry._verify_sources),"UNTRUSTED_REGISTRY","trusted verified registry required")
    _require(property_id is None or property_id==FINITE_PROPERTY_ID,"UNKNOWN_PROPERTY","unknown property")
    # Caller registry contributes only its selected graph.* attachment context.
    supplied = registry.catalog()
    base, execute, verify_sources = _trusted_session()
    _require(not any(k.startswith("graph.") for k in base), "UNTRUSTED_HOST", "host base contains graph nodes")
    _require(_encode({k: v for k, v in supplied.items() if not k.startswith("graph.")}) == _encode(base),
             "BASE_CATALOG_MISMATCH", "registry base differs from trusted host catalog")
    catalog = {**base, **{k: v for k, v in supplied.items() if k.startswith("graph.")}}
    graph = compile_source(source,catalog)
    _require(set(inputs.keys()) == set(graph["inputs"].keys()), "BAD_INPUT_KEYS", "inputs do not match declared graph inputs")
    child_by_id, child_by_sha = _index_children(child_graphs)
    static_proof, used_cat, req, closure = _verify_static(graph, catalog, child_by_id, requested_outputs, frozenset())
    runner, witness = _observe(execute)
    fresh = GraphRegistry(base, runner, verify_sources=verify_sources)
    for nid in sorted({p["node_id"] for p in graph["nodes"].values() if p["node_id"].startswith("graph.")}):
        _require(nid in catalog and nid in child_by_id, "MISSING_CHILD", "required child not attached")
        fresh.attach(child_by_id[nid], catalog[nid]["version"])
        _require(_encode(fresh.catalog().get(nid)) == _encode(catalog[nid]),
                 "ATTACHMENT_MISMATCH", "attachment differs from reconstructed child")
    verify_sources()
    receipt = fresh.run(graph, inputs, req)
    semantic_receipt = _normalize_receipt(receipt, graph, catalog, child_by_id, child_by_sha,
                                          inputs, req, closure, witness)
    prop_proof = None
    if property_id is not None:
        pin = base.get("dev.test_selection.v1")
        _require(type(pin) is dict and pin.get("effect") == "pure_det",
                 "PROPERTY_NODE_PIN", "verified pure property node required")
        def property_runner(node, payload):
            verify_sources()
            return execute(node, payload)
        prop_proof = _run_finite_property(property_id, property_runner, pin)
    verify_sources()
    body = {
        "schema": PROOF_SCHEMA,
        "scope": "verified_contracts_and_finite_domain_only",
        "source_sha256": _bytes_sha(source.encode("utf-8")),
        "graph_sha256": graph["graph_sha256"],
        "contract_sha256": graph["contract_sha256"],
        "used_catalog_sha256": _json_sha(used_cat),
        "input_sha256":semantic_receipt["input_sha256"],
        "output_sha256":semantic_receipt["output_sha256"],
        "requested_outputs":req,
        "actual_cold_execution":True,
        "runtime_llm_calls":0,
        "external_actions":0,
        "static_proof": static_proof,
        "semantic_receipt": semantic_receipt,
        "property_proof": prop_proof,
    }
    cert = {**body, "certificate_sha256": _json_sha(body)}
    _decode(_encode(cert))
    return cert


def verify_certificate(certificate: dict[str, Any], source: str, inputs: dict[str, Any], registry: Any, child_graphs: Any = (), requested_outputs: Any = None, property_id: str | None = None) -> dict[str, Any]:
    _require(isinstance(certificate, dict) and certificate.get("schema") == PROOF_SCHEMA, "BAD_CERT", "invalid certificate schema")
    _decode(_encode(certificate))
    supplied_sha = certificate.get("certificate_sha256")
    supplied_body = {k: v for k, v in certificate.items() if k != "certificate_sha256"}
    _require(isinstance(supplied_sha, str) and supplied_sha == _json_sha(supplied_body), "CERT_HASH_MISMATCH", "forged or tampered certificate_sha256")
    expected = issue_certificate(source, inputs, registry, child_graphs=child_graphs, requested_outputs=requested_outputs, property_id=property_id)
    _require(canonical(certificate) == canonical(expected) and certificate == expected, "CERT_MISMATCH", "certificate does not match recomputed proof")
    return expected
