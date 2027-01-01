'''NOL locked reference graph compiler (Python stdlib only).

Grammar, one statement per line, no surrounding whitespace:
    @R 1 name                               header, first statement
    in name:type                            graph input
    node alias=node.id@1.0.0#<sha256>       locked node reference
    node prefix[START:COUNT]=id@ver#sha    same pin, unique numeric aliases
    source>prefix[START:COUNT].port        broadcast to repeated aliases
    src[START:COUNT].port>dst[START:COUNT].port  equal-count position-wise zip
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


MAX_RANGE_COUNT = 4096
MAX_RANGE_START = 2147483647
_RANGE_SPEC = re.compile(r'([A-Za-z][A-Za-z0-9_]{0,63})\[(0|[1-9][0-9]{0,9}):(0|[1-9][0-9]{0,3})\]')
_NUM_ALIAS = re.compile(r'([A-Za-z][A-Za-z0-9_]*?)(0|[1-9][0-9]*)')

def _parse_range_spec(text, line, col):
    m = _RANGE_SPEC.fullmatch(text)
    if not m:
        raise NolDiagnostic('E_RANGE', 'invalid range spec %r; expected prefix[START:COUNT]' % text, line, col)
    prefix, start_s, count_s = m.groups()
    start, count = int(start_s), int(count_s)
    _validate_range(prefix,start,count,line,col)
    return prefix, start, count


def _validate_range(prefix,start,count,line=1,col=1):
    if type(prefix) is not str or type(start) is not int or type(count) is not int:
        raise NolDiagnostic('E_RANGE','range fields must be string/integer/integer',line,col)
    _check_name(prefix,line,col,'alias')
    if count <= 0 or count > MAX_RANGE_COUNT or start < 0 or start+count-1 > MAX_RANGE_START:
        raise NolDiagnostic('E_RANGE','numeric range exceeds bound',line,col)
    _check_name(prefix+str(start+count-1),line,col,'alias')


def range_aliases(prefix,start,count):
    """Typed graph family access; same bounded identity contract as legacy ranges."""
    _validate_range(prefix,start,count)
    return tuple(prefix+str(i) for i in range(start,start+count))

def _charge_range(text, count, budget, line):
    # Alias substitution has at most two decimal suffixes (10 digits each).
    # This deliberately conservative bound applies before allocating expansions.
    size = len(text.encode("utf8")) + 1
    budget[0] += count * (size + 20) - size
    if budget[0] > MAX_BYTES:
        raise NolDiagnostic("E_SIZE", "expanded source exceeds %d bytes" % MAX_BYTES, line, 1)


def _expand_node_range(text, line, nodes, wires, fixed, budget):
    form = 'node prefix[START:COUNT]=node.id@version#sha256'
    spec, rest, _ = _split(text[5:], '=', line, 6, form)
    prefix, start, count = _parse_range_spec(spec, line, 6)
    if fixed + len(nodes) + len(wires) + count > MAX_LINES:
        raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
    _charge_range(text, count, budget, line)
    # Parse immutable pin exactly once. Preserve the source columns and each
    # generated alias independently, never concatenate or duplicate internals.
    probe = {}
    shift = len(spec) - 1
    try:
        _parse_node('node a=' + rest, line, probe)
    except NolDiagnostic as exc:
        raise NolDiagnostic(exc.code, exc.message, line, exc.column + shift) from None
    ref = probe['a']
    ref = ref._replace(id_col=ref.id_col+shift, version_col=ref.version_col+shift, sha_col=ref.sha_col+shift)
    for i in range(count):
        alias = '%s%d' % (prefix, start + i)
        _unique(nodes, alias, line, 6, 'alias')
        nodes[alias] = ref

def _expand_wire_range(text, line, nodes, wires, fixed, budget):
    source, rest, to_col = _split(text, '>', line, 1, 'in, node, emit or source>target statement')
    to, question, guard = rest.partition('?')
    guard_col = to_col + len(to) + 1
    if '[' in guard:
        raise NolDiagnostic('E_RANGE', 'range syntax is not allowed in guard', line, guard_col)
    if '[' not in to:
        if '[' in source:
            raise NolDiagnostic('E_RANGE', 'range source requires a range target', line, 1)
        if fixed + len(nodes) + len(wires) + 1 > MAX_LINES:
            raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
        wires.append(_parse_wire(text, line))
        return
    to_alias, dot, to_port = to.partition('.')
    if not dot:
        raise NolDiagnostic('E_REF', 'wire target must be alias.port, got %r' % to, line, to_col)
    to_prefix, to_start, to_count = _parse_range_spec(to_alias, line, to_col)
    if fixed + len(nodes) + len(wires) + to_count > MAX_LINES:
        raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
    _charge_range(text, to_count, budget, line)
    suffix = ('?' + guard) if question else ''
    if '[' in source:
        if source.startswith('$'):
            raise NolDiagnostic('E_RANGE', 'range syntax is not allowed on input %r' % source, line, 1)
        src_alias, sdot, src_port = source.partition('.')
        if not sdot:
            raise NolDiagnostic('E_REF', 'wire source must be $input or alias.port, got %r' % source, line, 1)
        src_prefix, src_start, src_count = _parse_range_spec(src_alias, line, 1)
        if src_count != to_count:
            raise NolDiagnostic('E_RANGE', 'range source count %d does not match target count %d' % (src_count, to_count), line, 1)
        for i in range(to_count):
            wires.append(_parse_wire('%s%d.%s>%s%d.%s%s' % (src_prefix, src_start + i, src_port, to_prefix, to_start + i, to_port, suffix), line))
    else:
        for i in range(to_count):
            wires.append(_parse_wire('%s>%s%d.%s%s' % (source, to_prefix, to_start + i, to_port, suffix), line))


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
    budget = [size]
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
            if len(inputs) + len(outputs) + len(nodes) + len(wires) + 2 > MAX_LINES: raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
            field, kind, kind_col = _split(text[3:], ':', line, 4, 'in name:type')
            _check_name(field, line, 4, 'input')
            if kind not in TYPES:
                raise NolDiagnostic('E_TYPE', 'unknown type %r' % kind, line, kind_col)
            _unique(inputs, field, line, 4, 'input')
            inputs[field] = _Input(kind, line)
        elif text.startswith('node '):
            fixed = len(inputs) + len(outputs) + 1
            if '[' in text.partition('=')[0]:
                _expand_node_range(text, line, nodes, wires, fixed, budget)
            else:
                if fixed + len(nodes) + len(wires) + 1 > MAX_LINES:
                    raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
                _parse_node(text, line, nodes)
        elif text.startswith('emit '):
            if len(inputs) + len(outputs) + len(nodes) + len(wires) + 2 > MAX_LINES: raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, line, 1)
            field, ref, ref_col = _split(text[5:], '=', line, 6, 'emit name=alias.port')
            _check_name(field, line, 6, 'output')
            _check_ref(ref, line, ref_col, 'emit source', False)
            _unique(outputs, field, line, 6, 'output')
            outputs[field] = _Output(ref, line, ref_col)
        else:
            _expand_wire_range(text, line, nodes, wires, len(inputs) + len(outputs) + 1, budget)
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


_BODY_KEYS = frozenset(('schema', 'name', 'inputs', 'nodes', 'wires', 'outputs'))
_GRAPH_KEYS = _BODY_KEYS | frozenset(('contract_sha256', 'graph_sha256'))
_NODE_KEYS = frozenset(('node_id', 'version', 'source_sha256'))
_WIRE_KEYS = frozenset(('source', 'to', 'guard'))


def _check_keys(obj, expected, what, line=1):
    if type(obj) is not dict or frozenset(obj.keys()) != expected:
        raise NolDiagnostic('E_GRAPH', '%s must be a dict with exact keys %s'
                            % (what, sorted(expected)), line, 1)


def _check_str(value, what, line=1, col=1, max_len=None):
    if type(value) is not str:
        raise NolDiagnostic('E_GRAPH', '%s must be a string' % what, line, col)
    if max_len is not None and len(value) > max_len:
        raise NolDiagnostic('E_SIZE' if max_len == MAX_BYTES else 'E_REF',
                            '%s exceeds %d chars' % (what, max_len), line, col)
    return value


def _charge_bytes(total, count, line):
    total += count
    if total > MAX_BYTES:
        raise NolDiagnostic('E_SIZE', 'expanded source exceeds %d bytes' % MAX_BYTES, line, 1)
    return total


def _compile_parsed(parsed, catalog):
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
    graph['contract_sha256'] = digest(
        {k: catalog[k] for k in sorted({n.node_id for n in parsed.nodes.values()})})
    graph['graph_sha256'] = digest(graph)
    return graph


def compile_source(source, catalog):
    '''Compile source against a catalog into a canonical, hashed reference graph.'''
    return _compile_parsed(_parse(source), catalog)


def _parse_graph_ir_body(body):
    _check_keys(body, _BODY_KEYS, 'graph body')
    if type(body['schema']) is not str or body['schema'] != SCHEMA:
        raise NolDiagnostic('E_GRAPH', 'unsupported schema %r' % (body['schema'],), 1, 1)
    name_raw = _check_str(body['name'], 'graph name', 1, 6, 64)
    name = _check_name(name_raw, 1, 6, 'graph')

    raw_inputs = body['inputs']
    raw_nodes = body['nodes']
    raw_wires = body['wires']
    raw_outputs = body['outputs']
    if type(raw_inputs) is not dict:
        raise NolDiagnostic('E_GRAPH', 'inputs must be a dict', 1, 1)
    if type(raw_nodes) is not dict:
        raise NolDiagnostic('E_GRAPH', 'nodes must be a dict', 1, 1)
    if type(raw_wires) is not list:
        raise NolDiagnostic('E_GRAPH', 'wires must be a list', 1, 1)
    if type(raw_outputs) is not dict:
        raise NolDiagnostic('E_GRAPH', 'outputs must be a dict', 1, 1)

    total_lines = 1 + len(raw_inputs) + len(raw_nodes) + len(raw_wires) + len(raw_outputs)
    if total_lines > MAX_LINES:
        raise NolDiagnostic('E_SIZE', 'expanded graph exceeds %d lines' % MAX_LINES, MAX_LINES + 1, 1)

    # Canonical expanded source bytes without constructing text (trailing '\n' excluded like _parse).
    size = _charge_bytes(0, 5 + len(name), 1)  # '@R 1 ' + name
    line = 1

    inputs = {}
    for field, kind in raw_inputs.items():
        line += 1
        _check_str(field, 'input name', line, 4, 64)
        _check_name(field, line, 4, 'input')
        _check_str(kind, 'input type', line, 5 + len(field), 16)
        if kind not in TYPES:
            raise NolDiagnostic('E_TYPE', 'unknown type %r' % kind, line, 5 + len(field))
        size = _charge_bytes(size, 5 + len(field) + len(kind), line)  # '\nin ' + field + ':' + kind
        inputs[field] = _Input(kind, line)

    nodes = {}
    for alias, spec in raw_nodes.items():
        line += 1
        _check_str(alias, 'alias', line, 6, 64)
        _check_name(alias, line, 6, 'alias')
        _check_keys(spec, _NODE_KEYS, 'node %r' % alias, line)
        id_col = 6 + len(alias) + 1
        node_id = _check_str(spec['node_id'], 'node_id', line, id_col, MAX_BYTES)
        version_col = id_col + len(node_id) + 1
        version = _check_str(spec['version'], 'version', line, version_col, MAX_BYTES)
        sha_col = version_col + len(version) + 1
        sha = _check_str(spec['source_sha256'], 'source_sha256', line, sha_col, 64)
        # Charge before regexes to reject oversized node_id/version early.
        size = _charge_bytes(size, 73 + len(alias) + len(node_id) + len(version), line)
        if not _NODE_ID.fullmatch(node_id):
            raise NolDiagnostic('E_NODE_ID', 'invalid node id %r' % node_id, line, id_col)
        if not _SEMVER.fullmatch(version):
            raise NolDiagnostic('E_VERSION', 'invalid semantic version %r' % version, line, version_col)
        if len(sha) != 64 or not _SHA.fullmatch(sha):
            raise NolDiagnostic('E_SHA', 'source sha must be 64 lowercase hex digits', line, sha_col)
        nodes[alias] = _Node(node_id, version, sha, line, id_col, version_col, sha_col)

    wires = []
    for w in raw_wires:
        line += 1
        _check_keys(w, _WIRE_KEYS, 'wire', line)
        source = _check_str(w['source'], 'wire source', line, 1, 129)
        to_col = 1 + len(source) + 1
        to = _check_str(w['to'], 'wire target', line, to_col, 129)
        guard_raw = w['guard']
        if guard_raw is not None:
            _check_str(guard_raw, 'guard', line, to_col + len(to) + 1, 130)
        _check_ref(source, line, 1, 'wire source')
        _check_ref(to, line, to_col, 'wire target', False)
        guard_col = to_col + len(to) + 1
        if guard_raw is not None:
            g_col = guard_col + 1 if guard_raw.startswith('!') else guard_col
            _check_ref(guard_raw[1:] if guard_raw.startswith('!') else guard_raw, line, g_col, 'guard')
            guard_bytes = 1 + len(guard_raw)
        else:
            guard_bytes = 0
        size = _charge_bytes(size, 2 + len(source) + len(to) + guard_bytes, line)
        wires.append(_Wire(source, to, guard_raw, line, 1, to_col, guard_col))

    outputs = {}
    for field, ref in raw_outputs.items():
        line += 1
        _check_str(field, 'output name', line, 6, 64)
        _check_name(field, line, 6, 'output')
        ref_col = 6 + len(field) + 1
        _check_str(ref, 'emit source', line, ref_col, 129)
        _check_ref(ref, line, ref_col, 'emit source', False)
        size = _charge_bytes(size, 7 + len(field) + len(ref), line)  # '\nemit ' + field + '=' + ref
        outputs[field] = _Output(ref, line, ref_col)

    return _Parsed(name, 1, inputs, nodes, wires, outputs)


def compile_graph_ir(body, catalog):
    '''Compile a canonical GraphIR body directly without source formatting or parsing.'''
    return _compile_parsed(_parse_graph_ir_body(body), catalog)


def validate_graph_ir(graph, catalog):
    '''Validate a hashed GraphIR against catalog, hashes, and canonical ordering.'''
    _check_keys(graph, _GRAPH_KEYS, 'graph')
    graph_sha = _check_str(graph['graph_sha256'], 'graph_sha256', 1, 1, 64)
    contract_sha = _check_str(graph['contract_sha256'], 'contract_sha256', 1, 1, 64)
    if len(graph_sha) != 64 or not _SHA.fullmatch(graph_sha):
        raise NolDiagnostic('E_GRAPH', 'graph_sha256 must be 64 lowercase hex digits')
    if len(contract_sha) != 64 or not _SHA.fullmatch(contract_sha):
        raise NolDiagnostic('E_GRAPH', 'contract_sha256 must be 64 lowercase hex digits')
    body_with_contract = {k: v for k, v in graph.items() if k != 'graph_sha256'}
    body = {k: v for k, v in body_with_contract.items() if k != 'contract_sha256'}
    compiled = compile_graph_ir(body, catalog)
    if graph_sha != compiled['graph_sha256']:
        raise NolDiagnostic('E_GRAPH', 'graph_sha256 does not match graph body')
    if contract_sha != compiled['contract_sha256']:
        raise NolDiagnostic('E_GRAPH', 'contract_sha256 does not match catalog contract')
    if canonical(compiled) != canonical(graph):
        raise NolDiagnostic('E_GRAPH', 'graph is not in canonical form')
    return compiled


def _render_graph_source(body):
    lines = ['@R 1 ' + body['name']]
    lines += ['in %s:%s' % item for item in sorted(body['inputs'].items())]
    lines += ['node %s=%s@%s#%s' % (k, v['node_id'], v['version'], v['source_sha256'])
              for k, v in sorted(body['nodes'].items())]
    lines += [w['source'] + '>' + w['to'] + ('' if w['guard'] is None else '?' + w['guard'])
              for w in body['wires']]
    lines += ['emit %s=%s' % item for item in sorted(body['outputs'].items())]
    text = '\n'.join(lines) + '\n'
    return text


def export_graph_source(graph,catalog):
    """Explicit legacy source view of a verified graph, never parses text."""
    return _render_graph_source(validate_graph_ir(graph,catalog))


def format_graph(graph):
    '''Render a compiled graph as canonical source, rejecting altered graphs.'''
    try:
        body = {k: v for k, v in graph.items() if k != 'graph_sha256'}
        if graph['graph_sha256'] != digest(body):
            raise NolDiagnostic('E_GRAPH', 'graph_sha256 does not match graph body')
        text = _render_graph_source(body)
        if canonical(_body(_parse(text))) != canonical({k:v for k,v in body.items() if k!='contract_sha256'}):
            raise NolDiagnostic('E_GRAPH', 'graph is not in canonical form')
    except NolDiagnostic:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise NolDiagnostic('E_GRAPH', 'malformed graph: %s' % exc) from exc
    return text


def format_pattern_graph(graph):
    '''Render a compiled graph using compact range syntax when exact, else canonical.'''
    try:
        body = {k: v for k, v in graph.items() if k != 'graph_sha256'}
        if graph['graph_sha256'] != digest(body):
            raise NolDiagnostic('E_GRAPH', 'graph_sha256 does not match graph body')
        expected = canonical({k: v for k, v in body.items() if k != 'contract_sha256'})
        lines = ['@R 1 ' + body['name']]
        lines += ['in %s:%s' % item for item in sorted(body['inputs'].items())]
        node_groups = {}
        solo_nodes = []
        for alias, info in sorted(body['nodes'].items()):
            m = _NUM_ALIAS.fullmatch(alias)
            if m:
                key = (m.group(1), info['node_id'], info['version'], info['source_sha256'])
                node_groups.setdefault(key, []).append((int(m.group(2)), alias))
            else:
                solo_nodes.append((alias, info))
        node_lines = ['node %s=%s@%s#%s' % (a, i['node_id'], i['version'], i['source_sha256']) for a, i in solo_nodes]
        for (prefix, node_id, version, sha), items in sorted(node_groups.items()):
            items.sort()
            i = 0
            while i < len(items):
                j = i + 1
                while j < len(items) and items[j][0] == items[j - 1][0] + 1:
                    j += 1
                count = j - i
                if count >= 2 and count <= MAX_RANGE_COUNT and items[j-1][0] <= MAX_RANGE_START:
                    node_lines.append('node %s[%d:%d]=%s@%s#%s' % (prefix, items[i][0], count, node_id, version, sha))
                else:
                    for _, a in items[i:j]:
                        node_lines.append('node %s=%s@%s#%s' % (a, node_id, version, sha))
                i = j
        lines += sorted(node_lines)
        bcast_groups = {}
        raw_wires = []
        for w in body['wires']:
            if w['guard'] is None:
                to_alias, dot, to_port = w['to'].partition('.')
                m = _NUM_ALIAS.fullmatch(to_alias) if dot else None
                if m:
                    bcast_groups.setdefault((w['source'], m.group(1), to_port), []).append((int(m.group(2)), w))
                    continue
            raw_wires.append(w['source'] + '>' + w['to'] + ('' if w['guard'] is None else '?' + w['guard']))
        for (src, prefix, port), items in sorted(bcast_groups.items()):
            items.sort(key=lambda pair: pair[0])
            i = 0
            while i < len(items):
                j = i + 1
                while j < len(items) and items[j][0] == items[j - 1][0] + 1:
                    j += 1
                count = j - i
                if count >= 2 and count <= MAX_RANGE_COUNT and items[j-1][0] <= MAX_RANGE_START:
                    raw_wires.append('%s>%s[%d:%d].%s' % (src, prefix, items[i][0], count, port))
                else:
                    for _, w in items[i:j]:
                        raw_wires.append(w['source'] + '>' + w['to'])
                i = j
        lines += sorted(raw_wires)
        lines += ['emit %s=%s' % item for item in sorted(body['outputs'].items())]
        text = '\n'.join(lines) + '\n'
        try:
            if canonical(_body(_parse(text))) == expected:
                return text
        except NolDiagnostic:
            pass  # A legal ordinary graph can have a non-compressible alias or expansion budget.
    except NolDiagnostic:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise NolDiagnostic('E_GRAPH', 'malformed graph: %s' % exc) from exc
    return format_graph(graph)
