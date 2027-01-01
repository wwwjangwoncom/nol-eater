"""Version-pinned, detachable one-level child graph references; never flatten.
Children use only the locked pure base catalog. Reference snapshots are immutable
inside the registry. An execution retains its snapshot across concurrent detach.
"""
import json
import re
import time
from threading import RLock

from .nol_ref_parser import compile_source, format_graph, canonical, NolDiagnostic
from .nol_ref_sealed import SealedResults, _REGISTRY_CAPABILITY
from .nol_ref_runtime import (
    run_graph, RefCache, _encode, _decode, _sha, _fields, _require,
    _requested, _demand_key,
)


class GraphRegistry:
    def __init__(self, base_catalog, execute_node, verify_sources=None):
        self._base = json.loads(canonical(base_catalog))
        self._runner = execute_node
        self._verify_sources = verify_sources
        self._refs = {}
        self._cache = RefCache()
        self._requests = RefCache()
        self._sealed = SealedResults()
        self._lock = RLock()

    def attach(self, child, version='1.0.0'):
        g = compile_source(format_graph(child), self._base)
        if _encode(g) != _encode(child):
            raise NolDiagnostic('E_GRAPH', 'child graph verification failed')
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', g['name']) or not re.fullmatch(r'1\.[0-9]+\.[0-9]+', version):
            raise NolDiagnostic('E_NAME', 'child reference name or version invalid')
        nid = 'graph.' + g['name'] + '.v1'
        for pin in g['nodes'].values():
            node_id = pin['node_id']
            spec = self._base.get(node_id)
            if (node_id.startswith('graph.') or type(spec) is not dict or
                    spec.get('effect') != 'pure_det' or spec.get('version') != pin['version'] or
                    spec.get('source_sha256') != pin['source_sha256']):
                raise NolDiagnostic('E_GRAPH', 'child requires locked pure base nodes')
        outputs = {}
        for label, source in g['outputs'].items():
            alias, port = source.split('.', 1)
            outputs[label] = self._base[g['nodes'][alias]['node_id']]['outputs'][port]
        spec = {'version': version, 'source_sha256': g['graph_sha256'], 'effect': 'pure_det',
                'inputs': g['inputs'], 'outputs': outputs}
        locked = _decode(_encode({'spec': spec, 'graph': g}))
        with self._lock:
            if nid in self._refs and self._refs[nid] != locked:
                raise NolDiagnostic('E_GRAPH', 'detach older graph reference before attach')
            if nid in self._base:
                raise NolDiagnostic('E_GRAPH', 'graph reference collides with registered node')
            self._refs[nid] = locked
        return {'node_id': nid, 'version': version, 'source_sha256': g['graph_sha256'],
                'input_ports': spec['inputs'], 'output_ports': outputs}

    def detach(self, node_id):
        with self._lock:
            if node_id not in self._refs:
                raise NolDiagnostic('E_UNKNOWN_NODE', 'graph reference not attached')
            ref = self._refs.pop(node_id)
            self._requests = RefCache()
            self._sealed.revoke_all();self._sealed=SealedResults()
        return {'node_id': node_id, 'version': ref['spec']['version'],
                'source_sha256': ref['graph']['graph_sha256'], 'status': 'DETACHED_REFERENCE_ONLY'}

    def catalog(self):
        with self._lock:
            specs = {key: ref['spec'] for key, ref in self._refs.items()}
        return json.loads(canonical({**self._base, **specs}))

    def run(self, graph, payload, requested_outputs=None, parallel_workers=1, parallel_safe=False):
        # Recheck actual source pins at every graph boundary before reading any cache.
        # The loaded byte-verified modules are immutable execution snapshots.
        if self._verify_sources is not None: self._verify_sources()
        return run_graph(graph,payload,self.catalog(),self._execute_verified,cache=self._cache,
                         requested_outputs=requested_outputs,parallel_workers=parallel_workers,parallel_safe=parallel_safe)

    def run_and_seal(self, graph, payload, requested_outputs=None):
        _require(self._verify_sources is not None,'Trusted source verification required')
        with self._lock:
            receipt=self.run(graph,payload,requested_outputs)
            return receipt,self._sealed._issue(receipt,capability=_REGISTRY_CAPABILITY)

    def reuse_sealed(self, handle, expected_graph_sha256, expected_input_sha256, requested_outputs):
        with self._lock:
            return self._sealed.reuse(handle,expected_graph_sha256,expected_input_sha256,requested_outputs)

    def revoke_sealed(self):
        with self._lock:
            self._sealed.revoke_all();self._sealed=SealedResults()

    def execute(self, node_id, payload, requested_outputs=None):
        if self._verify_sources is not None: self._verify_sources()
        return self._execute_verified(node_id,payload,requested_outputs)

    def _execute_verified(self, node_id, payload, requested_outputs=None):
        if node_id in self._base:
            return self._runner(node_id, payload)
        with self._lock:
            if node_id not in self._refs:
                raise NolDiagnostic('E_UNKNOWN_NODE', 'graph reference not attached')
            ref, requests = self._refs[node_id], self._requests
        start = time.perf_counter()
        graph, spec = ref['graph'], ref['spec']
        payload_bytes = _encode(payload)
        payload = _decode(payload_bytes)
        _fields(payload, spec['inputs'], '$inputs')
        requested = _requested(graph['outputs'], requested_outputs)
        input_sha = _sha(payload_bytes)
        demand_key = _demand_key(graph['graph_sha256'], graph['contract_sha256'], input_sha, requested)
        key = bytes.fromhex(demand_key)
        hit = requests._get(key)
        if hit is None:
            child = run_graph(graph, payload, self._base, self._runner,
                              cache=self._cache, requested_outputs=requested)
            child['request_cache_hit'] = False
            requests._put(key, _encode(child), child['output_sha256'])
        else:
            blob, output_sha = hit
            child = _decode(blob)
            _require(type(child) is dict and _encode(child) == blob and
                     child.get('graph_sha256') == spec['source_sha256'] == graph['graph_sha256'] and
                     child.get('contract_sha256') == graph['contract_sha256'] and
                     child.get('input_sha256') == input_sha and child.get('requested_outputs') == requested and
                     child.get('demand_key') == demand_key and
                     child.get('output_sha256') == output_sha == _sha(_encode(child.get('outputs'))) and
                     child.get('runtime_llm_calls') == 0 and child.get('external_actions') == 0 and
                     child.get('nested_graph_receipts') == {}, 'Invalid cached graph request')
            _fields(child['outputs'], {label: spec['outputs'][label] for label in requested}, node_id)
            receipts = child.get('node_receipts')
            _require(type(receipts) is dict and receipts.keys() <= graph['nodes'].keys() and
                     all(type(receipt) is dict and all(receipt.get(k) == v for k, v in graph['nodes'][alias].items())
                         for alias, receipt in receipts.items()), 'Invalid cached graph pin')
            child.update(executed_aliases=[], cached_aliases=sorted(receipts),
                         dormant_aliases=sorted(graph['nodes'].keys() - receipts.keys()),
                         node_timings_ms={}, request_cache_hit=True)
        return {'node_id': node_id, 'result': {'type': 'object', 'value': child['outputs']},
                'result_sha256': child['output_sha256'], 'duration_ms': (time.perf_counter() - start) * 1000,
                'extra_llm_calls': 0, 'nested_graph_receipt': child, 'backend': 'nol-reference-graph'}
