import hashlib, io, json, os, pathlib, socket, subprocess, sys, tempfile, textwrap, threading, time, unittest, unittest.mock
from types import SimpleNamespace
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/ide"))
import multi_dap
from multi_dap import DapClient, DapError, MultiDAPService, NodeProvider, ExternalProvider, safe_value, verify_binary

FAKE = textwrap.dedent(r'''
import json, sys
mode = sys.argv[1]
r, w = sys.stdin.buffer, sys.stdout.buffer
seq = [100]
def send(o):
    seq[0] += 1; o['seq'] = seq[0]
    b = json.dumps(o).encode(); w.write(b'Content-Length: %d\r\n\r\n' % len(b) + b); w.flush()
def recv():
    n = None
    while True:
        l = r.readline()
        if not l: sys.exit(0)
        if l == b'\r\n': break
        if l.lower().startswith(b'content-length:'): n = int(l.split(b':')[1])
    return json.loads(r.read(n))
program = None
def resp(m, body=None, ok=True):
    send({'type': 'response', 'request_seq': m['seq'], 'command': m['command'], 'success': ok, 'body': body or {}})
while True:
    m = recv(); c = m['command']
    if c == 'initialize':
        if mode == 'runinterminal': send({'type': 'request', 'command': 'runInTerminal', 'arguments': {'args': ['calc']}})
        if mode == 'wrongseq': send({'type': 'response', 'request_seq': 999, 'command': 'x', 'success': True})
        if mode == 'oversize': w.write(b'Content-Length: 999999\r\n\r\n'); w.flush()
        if mode == 'garbage': w.write(b'not dap\r\n\r\n'); w.flush()
        if mode == 'noreply': continue
        resp(m, {})
    elif c == 'launch':
        program = m['arguments']['program']; resp(m); send({'type': 'event', 'event': 'initialized'})
        send({'type': 'event', 'event': 'output', 'body': {'output': 'SECRET-ADAPTER-OUTPUT C:\\\\evil'}})
    elif c == 'setBreakpoints':
        resp(m, {'breakpoints': [{'verified': mode != 'unverified'} for bp in m['arguments']['breakpoints']]})
    elif c in ('disconnect', 'terminate'): resp(m)
    elif c == 'configurationDone':
        if mode == 'eof': sys.exit(0)
        resp(m); send({'type': 'event', 'event': 'stopped', 'body': {'reason': 'breakpoint', 'threadId': 1}})
    elif c == 'threads': resp(m, {'threads': [{'id': 1, 'name': 'x'}]})
    elif c == 'stackTrace':
        resp(m, {'stackFrames': [
            {'id': 1, 'name': 'main', 'line': 1, 'source': {'path': program}},
            {'id': 2, 'name': 'lib', 'line': 5, 'source': {'path': 'C:\\outside\\secret.js'}},
            {'id': 3, 'name': 'top', 'line': 99999, 'source': {'path': program}}]})
    elif c == 'scopes': resp(m, {'scopes': [{'name': 'Global', 'variablesReference': 9}, {'name': 'Local', 'variablesReference': 7}]})
    elif c == 'variables': resp(m, {'variables': [
        {'name': 'n', 'value': '42', 'type': 'number', 'variablesReference': 0},
        {'name': 'name', 'value': '"bob"', 'type': 'string', 'variablesReference': 0},
        {'name': 'password', 'value': '5', 'type': 'number', 'variablesReference': 0},
        {'name': 'api_key', 'value': '"k"', 'type': 'string', 'variablesReference': 0},
        {'name': 'obj', 'value': 'Object', 'type': 'object', 'variablesReference': 3},
        {'name': '__proto__', 'value': '1', 'type': 'number', 'variablesReference': 0}]})
    elif c == 'evaluate': resp(m)
    elif c in ('continue', 'next', 'stepIn'):
        resp(m, {})
        if mode != 'terminated_only': send({'type': 'event', 'event': 'exited', 'body': {'exitCode': 7 if mode == 'nonzero_exit' else 0}})
        send({'type': 'event', 'event': 'terminated'})
    else: resp(m, ok=False)
''')


