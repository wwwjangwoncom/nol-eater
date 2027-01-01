"""Session-scoped provenance for authenticated IDE API operations."""

import hashlib
import hmac
import json
import secrets
import threading
from collections import deque
from pathlib import Path
from types import MappingProxyType
from weakref import WeakKeyDictionary


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


# Ports end in ? when optional. Full request validation belongs to the host.
# Each row specifies method, API suffix, adapter sources, effect, and input ports.
_GET = (
    ('tree', 'workspace', 'workspace_read', 'path:str?'),
    ('file', 'workspace', 'workspace_read', 'path:str line:str? column:str?'),
    ('search', 'workspace', 'workspace_read', 'q:str?'),
    ('language', 'workspace languages', 'workspace_read', 'path:str?'),
    ('lsp', 'lsp_client lsp_transport lsp_workspace lsp_html_css_provider lsp_ts_provider lsp_rust_provider lsp_web_tools rustfmt_provider', 'lsp_state_read', ''),
    ('diagnostics', 'workspace languages', 'workspace_read', 'path:str?'),
    ('terminal/poll', 'server win_job', 'terminal_state_read', 'id:str cursor:str?'),
    ('terminal/capabilities', 'server win_job', 'environment_read', ''),
    ('session-state', 'session_restore', 'private_state_read', ''),
)
_POST = (
    ('file', 'workspace', 'workspace_write', 'path:str text:str expected_sha256:str'),
    ('terminal/start', 'server win_job', 'process_start', 'command:str shell:str?'),
    ('terminal/cancel', 'server win_job', 'process_cancel', 'id:str'),
    ('project-snapshot/build', 'project_search_snapshot workspace', 'snapshot_write', 'trusted_workspace:bool'),
    ('project-snapshot/search', 'project_search_snapshot workspace', 'snapshot_read', 'query:str snapshot_id:str'),
    ('project-snapshot/refresh', 'project_search_snapshot workspace', 'snapshot_write', 'changed_paths:list snapshot_id:str'),
    ('project-snapshot/verify', 'project_search_snapshot workspace', 'workspace_read', 'hit:dict query:str snapshot_id:str'),
    ('project-snapshot/clear', 'project_search_snapshot workspace', 'snapshot_write', ''),
    ('project/search', 'project_search', 'workspace_read', 'query:str'),
    ('project/preview', 'project_search', 'project_state_write', 'query:str replacement:str'),
    ('project/apply', 'project_search', 'workspace_write', 'approved:bool plan_sha256:str'),
    ('project/undo', 'project_search', 'workspace_write', 'approved:bool plan_sha256:str'),
    ('project-tests/discover', 'project_tests', 'workspace_read', ''),
    ('project-tests/run', 'project_tests server win_job', 'process_start', 'path:str approved:bool'),
    ('project-tests/poll', 'project_tests server win_job', 'terminal_state_read', 'id:str cursor:int?'),
    ('project-tests/cancel', 'project_tests server win_job', 'process_cancel', 'id:str'),
    ('debugger/describe', 'debugger multi_dap debugger_worker server win_job', 'debugger_access', 'path:str'),
    ('debugger/launch', 'debugger multi_dap debugger_worker server win_job', 'process_start', 'path:str source_sha256:str approved:bool breakpoints:list'),
    ('debugger/poll', 'debugger multi_dap debugger_worker server win_job', 'debugger_state_write', 'session_id:str'),
    ('extensions/list', 'extensions', 'private_state_read', ''),
    ('extensions/connect', 'extensions', 'connection_write', 'extension_id:str pin:str grants:list approved:bool'),
    ('extensions/verify', 'extensions', 'external_access', 'extension_id:str pin:str'),
    ('extensions/run', 'extensions', 'external_execution', 'extension_id:str pin:str grants:list approved:bool input_text:str'),
    ('extensions/disconnect', 'extensions', 'connection_remove', 'extension_id:str pin:str approved:bool'),
    ('innovation/design', 'innovations', 'design_access', 'path:str style_paths:list'),
    ('innovation/impact', 'innovations', 'workspace_read', 'paths:list'),
) + tuple((prefix + action, 'innovations', effect, 'task_id:str approved:bool overage_disabled_confirmed:bool?' if action == 'ai-capture' else 'capture_id:str')
          for prefix in ('innovation/',) for action, effect in
          (('ai-capture', 'model_invocation'), ('ai-reuse', 'private_state_read')))
