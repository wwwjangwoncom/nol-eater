import hashlib
import hmac
import json
import math
import re
import secrets
from .nol_ref_parallel import parallel_layers, execute_layers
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


def _requested(outputs, requested_outputs):
    if requested_outputs is None:
        return sorted(outputs)
    _require(type(requested_outputs) in (list, tuple, set, frozenset) and
             0 < len(requested_outputs) <= len(outputs) and
             all(type(label) is str and label in outputs for label in requested_outputs) and
             len(set(requested_outputs)) == len(requested_outputs), 'Invalid requested outputs')
    return sorted(requested_outputs)


def _demand_key(graph_sha, contract_sha, input_sha, requested):
    return _sha(_encode(['nol.ref-graph.request.v1', graph_sha, contract_sha, input_sha, requested]))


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


def _merge_child(previous, child, pin, input_sha, requested, value, result_sha, alias):
    message = f'Nested graph receipt mismatch at {alias}'
    _require(type(child) is dict and child.get('graph_sha256') == pin['source_sha256'] and
             _matches(child.get('contract_sha256'), 'sha256') and
             child.get('input_sha256') == input_sha and child.get('requested_outputs') == requested and
             child.get('output_sha256') == result_sha and _encode(child.get('outputs')) == _encode(value) and
             type(child.get('runtime_llm_calls')) is int and child['runtime_llm_calls'] == 0 and
             type(child.get('external_actions')) is int and child['external_actions'] == 0 and
             child.get('demand_key') == _demand_key(pin['source_sha256'], child['contract_sha256'], input_sha, requested),
             message)
    groups = []
    for name in ('executed_aliases', 'cached_aliases', 'dormant_aliases'):
        items = child.get(name)
        _require(type(items) is list and all(type(a) is str for a in items) and items == sorted(set(items)), message)
        groups.append(set(items))
    executed, cached, dormant = groups
    _require(not executed & cached and not (executed | cached) & dormant and
             type(child.get('node_receipts')) is dict and child['node_receipts'].keys() == executed | cached and
             type(child.get('node_timings_ms')) is dict and child['node_timings_ms'].keys() == executed and
             type(child.get('active_branch_choices')) is dict and child.get('nested_graph_receipts') == {}, message)
    if previous is None:
        return dict(child, requests=[child])
    _require(previous['contract_sha256'] == child['contract_sha256'] and
             previous['input_sha256'] == input_sha and
             set(previous['dormant_aliases']) | previous['node_receipts'].keys() == executed | cached | dormant and
             not previous['outputs'].keys() & value.keys(), message)
    merged = dict(previous)
    for name in ('node_receipts', 'active_branch_choices'):
        old, new = previous[name], child[name]
        _require(all(_encode(old[k]) == _encode(new[k]) for k in old.keys() & new.keys()), message)
        merged[name] = dict(sorted({**old, **new}.items()))
    timings = dict(previous['node_timings_ms'])
    for key, duration in child['node_timings_ms'].items():
        timings[key] = timings.get(key, 0) + duration
    executed.update(previous['executed_aliases'])
    cached.update(previous['cached_aliases'])
    outputs = dict(sorted({**previous['outputs'], **value}.items()))
    labels = sorted(outputs)
    merged.update(outputs=outputs, output_sha256=_sha(_encode(outputs)), requested_outputs=labels,
                  demand_key=_demand_key(pin['source_sha256'], child['contract_sha256'], input_sha, labels),
                  executed_aliases=sorted(executed), cached_aliases=sorted(cached - executed),
                  dormant_aliases=sorted(dormant.intersection(previous['dormant_aliases'])),
                  node_timings_ms=dict(sorted(timings.items())), requests=previous['requests'] + [child],
                  request_cache_hit=previous.get('request_cache_hit', False) and child.get('request_cache_hit', False))
    return merged


