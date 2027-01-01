"""Host-only subscription CLI orchestration. Untrusted job JSON never authorizes execution."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib, json, os, pathlib, re, signal, stat, subprocess, tempfile, threading, time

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
    model_quota_binding_sha256:str|None=None

@dataclass(frozen=True)
class Provider:
    executable:str
    executable_sha256:str
    # host-controlled path to an independent, already-authorized read-only checkout
    workspaces:dict
    workspace_paths_exclusively_controlled:bool=False
    account_binding_sha256:str|None=None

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
    if type(job) is not dict or not {'id','provider','workspace','prompt','approval','cost_cap_usd'}<=set(job) or set(job)-{'id','provider','workspace','prompt','approval','cost_cap_usd','model'}:
        raise ValueError('invalid job schema')
    for k in ('id','provider','workspace','prompt'):
        if type(job[k]) is not str or not job[k].strip():raise ValueError('invalid '+k)
    if len(job['id'])>128 or len(job['workspace'])>128 or len(job['prompt'].encode())>MAX_PROMPT:
        raise ValueError('job too large')
    if job['provider'] not in {'dot','codex','claude','antigravity'}:raise ValueError('unknown provider')
    if job['approval'] is not True or type(job['cost_cap_usd']) is not int or job['cost_cap_usd']!=0:
        raise ValueError('explicit zero-cost approval required')
    if 'model' in job and (not isinstance(job['model'],str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}',job['model'])):raise ValueError('invalid model')
    return job

def _result(job,status,**fields):
    return {'id':job.get('id',''),'provider':job.get('provider',''),'status':status,**fields}

def run_jobs(jobs, *, providers=None, receipts=None, consume_receipt=None, private_sink=None, now=None, run=None, probe=probe_codex, model_roster=None):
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
    clock=(lambda:int(time.time())) if now is None else (lambda fixed=now:fixed)
    now=clock()
    ready=[]; out={}; used_workspaces=[]; seen_evidence=set()
    for j in jobs:
        jid=j['id']; provider=j['provider']
        if provider=='dot':
            out[jid]=_result(j,'DIRECT_DOT_REQUIRED',job_sha256=digest(j),model_calls=0)
            continue
        if provider!='codex':
            out[jid]=_result(j,'HOLD',reason='provider_safety_contract_unverified',model_calls=0)
            continue
        if 'model' in j:
            reason=model_eligibility(model_roster,provider,j['model'],clock(),cfg=providers.get(provider))
            if reason:
                out[jid]=_result(j,'HOLD',reason=reason,model_calls=0);continue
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
        if 'model' in j and receipt.model_quota_binding_sha256!=model_quota_binding(model_roster,provider,j['model']):
            out[jid]=_result(j,'HOLD',reason='model_quota_reservation_binding_missing',model_calls=0);continue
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
        ready.append((j,cfg,cwd,identity,receipt))
    def execute(item):
        j,cfg,cwd,identity,receipt=item
        launch_now=clock()
        if launch_now>=receipt.expires_epoch:
            return _result(j,"HOLD",reason="receipt_expired_before_launch",model_calls=0)
        if "model" in j:
            reason=model_eligibility(model_roster,j["provider"],j["model"],launch_now,cfg=cfg)
            if reason:return _result(j,"HOLD",reason=reason,model_calls=0)
        if identity!=_path_identity(cwd,directory=True) or not _check_provider(cfg):
            return _result(j,'HOLD',reason='workspace_or_executable_changed_before_launch',model_calls=0)
        args=[cfg.executable,'exec','--sandbox','read-only','--ephemeral','--ignore-user-config','--json','--cd',cwd]
        if 'model' in j:args.extend(['--model',j['model']])
        args.append('-')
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
                    private_sink=None, now=None, run=None, probe=probe_codex, model_roster=None):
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
                      consume_receipt=consume_receipt,private_sink=private_sink,now=now,run=run,probe=probe,model_roster=model_roster) if ready else {
                          'results':[],'parallel_jobs_dispatched':0}
    out.update({r['id']:r for r in dispatch['results']})
    return {'results':[out[jid] for jid in planned],
            'parallel_jobs_dispatched':dispatch['parallel_jobs_dispatched'],'paid_api_fallback':False}


def _is_sha(value):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{64}',value) is not None


def model_quota_binding(roster, provider, model):
    """Digest for a per-model quota reservation, bound to host-attested account and executable."""
    row=next(r for r in roster['providers'] if r.get('provider')==provider)
    return digest({'provider':provider,'model':model,'scope':row['quota_scope'],
                   'account_binding_sha256':row['account_binding_sha256'],
                   'executable_sha256':row['executable_sha256'],
                   'windows':sorted(row['quota_by_model'][model],key=lambda w:w['window_minutes'])})


def model_eligibility(roster, provider, model, now, max_age=300, cfg=None):
    """Trusted metadata is a launch precondition, never permission to spend or invoke."""
    if type(roster) is not dict or roster.get('schema')!='nol.live-model-roster.v1' or type(roster.get('providers')) is not list:
        return 'model_roster_missing'
    checked=roster.get('checked_at')
    if type(checked) is not int or type(now) is not int or not 0<=now-checked<=max_age:
        return 'model_roster_stale'
    rows=[r for r in roster['providers'] if isinstance(r,dict) and r.get('provider')==provider]
    if len(rows)!=1:return 'provider_not_uniquely_discovered'
    row=rows[0];models=row.get('models')
    observed=row.get('observed_at')
    if type(observed) is not int or not 0<=now-observed<=max_age or observed>checked:
        return 'provider_observation_stale'
    if row.get('authenticated') is not True:return 'authentication_unverified'
    if type(models) is not list or not all(type(x) is str for x in models) or len(models)!=len(set(models)):
        return 'model_list_unverified'
    if model not in models:return 'model_removed_or_unlisted'
    # Host must associate quota windows with the requested model. Missing/expired
    # windows are uncertainty, not evidence of zero cost or spare capacity.
    groups=row.get('quota_by_model')
    windows=groups.get(model) if isinstance(groups,dict) else None
    if type(windows) is not list or len(windows)!=2 or not all(type(w) is dict and type(w.get('window_minutes')) is int for w in windows) or {w.get('window_minutes') for w in windows}!={300,10080}:return 'quota_unverified'
    for window in windows:
        if type(window) is not dict:return 'quota_unverified'
        remaining=window.get('remaining_percent');reset=window.get('resets_at')
        if type(remaining) not in (int,float) or not 0<=remaining<=100 or type(reset) is not int:
            return 'quota_unverified'
        if reset<=now:return 'quota_snapshot_expired'
        if remaining<=0:return 'quota_exhausted'
    # Shared account/group percentages are advisory only. Until the host can
    # prove a model-specific reservation on the exact authenticated executable,
    # fail closed instead of treating the same bucket as multiple budgets.
    if row.get('quota_scope')!='host_verified_model_specific':return 'shared_quota_advisory_only'
    if not isinstance(cfg,Provider) or not _is_sha(cfg.account_binding_sha256) or row.get('account_binding_sha256')!=cfg.account_binding_sha256 or row.get('executable_sha256')!=cfg.executable_sha256 or not _check_provider(cfg):
        return 'provider_account_executable_binding_unverified'
    return None


def select_verified_model_candidates(roster, provider, now, cfg, explicit_model=None):
    if provider != "codex" or not isinstance(roster, dict) or not isinstance(cfg, Provider):
        return []
    rows=roster.get("providers")
    if type(rows) is not list: return []
    hits=[p for p in rows if type(p) is dict and p.get("provider")==provider]
    if len(hits)!=1: return []
    models=hits[0].get("models")
    if type(models) is not list or not all(type(mid) is str for mid in models): return []
    limit=MAX_JOBS

    def _valid(mid):
        if not isinstance(mid, str) or not mid or not re.search(r"\d", mid):
            return False
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}",mid) or not any(c.isdigit() for c in mid): return False
        if re.search(r"(?:^|[.-])latest(?:$|[.-])",mid,re.I): return False
        return model_eligibility(roster, provider, mid, now, cfg=cfg) is None

    def _ver_key(mid):
        parts = re.split(r"(\d+)", mid)
        return tuple((0, int(p)) if p.isdigit() else (1, p) for p in parts if p)

    if explicit_model is not None:
        if not isinstance(explicit_model, str) or explicit_model not in models:
            return []
        return [{"provider": provider, "model": explicit_model}] if _valid(explicit_model) else []

    eligible = [mid for mid in models if _valid(mid)]
    eligible.sort(key=_ver_key, reverse=True)
    return [{"provider": provider, "model": mid} for mid in eligible[:limit]]


def _save_checkpoint(path, value):
    """Atomic same-directory replacement; no prompt, stderr, stdout or tokens."""
    fd,tmp=tempfile.mkstemp(prefix='.nol-checkpoint-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            record={k:v for k,v in value.items() if k!='checkpoint_sha256'}
            record['checkpoint_sha256']=digest(record)
            f.write(canonical(record));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        if os.name=='posix':
            d=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(d)
            finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def run_checkpointed_model_job(job, candidates=None, *, checkpoint_path,
                               refresh_roster, issue_receipt, providers=None,
                               consume_receipt=None, private_sink=None, now=None,
                               run=None, probe=probe_codex):
    """Host-only sequential safe fallback. In-flight or uncertain turn never retries.

    The host owns checkpoint_path, refresh_roster and issue_receipt, and must ensure
    exclusive directory control. Evidence is still consumed atomically by run_jobs.
    The checkpoint records only digests and bounded statuses. An existing lock is
    always HOLD, even following a crash; recovery requires trusted operator review.
    """
    job=_validate_job(job)
    automatic=candidates is None
    if not automatic and (type(candidates) is not list or not 1<=len(candidates)<=MAX_JOBS):
        raise ValueError('invalid model candidate count')
    choices=[]
    for candidate in (candidates or []):
        if type(candidate) is not dict or set(candidate)!={'provider','model'}:
            raise ValueError('invalid model candidate')
        candidate_job={**job,**candidate}
        _validate_job(candidate_job)
        if candidate_job['provider']=='dot':raise ValueError('model fallback cannot invoke Dot')
        pair=(candidate['provider'],candidate['model'])
        if pair in choices:raise ValueError('duplicate model candidate')
        choices.append(pair)
    request_sha=digest({'job':job,'candidates':candidates})
    if not callable(refresh_roster) or not callable(issue_receipt) or not callable(consume_receipt):
        return {'status':'HOLD','reason':'trusted_checkpoint_host_missing','model_calls':0}
    path=pathlib.Path(checkpoint_path)
    if not path.is_absolute() or not _path_identity(path.parent,directory=True):
        return {'status':'HOLD','reason':'unsafe_checkpoint_directory','model_calls':0}
    if path.exists() and not _path_identity(path,directory=False):
        return {'status':'HOLD','reason':'unsafe_checkpoint_file','model_calls':0}
    lock=path.with_name(path.name+'.lock')
    try:
        fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
    except OSError:
        return {'status':'HOLD','reason':'checkpoint_locked_or_uncertain','model_calls':'unknown_no_retry'}
    try:
        if path.exists():
            try:
                if path.stat().st_size>MAX_OUTPUT:return {'status':'HOLD','reason':'checkpoint_too_large','model_calls':'unknown_no_retry'}
                prior=json.loads(path.read_bytes())
                check=prior.pop('checkpoint_sha256',None)
                if check!=digest(prior):return {'status':'HOLD','reason':'checkpoint_invalid_digest','model_calls':'unknown_no_retry'}
                if prior.get('schema')!='nol.model-checkpoint.v1' or prior.get('request_sha256')!=request_sha:
                    return {'status':'HOLD','reason':'checkpoint_request_mismatch','model_calls':'unknown_no_retry'}
                if prior.get('state')=='COMPLETED':
                    return {'status':'ALREADY_COMPLETED','checkpoint':prior,'model_calls':0}
                return {'status':'HOLD','reason':'checkpoint_existing_no_automatic_retry','model_calls':'unknown_no_retry'}
            except (OSError,ValueError,TypeError,AttributeError):
                return {'status':'HOLD','reason':'checkpoint_invalid','model_calls':'unknown_no_retry'}
        if automatic:
            try: snapshot=refresh_roster()
            except Exception: snapshot=None
            selected=select_verified_model_candidates(snapshot,job['provider'],int(time.time()) if now is None else now,(providers or {}).get(job['provider']),job.get('model'))
            if not selected:return {'status':'HOLD','reason':'no_verified_explicit_model_candidate','model_calls':0}
            choices=[(x['provider'],x['model']) for x in selected]
        record={'schema':'nol.model-checkpoint.v1','request_sha256':request_sha,'state':'PLANNED','attempts':[]}
        _save_checkpoint(path,record)
        clock=(lambda:int(time.time())) if now is None else (lambda:now)
        for provider,model in choices:
            attempt={**job,'provider':provider,'model':model}
            # A fresh probe per candidate prevents treating old cached eligibility
            # as a live health check. It never supplies approval or billing consent.
            try:roster=refresh_roster()
            except Exception:roster=None
            n=clock()
            reason=model_eligibility(roster,provider,model,n,cfg=(providers or {}).get(provider))
            info={'provider':provider,'model':model,'job_sha256':digest(attempt)}
            if reason:
                record['attempts'].append({**info,'result':'PRELAUNCH_HOLD','reason':reason,'model_calls':0})
                _save_checkpoint(path,record);continue
            try:receipt=issue_receipt(attempt,roster)
            except Exception:receipt=None
            if not isinstance(receipt,Receipt):
                record['attempts'].append({**info,'result':'PRELAUNCH_HOLD','reason':'fresh_receipt_missing','model_calls':0})
                _save_checkpoint(path,record);continue
            # Crash after this write is ambiguous, even if the CLI never started.
            record['state']='IN_FLIGHT'
            record['active']=info
            _save_checkpoint(path,record)
            try:
                result=run_jobs([attempt],providers=providers,receipts={attempt['id']:receipt},
                                consume_receipt=consume_receipt,private_sink=private_sink,
                                now=None if now is None else clock(),run=run,probe=probe,model_roster=roster)['results'][0]
            except Exception:
                record['state']='INDETERMINATE'
                _save_checkpoint(path,record)
                return {'status':'FAILED_OR_INDETERMINATE','reason':'dispatch_interrupted','model_calls':'unknown_no_retry','checkpoint':record}
            record.pop('active',None)
            safe_result={k:result[k] for k in ('status','reason','exit_code','private_output_sha256','model_calls') if k in result}
            record['attempts'].append({**info,'result':safe_result['status'],**{k:v for k,v in safe_result.items() if k!='status'}})
            if result.get('status')=='COMPLETED':
                record['state']='COMPLETED'
                _save_checkpoint(path,record)
                return {'status':'COMPLETED','checkpoint':record,'model_calls':result.get('model_calls')}
            if result.get('status')=='HOLD' and type(result.get('model_calls')) is int and result['model_calls']==0:
                record['state']='PLANNED'
                _save_checkpoint(path,record)
                continue
            record['state']='INDETERMINATE'
            _save_checkpoint(path,record)
            return {'status':'FAILED_OR_INDETERMINATE','checkpoint':record,'model_calls':'unknown_no_retry'}
        record['state']='HOLD'
        _save_checkpoint(path,record)
        return {'status':'HOLD','reason':'no_verified_model_can_launch','checkpoint':record,'model_calls':0}
    finally:
        # Do not remove any lock other than the one created exclusively above.
        try:lock.unlink()
        except OSError:pass