def frame(obj, raw=None):
    body = raw if raw is not None else json.dumps(obj).encode()
    return b"Content-Length: %d\r\n\r\n" % len(body) + body


def client_for(data, **kw):
    out = io.BytesIO()
    c = DapClient(io.BytesIO(data), out, **kw).start()
    c.thread.join(5)
    return c, out


class FramingTests(unittest.TestCase):
    def test_valid_event_and_eof(self):
        c, _ = client_for(frame({'seq': 1, 'type': 'event', 'event': 'stopped', 'body': {'threadId': 1}}))
        self.assertEqual(c.events[0]['event'], 'stopped')
        self.assertEqual(c.error, 'eof')

    def test_output_events_dropped_not_exposed(self):
        c, _ = client_for(frame({'seq': 1, 'type': 'event', 'event': 'output', 'body': {'output': 'SECRET'}}))
        self.assertEqual(len(c.events), 0)

    def test_oversize_rejected_before_read(self):
        c, _ = client_for(b"Content-Length: %d\r\n\r\n" % (multi_dap.MAX_MESSAGE + 1) + b"{}")
        self.assertEqual(c.error, 'oversize')

    def test_malformed_headers(self):
        for data in (b"Content-Length: abc\r\n\r\n{}", b"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}", b"X-Evil: 1\r\n\r\n{}",
                     b"Content-Length: 2\n\n{}", b"\r\n", b"Content-Length: -5\r\n\r\n{}", b"Content-Length: " + b"9" * 300):
            c, _ = client_for(data)
            self.assertIn(c.error, {'bad_content_length', 'bad_header', 'eof'}, data)
            self.assertNotEqual(c.error, None)

    def test_truncated_body(self):
        c, _ = client_for(b"Content-Length: 50\r\n\r\n{}")
        self.assertEqual(c.error, 'eof')

    def test_strict_json(self):
        for raw in (b'{"seq":1,"type":"event","event":"a","event":"b"}', b'{"seq":NaN,"type":"event"}', b'[1]', b'{"seq":true,"type":"event","event":"x"}',
                    b'\xff\xfe', b'{"seq":1,"type":"bogus"}', b'{"seq":1,"type":"event","event":5}'):
            c, _ = client_for(frame(None, raw))
            self.assertNotEqual(c.error, 'eof', raw)
            self.assertIsNotNone(c.error)

    def test_event_cap(self):
        data = b''.join(frame({'seq': i + 1, 'type': 'event', 'event': 'stopped'}) for i in range(5))
        c, _ = client_for(data, event_cap=3)
        self.assertEqual(c.error, 'event_cap')

    def test_uncorrelated_response_fails(self):
        c, _ = client_for(frame({'seq': 1, 'type': 'response', 'request_seq': 77, 'command': 'threads', 'success': True}))
        self.assertEqual(c.error, 'uncorrelated_response')

    def test_wrong_command_correlation(self):
        gate = threading.Event()

        class Slow(io.BytesIO):
            def readline(self, *a):
                gate.wait(5);return super().readline(*a)
        c = DapClient(Slow(frame({'seq': 1, 'type': 'response', 'request_seq': 1, 'command': 'scopes', 'success': True})), io.BytesIO()).start()
        p = c.request_async('threads')
        gate.set()
        with self.assertRaises(DapError):c.wait(p, 5)
        self.assertEqual(c.error, 'response_mismatch')

    def test_adapter_request_rejected(self):
        c, out = client_for(frame({'seq': 1, 'type': 'request', 'command': 'runInTerminal', 'arguments': {'args': ['calc']}}))
        self.assertEqual(c.error, 'adapter_request_rejected')
        self.assertIn(b'"success":false', out.getvalue())

    def test_forbidden_outgoing_commands(self):
        c = DapClient(io.BytesIO(), io.BytesIO())
        for cmd in ('evaluate', 'runInTerminal', 'setVariable', 'setExpression', 'source', 'completions', 'readMemory', 'exceptionInfo'):
            with self.assertRaises(DapError) as cx:c.request_async(cmd)
            self.assertEqual(str(cx.exception), 'forbidden_command')

    def test_outgoing_oversize(self):
        c = DapClient(io.BytesIO(), io.BytesIO(), max_message=100)
        with self.assertRaises(DapError):c.request_async('launch', {'x': 'a' * 200})

    def test_request_timeout(self):
        c = DapClient(io.BytesIO(b''), io.BytesIO())  # reader never started; nothing answers
        with self.assertRaises(DapError):c.request('threads', None, 0.1)
        self.assertEqual(c.error, 'timeout')


