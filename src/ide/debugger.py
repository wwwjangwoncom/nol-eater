import dis, hashlib, json, math, os, queue, re, secrets, signal, subprocess, sys, threading, time, types
from collections import deque
from pathlib import Path
from types import SimpleNamespace

if __package__:
    from .workspace import Workspace
    if os.name=='nt':from .win_job import Job
else:
    from workspace import Workspace
    if os.name=='nt':from win_job import Job

LIMIT = 128 * 1024
TIMEOUT = 120
WARNING = ('UNSANDBOXED execution under your user account with full filesystem and network permissions. '
           'Process containment is not a sandbox (POSIX processes that leave the group can escape cleanup). Malicious code can subvert the debug event stream. '
           'Debugger events are not security proof. Only the saved entry-script bytes are pinned; unsaved editor changes, imports and other files are not pinned. Only run trusted code. Locals may contain sensitive data.')
PRIVATE = {'.git', '.hg', '.svn', '.env', '.venv', 'venv', 'secrets', 'credentials', 'private',
           '__pycache__', 'node_modules', 'site-packages', 'appdata', 'keys', 'certs'}
SENSITIVE = re.compile(r'pass|secret|token|credential|cookie|auth|api_?key|private|session|bearer|access_?key', re.I)
NAME = re.compile(r'(?:[A-Za-z_]\w{0,63}|<module>|<lambda>|<listcomp>|<genexpr>|<dictcomp>|<setcomp>)\Z', re.ASCII)


def safe_name(value):
    return type(value) is str and NAME.fullmatch(value) and not SENSITIVE.search(value)


def clean_locals(values):
    result = {}
    if type(values) is not dict:
        return result
    for key, value in values.items():
        if len(result) >= 24:
            break
        if not safe_name(key) or key.startswith('__'):
            continue
        if value is None or type(value) is bool or (type(value) is int and value.bit_length() <= 128):
            result[key] = value
        elif type(value) is float and math.isfinite(value):
            result[key] = value
        elif type(value) is str:
            result[key] = '[redacted]'
    return result


