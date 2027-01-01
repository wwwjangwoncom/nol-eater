import hashlib
import hmac
import json
import math
import re
import secrets
from threading import Lock

from .nol_ref_parser import compile_source, format_graph, canonical, digest, NolDiagnostic


_MAX_BYTES = 4 * 1024 * 1024
_TYPES = {'object', 'array', 'string', 'number', 'bool', 'sha256', 'epoch_ms'}
_SHA256 = re.compile(r'[0-9a-f]{64}')


def _require(condition, message):
    if not condition:
        raise NolDiagnostic('NOL_RUNTIME', message)


def _encode(value):
    remaining_items, remaining_bytes = 100_000, _MAX_BYTES

    def visit(item, depth):
        nonlocal remaining_items, remaining_bytes
        remaining_items -= 1
        _require(depth <= 64 and remaining_items >= 0, 'JSON structure limit exceeded')
        kind = type(item)
        if kind is dict:
            for key, child in item.items():
                _require(type(key) is str and key not in {'__proto__','prototype','constructor'}, 'Invalid JSON object key')
                visit(key, depth + 1)
                visit(child, depth + 1)
        elif kind is list:
            for child in item:
                visit(child, depth + 1)
        elif kind is str:
            _require(len(item) <= remaining_bytes, 'JSON byte limit exceeded')
            remaining_bytes -= len(item.encode('utf-8'))
            _require(remaining_bytes >= 0, 'JSON byte limit exceeded')
        elif kind is int:
            _require(item.bit_length() <= 13_000, 'JSON integer limit exceeded')
            remaining_bytes -= max(1, item.bit_length() * 3 // 10)
            _require(remaining_bytes >= 0, 'JSON byte limit exceeded')
        else:
            _require(item is None or kind is bool or (kind is float and math.isfinite(item)), 'Invalid JSON value')

    try:
        visit(value, 0)
        data = canonical(value)
        data = data.encode('utf-8') if isinstance(data, str) else data
    except (ValueError, OverflowError, RecursionError) as exc:
        raise NolDiagnostic('NOL_RUNTIME', 'Invalid JSON encoding') from exc
    _require(type(data) is bytes and len(data) <= _MAX_BYTES, 'JSON byte limit exceeded')
    return data


def _decode(data):
    def pairs(items):
        result = dict(items)
        _require(len(result) == len(items), 'Duplicate JSON object key')
        return result

    def invalid_constant(_):
        _require(False, 'Non-finite JSON number')

    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid_constant)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _matches(value, expected):
    kind = type(value)
    if expected == 'number':
        return kind is int or (kind is float and math.isfinite(value))
    if expected == 'sha256':
        return kind is str and _SHA256.fullmatch(value) is not None
    if expected == 'epoch_ms':
        return kind is int and 0 <= value <= 2**53-1
    return kind is {'object': dict, 'array': list, 'string': str, 'bool': bool}.get(expected)


def _fields(value, contract, where):
    _require(type(value) is dict and value.keys() == contract.keys(), f'Invalid field set for {where}')
    for field, expected in contract.items():
        _require(_matches(value[field], expected), f'Expected {expected} at {where}.{field}')


class RefCache:
    """Process-local memoization for deterministic registered nodes."""

    __slots__ = ('__entries', '__secret', '__lock')

    def __init__(self):
        self.__entries = {}
        self.__secret = secrets.token_bytes(32)
        self.__lock = Lock()

    def _get(self, key):
        with self.__lock:
            entry = self.__entries.get(key)
        if entry is None:
            return None
        blob, result_sha, seal = entry
        _require(hmac.compare_digest(seal, self.__seal(key, blob, result_sha)), 'Invalid cache seal')
        return blob, result_sha

    def _put(self, key, blob, result_sha):
        with self.__lock:
            if key not in self.__entries and len(self.__entries) >= 128:
                del self.__entries[next(iter(self.__entries))]
            self.__entries[key] = (blob, result_sha, self.__seal(key, blob, result_sha))

    def __seal(self, key, blob, result_sha):
        return hmac.digest(self.__secret, key + bytes.fromhex(result_sha) + blob, 'sha256')


