import base64
import hashlib

_GRAPH_SCHEMA = "nol.ref-graph.v1"
_REQUEST_KEYS = frozenset({"base", "expected_graph_sha256", "name", "ops", "action", "input"})
_ACTIONS = frozenset({"validate", "run", "pack"})
_ACTION_STATUS = {
    "validate": "READY",
    "run": "EXECUTED",
    "pack": "PACKED",
}
_MAX_OPS = 4096
_MAX_STR_LEN = 262144

_OP_SCHEMAS = {
    "add_input": frozenset({"op", "name", "type"}),
    "remove_input": frozenset({"op", "name"}),
    "add_node": frozenset({"op", "alias", "node_id", "version", "source_sha256"}),
    "remove_node": frozenset({"op", "alias"}),
    "connect": frozenset({"op", "source", "to", "guard"}),
    "disconnect": frozenset({"op", "source", "to", "guard"}),
    "emit": frozenset({"op", "name", "source"}),
    "remove_emit": frozenset({"op", "name"}),
}


class GraphAuthoringError(ValueError):
    """Raised on invalid request, CAS mismatch, or graph operation error."""


def _require_non_empty_str(val, field):
    if not isinstance(val, str) or not val or len(val) > _MAX_STR_LEN:
        raise GraphAuthoringError(f"invalid {field}")
    return val


def _require_optional_str(val, field):
    if val is not None and (not isinstance(val, str) or not val or len(val) > _MAX_STR_LEN):
        raise GraphAuthoringError(f"invalid {field}")
    return val


def _check_string_bounds(obj):
    if isinstance(obj, str):
        if len(obj) > _MAX_STR_LEN:
            raise GraphAuthoringError("string exceeds maximum length")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _check_string_bounds(k)
            _check_string_bounds(v)
    elif isinstance(obj, list):
        for item in obj:
            _check_string_bounds(item)


def _ref_root(ref):
    return ref.split(".", 1)[0]


def _guard_root(guard):
    if guard is None:
        return None
    stripped = guard.lstrip("!")
    if not stripped:
        raise GraphAuthoringError("invalid guard")
    return _ref_root(stripped)


def _pin_matches_catalog(catalog, node_id, version, source_sha256):
    entry = catalog.get(node_id)
    return (type(entry) is dict and entry.get("effect")=="pure_det" and
            entry.get("version")==version and entry.get("source_sha256")==source_sha256)

def _validate_request(request):
    if not isinstance(request, dict):
        raise GraphAuthoringError("request must be a dict")
    _check_string_bounds(request)

    unknown = set(request.keys()) - _REQUEST_KEYS
    if unknown:
        raise GraphAuthoringError(f"unknown request keys: {sorted(unknown)}")
    for req_key in ("base", "expected_graph_sha256", "ops", "action"):
        if req_key not in request:
            raise GraphAuthoringError(f"missing request key: {req_key}")

    action = request["action"]
    if action not in _ACTIONS:
        raise GraphAuthoringError("invalid action")

    base = request["base"]
    if base is not None and not isinstance(base, dict):
        raise GraphAuthoringError("base must be null or dict")

    expected_sha = _require_optional_str(request["expected_graph_sha256"], "expected_graph_sha256")

    name = request.get("name")
    if base is None:
        _require_non_empty_str(name, "name")
    elif "name" in request and name is not None:
        raise GraphAuthoringError("name only allowed when base is null")

    ops = request["ops"]
    if not isinstance(ops, list) or len(ops) > _MAX_OPS:
        raise GraphAuthoringError("ops must be a bounded list")

    if action == "run":
        if "input" not in request or not isinstance(request["input"], dict):
            raise GraphAuthoringError("input must be a dict for run action")
        payload = request["input"]
    else:
        if "input" in request:
            raise GraphAuthoringError("input only allowed for run action")
        payload = None

    return base, expected_sha, name, ops, action, payload


def _has_incident_refs(draft, target_root):
    for wire in draft["wires"]:
        if _ref_root(wire["source"]) == target_root:
            return True
        if _ref_root(wire["to"]) == target_root:
            return True
        if _guard_root(wire["guard"]) == target_root:
            return True
    for src in draft["outputs"].values():
        if _ref_root(src) == target_root:
            return True
    return False


