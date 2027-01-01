'''NOL locked reference graph compiler (Python stdlib only).

Grammar, one statement per line, no surrounding whitespace:
    @R 1 name                               header, first statement
    in name:type                            graph input
    node alias=node.id@1.0.0#<sha256>       locked node reference
    source>alias.port                       wire
    source>alias.port?guard                 branch arm, taken when guard is true
    source>alias.port?!guard                branch arm, taken when guard is false
    emit name=alias.port                    graph output
source and guard are $input or alias.port. Blank and full-line // comments are ignored.
'''
import hashlib
import json
import re
from collections import namedtuple

SCHEMA = 'nol.ref-graph.v1'
MAX_BYTES = 262144
MAX_LINES = 4096
TYPES = frozenset(('object', 'array', 'string', 'number', 'bool', 'sha256', 'epoch_ms'))

_NAME = re.compile('[A-Za-z][A-Za-z0-9_]{0,63}')
_NODE_ID = re.compile('[a-z][a-z0-9_]*(?:[.][a-z][a-z0-9_]*)+')
_SHA = re.compile('[0-9a-f]{64}')
_NUM = '(?:0|[1-9][0-9]*)'
_PRE = '(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)'
_SEMVER = re.compile(
    _NUM + '[.]' + _NUM + '[.]' + _NUM
    + '(?:-' + _PRE + '(?:[.]' + _PRE + ')*)?'
    + '(?:[+][0-9A-Za-z-]+(?:[.][0-9A-Za-z-]+)*)?')

_Input = namedtuple('_Input', 'kind line')
_Node = namedtuple('_Node', 'node_id version sha line id_col version_col sha_col')
_Wire = namedtuple('_Wire', 'source to guard line source_col to_col guard_col')
_Output = namedtuple('_Output', 'source line col')
_Parsed = namedtuple('_Parsed', 'name line inputs nodes wires outputs')


class NolDiagnostic(ValueError):
    '''Compilation failure with a stable code and 1-based position.'''

    def __init__(self, code, message, line=1, column=1):
        super().__init__('%s at %d:%d: %s' % (code, line, column, message))
        self.code = code
        self.message = message
        self.line = line
        self.column = column


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False)


def digest(obj):
    return hashlib.sha256(canonical(obj).encode('utf-8')).hexdigest()


def _check_name(text, line, col, what):
    if not _NAME.fullmatch(text) or text in ('constructor','prototype','__proto__'):
        raise NolDiagnostic('E_NAME', 'invalid %s name %r' % (what, text), line, col)
    return text


def _check_ref(text, line, col, what, allow_input=True):
    if allow_input and text.startswith('$'):
        _check_name(text[1:], line, col + 1, 'input')
        return text
    alias, dot, port = text.partition('.')
    if not dot:
        expected = '$input or alias.port' if allow_input else 'alias.port'
        raise NolDiagnostic('E_REF', '%s must be %s, got %r' % (what, expected, text), line, col)
    _check_name(alias, line, col, 'alias')
    _check_name(port, line, col + len(alias) + 1, 'port')
    return text


def _split(text, sep, line, col, form):
    left, found, right = text.partition(sep)
    if not found:
        raise NolDiagnostic('E_SYNTAX', 'expected %s' % form, line, col)
    return left, right, col + len(left) + len(sep)


def _unique(table, name, line, col, what):
    if name in table:
        raise NolDiagnostic('E_DUPLICATE', '%s %r already declared on line %d'
                            % (what, name, table[name].line), line, col)


def _parse_header(text, line):
    parts = text.split(' ')
    if len(parts) != 3 or parts[0] != '@R':
        raise NolDiagnostic('E_HEADER', 'first statement must be: @R 1 name', line, 1)
    if parts[1] != '1':
        raise NolDiagnostic('E_HEADER', 'unsupported format version %r' % parts[1], line, 4)
    return _check_name(parts[2], line, 6, 'graph')