_DYNAMIC = {
    'debugger/command': ('debugger multi_dap debugger_worker server win_job', tuple((action,'debugger_control','session_id:str command:str') for action in ('continue','step_in','step_over','stop'))),
    'session-state': ('session_restore', (('save', 'private_state_write', 'expected_revision:str|null state:dict'),
                                                     ('clear', 'private_state_write', 'expected_revision:str|null'))),
    'language': ('workspace languages', (('format', 'workspace_read', 'path:str text:str'),
                                        ('definition', 'workspace_read', 'path:str text:str line:int column:int'))),
    'lsp': ('lsp_client lsp_transport lsp_workspace lsp_html_css_provider lsp_ts_provider lsp_rust_provider lsp_web_tools rustfmt_provider', (('status', 'lsp_state_read', ''), ('refresh', 'lsp_state_write', '')) +
            tuple((action, 'lsp_process_access', ports) for action, ports in (
                ('definition', 'path:str line:int column:int text:str?'), ('references', 'path:str line:int column:int text:str?'),
                ('completion', 'path:str line:int column:int text:str?'), ('diagnostics', 'path:str text:str? line:int? column:int?'), ('format_preview','path:str text:str? line:int? column:int?'),
                ('rename_preview', 'path:str line:int column:int new_name:str text:str?')))),
    'git': ('workspace', tuple((action, 'git_process_read', 'paths:list?') for action in ('status', 'diff', 'staged_diff')) +
            (('stage', 'git_write', 'paths:list'), ('unstage', 'git_write', 'paths:list'),
             ('commit', 'git_write', 'paths:list message:str'), ('switch', 'workspace_write', 'branch:str'),
             ('branch', 'git_process_read', ''), ('branch-create', 'git_write', 'branch:str'))),
}
_TYPES = {'str': str, 'int': int, 'dict': dict, 'list': list, 'bool': bool}
_STATUS = frozenset(('OK', 'PASS', 'FAIL', 'HOLD', 'ERROR', 'BLOCKED', 'conflict',
                     'running', 'completed', 'failed', 'cancelled', 'REJECT', 'described', 'paused', 'stopped', 'UNKNOWN', 'executed','saved','cleared','missing','PASS_STATIC','PASS_SCOPED'))
_Edge = tuple


class _Ticket:
    __slots__ = ('__weakref__',)