def run_graph(graph, inputs, catalog, execute_node, cache=None):
    _require(cache is None or type(cache) is RefCache, 'Expected a RefCache or None')
    _require(callable(execute_node), 'Expected a registered node runner')
    graph_bytes = _encode(graph)
    graph, inputs, catalog = _decode(graph_bytes), _decode(_encode(inputs)), _decode(_encode(catalog))
    _require(type(graph) is dict and graph.keys() == {
        'schema', 'name', 'inputs', 'nodes', 'wires', 'outputs', 'graph_sha256', 'contract_sha256'
    } and graph['schema'] == 'nol.ref-graph.v1', 'Invalid graph schema')
    try:
        rebuilt = compile_source(format_graph(graph), catalog)
    except NolDiagnostic:
        raise
    except Exception as exc:
        raise NolDiagnostic('NOL_RUNTIME', 'Graph verification failed') from exc
    _require(_encode(rebuilt) == graph_bytes, 'Graph differs from its recompiled form')
    _require(_matches(graph['graph_sha256'], 'sha256'), 'Invalid graph hash')

    def check_contract(contract):
        _require(type(contract) is dict and all(type(t) is str and t in _TYPES for t in contract.values()),
                 'Unsupported field contract')

    check_contract(graph['inputs'])
    _fields(inputs, graph['inputs'], '$inputs')
    nodes = graph['nodes']
    _require(type(catalog) is dict, 'Invalid catalog')
    contracts = {}
    for alias, pin in nodes.items():
        spec = catalog.get(pin['node_id'])
        _require(type(spec) is dict and spec.get('version') == pin['version'] and
                 spec.get('source_sha256') == pin['source_sha256'] and
                 _matches(pin['source_sha256'], 'sha256'), f'Invalid catalog pin for {alias}')
        contracts[alias] = spec.get('inputs'), spec.get('outputs')
        for contract in contracts[alias]:
            check_contract(contract)

    incoming = {(alias, field): [] for alias, (fields, _) in contracts.items() for field in fields}
    for wire in graph['wires']:
        target = tuple(wire['to'].split('.', 1))
        _require(target in incoming, f"Unknown destination {wire['to']}")
        incoming[target].append(wire)
    # Compiler has already validated all wires; only demanded aliases need bound inputs.

    values, receipts, timings, pending, child_receipts = {}, {}, {}, {}, {}
    active, cached = set(), set();choices={}

    def read(source):
        if source.startswith('$'):
            name = source[1:]
            _require(name in inputs, f'Unknown source {source}')
            return inputs[name]
        alias, separator, port = source.partition('.')
        _require(separator and alias in contracts and port in contracts[alias][1], f'Unknown source {source}')
        return evaluate(alias)[port]

    def enabled(guard):
        if guard is None:
            return True
        negated = guard.startswith('!')
        flag = read(guard[1:] if negated else guard)
        _require(type(flag) is bool, f'Expected bool at guard {guard}')
        return not flag if negated else flag

    def evaluate(alias):
        if alias in values:
            return values[alias]
        _require(alias not in active, f'Dependency cycle at {alias}')
        active.add(alias)
        pin = nodes[alias]
        input_contract, output_contract = contracts[alias]
        selected = {}
        for field in sorted(input_contract):
            wires = [wire for wire in incoming[alias, field] if enabled(wire['guard'])]
            _require(len(wires) == 1, f'Expected one enabled wire at {alias}.{field}')
            selected[field] = wires[0]['source']
            if wires[0]['guard'] is not None:choices[alias+'.'+field]={'guard':wires[0]['guard'],'selected_source':wires[0]['source']}
        payload = {field: read(source) for field, source in selected.items()}
        _fields(payload, input_contract, alias)
        payload_bytes = _encode(payload)
        key = bytes.fromhex(_sha(_encode([pin, input_contract, output_contract]))) + payload_bytes
        is_graph=pin['node_id'].startswith('graph.')
        hit = cache._get(key) if cache is not None and not is_graph else None
        if hit is None:
            try:
                response = execute_node(pin['node_id'], _decode(payload_bytes))
            except Exception as exc:
                raise NolDiagnostic('NOL_RUNTIME', f'Runner failed at {alias}') from exc
            response = _decode(_encode(response))
            _require(type(response) is dict and {'node_id','result','result_sha256','duration_ms','extra_llm_calls'}<=response.keys() and not set(response)-{'node_id','result','result_sha256','duration_ms','extra_llm_calls','backend','nested_graph_receipt'} and response['node_id'] == pin['node_id'], f'Invalid runner receipt at {alias}')
            calls, duration = response['extra_llm_calls'], response['duration_ms']
            _require(type(calls) is int and calls == 0, f'Unexpected LLM calls at {alias}')
            _require(_matches(duration, 'number') and duration >= 0, f'Invalid duration at {alias}')
            result = response['result']
            _require(type(result) is dict and result.keys() == {'type', 'value'} and
                     result['type'] == 'object', f'Invalid runner result at {alias}')
            blob, result_sha = _encode(result['value']), response['result_sha256']
            timings[alias] = duration
            if is_graph:
                child=response.get('nested_graph_receipt')
                _require(type(child) is dict and child.get('graph_sha256')==pin['source_sha256'] and child.get('output_sha256')==result_sha and child.get('runtime_llm_calls')==0, f'Nested graph receipt mismatch at {alias}')
                child_receipts[alias]=child
        else:
            blob, result_sha = hit
            cached.add(alias)
        _require(_matches(result_sha, 'sha256') and _sha(blob) == result_sha, f'Result hash mismatch at {alias}')
        value = _decode(blob)
        _require(_encode(value) == blob, f'Noncanonical result at {alias}')
        _require(type(value) is dict and output_contract.keys()<=value.keys(), f'Missing declared output at {alias}')
        for field,expected in output_contract.items():_require(_matches(value[field],expected), f'Expected {expected} at {alias}.{field}')
        if hit is None and cache is not None and not is_graph:
            pending[key] = (blob, result_sha)
        values[alias] = value
        receipts[alias] = dict(pin, input_sha256=_sha(payload_bytes), result_sha256=result_sha)
        active.remove(alias)
        return value

    try:
        outputs = {label: read(graph['outputs'][label]) for label in sorted(graph['outputs'])}
        output_bytes = _encode(outputs)
    except RecursionError as exc:
        raise NolDiagnostic('NOL_RUNTIME', 'Graph dependency depth exceeded') from exc
    for key, (blob, result_sha) in pending.items():
        cache._put(key, blob, result_sha)
    return {
        'status': 'EXECUTED_DETERMINISTIC',
        'graph_sha256': graph['graph_sha256'],
        'output_sha256': _sha(output_bytes),
        'outputs': _decode(output_bytes),
        'executed_aliases': sorted(timings),
        'cached_aliases': sorted(cached),
        'dormant_aliases': sorted(nodes.keys() - values.keys()),
        'node_receipts': dict(sorted(receipts.items())),
        'node_timings_ms': dict(sorted(timings.items())),
        'nested_graph_receipts':dict(sorted(child_receipts.items())),
        'runtime_llm_calls': 0,
        'external_actions': 0,
        'source_pin_scope': 'registered source hash and typed effect contract; not mathematical proof',
        'contract_sha256':graph['contract_sha256'],'active_branch_choices':dict(sorted(choices.items())),'proof_level':'contract_checked_provenance_only',
    }