def run_graph(graph, inputs, catalog, execute_node, cache=None, requested_outputs=None, parallel_workers=1, parallel_safe=False):
    _require(cache is None or type(cache) is RefCache, 'Expected a RefCache or None')
    _require(callable(execute_node), 'Expected a registered node runner')
    graph_bytes = _encode(graph)
    input_bytes = _encode(inputs)
    catalog_bytes = _encode(catalog)
    graph, inputs, catalog = _decode(graph_bytes), _decode(input_bytes), _decode(catalog_bytes)
    _require(type(graph) is dict and graph.keys() == {
        'schema', 'name', 'inputs', 'nodes', 'wires', 'outputs', 'graph_sha256', 'contract_sha256'
    } and graph['schema'] == 'nol.ref-graph.v1', 'Invalid graph schema')
    validation_key = b'nol.ref.validation.v1\0' + bytes.fromhex(_sha(graph_bytes)) + bytes.fromhex(_sha(catalog_bytes))
    validated = cache._get(validation_key) if cache is not None else None
    if validated is None:
        try:
            rebuilt = compile_source(format_graph(graph), catalog)
        except NolDiagnostic:
            raise
        except Exception as exc:
            raise NolDiagnostic('NOL_RUNTIME', 'Graph verification failed') from exc
        _require(_encode(rebuilt) == graph_bytes, 'Graph differs from its recompiled form')
        if cache is not None: cache._put(validation_key, graph_bytes, _sha(graph_bytes))
    else:
        _require(validated == (graph_bytes, _sha(graph_bytes)), 'Invalid verified graph cache')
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

    requested = _requested(graph['outputs'], requested_outputs)
    input_sha = _sha(input_bytes)
    demand_key = _demand_key(graph['graph_sha256'], graph['contract_sha256'], input_sha, requested)
    values, receipts, timings, pending, child_receipts = {}, {}, {}, {}, {}
    active, cached, choices, bound = set(), set(), {}, {}

    def read(source):
        if source.startswith('$'):
            name = source[1:]
            _require(name in inputs, f'Unknown source {source}')
            return inputs[name]
        alias, separator, port = source.partition('.')
        _require(separator and alias in contracts and port in contracts[alias][1], f'Unknown source {source}')
        return evaluate(alias, port)[port]

    def enabled(guard):
        if guard is None:
            return True
        negated = guard.startswith('!')
        flag = read(guard[1:] if negated else guard)
        _require(type(flag) is bool, f'Expected bool at guard {guard}')
        return not flag if negated else flag

    def evaluate(alias, port):
        if alias in values and port in values[alias]:
            return values[alias]
        _require(alias not in active, f'Dependency cycle at {alias}')
        active.add(alias)
        pin = nodes[alias]
        input_contract, output_contract = contracts[alias]
        if alias not in bound:
            selected = {}
            for field in sorted(input_contract):
                wires = [wire for wire in incoming[alias, field] if enabled(wire['guard'])]
                _require(len(wires) == 1, f'Expected one enabled wire at {alias}.{field}')
                wire = wires[0]
                selected[field] = wire['source']
                if wire['guard'] is not None:
                    choices[alias+'.'+field] = {'guard': wire['guard'], 'selected_source': wire['source']}
            payload = {field: read(source) for field, source in selected.items()}
            _fields(payload, input_contract, alias)
            bound[alias] = _encode(payload)
        payload_bytes = bound[alias]
        payload_sha = _sha(payload_bytes)
        is_graph = pin['node_id'].startswith('graph.')
        subset = [port] if is_graph else None
        key = bytes.fromhex(_sha(_encode([pin, input_contract, output_contract]))) + payload_bytes
        hit = cache._get(key) if cache is not None and not is_graph else None
        if hit is None:
            try:
                if is_graph:
                    response = execute_node(pin['node_id'], _decode(payload_bytes), requested_outputs=list(subset))
                else:
                    response = execute_node(pin['node_id'], _decode(payload_bytes))
            except Exception as exc:
                raise NolDiagnostic('NOL_RUNTIME', f'Runner failed at {alias}') from exc
            response = _decode(_encode(response))
            required = {'node_id', 'result', 'result_sha256', 'duration_ms', 'extra_llm_calls'}
            _require(type(response) is dict and required <= response.keys() and
                     not set(response) - required - {'backend', 'nested_graph_receipt'} and
                     response['node_id'] == pin['node_id'], f'Invalid runner receipt at {alias}')
            calls, duration = response['extra_llm_calls'], response['duration_ms']
            _require(type(calls) is int and calls == 0, f'Unexpected LLM calls at {alias}')
            _require(_matches(duration, 'number') and duration >= 0, f'Invalid duration at {alias}')
            result = response['result']
            _require(type(result) is dict and result.keys() == {'type', 'value'} and
                     result['type'] == 'object', f'Invalid runner result at {alias}')
            blob, result_sha = _encode(result['value']), response['result_sha256']
        else:
            blob, result_sha = hit
            cached.add(alias)
        _require(_matches(result_sha, 'sha256') and _sha(blob) == result_sha, f'Result hash mismatch at {alias}')
        value = _decode(blob)
        _require(_encode(value) == blob, f'Noncanonical result at {alias}')
        expected_fields = {port: output_contract[port]} if is_graph else output_contract
        _require(type(value) is dict and expected_fields.keys() <= value.keys(), f'Missing declared output at {alias}')
        if is_graph:
            _require(value.keys() == expected_fields.keys(), f'Invalid field set for {alias}')
        for field, expected in expected_fields.items():
            _require(_matches(value[field], expected), f'Expected {expected} at {alias}.{field}')
        if is_graph:
            child = response.get('nested_graph_receipt')
            aggregate = _merge_child(child_receipts.get(alias), child, pin, payload_sha, subset, value, result_sha, alias)
            child_receipts[alias] = aggregate
            value, result_sha = aggregate['outputs'], aggregate['output_sha256']
            if child.get('request_cache_hit') is True:
                if alias not in timings:
                    cached.add(alias)
            else:
                cached.discard(alias)
                timings[alias] = timings.get(alias, 0) + duration
        elif hit is None:
            timings[alias] = duration
            if cache is not None:
                pending[key] = (blob, result_sha)
        values[alias] = value
        receipts[alias] = dict(pin, input_sha256=payload_sha, result_sha256=result_sha)
        active.remove(alias)
        return value

    _require(type(parallel_workers) is int and 1 <= parallel_workers <= 8, 'Invalid parallel worker count')
    _require(type(parallel_safe) is bool, 'Invalid parallel safety flag')
    schedule = {'status':'SEQUENTIAL','max_workers':1,'layers':[]}
    if parallel_workers > 1:
        _require(parallel_safe, 'Parallel mode requires an isolated pure runner')
        layers = parallel_layers(graph, requested)
        if layers is None:
            schedule['status']='SEQUENTIAL_GUARD_OR_NESTED'
        else:
            metrics = execute_layers(layers, lambda alias: evaluate(alias, sorted(contracts[alias][1])[0]), parallel_workers)
            schedule = dict(metrics,status='PARALLEL_STATIC_PURE',layers=layers)
    try:
        outputs = {label: read(graph['outputs'][label]) for label in requested}
        output_bytes = _encode(outputs)
    except RecursionError as exc:
        raise NolDiagnostic('NOL_RUNTIME', 'Graph dependency depth exceeded') from exc
    for key, (blob, result_sha) in pending.items():
        cache._put(key, blob, result_sha)
    return {
        'status': 'EXECUTED_DETERMINISTIC',
        'graph_sha256': graph['graph_sha256'],
        'contract_sha256': graph['contract_sha256'],
        'input_sha256': input_sha,
        'requested_outputs': requested,
        'parallel_schedule': schedule,
        'demand_key': demand_key,
        'output_sha256': _sha(output_bytes),
        'outputs': _decode(output_bytes),
        'executed_aliases': sorted(timings),
        'cached_aliases': sorted(cached),
        'dormant_aliases': sorted(nodes.keys() - values.keys()),
        'node_receipts': dict(sorted(receipts.items())),
        'node_timings_ms': dict(sorted(timings.items())),
        'nested_graph_receipts': dict(sorted(child_receipts.items())),
        'runtime_llm_calls': 0,
        'external_actions': 0,
        'source_pin_scope': 'registered source hash and typed effect contract; not mathematical proof',
        'active_branch_choices': dict(sorted(choices.items())),
        'proof_level': 'contract_checked_provenance_only',
    }