class DebuggerService:
    def __init__(self, workspace: Path, timeout_seconds=TIMEOUT):
        self.workspace=Workspace(workspace)
        self.root=self.workspace.root
        if type(timeout_seconds) not in (int,float) or not 0.1 <= timeout_seconds <= TIMEOUT:raise ValueError('invalid timeout')
        self.timeout_seconds=timeout_seconds
        self.lock = threading.RLock()
        self.session = None
        self.closed = False

    def _snapshot(self, name):
        if type(name) is not str or not name or len(name)>512 or not name.lower().endswith('.py') or any(part.casefold() in PRIVATE or SENSITIVE.search(part) for part in name.split('/')):
            raise ValueError
        row=self.workspace.read(name)
        source=row['text'];raw=source.encode('utf-8','strict')
        if len(raw)>LIMIT or hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError
        return self.root.joinpath(*name.split('/')),source,row['sha256']

    def dispatch(self, action, payload):
        try:
            expected={'describe':{'path'},'launch':{'path','source_sha256','approved','breakpoints'},'poll':{'session_id'},'command':{'session_id','command'}}
            if type(payload) is not dict or action not in expected or set(payload)!=expected[action]:raise ValueError
            if action in ('describe', 'launch'):
                path, source, digest = self._snapshot(payload.get('path'))
                if action == 'describe':
                    return {'ok': True, 'status':'described','path':path.relative_to(self.root).as_posix(),'source_sha256':digest,'warning':WARNING,'timeout_seconds':self.timeout_seconds}
                if payload.get('approved') is not True or payload.get('source_sha256') != digest:
                    return {'ok': False, 'status': 'HOLD', 'error': 'approval_or_source_mismatch', 'warning': WARNING}
                points = payload.get('breakpoints', [])
                lines = source.count('\n') + source.count('\r') - source.count('\r\n') + 1
                if type(points) is not list or len(points) > 100 or any(type(n) is not int or not 1 <= n <= lines for n in points):
                    raise ValueError
                try:
                    code=compile(source.removeprefix(chr(0xfeff)),str(path),'exec',dont_inherit=True)
                except SyntaxError:
                    # Worker reports the actual syntax error with line; no breakpoint assertion.
                    if points:return {'ok':False,'status':'HOLD','error':'breakpoint_unverified_syntax_error'}
                else:
                    pending=[code];executable=set()
                    while pending:
                        c=pending.pop();executable.update(line for _,line in dis.findlinestarts(c) if line and line>0)
                        pending.extend(x for x in c.co_consts if isinstance(x,types.CodeType))
                    if any(n not in executable for n in points):return {'ok':False,'status':'HOLD','error':'non_executable_breakpoint'}
                with self.lock:
                    return self._launch(path, source, digest, sorted(set(points)), lines)
            with self.lock:
                s = self.session
                if not s or type(payload.get('session_id')) is not str or not secrets.compare_digest(payload['session_id'],s.id):
                    return {'ok': False, 'status':'REJECT','error': 'unknown_session'}
                if action == 'poll':
                    events = list(s.events)
                    s.events.clear()
                    dropped=s.dropped;s.dropped=0
                    return {'ok': True, 'session_id': s.id, 'status': s.state, 'events': events, 'dropped': dropped}
                if action != 'command':
                    raise ValueError
                cmd = payload.get('command')
                if cmd == 'stop':pass
                elif cmd in ('continue', 'step_in', 'step_over') and s.state == 'paused':
                    s.commands.put_nowait({'command': cmd})
                    s.state = 'running'
                else:
                    return {'ok': False, 'status':'REJECT','error': 'invalid_command_or_state'}
            if cmd=='stop':self._finish(s,'stopped')
            with self.lock:return {'ok':True,'status':s.state,'session_id':s.id}
        except Exception:
            return {'ok': False, 'status':'REJECT','error': 'invalid_request_or_unavailable_source'}

    def _launch(self, path, source, digest, points, lines):
        if self.closed or (self.session and (not self.session.done or self.session.state in {'HOLD','stopping'})):
            return {'ok': False, 'status':'REJECT','error': 'closed_or_busy'}
        s = SimpleNamespace(id=secrets.token_hex(16), state='running', done=False, events=deque(maxlen=64),
                            dropped=0, sequence=0, commands=queue.Queue(4), proc=None, job=None, timer=None,
                            path=path.relative_to(self.root).as_posix(), lines=lines,threads=[],ended=threading.Event())
        self.session = s
        try:
            worker = Path(__file__).resolve().with_name('debugger_worker.py')
            env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ} if os.name == 'nt' else {}
            if os.name == 'nt':
                s.job = Job()
            exe=getattr(sys,'_base_executable',sys.executable) if os.name=='nt' else sys.executable
            s.proc = subprocess.Popen([exe, '-I', '-S', '-B', str(worker)], shell=False,
                cwd=self.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                close_fds=True, start_new_session=os.name != 'nt', creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            if s.job is not None:s.job.assign(s.proc)
            s.timer = threading.Timer(self.timeout_seconds, self._finish, (s, 'timed_out'))
            s.timer.daemon = True
            s.timer.start()
            s.commands.put_nowait({'filename': str(path), 'source': source, 'sha256': digest, 'breakpoints': points,'timeout_seconds':self.timeout_seconds+2})
            for target in (self._read, self._write):
                t=threading.Thread(target=target,args=(s,),daemon=True);s.threads.append(t);t.start()
            return {'ok': True, 'session_id': s.id, 'status': s.state, 'warning': WARNING}
        except Exception:
            self._finish(s, 'HOLD')
            return {'ok': False, 'status': 'HOLD', 'error': 'worker_or_containment_failed', 'warning': WARNING}

    def _write(self, s):
        try:
            with s.proc.stdin as pipe:
                while not s.done:
                    item = s.commands.get()
                    if item is None or s.done:
                        break
                    pipe.write(json.dumps(item, ensure_ascii=True).encode('ascii') + b'\n')
                    pipe.flush()
        except Exception:
            self._finish(s, 'failed')

    def _event(self, s, event):
        if len(s.events) == s.events.maxlen:
            s.dropped += 1
        s.sequence+=1;s.events.append(dict(event,seq=s.sequence))

    def _read(self, s):
        terminal='failed'
        try:
            with s.proc.stdout as pipe:
                while not s.done:
                    raw=pipe.readline(65537)
                    if not raw or len(raw)>65536 or not raw.endswith(b'\n'):break
                    msg=json.loads(raw.decode('ascii'))
                    with self.lock:
                        if s.done:return
                        kind=msg['event']
                        if kind=='finished':terminal='finished';break
                        if kind=='error':
                            line,cls=msg.get('line'),msg.get('class')
                            self._event(s,{'type':'error','error':cls if safe_name(cls) else 'Error','line':line if type(line) is int and 1<=line<=s.lines else None,'path':s.path})
                            break
                        if kind!='paused' or s.state!='running' or type(msg['stack']) is not list:break
                        stack=[]
                        for frame in msg['stack'][:16]:
                            line,name=frame['line'],frame['function']
                            if type(line) is not int or not 1<=line<=s.lines:raise ValueError
                            stack.append({'path':s.path,'line':line,'function':name if safe_name(name) else '?','locals':clean_locals(frame.get('locals'))})
                        if not stack:break
                        s.state='paused'
                        self._event(s,{'type':'paused','line':stack[0]['line'],'path':s.path,'stack':stack,'locals':stack[0]['locals']})
        except Exception:pass
        self._finish(s,terminal)

    @staticmethod
    def _windows_job_empty(job, timeout=3):
        import ctypes
        from ctypes import wintypes
        class Accounting(ctypes.Structure):
            _fields_=[('TotalUserTime',ctypes.c_longlong),('TotalKernelTime',ctypes.c_longlong),
                      ('ThisPeriodTotalUserTime',ctypes.c_longlong),('ThisPeriodTotalKernelTime',ctypes.c_longlong),
                      ('TotalPageFaultCount',wintypes.DWORD),('TotalProcesses',wintypes.DWORD),
                      ('ActiveProcesses',wintypes.DWORD),('TotalTerminatedProcesses',wintypes.DWORD)]
        query=ctypes.WinDLL('kernel32',use_last_error=True).QueryInformationJobObject
        query.argtypes=[wintypes.HANDLE,ctypes.c_int,wintypes.LPVOID,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
        query.restype=wintypes.BOOL
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            a=Accounting();n=wintypes.DWORD()
            if not query(job._h,1,ctypes.byref(a),ctypes.sizeof(a),ctypes.byref(n)):return False
            if a.ActiveProcesses==0:return True
            time.sleep(.02)
        return False

    @staticmethod
    def _posix_group_empty(pid, timeout=3):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:os.killpg(pid,0)
            except ProcessLookupError:return True
            except PermissionError:return False
            time.sleep(.02)
        return False

    def _finish(self, s, state):
        with self.lock:
            if s.done:return
            s.done,s.state=True,'stopping'
            if s.timer:s.timer.cancel()
            try:s.commands.put_nowait(None)
            except queue.Full:pass
        confirmed=True
        try:
            if s.proc:
                try:
                    if os.name=='nt':
                        s.job.terminate();confirmed=self._windows_job_empty(s.job)
                    else:os.killpg(s.proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                except Exception:confirmed=False
                try:s.proc.kill()
                except OSError:pass
                try:s.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:confirmed=False
                if os.name!='nt':confirmed=self._posix_group_empty(s.proc.pid) and confirmed
            if s.job:
                try:s.job.close()
                except Exception:confirmed=False
        finally:
            with self.lock:
                if not confirmed:state='HOLD'
                s.state=state;self._event(s,{'type':state,'cleanup_confirmed':confirmed,'cleanup_scope':'Windows Job active process count' if os.name=='nt' else 'POSIX process group only; escaped processes excluded'});s.ended.set()

    def close(self):
        with self.lock:self.closed=True;s=self.session
        if s:
            self._finish(s,'stopped');s.ended.wait(7)
            for thread in s.threads:
                if thread is not threading.current_thread():thread.join(timeout=3)
