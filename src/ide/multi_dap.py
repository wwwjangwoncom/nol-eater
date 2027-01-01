"""DAP client and manager for the pinned Node bridge and CodeLLDB adapters.

Single role: drive a *verified* adapter over real DAP and expose the same browser-facing shape as DebuggerService.
Nothing is executed by ``describe``.  Adapter output is never relayed; only same-source stack lines and
safe scalar locals are surfaced.  Containment reuses the Windows Job / POSIX process group logic of DebuggerService.
"""
import hashlib, json, math, os, queue, re, secrets, signal, socket, subprocess, threading, time
from collections import deque
from pathlib import Path
from types import SimpleNamespace

if __package__:
    from .workspace import Workspace
    from .debugger import DebuggerService, LIMIT, TIMEOUT, PRIVATE, SENSITIVE, safe_name
    if os.name == 'nt':from .win_job import Job
else:
    from workspace import Workspace
    from debugger import DebuggerService, LIMIT, TIMEOUT, PRIVATE, SENSITIVE, safe_name
    if os.name == 'nt':from win_job import Job

MAX_MESSAGE = 128 * 1024
MAX_HEADER_LINE = 128
MAX_HEADER_BYTES = 512
EVENT_CAP = 64
MESSAGE_CAP = 20000
REQUEST_TIMEOUT = 15
DEFAULT_NODE_EXE = r'C:\Program Files\nodejs\node.exe'
DEFAULT_NODE_SHA256 = '1a86b01b32f129527aaf4226c334a8f75a0d318fd021c9f05112f3b8bac08c25'
BRIDGE = Path(__file__).resolve().with_name('node_dap_bridge.mjs')
BRIDGE_SHA256 = 'dff43835a0752867f3cc196a7b669c0284fa7cea3b29d6d5c62dd5481b518731'
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
WARNING = ('UNSANDBOXED execution under your user account with full filesystem and network permissions. '
           'Process containment is not a sandbox. Only the saved source bytes and the verified adapter/program binaries are pinned; '
           'imports, other files and unsaved editor changes are not. Debug events are not security proof. Locals may be sensitive; strings are redacted.')

ALLOWED_COMMANDS = frozenset({'initialize', 'launch', 'setBreakpoints', 'configurationDone', 'threads', 'stackTrace',
                              'scopes', 'variables', 'continue', 'next', 'stepIn', 'disconnect', 'terminate'})
QUEUED_EVENTS = frozenset({'initialized', 'stopped', 'terminated', 'exited', 'breakpoint'})
STEP = {'continue': 'continue', 'step_in': 'stepIn', 'step_over': 'next'}


class DapError(Exception):
    """Message is always a short internal reason code, never adapter-supplied text."""


def _strict_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:raise DapError('duplicate_json_key')
        out[k] = v
    return out


def _no_constant(_):
    raise DapError('json_constant')


def _isint(v):
    return type(v) is int


class _Pending:
    def __init__(self, command):
        self.command, self.event, self.response = command, threading.Event(), None