class ValueTests(unittest.TestCase):
    def test_projection(self):
        self.assertEqual(safe_value('string', '"x"'), (True, '[redacted]'))
        self.assertEqual(safe_value('number', '4'), (True, 4))
        self.assertEqual(safe_value('number', '4.5e2'), (True, 450.0))
        self.assertEqual(safe_value('boolean', 'true'), (True, True))
        self.assertEqual(safe_value('object', '{a:1}'), (False, None))
        self.assertEqual(safe_value('number', 'NaN'), (False, None))
        self.assertEqual(safe_value('number', 'x' * 999), (False, None))


class BinaryPinTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory();self.addCleanup(self.d.cleanup)
        self.exe = os.path.join(os.path.realpath(self.d.name), 'a.exe')
        pathlib.Path(self.exe).write_bytes(b'bin')
        self.sha = hashlib.sha256(b'bin').hexdigest()

    def test_verify(self):
        self.assertEqual(verify_binary(self.exe, self.sha, 'x'), (self.exe, None))
        self.assertEqual(verify_binary(self.exe, '0' * 64, 'x')[1], 'x_sha256_mismatch')
        self.assertEqual(verify_binary('a.exe', self.sha, 'x')[1], 'x_path_not_absolute')
        self.assertEqual(verify_binary(self.exe, None, 'x')[1], 'x_sha256_missing')
        self.assertEqual(verify_binary(self.exe + '.no', self.sha, 'x')[1], 'x_absent')

    def test_verified_on_every_use(self):
        self.assertIsNone(verify_binary(self.exe, self.sha, 'x')[1])
        pathlib.Path(self.exe).write_bytes(b'tampered')
        self.assertEqual(verify_binary(self.exe, self.sha, 'x')[1], 'x_sha256_mismatch')

    def test_node_config_rules(self):
        self.assertEqual(NodeProvider({'NOL_DAP_NODE_EXE': self.exe}).prepare('p', 'c', 'd', 1)[1], 'node_config_incomplete')
        self.assertEqual(NodeProvider({'NOL_DAP_NODE_EXE': self.exe, 'NOL_DAP_NODE_SHA256': '1' * 64}).prepare('p', 'c', 'd', 1)[1], 'node_sha256_mismatch')
        self.assertEqual(NodeProvider({'NOL_DAP_NODE_SHA256': self.sha}).prepare('p', 'c', 'd', 1)[1], 'node_config_incomplete')
        self.assertEqual(multi_dap.DEFAULT_NODE_SHA256, '1a86b01b32f129527aaf4226c334a8f75a0d318fd021c9f05112f3b8bac08c25')

    def test_node_never_uses_path(self):
        with unittest.mock.patch.object(multi_dap, 'DEFAULT_NODE_EXE', str(pathlib.Path(self.d.name) / 'nonexistent' / 'node.exe')):
            if os.name == 'nt':
                self.assertEqual(NodeProvider({}).prepare('p', 'c', 'd', 1)[1], 'node_absent')
            else:
                self.assertEqual(NodeProvider({}).prepare('p', 'c', 'd', 1)[1], 'node_unconfigured')

    def test_external_holds_precisely(self):
        p = ExternalProvider({})
        self.assertEqual(p.prepare('p', 'c', 'd', 1)[1], 'external_adapter_unconfigured')
        env = {'NOL_DAP_EXTERNAL_ADAPTER': self.exe, 'NOL_DAP_EXTERNAL_ADAPTER_SHA256': self.sha}
        self.assertEqual(ExternalProvider(env).prepare('p', 'c', 'd', 1)[1], 'external_program_unconfigured')
        env['NOL_DAP_EXTERNAL_PROGRAM'] = self.exe
        self.assertEqual(ExternalProvider(env).prepare('p', 'c', 'd', 1)[1], 'external_program_sha256_missing')
        env['NOL_DAP_EXTERNAL_PROGRAM_SHA256'] = self.sha
        env['NOL_DAP_EXTERNAL_TRANSPORT'] = 'codelldb-reverse'
        root = pathlib.Path(self.exe).parent
        self.assertEqual(ExternalProvider(env).prepare('p', root / 'other', 'd', 1)[1],
                         'external_program_outside_workspace')
        spec, hold = ExternalProvider(env).prepare('p', root, 'd', 1)
        self.assertIsNone(hold)
        self.assertEqual(spec.argv, [self.exe])
        self.assertEqual(spec.contract['program'], self.exe)
        env['NOL_DAP_EXTERNAL_ADAPTER'] = self.exe + '.missing'
        self.assertEqual(ExternalProvider(env).prepare('p', 'c', 'd', 1)[1], 'external_adapter_absent')


