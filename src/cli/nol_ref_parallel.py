"""nol_ref_parallel.py - pure stdlib layer scheduler for a pinned NOL reference graph.
No I/O, no model calls. The host supplies a thread-safe, isolated leaf runner evaluate(alias).
Uses the verified @R nodes/wires/output-label graph shape..
Report scope: static, unguarded, non-nested graphs only. No speedup figures are computed or claimed.
"""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_EXCEPTION
import time

REPORT_SCOPE = 'static unguarded non-nested only'
_GUARD = ('guard', 'when', 'if', 'condition')
_NEST = ('graph', 'ref', 'uses', 'use', 'type', 'op', 'kind', 'call')


def _guarded(o):
    return any(o.get(k) not in (None, False, '') for k in _GUARD)


def _nested(n):
    # nested graph ids (graph.*) are never scheduled here
    return any(isinstance(n.get(k), str) and n[k].startswith('graph.') for k in _NEST)


def _split(ref):
    # exact 'alias.port' only
    a, s, p = ref.partition('.')
    return (a, p) if s and a and p else None


def _inputs(n):
    i = n.get('inputs', {})
    return list(i.values()) if isinstance(i, dict) else list(i) if isinstance(i, (list, tuple)) else []


def _layers(graph, req):
    nodes = graph['nodes']
    incoming = {}
    for wire in graph['wires']:
        dest, _, port = wire['to'].partition('.')
        incoming.setdefault(dest, []).append(wire)
    stack = [graph['outputs'][label].partition('.')[0] for label in req]
    deps = {}
    while stack:
        alias = stack.pop()
        if alias in deps: continue
        node = nodes[alias]
        if node['node_id'].startswith('graph.'): return None
        d = set()
        for wire in incoming.get(alias, []):
            if wire['guard'] is not None: return None
            src = wire['source']
            if not src.startswith('$'): d.add(src.partition('.')[0])
        deps[alias] = d
        stack.extend(d)
    indeg = {a: len(d) for a, d in deps.items()}
    users = {a: [] for a in deps}
    for a, d in deps.items():
        for src in d: users[src].append(a)
    ready = sorted(a for a, k in indeg.items() if k == 0)
    out, seen = [], 0
    while ready:
        out.append(ready); seen += len(ready); nxt = []
        for a in ready:
            for u in users[a]:
                indeg[u] -= 1
                if indeg[u] == 0: nxt.append(u)
        ready = sorted(nxt)
    return out if seen == len(deps) else None


def parallel_layers(graph, requested_outputs):
    '''Return list of sorted alias layers, or None (fail closed) if guarded, nested, cyclic or invalid.'''
    try:
        return _layers(graph, requested_outputs)
    except (AttributeError, TypeError, KeyError, ValueError):
        return None


def execute_layers(layers, evaluate, workers=2):
    '''Run layers in order with a barrier between them; return measured stats only.'''
    w = max(2, min(8, int(workers)))
    peak = 0
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=w) as ex:
        for layer in layers:
            futs = [ex.submit(evaluate, a) for a in sorted(layer)]
            wait(futs, return_when=FIRST_EXCEPTION)
            err = next((f for f in futs if f.done() and not f.cancelled() and f.exception()), None)
            if err is not None:
                for f in futs:
                    f.cancel()  # cancel pending futures
                raise err.exception()
            peak = max(peak, min(w, len(futs)))
    return {'execution_ms': round((time.perf_counter() - t0) * 1000, 3), 'max_workers': peak, 'layer_count': len(layers)}