def _parse_node(text, line, nodes):
    form = 'node alias=node.id@version#sha256'
    alias, rest, id_col = _split(text[5:], '=', line, 6, form)
    _check_name(alias, line, 6, 'alias')
    node_id, rest, version_col = _split(rest, '@', line, id_col, form)
    version, sha, sha_col = _split(rest, '#', line, version_col, form)
    if not _NODE_ID.fullmatch(node_id):
        raise NolDiagnostic('E_NODE_ID', 'invalid node id %r' % node_id, line, id_col)
    if not _SEMVER.fullmatch(version):
        raise NolDiagnostic('E_VERSION', 'invalid semantic version %r' % version, line, version_col)
    if not _SHA.fullmatch(sha):
        raise NolDiagnostic('E_SHA', 'source sha must be 64 lowercase hex digits', line, sha_col)
    _unique(nodes, alias, line, 6, 'alias')
    nodes[alias] = _Node(node_id, version, sha, line, id_col, version_col, sha_col)


def _parse_wire(text, line):
    source, rest, to_col = _split(text, '>', line, 1, 'in, node, emit or source>target statement')
    to, question, guard = rest.partition('?')
    _check_ref(source, line, 1, 'wire source')
    _check_ref(to, line, to_col, 'wire target', False)
    guard_col = to_col + len(to) + 1
    if not question:
        return _Wire(source, to, None, line, 1, to_col, guard_col)
    if guard.startswith('!'):
        guard_col += 1
    _check_ref(guard[1:] if guard.startswith('!') else guard, line, guard_col, 'guard')
    return _Wire(source, to, guard, line, 1, to_col, guard_col)


def _parse(source):
    if not isinstance(source, str):
        raise NolDiagnostic('E_SOURCE', 'source must be a string')
    if source.endswith('\n'):
        source = source[:-1]
    try: size=len(source.encode('utf-8','strict'))
    except UnicodeError:raise NolDiagnostic('E_SOURCE','invalid UTF-8 source') from None
    if size > MAX_BYTES:
        raise NolDiagnostic('E_SIZE', 'source exceeds %d bytes' % MAX_BYTES)
    lines = source.split('\n')
    if len(lines) > MAX_LINES:
        raise NolDiagnostic('E_SIZE', 'source exceeds %d lines' % MAX_LINES, MAX_LINES + 1)
    name, header_line = None, 1
    inputs, nodes, wires, outputs = {}, {}, [], {}
    for line, text in enumerate(lines, 1):
        if text.endswith('\r'):
            text = text[:-1]
        if not text.strip(' \t') or text.startswith('//'):
            continue
        if name is None:
            name, header_line = _parse_header(text, line), line
        elif text.startswith('in '):
            field, kind, kind_col = _split(text[3:], ':', line, 4, 'in name:type')
            _check_name(field, line, 4, 'input')
            if kind not in TYPES:
                raise NolDiagnostic('E_TYPE', 'unknown type %r' % kind, line, kind_col)
            _unique(inputs, field, line, 4, 'input')
            inputs[field] = _Input(kind, line)
        elif text.startswith('node '):
            _parse_node(text, line, nodes)
        elif text.startswith('emit '):
            field, ref, ref_col = _split(text[5:], '=', line, 6, 'emit name=alias.port')
            _check_name(field, line, 6, 'output')
            _check_ref(ref, line, ref_col, 'emit source', False)
            _unique(outputs, field, line, 6, 'output')
            outputs[field] = _Output(ref, line, ref_col)
        else:
            wires.append(_parse_wire(text, line))
    if name is None:
        raise NolDiagnostic('E_HEADER', 'missing header: @R 1 name')
    return _Parsed(name, header_line, inputs, nodes, wires, outputs)


def _body(parsed):
    wires = sorted(parsed.wires, key=lambda w: (w.to, w.guard or '', w.source))
    return {
        'schema': SCHEMA,
        'name': parsed.name,
        'inputs': {k: v.kind for k, v in sorted(parsed.inputs.items())},
        'nodes': {k: {'node_id': v.node_id, 'version': v.version, 'source_sha256': v.sha}
                  for k, v in sorted(parsed.nodes.items())},
        'wires': [{'source': w.source, 'to': w.to, 'guard': w.guard} for w in wires],
        'outputs': {k: v.source for k, v in sorted(parsed.outputs.items())},
    }