class FakeProvider:
    """Test-only provider: runs the fake adapter through the real manager (process, Job/group, DAP)."""
    name, extensions = 'fake', ('.js',)

    def __init__(self, script, mode):
        self.script, self.mode, self.contracts = script, mode, []

    def prepare(self, program, cwd, digest, lines):
        return SimpleNamespace(argv=[sys.executable, '-I', '-S', '-B', self.script, self.mode],
                               contract={'program': str(program), 'cwd': str(cwd), 'sourceSha256': digest}), None


class PosixCleanupTests(unittest.TestCase):
    # Portable modeled XNU errno sequence; no signal sent to any real PID here.
    def _case(self,initial,final,wait_timeout=False):
        proc=unittest.mock.Mock()
        proc.pid=12345
        proc.poll.return_value=None if wait_timeout else 0
        if wait_timeout:proc.wait.side_effect=subprocess.TimeoutExpired('fixture',3)
        else:proc.wait.return_value=0
        calls=[]
        def killpg(pid,sig):
            self.assertEqual(pid,proc.pid);calls.append(sig)
            error=initial if sig else final
            if error:raise error
        with unittest.mock.patch.object(multi_dap.os,'killpg',side_effect=killpg,create=True), \
             unittest.mock.patch.object(multi_dap.signal,'SIGKILL',9,create=True), \
             unittest.mock.patch.object(multi_dap.time,'monotonic',side_effect=[0,0,4]), \
             unittest.mock.patch.object(multi_dap.time,'sleep'):
            confirmed,detail=MultiDAPService._posix_cleanup(proc)
        self.assertEqual(calls[0],9);self.assertIn(0,calls)
        proc.wait.assert_called_once_with(timeout=3)
        proc.kill.assert_called_once()
        return confirmed,detail

    def test_exit_race_eperm_then_reaped_esrch(self):
        import errno
        confirmed,detail=self._case(PermissionError(errno.EPERM,'fixture'),ProcessLookupError(errno.ESRCH,'fixture'))
        self.assertTrue(confirmed);self.assertEqual(detail,{'initial_signal_status':'errno:'+str(errno.EPERM),'direct_child_reaped':True,'process_group_absent':True})

    def test_persistent_permission_or_live_group_not_confirmed(self):
        import errno
        for final in (PermissionError(errno.EPERM,'fixture'),None):
            with self.subTest(final=type(final).__name__):
                confirmed,detail=self._case(PermissionError(errno.EPERM,'fixture'),final)
                self.assertFalse(confirmed);self.assertTrue(detail['direct_child_reaped']);self.assertFalse(detail['process_group_absent'])

    def test_child_wait_timeout_not_confirmed_even_if_group_absent(self):
        import errno
        confirmed,detail=self._case(ProcessLookupError(errno.ESRCH,'fixture'),ProcessLookupError(errno.ESRCH,'fixture'),wait_timeout=True)
        self.assertFalse(confirmed);self.assertFalse(detail['direct_child_reaped']);self.assertTrue(detail['process_group_absent'])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory();self.addCleanup(self.d.cleanup)
        self.root = pathlib.Path(self.d.name).resolve() / 'ws'
        self.root.mkdir()
        self.src = "let n = 42;\nlet name = 'bob';\nconsole.log(n);\n"
        (self.root / 'a.js').write_bytes(self.src.encode('utf8'))
        (self.root / 'a.py').write_text('x=1\n', encoding='utf8')
        self.sha = hashlib.sha256(self.src.encode()).hexdigest()
        self.script = str(pathlib.Path(self.d.name).resolve() / 'fake.py')
        pathlib.Path(self.script).write_text(FAKE, encoding='utf8')
        self.svcs = []

    def tearDown(self):
        for s in self.svcs:s.close()

    def svc(self, mode='normal', timeout=10, providers=None):
        s = MultiDAPService(self.root, timeout, providers if providers is not None else [FakeProvider(self.script, mode)])
        self.svcs.append(s);return s

    def launch(self, s, **over):
        p = {'path': 'a.js', 'source_sha256': self.sha, 'approved': True, 'breakpoints': [1]}
        p.update(over);return s.dispatch('launch', p)

    def poll_until(self, s, sid, pred, timeout=15):
        end, seen = time.monotonic() + timeout, []
        while time.monotonic() < end:
            r = s.dispatch('poll', {'session_id': sid});seen += r['events']
            if any(pred(e) for e in seen):return r, seen
            time.sleep(0.05)
        self.fail('timeout waiting; events=%r' % seen)

    def test_describe_executes_nothing(self):
        marker = self.root / 'ran'
        s = self.svc(providers=[SimpleNamespace(name='x', extensions=('.js',), prepare=lambda *a: (None, 'node_absent'))])
        r = s.dispatch('describe', {'path': 'a.js'})
        self.assertTrue(r['ok']);self.assertEqual(r['status'], 'described');self.assertEqual(r['source_sha256'], self.sha)
        self.assertFalse(r['provider_ready']);self.assertEqual(r['provider_hold'], 'node_absent')
        self.assertFalse(marker.exists());self.assertIsNone(s.session)

    def test_describe_shape_and_rejects(self):
        s = self.svc()
        self.assertTrue(s.dispatch('describe', {'path': 'a.js'})['provider_ready'])
        for bad in ({'path': 'a.py'}, {'path': '../a.js'}, {'path': 'a.js', 'x': 1}, {'path': 'nope.js'}, {'path': '.env/a.js'}, {}):
            self.assertEqual(s.dispatch('describe', bad)['status'], 'REJECT', bad)
        self.assertEqual(s.dispatch('bogus', {})['status'], 'REJECT')
        self.assertEqual(s.dispatch('launch', {'path': 'a.js'})['status'], 'REJECT')

    def test_approval_and_pin(self):
        s = self.svc()
        self.assertEqual(self.launch(s, approved=False)['error'], 'approval_or_source_mismatch')
        self.assertEqual(self.launch(s, approved='true')['status'], 'HOLD')
        self.assertEqual(self.launch(s, source_sha256='0' * 64)['status'], 'HOLD')
        self.assertIsNone(s.session)
        for pts in ([0], [5], [True], ['1'], list(range(1, 102)), 'x'):
            self.assertEqual(self.launch(s, breakpoints=pts)['status'], 'REJECT', pts)

    def test_provider_hold_reported(self):
        s = self.svc(providers=[SimpleNamespace(name='node', extensions=('.js',), prepare=lambda *a: (None, 'node_sha256_mismatch'))])
        r = self.launch(s)
        self.assertEqual((r['ok'], r['status'], r['error'], r['backend']), (False, 'HOLD', 'node_sha256_mismatch', 'node'))
        self.assertIsNone(s.session)

    def test_unsupported_extension_and_external_hold(self):
        (self.root / 'm.rs').write_bytes(b'fn main(){}\n')
        s = MultiDAPService(self.root, 5, [NodeProvider({}), ExternalProvider({})]);self.svcs.append(s)
        d = s.dispatch('describe', {'path': 'm.rs'})
        self.assertEqual((d['backend'], d['provider_ready'], d['provider_hold']), ('external', False, 'external_adapter_unconfigured'))
        sha = hashlib.sha256(b'fn main(){}\n').hexdigest()
        r = s.dispatch('launch', {'path': 'm.rs', 'source_sha256': sha, 'approved': True, 'breakpoints': []})
        self.assertEqual((r['status'], r['error']), ('HOLD', 'external_adapter_unconfigured'))
        self.assertEqual(s.dispatch('describe', {'path': 'a.py'})['status'], 'REJECT')

    def test_full_session_safe_projection_and_cleanup(self):
        s = self.svc()
        r = self.launch(s)
        self.assertTrue(r['ok'], r);self.assertEqual(r['backend'], 'fake')
        sid = r['session_id']
        _, ev = self.poll_until(s, sid, lambda e: e['type'] == 'paused')
        p = next(e for e in ev if e['type'] == 'paused')
        self.assertEqual((p['line'], p['path']), (1, 'a.js'))
        self.assertEqual(len(p['stack']), 1)  # external-path frame and out-of-range frame omitted
        self.assertEqual(p['locals'], {'n': 42, 'name': '[redacted]'})
        blob = json.dumps(ev)
        for leak in ('SECRET', 'evil', 'outside', 'bob', 'password', 'api_key', str(self.root), 'proto'):
            self.assertNotIn(leak, blob)
        self.assertEqual(s.dispatch('command', {'session_id': sid, 'command': 'evaluate'})['status'], 'REJECT')
        self.assertEqual(s.dispatch('command', {'session_id': 'x' * 32, 'command': 'continue'})['status'], 'REJECT')
        self.assertTrue(s.dispatch('command', {'session_id': sid, 'command': 'step_over'})['ok'])
        _, ev = self.poll_until(s, sid, lambda e: e['type'] == 'finished')
        fin = next(e for e in ev if e['type'] == 'finished')
        self.assertTrue(fin['cleanup_confirmed'])
        self.assertEqual(s.session.proc.poll() is not None, True)

    def test_terminal_event_without_successful_exit_is_not_finished(self):
        for mode,state,reason in [('terminated_only','HOLD','debuggee_exit_unconfirmed'),('nonzero_exit','failed','debuggee_exit_nonzero')]:
            with self.subTest(mode=mode):
                svc=self.svc(mode);sid=self.launch(svc)['session_id']
                self.poll_until(svc,sid,lambda e:e['type']=='paused')
                self.assertTrue(svc.dispatch('command',{'session_id':sid,'command':'continue'})['ok'])
                _,ev=self.poll_until(svc,sid,lambda e:e['type'] in ('finished','failed','HOLD'))
                self.assertEqual((ev[-1]['type'],ev[-1].get('reason')),(state,reason))
                self.assertTrue(ev[-1]['cleanup_confirmed'])
                if mode=='nonzero_exit':self.assertEqual(ev[-1]['exit_code'],7)

    def test_stop_confirms_cleanup(self):
        s = self.svc()
        sid = self.launch(s)['session_id']
        self.poll_until(s, sid, lambda e: e['type'] == 'paused')
        self.assertTrue(s.dispatch('command', {'session_id': sid, 'command': 'stop'})['ok'])
        _, ev = self.poll_until(s, sid, lambda e: e['type'] == 'stopped')
        self.assertTrue(next(e for e in ev if e['type'] == 'stopped')['cleanup_confirmed'])
        self.assertIsNotNone(s.session.proc.poll())

    def test_busy_then_relaunch_after_finish(self):
        s = self.svc()
        sid = self.launch(s)['session_id']
        self.assertEqual(self.launch(s)['error'], 'closed_or_busy')
        s.dispatch('command', {'session_id': sid, 'command': 'stop'})
        self.poll_until(s, sid, lambda e: e['type'] == 'stopped')
        self.assertTrue(self.launch(s)['ok'])

    def test_hostile_adapters_fail_closed(self):
        for mode, reason in (('runinterminal', 'adapter_request_rejected'), ('wrongseq', 'uncorrelated_response'),
                             ('oversize', 'oversize'), ('garbage', None)):
            with self.subTest(mode):
                s = self.svc(mode)
                r = self.launch(s);self.assertTrue(r['ok'])
                _, ev = self.poll_until(s, r['session_id'], lambda e: e['type'] in ('failed', 'HOLD'))
                f = next(e for e in ev if e['type'] in ('failed', 'HOLD'))
                self.assertEqual(f['type'], 'failed');self.assertTrue(f['cleanup_confirmed'])
                if reason:self.assertEqual(f['reason'], reason)
                self.assertNotIn('calc', json.dumps(ev))
                self.assertIsNotNone(s.session.proc.poll())

    def test_session_timeout_kills_silent_adapter(self):
        s = self.svc('noreply', timeout=0.5)
        r = self.launch(s)
        _, ev = self.poll_until(s, r['session_id'], lambda e: e['type'] in ('timed_out', 'failed'))
        self.assertTrue(ev[-1]['cleanup_confirmed'])
        self.assertIsNotNone(s.session.proc.poll())

    def test_eof_and_unverified_breakpoints(self):
        for mode, state, reason in [('eof', 'failed', 'eof'), ('unverified', 'HOLD', 'breakpoints_unverified')]:
            with self.subTest(mode=mode):
                s = self.svc(mode)
                sid = self.launch(s)['session_id']
                result, events = self.poll_until(s, sid, lambda e: e['type'] in ('failed', 'HOLD', 'finished'))
                self.assertEqual((result['status'], events[-1]['reason']), (state, reason))
                self.assertTrue(events[-1]['cleanup_confirmed'])
                self.assertFalse(any(e['type'] == 'paused' for e in events))

    @unittest.skipUnless(os.name == 'nt', 'Windows Job')
    def test_process_is_in_job_before_dap(self):
        s = self.svc()
        r = self.launch(s)
        self.assertIsNotNone(s.session.job)
        self.poll_until(s, r['session_id'], lambda e: e['type'] == 'paused')
        s.dispatch('command', {'session_id': r['session_id'], 'command': 'stop'})
        self.poll_until(s, r['session_id'], lambda e: e['type'] == 'stopped')