class DapClient:
    """Bounded Content-Length framed DAP client; strict JSON; seq/request_seq correlation; adapter requests rejected."""

    def __init__(self, rfile, wfile, max_message=MAX_MESSAGE, event_cap=EVENT_CAP, on_fail=None):
        self.r, self.w, self.max_message, self.event_cap, self.on_fail = rfile, wfile, max_message, event_cap, on_fail
        self.seq, self.pending, self.events, self.error = 0, {}, deque(), None
        self.cond, self.wlock, self.count = threading.Condition(), threading.Lock(), 0
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self.thread.start();return self

    # ---- failure -------------------------------------------------------
    def fail(self, reason):
        with self.cond:
            first = self.error is None
            if first:self.error = reason
            self.cond.notify_all()
            waiting = list(self.pending.values())
        for p in waiting:p.event.set()
        if first and self.on_fail:
            try:self.on_fail(reason)
            except Exception:pass

    # ---- framing -------------------------------------------------------
    def _frame(self, obj):
        body = json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii')
        if len(body) > self.max_message:raise DapError('outgoing_oversize')
        with self.wlock:
            self.w.write(b'Content-Length: %d\r\n\r\n' % len(body) + body);self.w.flush()

    def _read_message(self):
        length, seen, total = None, set(), 0
        while True:
            line = self.r.readline(MAX_HEADER_LINE + 1)
            if not line:raise DapError('eof')
            if len(line) > MAX_HEADER_LINE or not line.endswith(b'\r\n'):raise DapError('bad_header')
            total += len(line)
            if total > MAX_HEADER_BYTES:raise DapError('bad_header')
            if line == b'\r\n':break
            name, sep, value = line[:-2].partition(b':')
            name = name.lower()
            if not sep or name in seen:raise DapError('bad_header')
            seen.add(name)
            value = value.strip()
            if name == b'content-length':
                if not re.fullmatch(rb'[0-9]{1,7}', value):raise DapError('bad_content_length')
                length = int(value)
            elif name == b'content-type':
                if not re.fullmatch(rb'[ -~]{1,64}', value):raise DapError('bad_header')
            else:raise DapError('bad_header')
        if length is None or length < 2:raise DapError('bad_content_length')
        if length > self.max_message:raise DapError('oversize')
        body = self.r.read(length)
        if body is None or len(body) != length:raise DapError('eof')
        try:
            msg = json.loads(body.decode('utf-8', 'strict'), object_pairs_hook=_strict_pairs, parse_constant=_no_constant)
        except DapError:raise
        except (ValueError, RecursionError):raise DapError('bad_json')
        if type(msg) is not dict or not _isint(msg.get('seq')) or msg['seq'] < 1 or type(msg.get('type')) is not str:raise DapError('bad_message')
        return msg

    def _loop(self):
        try:
            while True:
                msg = self._read_message()
                self.count += 1
                if self.count > MESSAGE_CAP:raise DapError('message_cap')
                self._dispatch(msg)
        except DapError as e:self.fail(str(e))
        except Exception:self.fail('read_failure')

    def _dispatch(self, msg):
        kind = msg['type']
        if kind == 'response':
            rs = msg.get('request_seq')
            with self.cond:
                p = self.pending.get(rs) if _isint(rs) else None
                if p is None:raise DapError('uncorrelated_response')
                if msg.get('command') != p.command or type(msg.get('success')) is not bool:raise DapError('response_mismatch')
                body = msg.get('body')
                if body is not None and type(body) is not dict:raise DapError('bad_body')
                p.response = {'success': msg['success'], 'body': body or {}}
                del self.pending[rs]
                p.event.set()
        elif kind == 'event':
            name, body = msg.get('event'), msg.get('body')
            if type(name) is not str or (body is not None and type(body) is not dict):raise DapError('bad_event')
            if name not in QUEUED_EVENTS:return  # output/module/etc. are dropped, never exposed
            with self.cond:
                if len(self.events) >= self.event_cap:raise DapError('event_cap')
                self.events.append({'event': name, 'body': body or {}});self.cond.notify_all()
        elif kind == 'request':
            cmd = msg.get('command')
            try:
                self._frame({'seq': self._next_seq(), 'type': 'response', 'request_seq': msg['seq'], 'success': False,
                             'command': cmd if type(cmd) is str and len(cmd) < 64 else 'unknown', 'message': 'unsupported'})
            except Exception:pass
            raise DapError('adapter_request_rejected')
        else:raise DapError('bad_message_type')

    # ---- requests ------------------------------------------------------
    def _next_seq(self):
        with self.cond:
            self.seq += 1;return self.seq

    def request_async(self, command, arguments=None):
        if command not in ALLOWED_COMMANDS:raise DapError('forbidden_command')
        if self.error:raise DapError(self.error)
        p = _Pending(command)
        with self.cond:
            self.seq += 1;seq = self.seq;self.pending[seq] = p
        msg = {'seq': seq, 'type': 'request', 'command': command}
        if arguments is not None:msg['arguments'] = arguments
        try:self._frame(msg)
        except DapError:
            with self.cond:self.pending.pop(seq, None)
            raise
        except Exception:
            self.fail('write_failure');raise DapError('write_failure')
        return p

    def wait(self, p, timeout=REQUEST_TIMEOUT):
        if not p.event.wait(timeout):
            self.fail('timeout');raise DapError('timeout')
        if p.response is None:raise DapError(self.error or 'closed')
        if not p.response['success']:raise DapError('request_failed')
        return p.response['body']

    def request(self, command, arguments=None, timeout=REQUEST_TIMEOUT):
        return self.wait(self.request_async(command, arguments), timeout)

    def wait_event(self, names, timeout):
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                if self.error:
                    if (self.error == 'eof' and self.events
                            and self.events[0]['event'] in names):
                        return self.events.popleft()
                    raise DapError(self.error)
                while self.events:
                    ev = self.events.popleft()
                    if ev['event'] in names:return ev
                    raise DapError('unexpected_event')
                left = deadline - time.monotonic()
                if left <= 0:break
                self.cond.wait(min(left, 0.25))
        self.fail('timeout');raise DapError('timeout')

    def poll_event(self, names, timeout):
        """Like wait_event but returns None on timeout without failing the client."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                if self.error:raise DapError(self.error)
                if self.events:
                    ev = self.events.popleft()
                    if ev['event'] in names:return ev
                    raise DapError('unexpected_event')
                left = deadline - time.monotonic()
                if left <= 0:return None
                self.cond.wait(left)


# ---------------------------------------------------------------------------
# Verified binaries / providers
# ---------------------------------------------------------------------------
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):h.update(chunk)
    return h.hexdigest()


def verify_binary(path, expected, label):
    """Returns (abs_path|None, hold_reason|None). Never uses PATH; verifies on every call."""
    if type(path) is not str or not path or not os.path.isabs(path) or '\x00' in path:return None, label + '_path_not_absolute'
    if type(expected) is not str or not HEX64.fullmatch(expected.lower()):return None, label + '_sha256_missing'
    try:
        if not os.path.isfile(path) or os.path.islink(path):return None, label + '_absent'
        if os.path.normcase(os.path.realpath(path)) != os.path.normcase(os.path.abspath(path)):return None, label + '_not_canonical'
        if not secrets.compare_digest(sha256_file(path), expected.lower()):return None, label + '_sha256_mismatch'
    except OSError:return None, label + '_unreadable'
    return os.path.abspath(path), None


class NodeProvider:
    name, extensions = 'node', ('.js', '.cjs')

    def __init__(self, env=None):
        self.env = os.environ if env is None else env

    def prepare(self, program, cwd, digest, lines):
        exe, sha = self.env.get('NOL_DAP_NODE_EXE'), self.env.get('NOL_DAP_NODE_SHA256')
        if exe or sha:
            if not (exe and sha):return None, 'node_config_incomplete'
        elif os.name == 'nt':exe, sha = DEFAULT_NODE_EXE, DEFAULT_NODE_SHA256
        else:return None, 'node_unconfigured'
        exe, hold = verify_binary(exe, sha, 'node')
        if hold:return None, hold
        if not BRIDGE.is_file() or BRIDGE.is_symlink():return None, 'node_bridge_absent'
        if not secrets.compare_digest(sha256_file(BRIDGE), BRIDGE_SHA256):return None, 'node_bridge_sha256_mismatch'
        return SimpleNamespace(argv=[exe, str(BRIDGE)],
                               contract={'program': str(program), 'cwd': str(cwd), 'sourceSha256': digest}), None


class ExternalProvider:
    """Operator-configured CodeLLDB reverse transport for Rust/C/C++.

    NOL_DAP_EXTERNAL_ADAPTER/_SHA256 pin the adapter; NOL_DAP_EXTERNAL_PROGRAM/_PROGRAM_SHA256 pin the debuggee
    binary. The workspace source is pinned by hash, but source->binary correspondence is NOT provable, so the
    program pin is mandatory and reported."""
    name, extensions = 'external', ('.rs', '.c', '.cc', '.cpp', '.cxx')

    def __init__(self, env=None):
        self.env = os.environ if env is None else env

    def prepare(self, program, cwd, digest, lines):
        g = self.env.get
        if not g('NOL_DAP_EXTERNAL_ADAPTER'):return None, 'external_adapter_unconfigured'
        adapter, hold = verify_binary(g('NOL_DAP_EXTERNAL_ADAPTER'), g('NOL_DAP_EXTERNAL_ADAPTER_SHA256'), 'external_adapter')
        if hold:return None, hold
        if not g('NOL_DAP_EXTERNAL_PROGRAM'):return None, 'external_program_unconfigured'
        binary, hold = verify_binary(g('NOL_DAP_EXTERNAL_PROGRAM'), g('NOL_DAP_EXTERNAL_PROGRAM_SHA256'), 'external_program')
        if hold:return None, hold
        if not Path(binary).is_relative_to(cwd):return None, 'external_program_outside_workspace'
        if g('NOL_DAP_EXTERNAL_TRANSPORT') != 'codelldb-reverse':return None, 'external_transport_unconfigured'
        return SimpleNamespace(argv=[adapter], reverse=True, adapter_id='lldb',
                               program_sha=g('NOL_DAP_EXTERNAL_PROGRAM_SHA256'),
                               contract={'program': binary, 'cwd': str(cwd), 'terminal': 'console',
                                         'args': [], 'stopOnEntry': False}), None


def _authenticate_reverse(peer, token, deadline):
    expected = b'Auth-Token: ' + token.encode('ascii') + b'\r\n'
    header = bytearray()
    while len(header) < len(expected):
        remaining = deadline - time.monotonic()
        if remaining <= 0:raise DapError('adapter_connect_timeout')
        peer.settimeout(remaining)
        chunk = peer.recv(len(expected) - len(header))
        if not chunk:break
        header.extend(chunk)
    if not secrets.compare_digest(header, expected):raise DapError('adapter_auth_failed')


# ---------------------------------------------------------------------------
# Safe value projection
# ---------------------------------------------------------------------------
_INT = re.compile(r'-?(?:0|[1-9][0-9]{0,37})\Z')
_FLOAT = re.compile(r'-?(?:0|[1-9][0-9]{0,30})(?:\.[0-9]{1,30})?(?:[eE][+-]?[0-9]{1,3})?\Z')
_NUM_TYPES = {'number', 'int', 'integer', 'float', 'double', 'long', 'short', 'bool', 'boolean', 'null', 'undefined', 'i8', 'i16', 'i32', 'i64', 'u8', 'u16', 'u32', 'u64',
              'isize', 'usize', 'f32', 'f64', 'char', 'unsigned int', 'unsigned long', 'unsigned char', 'size_t'}


def safe_value(typ, value):
    """Returns (keep, value). Strings -> '[redacted]'; objects/unknown types omitted."""
    if type(typ) is not str or type(value) is not str or len(value) > 256:return False, None
    t = typ.strip().lower()
    if t in ('string', 'str', '&str', 'std::string', 'string literal', 'const char *', 'char *', 'symbol'):return True, '[redacted]'
    if t not in _NUM_TYPES:return False, None
    v = value.strip()
    if v in ('true', 'false'):return True, v == 'true'
    if v == 'null':return True, None
    if _INT.fullmatch(v):return True, int(v)
    if _FLOAT.fullmatch(v):
        f = float(v)
        return (True, f) if math.isfinite(f) else (False, None)
    return False, None


def _same(a, b):
    return type(a) is str and 0 < len(a) < 1024 and os.path.normcase(os.path.abspath(a)) == os.path.normcase(b)


# ---------------------------------------------------------------------------
# Manager service
# ---------------------------------------------------------------------------
class MultiDAPService:
    def __init__(self, workspace, timeout_seconds=TIMEOUT, providers=None, step_timeout=None):
        self.workspace = Workspace(workspace)
        self.root = self.workspace.root
        if type(timeout_seconds) not in (int, float) or not 0.1 <= timeout_seconds <= TIMEOUT:raise ValueError('invalid timeout')
        self.timeout_seconds = timeout_seconds
        self.providers = list(providers) if providers is not None else [NodeProvider(), ExternalProvider()]
        self.lock, self.session, self.closed = threading.RLock(), None, False

    def _provider(self, name):
        ext = os.path.splitext(name)[1].lower()
        return next((p for p in self.providers if ext in p.extensions), None)

    def _snapshot(self, name):
        if type(name) is not str or not name or len(name) > 512 or any(part.casefold() in PRIVATE or SENSITIVE.search(part) for part in name.split('/')):raise ValueError
        provider = self._provider(name)
        if provider is None:raise ValueError
        row = self.workspace.read(name)
        raw = row['text'].encode('utf-8', 'strict')
        if len(raw) > LIMIT or hashlib.sha256(raw).hexdigest() != row['sha256']:raise ValueError
        text = row['text']
        lines = text.count('\n') + text.count('\r') - text.count('\r\n') + 1
        return provider, self.root.joinpath(*name.split('/')), row['sha256'], lines

    def dispatch(self, action, payload):
        try:
            expected = {'describe': {'path'}, 'launch': {'path', 'source_sha256', 'approved', 'breakpoints'}, 'poll': {'session_id'}, 'command': {'session_id', 'command'}}
            if type(payload) is not dict or action not in expected or set(payload) != expected[action]:raise ValueError
            if action in ('describe', 'launch'):
                provider, path, digest, lines = self._snapshot(payload['path'])
                rel = path.relative_to(self.root).as_posix()
                warning = WARNING
                if provider.name == 'external':
                    warning += ' Source-to-binary mapping is unproven. Approval trusts the operator-pinned compiled binary.'
                if action == 'describe':
                    _, hold = provider.prepare(path, self.root, digest, lines)
                    return {'ok': True, 'status': 'described', 'backend': provider.name, 'path': rel, 'source_sha256': digest, 'warning': warning,
                            'timeout_seconds': self.timeout_seconds, 'provider_ready': hold is None, 'provider_hold': hold}
                if payload['approved'] is not True or payload['source_sha256'] != digest:
                    return {'ok': False, 'status': 'HOLD', 'error': 'approval_or_source_mismatch', 'backend': provider.name, 'warning': warning}
                points = payload['breakpoints']
                if type(points) is not list or len(points) > 100 or any(not _isint(n) or not 1 <= n <= lines for n in points):raise ValueError
                with self.lock:
                    spec, hold = provider.prepare(path, self.root, digest, lines)
                    if hold:return {'ok': False, 'status': 'HOLD', 'error': hold, 'backend': provider.name, 'warning': warning}
                    return self._launch(provider, spec, path, rel, lines, sorted(set(points)), warning)
            with self.lock:
                s = self.session
                if not s or type(payload['session_id']) is not str or not secrets.compare_digest(payload['session_id'], s.id):
                    return {'ok': False, 'status': 'REJECT', 'error': 'unknown_session'}
                if action == 'poll':
                    events = list(s.events);s.events.clear()
                    dropped, s.dropped = s.dropped, 0
                    return {'ok': True, 'session_id': s.id, 'status': s.state, 'backend': s.backend, 'events': events, 'dropped': dropped}
                cmd = payload['command']
                if cmd == 'stop':pass
                elif cmd in STEP and s.state == 'paused':
                    s.commands.put_nowait(cmd);s.state = 'running'
                else:return {'ok': False, 'status': 'REJECT', 'error': 'invalid_command_or_state'}
            if cmd == 'stop':self._finish(s, 'stopped')
            with self.lock:return {'ok': True, 'status': s.state, 'session_id': s.id, 'backend': s.backend}
        except Exception:
            return {'ok': False, 'status': 'REJECT', 'error': 'invalid_request_or_unavailable_source'}

    # ---- launch ---------------------------------------------------------
    def _launch(self, provider, spec, path, rel, lines, points, warning):
        if self.closed or (self.session and (not self.session.done or self.session.state in {'HOLD', 'stopping'})):
            return {'ok': False, 'status': 'REJECT', 'error': 'closed_or_busy'}
        s = SimpleNamespace(id=secrets.token_hex(16), state='running', done=False, events=deque(maxlen=64), dropped=0, sequence=0,
                            commands=queue.Queue(4), proc=None, job=None, timer=None, client=None, path=rel, lines=lines,
                            program=str(path), points=points, spec=spec, backend=provider.name, threads=[], ended=threading.Event(),
                            listener=None, peer=None, reader=None, writer=None, exit_code=None)
        self.session = s
        try:
            env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ} if os.name == 'nt' else {}
            reverse = getattr(spec, 'reverse', False)
            argv, pipe = spec.argv, subprocess.PIPE
            if reverse:
                deadline = time.monotonic() + min(REQUEST_TIMEOUT, self.timeout_seconds)
                s.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.listener.bind(('127.0.0.1', 0))
                s.listener.listen(1)
                token = secrets.token_hex(32)
                argv = [*argv, '--connect', str(s.listener.getsockname()[1]), '--auth-token', token]
                pipe = subprocess.DEVNULL
            if os.name == 'nt':s.job = Job()
            s.proc = subprocess.Popen(argv, shell=False, cwd=self.root, env=env, stdin=pipe, stdout=pipe,
                                      stderr=subprocess.DEVNULL, close_fds=True, start_new_session=os.name != 'nt',
                                      creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if s.job is not None:s.job.assign(s.proc)  # contained before any DAP byte (incl. launch) is sent
            if reverse:
                remaining = deadline - time.monotonic()
                if remaining <= 0:raise DapError('adapter_connect_timeout')
                s.listener.settimeout(remaining)
                s.peer, address = s.listener.accept()
                s.listener.close()
                s.listener = None
                if address[0] != '127.0.0.1':raise DapError('adapter_peer_not_loopback')
                _authenticate_reverse(s.peer, token, deadline)
                s.peer.settimeout(self.timeout_seconds)
                s.reader = s.peer.makefile('rb')
                s.writer = s.peer.makefile('wb')
            else:
                s.reader, s.writer = s.proc.stdout, s.proc.stdin
            s.client = DapClient(s.reader, s.writer).start()
            s.timer = threading.Timer(self.timeout_seconds, self._finish, (s, 'timed_out'));s.timer.daemon = True;s.timer.start()
            t = threading.Thread(target=self._run, args=(s,), daemon=True);s.threads.append(t);t.start()
            return {'ok': True, 'session_id': s.id, 'status': s.state, 'backend': s.backend, 'warning': warning}
        except Exception as e:
            reason = (str(e) if isinstance(e, DapError) else 'adapter_connect_timeout' if isinstance(e, TimeoutError)
                      else 'adapter_or_containment_failed')
            self._finish(s, 'HOLD', reason)
            return {'ok': False, 'status': 'HOLD', 'error': reason, 'backend': provider.name, 'warning': warning}

    # ---- DAP driver -----------------------------------------------------
    def _run(self, s):
        c, end, reason = s.client, 'failed', None
        T = self.timeout_seconds
        try:
            c.request('initialize', {'clientID': 'nol-ide', 'adapterID': getattr(s.spec, 'adapter_id', s.backend), 'linesStartAt1': True, 'columnsStartAt1': True,
                                     'pathFormat': 'path', 'supportsRunInTerminalRequest': False}, min(REQUEST_TIMEOUT, T))
            if getattr(s.spec, 'reverse', False):
                _, hold = verify_binary(s.spec.contract['program'], s.spec.program_sha, 'external_program')
                if hold:
                    end = 'HOLD'
                    raise DapError(hold)
            launch = c.request_async('launch', s.spec.contract)
            c.wait_event({'initialized'}, T)
            result = c.request('setBreakpoints', {'source': {'path': s.program}, 'breakpoints': [{'line': n} for n in s.points]}, min(REQUEST_TIMEOUT, T))
            rows = result.get('breakpoints')
            pending_lines = set()
            if s.points:
                if type(rows) is not list or len(rows) != len(s.points):
                    end = 'HOLD'
                    raise DapError('breakpoints_unverified')
                for line, row in zip(s.points, rows):
                    if type(row) is dict and row.get('verified') is True:continue
                    if (s.backend == 'node' and type(row) is dict and row.get('verified') is False
                            and row.get('id') == line and row.get('line') == line):
                        pending_lines.add(line)
                        continue
                    end = 'HOLD'
                    raise DapError('breakpoints_unverified')
            c.request('configurationDone', None, min(REQUEST_TIMEOUT, T))
            c.wait(launch, min(REQUEST_TIMEOUT, T))
            while True:
                ev = c.wait_event({'stopped', 'terminated', 'exited', 'breakpoint'}, T)
                if ev['event'] == 'breakpoint':
                    bp = ev['body'].get('breakpoint')
                    if type(bp) is dict and bp.get('verified') is True and _isint(bp.get('id')) and bp.get('line') == bp['id']:
                        pending_lines.discard(bp['id'])
                    if type(bp) is dict and bp.get('verified') is False:
                        end = 'HOLD'
                        raise DapError('breakpoints_unverified')
                    continue
                if pending_lines:
                    end = 'HOLD'
                    raise DapError('breakpoints_unverified')
                if ev['event'] != 'stopped':
                    if ev['event'] == 'terminated':
                        # A terminal event alone is not execution evidence.
                        end = 'HOLD'
                        raise DapError('debuggee_exit_unconfirmed')
                    code = ev['body'].get('exitCode')
                    if not _isint(code):
                        end = 'HOLD'
                        raise DapError('debuggee_exit_unconfirmed')
                    s.exit_code = code
                    if code != 0:raise DapError('debuggee_exit_nonzero')
                    end = 'finished'
                    break
                tid, stack = self._capture(s, ev['body'])
                with self.lock:
                    if s.done:return
                    s.state = 'paused'
                    self._event(s, {'type': 'paused', 'line': stack[0]['line'], 'path': s.path, 'stack': stack, 'locals': stack[0]['locals']})
                cmd = None
                while cmd is None:
                    if s.done:return
                    if c.error:raise DapError(c.error)
                    try:cmd = s.commands.get(timeout=0.2)
                    except queue.Empty:pass
                    if cmd is None and s.commands.empty() and s.done:return
                if cmd is None:return
                c.request(STEP[cmd], {'threadId': tid}, min(REQUEST_TIMEOUT, T))
        except DapError as e:reason = str(e)
        except Exception:reason = 'internal_error'
        self._finish(s, end, reason)

    def _capture(self, s, body):
        c, T = s.client, min(REQUEST_TIMEOUT, self.timeout_seconds)
        rows = c.request('threads', None, T).get('threads')
        ids = [t.get('id') for t in rows if type(t) is dict and _isint(t.get('id')) and t['id'] >= 0] if type(rows) is list else []
        if not ids:raise DapError('no_threads')
        tid = body.get('threadId') if body.get('threadId') in ids and _isint(body.get('threadId')) else ids[0]
        frames = c.request('stackTrace', {'threadId': tid, 'startFrame': 0, 'levels': 16}, T).get('stackFrames')
        if type(frames) is not list:raise DapError('bad_stack')
        stack = []
        for f in frames[:16]:
            src = f.get('source') if type(f) is dict else None
            line, name, fid = (f.get('line'), f.get('name'), f.get('id')) if type(f) is dict else (None, None, None)
            if type(src) is not dict or not _same(src.get('path'), s.program) or not _isint(line) or not 1 <= line <= s.lines or not _isint(fid):continue
            stack.append({'path': s.path, 'line': line, 'function': name if safe_name(name) else '?', 'locals': self._locals(c, fid, T)})
        if not stack:raise DapError('no_same_source_frame')
        return tid, stack

    @staticmethod
    def _locals(c, fid, T):
        scopes = c.request('scopes', {'frameId': fid}, T).get('scopes')
        out = {}
        if type(scopes) is not list:return out
        for sc in scopes[:8]:
            if type(sc) is not dict or sc.get('name') not in ('Local', 'Locals') or not _isint(sc.get('variablesReference')) or sc['variablesReference'] <= 0:continue
            rows = c.request('variables', {'variablesReference': sc['variablesReference']}, T).get('variables')
            for v in (rows[:128] if type(rows) is list else []):
                if len(out) >= 24:break
                if type(v) is not dict:continue
                name = v.get('name')
                if not safe_name(name) or name.startswith('__') or name in out:continue
                if _isint(v.get('variablesReference')) and v['variablesReference'] > 0:continue
                keep, val = safe_value(v.get('type'), v.get('value'))
                if keep:out[name] = val
            break
        return out

    # ---- events / cleanup ------------------------------------------------
    def _event(self, s, event):
        if len(s.events) == s.events.maxlen:s.dropped += 1
        s.sequence += 1;s.events.append(dict(event, seq=s.sequence))

    @staticmethod
    def _posix_cleanup(proc):
        # Darwin killpg may return EPERM when a group contains only a zombie.
        # Initial signaling is not proof of either containment or its failure.
        # Only a reaped direct child AND a definitive final absent group count.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            signal_status = 'sent'
        except ProcessLookupError:
            signal_status = 'esrch'
        except OSError as exc:
            signal_status = 'errno:'+str(exc.errno) if exc.errno is not None else 'oserror'
        except Exception:
            signal_status = 'error'
        try:proc.kill()
        except OSError:pass
        child_reaped = False
        try:
            proc.wait(timeout=3)
            child_reaped = proc.poll() is not None
        except Exception:pass
        try:group_empty = DebuggerService._posix_group_empty(proc.pid)
        except Exception:group_empty = False
        return child_reaped and group_empty, {'initial_signal_status':signal_status,
            'direct_child_reaped':child_reaped,'process_group_absent':group_empty}

    def _finish(self, s, state, reason=None):
        with self.lock:
            if s.done:return
            s.done, s.state = True, 'stopping'
            if s.timer:s.timer.cancel()
            try:s.commands.put_nowait(None)
            except queue.Full:pass
        confirmed = True
        cleanup_detail = None
        try:
            if s.proc:
                if s.client and not s.client.error and state in ('stopped', 'finished') and threading.current_thread() is not s.client.thread:
                    try:s.client.request('disconnect', {'terminateDebuggee': True}, 0.5)  # best effort; containment below is authoritative
                    except Exception:pass
                if os.name == 'nt':
                    try:s.job.terminate();confirmed = DebuggerService._windows_job_empty(s.job)
                    except ProcessLookupError:pass
                    except Exception:confirmed = False
                    try:s.proc.kill()
                    except OSError:pass
                    try:s.proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:confirmed = False
                else:
                    confirmed,cleanup_detail = self._posix_cleanup(s.proc)
            if s.job:
                try:s.job.close()
                except Exception:confirmed = False
        finally:
            if s.peer:
                try:s.peer.shutdown(socket.SHUT_RDWR)
                except OSError:pass
                s.peer.close()
            if s.listener:s.listener.close()
            for stream in (s.reader, s.writer):
                try:stream and stream.close()
                except Exception:pass
            with self.lock:
                if not confirmed:state = 'HOLD'
                s.state = state
                ev = {'type': state, 'cleanup_confirmed': confirmed,
                      'cleanup_scope': 'Windows Job active process count' if os.name == 'nt' else 'POSIX process group only; escaped processes excluded'}
                if cleanup_detail is not None:ev['cleanup_detail'] = cleanup_detail
                if reason:ev['reason'] = reason
                if s.exit_code is not None:ev['exit_code'] = s.exit_code
                self._event(s, ev);s.ended.set()

    def close(self):
        with self.lock:self.closed = True;s = self.session
        if s:
            self._finish(s, 'stopped');s.ended.wait(7)
            for thread in s.threads:
                if thread is not threading.current_thread():thread.join(timeout=3)