def _resolve_node(node, catalog):
    '''Check a node lock against the catalog and return its port tables.'''
    entry = catalog.get(node.node_id)
    if entry is None:
        raise NolDiagnostic('E_UNKNOWN_NODE', 'node %r is not in catalog' % node.node_id,
                            node.line, node.id_col)
    if not isinstance(entry,dict) or entry.get('effect')!='pure_det':
        raise NolDiagnostic('E_EFFECT','reference graph permits only vetted pure_det nodes',node.line,node.id_col)
    ports = {}
    for side in ('inputs', 'outputs'):
        table = entry.get(side) if isinstance(entry, dict) else None
        if not isinstance(table, dict) or not all(
                isinstance(k, str) and _NAME.fullmatch(k) and isinstance(v, str) and v in TYPES
                for k, v in table.items()):
            raise NolDiagnostic('E_CATALOG', 'catalog entry %r has invalid %s'
                                % (node.node_id, side), node.line, node.id_col)
        ports[side] = table
    if entry.get('version') != node.version:
        raise NolDiagnostic('E_VERSION', 'version lock %s does not match catalog %r'
                            % (node.version, entry.get('version')), node.line, node.version_col)
    if entry.get('source_sha256') != node.sha:
        raise NolDiagnostic('E_SHA', 'source sha lock does not match catalog',
                            node.line, node.sha_col)
    return ports


def _ref_type(ref, side, parsed, ports, line, col):
    if ref.startswith('$'):
        if ref[1:] not in parsed.inputs:
            raise NolDiagnostic('E_UNKNOWN_INPUT', 'unknown input %r' % ref, line, col)
        return parsed.inputs[ref[1:]].kind
    alias, _, port = ref.partition('.')
    if alias not in ports:
        raise NolDiagnostic('E_UNKNOWN_ALIAS', 'unknown alias %r' % alias, line, col)
    if port not in ports[alias][side]:
        raise NolDiagnostic('E_UNKNOWN_PORT', '%r has no port %r in %s' % (alias, port, side),
                            line, col + len(alias) + 1)
    return ports[alias][side][port]


def _check_wires(parsed, ports):
    '''Validate every wire, demanded or not, and return wires grouped by target.'''
    by_target = {}
    for w in parsed.wires:
        have = _ref_type(w.source, 'outputs', parsed, ports, w.line, w.source_col)
        want = _ref_type(w.to, 'inputs', parsed, ports, w.line, w.to_col)
        if have != want:
            raise NolDiagnostic('E_TYPE_MISMATCH', '%s is %s but %s needs %s'
                                % (w.source, have, w.to, want), w.line, w.source_col)
        if w.guard is not None:
            kind = _ref_type(w.guard.lstrip('!'), 'outputs', parsed, ports, w.line, w.guard_col)
            if kind != 'bool':
                raise NolDiagnostic('E_GUARD_TYPE', 'guard must be bool, got %s' % kind,
                                    w.line, w.guard_col)
        arms = by_target.setdefault(w.to, [])
        if arms:
            first = arms[0].guard
            paired = (len(arms) == 1 and first is not None and w.guard is not None
                      and (first == '!' + w.guard or w.guard == '!' + first))
            if not paired:
                raise NolDiagnostic('E_DUPLICATE_TARGET', '%s already wired on line %d without a '
                                    'complementary guard' % (w.to, arms[0].line), w.line, w.to_col)
        arms.append(w)
    for arms in by_target.values():
        if len(arms) == 1 and arms[0].guard is not None:
            raise NolDiagnostic('E_INCOMPLETE_BRANCH', '%s lacks the complementary guarded wire'
                                % arms[0].to, arms[0].line, arms[0].guard_col)
    return by_target