def _apply_op(draft, raw_op, catalog, seen_pins):
    if not isinstance(raw_op, dict):
        raise GraphAuthoringError("op must be a dict")
    op_name = raw_op.get("op")
    schema = _OP_SCHEMAS.get(op_name)
    if schema is None:
        raise GraphAuthoringError(f"unknown op: {op_name}")
    if set(raw_op.keys()) != schema:
        raise GraphAuthoringError(f"invalid keys for {op_name}")

    inputs = draft["inputs"]
    nodes = draft["nodes"]
    wires = draft["wires"]
    outputs = draft["outputs"]

    if op_name == "add_input":
        name = _require_non_empty_str(raw_op["name"], "name")
        typ = _require_non_empty_str(raw_op["type"], "type")
        if name in inputs:
            raise GraphAuthoringError(f"duplicate input: {name}")
        inputs[name] = typ

    elif op_name == "remove_input":
        name = _require_non_empty_str(raw_op["name"], "name")
        if name not in inputs:
            raise GraphAuthoringError(f"unknown input: {name}")
        if _has_incident_refs(draft, "$" + name):
            raise GraphAuthoringError(f"input in use: {name}")
        del inputs[name]

    elif op_name == "add_node":
        alias = _require_non_empty_str(raw_op["alias"], "alias")
        node_id = _require_non_empty_str(raw_op["node_id"], "node_id")
        version = _require_non_empty_str(raw_op["version"], "version")
        source_sha256 = _require_non_empty_str(raw_op["source_sha256"], "source_sha256")
        pin = (node_id, version, source_sha256)
        if alias in nodes:
            raise GraphAuthoringError(f"duplicate node alias: {alias}")
        if alias in seen_pins and seen_pins[alias] != pin:
            raise GraphAuthoringError(f"cannot re-add alias with different pin: {alias}")
        if not _pin_matches_catalog(catalog, node_id, version, source_sha256):
            raise GraphAuthoringError(f"node pin not found in catalog: {node_id}@{version}")
        nodes[alias] = {
            "node_id": node_id,
            "version": version,
            "source_sha256": source_sha256,
        }
        seen_pins[alias] = pin

    elif op_name == "remove_node":
        alias = _require_non_empty_str(raw_op["alias"], "alias")
        if alias not in nodes:
            raise GraphAuthoringError(f"unknown node alias: {alias}")
        if _has_incident_refs(draft, alias):
            raise GraphAuthoringError(f"node has incident refs or emits: {alias}")
        del nodes[alias]

    elif op_name == "connect":
        source = _require_non_empty_str(raw_op["source"], "source")
        to = _require_non_empty_str(raw_op["to"], "to")
        guard = _require_optional_str(raw_op["guard"], "guard")
        if guard is not None:
            _guard_root(guard)
        wire = {"source": source, "to": to, "guard": guard}
        if wire in wires:
            raise GraphAuthoringError("duplicate wire")
        wires.append(wire)

    elif op_name == "disconnect":
        source = _require_non_empty_str(raw_op["source"], "source")
        to = _require_non_empty_str(raw_op["to"], "to")
        guard = _require_optional_str(raw_op["guard"], "guard")
        wire = {"source": source, "to": to, "guard": guard}
        try:
            idx = wires.index(wire)
        except ValueError as exc:
            raise GraphAuthoringError("wire not found") from exc
        wires.pop(idx)

    elif op_name == "emit":
        name = _require_non_empty_str(raw_op["name"], "name")
        source = _require_non_empty_str(raw_op["source"], "source")
        if name in outputs:
            raise GraphAuthoringError(f"duplicate emit: {name}")
        outputs[name] = source

    elif op_name == "remove_emit":
        name = _require_non_empty_str(raw_op["name"], "name")
        if name not in outputs:
            raise GraphAuthoringError(f"unknown emit: {name}")
        del outputs[name]