def _real_node():
    exe = os.environ.get('NOL_DAP_NODE_EXE') or (multi_dap.DEFAULT_NODE_EXE if os.name == 'nt' else None)
    sha = os.environ.get('NOL_DAP_NODE_SHA256') or multi_dap.DEFAULT_NODE_SHA256
    if not exe or not multi_dap.BRIDGE.is_file():return None
    return exe if verify_binary(exe, sha, 'node')[1] is None else None


@unittest.skipUnless(_real_node(), 'verified Node and node_dap_bridge.mjs both required')
class RealNodeBridgeTests(unittest.TestCase):
    def test_breakpoint_locals_step_and_finish(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d).resolve()
            src = "let n = 42;\nlet password = 'p';\nlet s = 'text';\nn = n + 1;\n"
            (root / 'a.cjs').write_bytes(src.encode('utf8'))
            sha = hashlib.sha256(src.encode()).hexdigest()
            svc = MultiDAPService(root, 30);self.addCleanup(svc.close)
            self.assertTrue(svc.dispatch('describe', {'path': 'a.cjs'})['provider_ready'])
            r = svc.dispatch('launch', {'path': 'a.cjs', 'source_sha256': sha, 'approved': True, 'breakpoints': [4]})
            self.assertTrue(r['ok'], r);sid = r['session_id']
            _, seen = ServiceTests.poll_until(self, svc, sid,
                                              lambda e: e['type'] in ('paused', 'finished', 'failed', 'HOLD', 'timed_out'))
            p = seen[-1]
            self.assertEqual(p['type'], 'paused', seen)
            self.assertEqual((p['line'], p['path']), (4, 'a.cjs'))
            self.assertEqual(p['locals'].get('n'), 42)
            self.assertNotIn('password', p['locals']);self.assertNotIn(str(root), json.dumps(seen))
            self.assertTrue(svc.dispatch('command', {'session_id': sid, 'command': 'continue'})['ok'])
            _, events = ServiceTests.poll_until(self, svc, sid,
                                                lambda e: e['type'] in ('finished', 'failed', 'HOLD', 'timed_out'))
            self.assertEqual(events[-1]['type'], 'finished', events)
            self.assertTrue(events[-1]['cleanup_confirmed'])