def _dependencies(wire):
    '''Yield (alias, column) for each node the wire reads, guard included.'''
    if not wire.source.startswith('$'):
        yield wire.source.partition('.')[0], wire.source_col
    guard = (wire.guard or '$').lstrip('!')
    if not guard.startswith('$'):
        yield guard.partition('.')[0], wire.guard_col


def _check_acyclic(parsed):
    edges = {alias: [] for alias in parsed.nodes}
    for w in parsed.wires:
        for alias, col in _dependencies(w):
            edges[alias].append((w.to.partition('.')[0], w.line, col))
    state = {}
    for root in sorted(edges):
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(edges[root]))]
        while stack:
            alias, pending = stack[-1]
            step = next(pending, None)
            if step is None:
                state[alias] = 2
                stack.pop()
                continue
            target, line, col = step
            if state.get(target) == 1:
                raise NolDiagnostic('E_CYCLE', 'dependency %s -> %s closes a cycle'
                                    % (alias, target), line, col)
            if target not in state:
                state[target] = 1
                stack.append((target, iter(edges[target])))


def _check_demand(parsed, ports, by_target):
    '''Require all inputs of nodes reachable backwards from emitted outputs.'''
    pending = [out.source.partition('.')[0] for out in parsed.outputs.values()]
    seen = set()
    while pending:
        alias = pending.pop()
        if alias in seen:
            continue
        seen.add(alias)
        for port in sorted(ports[alias]['inputs']):
            arms = by_target.get(alias + '.' + port)
            if not arms:
                raise NolDiagnostic('E_MISSING_INPUT', 'demanded input %s.%s is not wired'
                                    % (alias, port), parsed.nodes[alias].line, 6)
            for w in arms:
                pending.extend(dep for dep, _ in _dependencies(w))


def compile_source(source, catalog):
    '''Compile source against a catalog into a canonical, hashed reference graph.'''
    parsed = _parse(source)
    if not isinstance(catalog, dict):
        raise NolDiagnostic('E_CATALOG', 'catalog must be a dict')
    ports = {alias: _resolve_node(node, catalog) for alias, node in parsed.nodes.items()}
    by_target = _check_wires(parsed, ports)
    for out in parsed.outputs.values():
        _ref_type(out.source, 'outputs', parsed, ports, out.line, out.col)
    if not parsed.outputs:
        raise NolDiagnostic('E_NO_OUTPUT', 'graph emits no outputs', parsed.line, 1)
    _check_acyclic(parsed)
    _check_demand(parsed, ports, by_target)
    graph = _body(parsed)
    graph['contract_sha256']=digest({k:catalog[k] for k in sorted({n.node_id for n in parsed.nodes.values()})})
    graph['graph_sha256'] = digest(graph)
    return graph


def format_graph(graph):
    '''Render a compiled graph as canonical source, rejecting altered graphs.'''
    try:
        body = {k: v for k, v in graph.items() if k != 'graph_sha256'}
        if graph['graph_sha256'] != digest(body):
            raise NolDiagnostic('E_GRAPH', 'graph_sha256 does not match graph body')
        lines = ['@R 1 ' + body['name']]
        lines += ['in %s:%s' % item for item in sorted(body['inputs'].items())]
        lines += ['node %s=%s@%s#%s' % (k, v['node_id'], v['version'], v['source_sha256'])
                  for k, v in sorted(body['nodes'].items())]
        lines += [w['source'] + '>' + w['to'] + ('' if w['guard'] is None else '?' + w['guard'])
                  for w in body['wires']]
        lines += ['emit %s=%s' % item for item in sorted(body['outputs'].items())]
        text = '\n'.join(lines) + '\n'
        if canonical(_body(_parse(text))) != canonical({k:v for k,v in body.items() if k!='contract_sha256'}):
            raise NolDiagnostic('E_GRAPH', 'graph is not in canonical form')
    except NolDiagnostic:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise NolDiagnostic('E_GRAPH', 'malformed graph: %s' % exc) from exc
    return text