_ADD_NODE_FAMILY_KEYS = frozenset({"op", "prefix", "start", "count", "node_id", "version", "source_sha256"})
_CONNECT_FAMILY_KEYS = frozenset({"op", "source", "target", "guard"})
_RANGE_PORT_KEYS = frozenset({"prefix", "start", "count", "port"})
def _validate_range_port(obj,label,parser):
    if type(obj) is not dict or obj.keys() != _RANGE_PORT_KEYS:
        raise ValueError(f"invalid {label} shape")
    port = obj["port"]
    if not isinstance(port, str) or not port:
        raise ValueError(f"{label}.port must be a non-empty str")
    parser._validate_range(obj["prefix"],obj["start"],obj["count"]); return obj["count"]


def _family_count(op,parser):
    if type(op) is not dict:
        raise ValueError("op must be a dict")
    kind = op.get("op")
    if kind == "add_node_family":
        if op.keys() != _ADD_NODE_FAMILY_KEYS:
            raise ValueError("invalid add_node_family keys")
        for k in ("node_id", "version", "source_sha256"):
            if not isinstance(op[k], str) or not op[k]:
                raise ValueError(f"{k} must be a non-empty str")
        parser._validate_range(op["prefix"],op["start"],op["count"]); return op["count"]
    if kind == "connect_family":
        if op.keys() != _CONNECT_FAMILY_KEYS:
            raise ValueError("invalid connect_family keys")
        guard = op["guard"]
        if guard is not None and not isinstance(guard, str):
            raise ValueError("guard must be None or str")
        t_count = _validate_range_port(op["target"],"target",parser)
        src = op["source"]
        if isinstance(src, str):
            _require_non_empty_str(src,"source")
        elif type(src) is dict:
            s_count = _validate_range_port(src,"source",parser)
            if s_count != t_count:
                raise ValueError("source and target range counts must match")
        else:
            raise ValueError("invalid source type")
        return t_count
    raise ValueError(f"unknown family op: {kind!r}")


def _family_ops(op, parser):
    kind = op["op"]
    if kind == "add_node_family":
        for alias in parser.range_aliases(op["prefix"], op["start"], op["count"]):
            yield {
                "op": "add_node",
                "alias": alias,
                "node_id": op["node_id"],
                "version": op["version"],
                "source_sha256": op["source_sha256"],
            }
        return
    tgt = op["target"]
    t_aliases = parser.range_aliases(tgt["prefix"], tgt["start"], tgt["count"])
    t_port = tgt["port"]
    src = op["source"]
    guard = op["guard"]
    if type(src) is dict:
        s_aliases = parser.range_aliases(src["prefix"], src["start"], src["count"])
        s_port = src["port"]
        for s_alias, t_alias in zip(s_aliases, t_aliases):
            yield {
                "op": "connect",
                "source": f"{s_alias}.{s_port}",
                "to": f"{t_alias}.{t_port}",
                "guard": guard,
            }
    else:
        for t_alias in t_aliases:
            yield {
                "op": "connect",
                "source": src,
                "to": f"{t_alias}.{t_port}",
                "guard": guard,
            }