class ReverseAuthTests(unittest.TestCase):
    def test_exact_header_preserves_dap_bytes(self):
        for header in (b'Auth-Token: expected\r\n', b'Auth-Token: wrongxxx\r\n'):
            with self.subTest(header=header):
                sender, receiver = socket.socketpair()
                with sender, receiver:
                    sender.sendall(header + b'DAP')
                    if b'expected' in header:
                        multi_dap._authenticate_reverse(receiver, 'expected', time.monotonic() + 1)
                        self.assertEqual(receiver.recv(3), b'DAP')
                    else:
                        with self.assertRaisesRegex(DapError, '^adapter_auth_failed$'):
                            multi_dap._authenticate_reverse(receiver, 'expected', time.monotonic() + 1)


@unittest.skipUnless(os.environ.get('NOL_DAP_EXTERNAL_TRANSPORT') == 'codelldb-reverse'
                     and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER')
                     and os.environ.get('NOL_DAP_EXTERNAL_ADAPTER_SHA256'), 'operator-configured CodeLLDB required')
class RealCodeLLDBTests(unittest.TestCase):
    def test_rust_breakpoint_step_and_finish(self):
        env = os.environ.copy()
        _, hold = verify_binary(env['NOL_DAP_EXTERNAL_ADAPTER'], env['NOL_DAP_EXTERNAL_ADAPTER_SHA256'], 'external_adapter')
        self.assertIsNone(hold)
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory).resolve()
            source, binary = root / 'main.rs', root / 'main.exe'
            source.write_bytes(b'fn main() {\n    let mut n = 41i32;\n    n += 1;\n    std::hint::black_box(n);\n}\n')
            build = subprocess.run(['rustc', '-g', '-C', 'opt-level=0', str(source), '-o', str(binary)],
                                   cwd=root, capture_output=True, text=True, timeout=60)
            self.assertEqual(build.returncode, 0, build.stderr)
            env['NOL_DAP_EXTERNAL_PROGRAM'] = str(binary)
            env['NOL_DAP_EXTERNAL_PROGRAM_SHA256'] = multi_dap.sha256_file(binary)
            svc = MultiDAPService(root, 40, [ExternalProvider(env)])
            try:
                launched = svc.dispatch('launch', {'path': source.name, 'source_sha256': multi_dap.sha256_file(source),
                                                   'approved': True, 'breakpoints': [3]})
                self.assertTrue(launched['ok'], launched)
                session = {'session_id': launched['session_id']}
                for state, line, n, command in [('paused', 3, 41, 'step_over'), ('paused', 4, 42, 'continue'),
                                                 ('finished', None, None, None)]:
                    _, events = ServiceTests.poll_until(self, svc, session['session_id'],
                                                        lambda e: e['type'] in {state, 'failed', 'HOLD', 'timed_out'})
                    event = events[-1]
                    self.assertEqual(event['type'], state, events)
                    if command:
                        self.assertEqual((event['line'], event['locals'].get('n')), (line, n))
                        self.assertTrue(svc.dispatch('command', dict(session, command=command))['ok'])
                    else:
                        self.assertTrue(event['cleanup_confirmed'])
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