class NodeFabric:
    def __init__(self, root):
        root = Path(root).resolve(strict=True)
        names = {'server','node_fabric'} | {name for _, files, _, _ in _GET + _POST for name in files.split()}
        names.update(name for files, _ in _DYNAMIC.values() for name in files.split())
        digests = {}
        for name in sorted(names):
            candidate = root / (name + '.py')
            if candidate.is_file() and not candidate.is_symlink() and candidate.resolve().parent == root:
                digests[name] = _sha(candidate.read_bytes())
        if set(digests)!=names:
            raise ValueError('Missing trusted IDE adapter source')
        rows = [(method, route, None, files, effect, ports) for method, routes in
                (('GET', _GET), ('POST', _POST)) for route, files, effect, ports in routes]
        rows.extend(('POST', route, action, files, effect, ports) for route, (files, actions) in
                    _DYNAMIC.items() for action, effect, ports in actions)
        manifest, routes = [], {}
        for method, route, action, files, effect, ports in rows:
            path = '/api/' + route
            node_id = 'ide.'+'.'.join(filter(None, (method.lower(), route.replace('/', '.'), action)))+'.v1'
            fields = tuple(tuple(port.split(':')) for port in ports.split())
            contract = {'node_id': node_id, 'version': '1.0.0', 'method': method, 'route': path,
                        'action': 'branch' if action == 'branch-create' else action,
                        'variant': action, 'effect': effect,
                        'inputs': {key: kind for key, kind in fields}, 'input_validation':'typed primitive boundary then existing authenticated host domain contract', 'outputs': {'body': 'json', 'http_status': 'int'},
                        'sources': {name + '.py': digests[name] for name in ('server','node_fabric', *files.split())}}
            connection_ports={
                'project-snapshot/search':{'outputs':{'snapshot_hit':'snapshot_hit.v1'}},
                'project-snapshot/verify':{'inputs':{'hit':'snapshot_hit.v1'},'outputs':{'verified_source_position':'verified_source_position.v1'}},
                'file':{'inputs':{'source_position':'verified_source_position.v1'}} if method=='GET' else {},
            }.get(route,{})
            if connection_ports:contract['connection_ports']=connection_ports
            address = node_id + '@1.0.0#' + _sha(_canonical(contract))
            manifest.append(dict(contract, address=address))
            routes[method, path, action] = address, fields
            if route in ('innovation/ai-capture','innovation/ai-reuse'): routes[method,'/api/'+route.split('/')[-1],action]=(address,fields)
        self._root=root
        self._pins=MappingProxyType({row['address']:tuple(sorted(row['sources'].items())) for row in manifest})
        self._manifest = _canonical(manifest)
        self._routes = MappingProxyType(routes)
        self._session = secrets.token_hex(16)
        self._key, self._lock = secrets.token_bytes(32), threading.Lock()
        self._pending, self._edges, self._sequence = WeakKeyDictionary(), deque(maxlen=512), 0
        self._flow_tokens={};self._data_edges=deque(maxlen=512)
        self._invoked_counts={address:0 for address in self._pins}
        self._flow_plan={'id':'ide.flow.snapshot_open.v1','version':'1.0.0','nodes':[
            routes[('POST','/api/project-snapshot/search',None)][0],routes[('POST','/api/project-snapshot/verify',None)][0],routes[('GET','/api/file',None)][0]],
            'ports':[{'from':'matches.snapshot_hit','to':'hit','type':'snapshot_hit.v1'},{'from':'verified_source_position','to':'path,line,column','type':'verified_source_position.v1'}]}
        self._flow_plan['address']=_sha(_canonical(self._flow_plan))

    def _commit(self, domain, value):
        return hmac.new(self._key, domain + _canonical(value), hashlib.sha256).hexdigest()

    def begin(self, method, path, body, query, expected_address=None, connection=None):
        action = None
        payload = query if method == 'GET' else body
        if method == 'POST' and path.startswith('/api/') and path[5:] in _DYNAMIC:
            action = body.get('command' if path=='/api/debugger/command' else 'action') if type(body) is dict else None
            if type(action) is not str or action == 'branch-create':
                raise ValueError('Unknown API action')
            if path == '/api/git' and action == 'branch' and body.get('branch') is not None:
                action = 'branch-create'
        entry = self._routes.get((method, path, action))
        if entry is None:
            raise ValueError('Unknown API operation')
        address, fields = entry
        if expected_address is not None and expected_address != address:
            raise ValueError('Operation address mismatch')
        if type(payload) is not dict and not (method == 'GET' and payload is None):
            raise ValueError('Invalid API payload')
        # Primitive types are enforced here; existing host retains exact domain,
        # path, approval, resource and side-effect validation.
        obj=payload or {}
        for key, kind in fields:
            present=key in obj
            value=obj.get(key)
            if method=='GET' and isinstance(value,list):
                if len(value)!=1:raise ValueError('Ambiguous API input port')
                value=value[0]
            if kind.endswith('?') and (not present or value is None):continue
            if not present:raise ValueError('Missing required API input port')
            types=tuple(type(None) if name=='null' else _TYPES[name] for name in kind.rstrip('?').split('|'))
            if type(value) not in types:raise ValueError('Invalid API input port')
        for name,digest in self._pins[address]:
            source=self._root/name
            if source.is_symlink() or not source.is_file() or _sha(source.read_bytes())!=digest:
                raise ValueError('IDE operation source changed; restart required')
        ticket = _Ticket()
        digest = self._commit(b'input\0', [address, body, query])
        with self._lock:
            flow=None
            if connection is not None:
                flow=self._flow_tokens.get(connection)
                if flow is None:raise ValueError('Unknown or consumed connection')
                if flow['kind']=='candidate' and address==self._flow_plan['nodes'][1]:
                    binding=self._commit(b'snapshot-hit\0',[body.get('snapshot_id'),body.get('query'),body.get('hit')])
                elif flow['kind']=='verified' and address==self._flow_plan['nodes'][2]:
                    try:binding=self._commit(b'editor-position\0',[query['path'][0],int(query['line'][0]),int(query['column'][0])])
                    except (KeyError,IndexError,ValueError,TypeError):raise ValueError('Missing connected position')
                else:raise ValueError('Wrong connection destination')
                if not hmac.compare_digest(binding,flow['binding']):raise ValueError('Connected input mismatch')
                del self._flow_tokens[connection]
            self._pending[ticket] = (address, digest, flow)
        return ticket

    def finish(self, ticket, result, http_status, body=None, query=None):
        status = result.get('status') if type(result) is dict else None
        status = status if type(status) is str and status in _STATUS else ('RESPONSE' if 200 <= http_status < 300 else 'HTTP_ERROR')
        if isinstance(result,dict) and type(result.get('exit_code')) is int and result['exit_code']!=0:status='NONZERO_EXIT'
        if isinstance(result,dict) and result.get('ok') is False and status=='RESPONSE':status='REJECT'
        with self._lock:
            address,_,flow=self._pending[ticket]
        if flow and flow['kind']=='verified':
            proof=self._commit(b'live-file\0',[query['path'][0],result.get('sha256')])
            if not hmac.compare_digest(proof,flow['live']):raise ValueError('Connected source changed after verification')
        seq=self._record(ticket,http_status,status,self._commit(b'output\0',[http_status,result]))
        # Only exact live verification/read success yields a real typed data edge.
        with self._lock:
            if flow and (flow['kind']=='verified' or result.get('status')=='OK'):
                self._data_edges.append({'relation':'connected','flow_sha256':self._flow_plan['address'],'from_address':flow['source'],'from_sequence':flow['seq'],'to_address':address,'to_sequence':seq,'type':'snapshot_hit.v1' if flow['kind']=='candidate' else 'verified_source_position.v1','binding_commitment':flow['binding'],'status':'VERIFIED'})
            if address in (self._routes[('POST','/api/project-snapshot/'+x,None)][0] for x in ('build','refresh','clear')) and result.get('status')=='OK':self._flow_tokens.clear()
            if address==self._flow_plan['nodes'][0] and result.get('status')=='OK':
                self._flow_tokens.clear();handles=[]
                for hit in result.get('matches',[])[:2000]:
                    token=secrets.token_urlsafe(24);handles.append(token)
                    self._flow_tokens[token]={'kind':'candidate','binding':self._commit(b'snapshot-hit\0',[body['snapshot_id'],body['query'],hit]),'source':address,'seq':seq}
                result=dict(result,fabric_connections=handles)
            elif flow and flow['kind']=='candidate' and result.get('status')=='OK':
                hit=body['hit'];token=secrets.token_urlsafe(24)
                if len(self._flow_tokens)>=2001:self._flow_tokens.pop(next(iter(self._flow_tokens)))
                self._flow_tokens[token]={'kind':'verified','binding':self._commit(b'editor-position\0',[hit['path'],hit['line'],hit['column']]),'live':self._commit(b'live-file\0',[hit['path'],result['sha256']]),'source':address,'seq':seq}
                result=dict(result,fabric_open_connection=token)
        return result

    def fail(self, ticket, http_status):
        self._record(ticket, http_status, 'http_error', None)

    def _record(self, ticket, http_status, status, output):
        if type(http_status) is not int or not 100 <= http_status <= 599:
            raise ValueError('Invalid HTTP status')
        with self._lock:
            address, inputs, _ = self._pending.pop(ticket)
            self._sequence += 1
            self._invoked_counts[address]+=1
            self._edges.append(_Edge((self._session, 'invoked', address, self._sequence, http_status, status, inputs, output)))
            return self._sequence

    def view(self):
        keys = ('session', 'relation', 'address', 'sequence', 'http_status', 'status', 'input_commitment', 'output_commitment')
        with self._lock:
            edges, total = tuple(self._edges), self._sequence
            data_edges=tuple(self._data_edges);by_node_address=dict(self._invoked_counts)
        nodes=json.loads(self._manifest);by_address={node['address']:node for node in nodes}
        events=[dict(zip(keys,edge),node_id=by_address[edge[2]]['node_id'],effect=by_address[edge[2]]['effect']) for edge in edges]
        return {'session':self._session,'nodes':nodes,'manifest':nodes,'edges':events,'connections':list(data_edges),'flow_plans':[json.loads(_canonical(self._flow_plan))],
                'counts':{'registered':len(nodes),'invoked':total,'edges':len(edges),'retained':len(edges),'evicted':total-len(edges),'by_node_address':by_node_address},
                'scope':'session-local authenticated host invocation graph; explicit snapshot-to-verified-file read connection only; no inferred dependencies or cached test PASS'}