def compact_pin_sha256(roles, catalog):
    import hashlib
    import json

    if not isinstance(catalog, dict):
        raise GraphAuthoringError("catalog must be a dict")
    if not isinstance(roles, list) or len(roles) > _MAX_OPS:
        raise GraphAuthoringError("compact roles must be a bounded list")

    seen = set()
    records = {}
    for role in roles:
        _require_non_empty_str(role, "role")
        if role in seen:
            raise GraphAuthoringError(f"duplicate compact role: {role}")
        seen.add(role)
        entry = catalog.get(role)
        if type(entry) is not dict:
            raise GraphAuthoringError(f"unknown compact role: {role}")
        if entry.get("effect") != "pure_det":
            raise GraphAuthoringError(f"compact role effect must be pure_det: {role}")
        _require_non_empty_str(entry.get("version"), "version")
        pin=_require_non_empty_str(entry.get("source_sha256"), "source_sha256")
        if len(pin)!=64 or any(c not in "0123456789abcdef" for c in pin):raise GraphAuthoringError("invalid role source pin")
        records[role] = entry

    try:
        canonical = json.dumps(
            {"schema":"nol.geometry.ops.roles.v1","roles": roles, "records": records},
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise GraphAuthoringError("compact catalog record is not canonical JSON") from exc

    return hashlib.sha256(canonical).hexdigest()


def expand_compact(request, catalog):
    if not isinstance(request, dict):
        raise GraphAuthoringError("request must be a dict")
    if "compact" not in request:
        return dict(request)
    if "ops" in request:
        raise GraphAuthoringError("cannot combine ops and compact")

    allowed_top = {"base", "expected_graph_sha256", "name", "action", "input", "compact"}
    unknown = set(request.keys()) - allowed_top
    if unknown:
        raise GraphAuthoringError(f"unknown request keys: {sorted(unknown)}")

    compact = request["compact"]
    if type(compact) is not dict:
        raise GraphAuthoringError("compact must be a dict")
    if set(compact.keys()) != {"schema", "roles", "pin_sha256", "ops"}:
        raise GraphAuthoringError("invalid compact keys")
    if compact["schema"] != "nol.geometry.ops.v1":
        raise GraphAuthoringError("invalid compact schema")

    roles = compact["roles"]
    pin_sha256 = _require_non_empty_str(compact["pin_sha256"], "pin_sha256")
    expected_pin = compact_pin_sha256(roles, catalog)
    if pin_sha256 != expected_pin:
        raise GraphAuthoringError("compact pin_sha256 mismatch")

    compact_ops = compact["ops"]
    if not isinstance(compact_ops, list) or len(compact_ops) > _MAX_OPS:
        raise GraphAuthoringError("compact ops must be a bounded list")

    expanded_ops = []
    next_role_idx = 0
    role_count = len(roles)

    for raw in compact_ops:
        if type(raw) is not list or not raw:
            raise GraphAuthoringError("compact op must be a non-empty list")
        tag = raw[0]
        arity = len(raw)

        if tag == "n":
            if arity != 3:
                raise GraphAuthoringError("invalid arity for compact op n")
            alias = _require_non_empty_str(raw[1], "alias")
            idx = raw[2]
            if type(idx) is not int or idx < 0 or idx >= role_count:
                raise GraphAuthoringError("invalid compact role index")
            if idx == next_role_idx:
                next_role_idx += 1
            elif idx > next_role_idx:
                raise GraphAuthoringError("compact role index out of first-use order")
            node_id = roles[idx]
            entry = catalog[node_id]
            expanded_ops.append({
                "op": "add_node",
                "alias": alias,
                "node_id": node_id,
                "version": entry["version"],
                "source_sha256": entry["source_sha256"],
            })
        elif tag == "i":
            if arity != 3:
                raise GraphAuthoringError("invalid arity for compact op i")
            expanded_ops.append({
                "op": "add_input",
                "name": _require_non_empty_str(raw[1], "name"),
                "type": _require_non_empty_str(raw[2], "type"),
            })
        elif tag == "I":
            if arity != 2:
                raise GraphAuthoringError("invalid arity for compact op I")
            expanded_ops.append({
                "op": "remove_input",
                "name": _require_non_empty_str(raw[1], "name"),
            })
        elif tag == "N":
            if arity != 2:
                raise GraphAuthoringError("invalid arity for compact op N")
            expanded_ops.append({
                "op": "remove_node",
                "alias": _require_non_empty_str(raw[1], "alias"),
            })
        elif tag == "w":
            if arity not in (3, 4):
                raise GraphAuthoringError("invalid arity for compact op w")
            guard = _require_non_empty_str(raw[3], "guard") if arity == 4 else None
            expanded_ops.append({
                "op": "connect",
                "source": _require_non_empty_str(raw[1], "source"),
                "to": _require_non_empty_str(raw[2], "to"),
                "guard": guard,
            })
        elif tag == "W":
            if arity not in (3, 4):
                raise GraphAuthoringError("invalid arity for compact op W")
            guard = _require_non_empty_str(raw[3], "guard") if arity == 4 else None
            expanded_ops.append({
                "op": "disconnect",
                "source": _require_non_empty_str(raw[1], "source"),
                "to": _require_non_empty_str(raw[2], "to"),
                "guard": guard,
            })
        elif tag == "e":
            if arity != 3:
                raise GraphAuthoringError("invalid arity for compact op e")
            expanded_ops.append({
                "op": "emit",
                "name": _require_non_empty_str(raw[1], "name"),
                "source": _require_non_empty_str(raw[2], "source"),
            })
        elif tag == "E":
            if arity != 2:
                raise GraphAuthoringError("invalid arity for compact op E")
            expanded_ops.append({
                "op": "remove_emit",
                "name": _require_non_empty_str(raw[1], "name"),
            })
        else:
            raise GraphAuthoringError(f"unknown compact op: {tag!r}")

    if next_role_idx != role_count:
        raise GraphAuthoringError("unused compact role")

    expanded = {k: v for k, v in request.items() if k != "compact"}
    expanded["ops"] = expanded_ops
    return expanded

def execute(request, registry, parser, codec, runtime):
    """Execute a graph-first authoring request atomically without mutating inputs."""
    request=runtime._decode(runtime._encode(request))
    catalog = registry.catalog()
    compact = "compact" in request
    request=expand_compact(request,catalog)
    base, expected_sha, name, ops, action, payload = _validate_request(request)

    if base is None:
        if expected_sha is not None:
            raise GraphAuthoringError("expected_graph_sha256 mismatch for null base")
        prior_sha = None
        draft = {
            "schema": _GRAPH_SCHEMA,
            "name": name,
            "inputs": {},
            "nodes": {},
            "wires": [],
            "outputs": {},
        }
    else:
        if expected_sha is None:
            raise GraphAuthoringError("expected_graph_sha256 required for non-null base")
        canonical_base = parser.validate_graph_ir(base,catalog)
        prior_sha = canonical_base.get("graph_sha256")
        if not isinstance(prior_sha, str) or not prior_sha:
            raise GraphAuthoringError("canonical base missing graph_sha256")
        if expected_sha != prior_sha:
            raise GraphAuthoringError("expected_graph_sha256 mismatch")
        draft = canonical_base
        draft.pop("graph_sha256", None)
        draft.pop("contract_sha256", None)

    seen_pins = {
        alias: (spec["node_id"], spec["version"], spec["source_sha256"])
        for alias, spec in draft["nodes"].items()
    }

    families={"add_node_family","connect_family"}
    expanded=0
    for op in ops:
        count=_family_count(op,parser) if type(op) is dict and type(op.get("op")) is str and op["op"] in families else 1
        expanded+=count
        if expanded>_MAX_OPS:raise GraphAuthoringError("expanded operation limit")
    for op in ops:
        if type(op) is dict and type(op.get("op")) is str and op["op"] in families:
            for primitive in _family_ops(op,parser):
                _apply_op(draft,primitive,catalog,seen_pins)
        else:_apply_op(draft,op,catalog,seen_pins)


    compiled = parser.compile_graph_ir(draft,catalog)
    graph = compiled
    graph_sha256 = graph.get("graph_sha256")
    if not isinstance(graph_sha256, str) or not graph_sha256:
        raise GraphAuthoringError("compiled graph missing graph_sha256")

    response = {
        "status": _ACTION_STATUS[action],
        "graph": graph,
        "prior_graph_sha256": prior_sha,
        "operation_count": len(ops),"expanded_operation_count":expanded,
        "graph_sha256": graph_sha256,
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }

    if compact:response["transport_schema"]="nol.geometry.ops.v1"
    if action == "run":
        response["result"] = registry.run(graph,payload)
    elif action == "pack":
        packed = codec.pack_graph(
            graph,
            catalog,
            None,
            None,
            direct_validator=parser.validate_graph_ir,
        )
        if not isinstance(packed, (bytes, bytearray)):
            raise GraphAuthoringError("codec.pack_graph must return bytes")
        packed_bytes = bytes(packed)
        unpacked = codec.unpack_graph(packed_bytes,catalog,None,None,direct_validator=parser.validate_graph_ir)["graph"]
        if unpacked != graph:
            raise GraphAuthoringError("pack_graph/unpack_graph roundtrip mismatch")
        response["package_base64"] = base64.b64encode(packed_bytes).decode("ascii")
        response["package_sha256"] = hashlib.sha256(packed_bytes).hexdigest()

    return response
