"""Host-only subscription CLI orchestration. Untrusted job JSON never authorizes execution."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib, json, os, pathlib, signal, stat, subprocess, threading, time

MAX_JOBS=8
MAX_PROMPT=32768
MAX_OUTPUT=2*1024*1024
def canonical(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def digest(x):
    return hashlib.sha256(canonical(x)).hexdigest()
def file_sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

@dataclass(frozen=True)
class Receipt:
    """Trusted host evidence, not part of CLI/MCP request. Fresh quota reserved per job."""
    job_sha256:str
    provider:str
    subscription_verified:bool
    auth_verified:bool
    quota_reserved:bool
    no_overage_verified:bool
    issued_epoch:int
    expires_epoch:int
    evidence_id:str

@dataclass(frozen=True)
class Provider:
    executable:str
    executable_sha256:str
    # host-controlled path to an independent, already-authorized read-only checkout
    workspaces:dict
    workspace_paths_exclusively_controlled:bool=False

def _safe_env():
    # No model keys, token or arbitrary provider/base URL overrides are inherited.
    allowed={'PATH','HOME','USERPROFILE','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR',
             'LOCALAPPDATA','APPDATA','CODEX_HOME','XDG_CONFIG_HOME','XDG_DATA_HOME',
             'XDG_CACHE_HOME','LANG','LC_ALL','PATHEXT'}
    return {k:v for k,v in os.environ.items() if k.upper() in allowed}

class OutputLimitExceeded(subprocess.SubprocessError):
    pass

def _bounded_run(args, *, env, timeout, stdin=None, input=None, cwd=None,
                 capture_output=True, text=True, check=False):
    """Bound combined pipe output during collection, not after allocating it."""
    proc=subprocess.Popen(args,env=env,cwd=cwd,
                          stdin=subprocess.PIPE if input is not None else stdin,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          start_new_session=(os.name=='posix'),shell=False)
    buffers=[bytearray(),bytearray()]
    lock=threading.Lock();overflow=threading.Event();failed=threading.Event()
    def terminate():
        try:
            if os.name=='posix':os.killpg(proc.pid,signal.SIGKILL)
            elif proc.poll() is None:proc.kill()
        except OSError:pass
    def reader(stream, target):
        try:
            while True:
                chunk=stream.read1(65536)
                if not chunk:break
                with lock:
                    remaining=MAX_OUTPUT-sum(map(len,buffers))
                    if len(chunk)>remaining:
                        overflow.set()
                        terminate()
                        break
                    target.extend(chunk)
        except OSError:
            failed.set()
        finally:
            stream.close()
    def writer():
        if input is not None:
            try:
                proc.stdin.write(input.encode('utf-8'));proc.stdin.flush()
            except (OSError,ValueError):pass
            finally:proc.stdin.close()
    readers=[threading.Thread(target=reader,args=(stream,buf),daemon=True)
             for stream,buf in zip((proc.stdout,proc.stderr),buffers)]
    for t in readers:t.start()
    w=threading.Thread(target=writer,daemon=True);w.start()
    deadline=time.monotonic()+timeout
    try:
        proc.wait(timeout=max(0.01,deadline-time.monotonic()))
        for t in readers:t.join(max(0,deadline-time.monotonic()))
        if any(t.is_alive() for t in readers):
            terminate()
            raise subprocess.TimeoutExpired(args,timeout)
        if overflow.is_set():raise OutputLimitExceeded('combined output limit exceeded')
        if failed.is_set():raise subprocess.SubprocessError('pipe read failed')
        try:
            stdout,stderr=(bytes(b).decode('utf-8') for b in buffers)
        except UnicodeDecodeError as exc:
            raise subprocess.SubprocessError('invalid UTF-8 CLI output') from exc
        return subprocess.CompletedProcess(args,proc.returncode,stdout,stderr)
    finally:
        if proc.poll() is None or any(t.is_alive() for t in readers):
            terminate()
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:pass

def _path_identity(path, *, directory):
    """Reject all symlink/reparse components, capture identities for rechecks."""
    p=pathlib.Path(path)
    if not p.is_absolute() or '..' in p.parts:return None
    identities=[]
    try:
        for part in reversed([p,*p.parents]):
            info=part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400):
                return None
            identities.append((info.st_dev,info.st_ino,info.st_mode))
        if directory != stat.S_ISDIR(info.st_mode):return None
        if not directory and not stat.S_ISREG(info.st_mode):return None
        return tuple(identities)
    except (OSError,ValueError):return None

def _check_provider(cfg):
    p=pathlib.Path(cfg.executable)
    identity=_path_identity(p,directory=False)
    if identity is None:return False
    try:return file_sha(p)==cfg.executable_sha256 and identity==_path_identity(p,directory=False)
    except OSError:return False

def probe_codex(cfg, run=None):
    """Only harmless CLI local status/help, never invokes a model."""
    run=run or _bounded_run
    if not _check_provider(cfg):return {'ok':False,'reason':'untrusted_executable'}
    kwargs={'env':_safe_env(),'capture_output':True,'text':True,'timeout':20,'check':False,'stdin':subprocess.DEVNULL}
    try:
        version=run([cfg.executable,'--version'],**kwargs)
        auth=run([cfg.executable,'login','status'],**kwargs)
        help_=run([cfg.executable,'exec','--help'],**kwargs)
    except (OSError,subprocess.SubprocessError):return {'ok':False,'reason':'probe_failed'}
    combined=(auth.stdout+'\n'+auth.stderr).strip()
    flags=all(f in help_.stdout for f in ('--sandbox','--ephemeral','--ignore-user-config','--json'))
    return {'ok': version.returncode==0 and auth.returncode==0 and
                  'Logged in using ChatGPT' in combined and help_.returncode==0 and flags,
            'version':version.stdout.strip()[:200],'chatgpt_auth':auth.returncode==0 and
                  'Logged in using ChatGPT' in combined,
            'safe_flags':flags,'quota_verified':False,'no_overage_verified':False}

def _validate_job(job):
    if type(job) is not dict or set(job)!={'id','provider','workspace','prompt','approval','cost_cap_usd'}:
        raise ValueError('invalid job schema')
    for k in ('id','provider','workspace','prompt'):
        if type(job[k]) is not str or not job[k].strip():raise ValueError('invalid '+k)
    if len(job['id'])>128 or len(job['workspace'])>128 or len(job['prompt'].encode())>MAX_PROMPT:
        raise ValueError('job too large')
    if job['provider'] not in {'dot','codex','claude','antigravity'}:raise ValueError('unknown provider')
    if job['approval'] is not True or type(job['cost_cap_usd']) is not int or job['cost_cap_usd']!=0:
        raise ValueError('explicit zero-cost approval required')
    return job

def _result(job,status,**fields):
    return {'id':job.get('id',''),'provider':job.get('provider',''),'status':status,**fields}

def run_jobs(jobs, *, providers=None, receipts=None, consume_receipt=None, private_sink=None, now=None, run=None, probe=probe_codex):
    """Trusted-host API; receipts/config never accepted from user-supplied request.
    The host must authenticate each evidence ID, reserve quota and consume approval
    once using the mandatory atomic consume_receipt callback. In the absence of a verified host integration, HOLD.
    No fallback to paid APIs; no model calls to implement Dot jobs.
    """
    if type(jobs) is not list or not 1<=len(jobs)<=MAX_JOBS:raise ValueError('invalid job count')
    jobs=[_validate_job(j) for j in jobs]
    if len({j['id'] for j in jobs})!=len(jobs):raise ValueError('duplicate job ID')
    run=run or _bounded_run
    providers=providers or {}
    receipts=receipts or {}
    now=int(time.time()) if now is None else now
    ready=[]; out={}; used_workspaces=[]; seen_evidence=set()
    for j in jobs:
        jid=j['id']; provider=j['provider']
        if provider=='dot':
            out[jid]=_result(j,'DIRECT_DOT_REQUIRED',job_sha256=digest(j),model_calls=0)
            continue
        if provider!='codex':
            out[jid]=_result(j,'HOLD',reason='provider_safety_contract_unverified',model_calls=0)
            continue
        cfg=providers.get(provider); receipt=receipts.get(jid)
        if not isinstance(cfg,Provider) or not isinstance(receipt,Receipt) or not callable(consume_receipt):
            out[jid]=_result(j,'HOLD',reason='trusted_host_approval_or_provider_missing',model_calls=0);continue
        if not (receipt.job_sha256==digest(j) and receipt.provider==provider and
                receipt.subscription_verified is True and receipt.auth_verified is True and
                receipt.quota_reserved is True and receipt.no_overage_verified is True and
                0<=now-receipt.issued_epoch<=300 and now<receipt.expires_epoch and
                receipt.expires_epoch-receipt.issued_epoch<=300 and
                receipt.evidence_id and receipt.evidence_id not in seen_evidence):
            out[jid]=_result(j,'HOLD',reason='receipt_invalid_or_stale',model_calls=0);continue
        if cfg.workspace_paths_exclusively_controlled is not True:
            out[jid]=_result(j,'HOLD',reason='exclusive_path_control_not_verified',model_calls=0);continue
        if not _check_provider(cfg):
            out[jid]=_result(j,'HOLD',reason='untrusted_executable',model_calls=0);continue
        cwd=cfg.workspaces.get(j['workspace'])
        identity=_path_identity(cwd,directory=True) if cwd else None
        if identity is None:
            out[jid]=_result(j,'HOLD',reason='unapproved_workspace',model_calls=0);continue
        cwd=str(pathlib.Path(cwd))
        ancestry=tuple(x[:2] for x in identity)
        if any(ancestry[:len(other)]==other or other[:len(ancestry)]==ancestry
               for other in used_workspaces):
            out[jid]=_result(j,'HOLD',reason='workspace_not_independent',model_calls=0);continue
        if not probe(cfg,run=run).get('ok'):
            out[jid]=_result(j,'HOLD',reason='subscription_auth_probe_failed',model_calls=0);continue
        if identity!=_path_identity(cwd,directory=True):
            out[jid]=_result(j,'HOLD',reason='workspace_changed_before_approval',model_calls=0);continue
        try:
            consumed=consume_receipt(receipt)
        except Exception:
            consumed=False
        if consumed is not True:
            out[jid]=_result(j,'HOLD',reason='approval_consumption_failed',model_calls=0);continue
        seen_evidence.add(receipt.evidence_id);used_workspaces.append(ancestry)
        ready.append((j,cfg,cwd,identity))
    def execute(item):
        j,cfg,cwd,identity=item
        if identity!=_path_identity(cwd,directory=True) or not _check_provider(cfg):
            return _result(j,'HOLD',reason='workspace_or_executable_changed_before_launch',model_calls=0)
        args=[cfg.executable,'exec','--sandbox','read-only','--ephemeral','--ignore-user-config','--json','--cd',cwd,'-']
        try:
            p=run(args,input=j['prompt'],cwd=cwd,env=_safe_env(),capture_output=True,text=True,
                  timeout=300,check=False)
        except OutputLimitExceeded:
            return _result(j,'FAILED_OR_INDETERMINATE',reason='output_limit',model_calls='unknown_no_retry')
        except (OSError,subprocess.SubprocessError):
            return _result(j,'FAILED_OR_INDETERMINATE',reason='native_cli_error',model_calls='unknown_no_retry')
        # Output must stay in the private host. Do not log command stdin, auth data or stdout.
        raw=p.stdout.encode('utf-8')
        if len(raw)+len(p.stderr.encode('utf-8'))>MAX_OUTPUT:
            return _result(j,'FAILED_OR_INDETERMINATE',reason='output_limit',model_calls='unknown_no_retry')
        events=[]
        try:
            for line in p.stdout.splitlines():
                if line.strip():events.append(json.loads(line))
        except ValueError:
            return _result(j,'FAILED_OR_INDETERMINATE',reason='non_jsonl_output',model_calls='unknown_no_retry')
        if p.returncode!=0 or not any(e.get('type')=='turn.completed' for e in events if isinstance(e,dict)):
            return _result(j,'FAILED_OR_INDETERMINATE',reason='turn_not_confirmed',model_calls='unknown_no_retry',exit_code=p.returncode)
        output_sha=hashlib.sha256(raw).hexdigest()
        if private_sink is not None:
            try:private_sink(j['id'],events)
            except Exception:
                return _result(j,'FAILED_OR_INDETERMINATE',reason='private_sink_failed',
                               private_output_sha256=output_sha,model_calls='subscription_turn_confirmed_no_retry')
        return _result(j,'COMPLETED',exit_code=0,private_output_sha256=output_sha,
                       model_calls='subscription_turn_confirmed')
    with ThreadPoolExecutor(max_workers=min(4,max(1,len(ready)))) as pool:
        for result in pool.map(execute,ready):out[result['id']]=result
    return {'results':[out[j['id']] for j in jobs],'parallel_jobs_dispatched':len(ready),
            'paid_api_fallback':False}

def run_routed_jobs(cases, *, providers=None, receipts=None, consume_receipt=None,
                    private_sink=None, now=None, run=None, probe=probe_codex):
    """Integrates the existing pure NOL route selector with the trusted host runner.
    NOL_NODE and DIRECT_DOT are returned as distinct host handoffs; only an
    exact matched OFFICIAL_CLI target may enter the native execution gate.
    """
    if __package__:
        from .agent_cli_route import choose
    else:
        from agent_cli_route import choose
    if type(cases) is not list or not 1<=len(cases)<=MAX_JOBS:raise ValueError('invalid cases')
    planned=[]; out={}; ready=[]; ids=set()
    for case in cases:
        if type(case) is not dict or set(case)!={'routing','job'}:raise ValueError('invalid case')
        job=_validate_job(case['job']);jid=job['id']
        if jid in ids:raise ValueError('duplicate job ID')
        ids.add(jid)
        decision=choose(case['routing']);planned.append(jid)
        route=decision['route'];selected=decision['selected']
        if route=='OFFICIAL_CLI' and selected==job['provider']:
            ready.append(job)
        elif route=='DIRECT_DOT' and job['provider']=='dot':
            out[jid]=_result(job,'DIRECT_DOT_REQUIRED',job_sha256=digest(job),model_calls=0)
        elif route=='NOL_NODE':
            out[jid]=_result(job,'NOL_NODE_REQUIRED',verified_node_candidate=selected,
                             model_calls=0,advisory_only=True)
        else:
            out[jid]=_result(job,'HOLD',reason='route_not_authorized_or_target_mismatch',model_calls=0)
    dispatch=run_jobs(ready,providers=providers,receipts=receipts,
                      consume_receipt=consume_receipt,private_sink=private_sink,now=now,run=run,probe=probe) if ready else {
                          'results':[],'parallel_jobs_dispatched':0}
    out.update({r['id']:r for r in dispatch['results']})
    return {'results':[out[jid] for jid in planned],
            'parallel_jobs_dispatched':dispatch['parallel_jobs_dispatched'],'paid_api_fallback':False}
