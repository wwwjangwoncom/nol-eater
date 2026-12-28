"""Host-only subscription CLI orchestration. Untrusted job JSON never authorizes execution."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib, json, os, pathlib, subprocess, time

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

def _safe_env():
    # No model keys, token or arbitrary provider/base URL overrides are inherited.
    allowed={'PATH','HOME','USERPROFILE','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR',
             'LOCALAPPDATA','APPDATA','CODEX_HOME','XDG_CONFIG_HOME','XDG_DATA_HOME',
             'XDG_CACHE_HOME','LANG','LC_ALL','PATHEXT'}
    return {k:v for k,v in os.environ.items() if k.upper() in allowed}

def _check_provider(cfg):
    p=pathlib.Path(cfg.executable)
    if not p.is_absolute() or not p.is_file() or p.is_symlink():return False
    return file_sha(p)==cfg.executable_sha256

def probe_codex(cfg, run=subprocess.run):
    """Only harmless CLI local status/help, never invokes a model."""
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

def run_jobs(jobs, *, providers=None, receipts=None, consume_receipt=None, now=None, run=subprocess.run, probe=probe_codex):
    """Trusted-host API; receipts/config never accepted from user-supplied request.
    The host must authenticate each evidence ID, reserve quota and consume approval
    once using the mandatory atomic consume_receipt callback. In the absence of a verified host integration, HOLD.
    No fallback to paid APIs; no model calls to implement Dot jobs.
    """
    if type(jobs) is not list or not 1<=len(jobs)<=MAX_JOBS:raise ValueError('invalid job count')
    jobs=[_validate_job(j) for j in jobs]
    if len({j['id'] for j in jobs})!=len(jobs):raise ValueError('duplicate job ID')
    providers=providers or {}
    receipts=receipts or {}
    now=int(time.time()) if now is None else now
    ready=[]; out={}; used_workspaces=set(); seen_evidence=set()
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
        if not _check_provider(cfg):
            out[jid]=_result(j,'HOLD',reason='untrusted_executable',model_calls=0);continue
        cwd=cfg.workspaces.get(j['workspace'])
        if not cwd or not pathlib.Path(cwd).is_absolute() or not pathlib.Path(cwd).is_dir():
            out[jid]=_result(j,'HOLD',reason='unapproved_workspace',model_calls=0);continue
        cwd=str(pathlib.Path(cwd).resolve())
        if cwd in used_workspaces:
            out[jid]=_result(j,'HOLD',reason='workspace_not_independent',model_calls=0);continue
        if not probe(cfg,run=run).get('ok'):
            out[jid]=_result(j,'HOLD',reason='subscription_auth_probe_failed',model_calls=0);continue
        try:
            consumed=consume_receipt(receipt)
        except Exception:
            consumed=False
        if consumed is not True:
            out[jid]=_result(j,'HOLD',reason='approval_consumption_failed',model_calls=0);continue
        seen_evidence.add(receipt.evidence_id);used_workspaces.add(cwd)
        ready.append((j,cfg,cwd))
    def execute(item):
        j,cfg,cwd=item
        args=[cfg.executable,'exec','--sandbox','read-only','--ephemeral','--ignore-user-config','--json','--cd',cwd,'-']
        try:
            p=run(args,input=j['prompt'],cwd=cwd,env=_safe_env(),capture_output=True,text=True,
                  timeout=300,check=False)
        except (OSError,subprocess.SubprocessError):
            return _result(j,'FAILED_OR_INDETERMINATE',reason='native_cli_error',model_calls='unknown_no_retry')
        # Output must stay in the private host. Do not log command stdin, auth data or stdout.
        raw=p.stdout.encode('utf-8')
        if len(raw)>MAX_OUTPUT:
            return _result(j,'FAILED_OR_INDETERMINATE',reason='output_limit',model_calls='unknown_no_retry')
        events=[]
        try:
            for line in p.stdout.splitlines():
                if line.strip():events.append(json.loads(line))
        except ValueError:
            return _result(j,'FAILED_OR_INDETERMINATE',reason='non_jsonl_output',model_calls='unknown_no_retry')
        if p.returncode!=0 or not any(e.get('type')=='turn.completed' for e in events if isinstance(e,dict)):
            return _result(j,'FAILED_OR_INDETERMINATE',reason='turn_not_confirmed',model_calls='unknown_no_retry',exit_code=p.returncode)
        return _result(j,'COMPLETED',exit_code=0,private_output_sha256=hashlib.sha256(raw).hexdigest(),
                       private_events=events,model_calls='subscription_turn_confirmed')
    with ThreadPoolExecutor(max_workers=min(4,max(1,len(ready)))) as pool:
        for result in pool.map(execute,ready):out[result['id']]=result
    return {'results':[out[j['id']] for j in jobs],'parallel_jobs_dispatched':len(ready),
            'paid_api_fallback':False}

def run_routed_jobs(cases, *, providers=None, receipts=None, consume_receipt=None,
                    now=None, run=subprocess.run, probe=probe_codex):
    """Integrates the existing pure NOL route selector with the trusted host runner.
    NOL_NODE and DIRECT_DOT are returned as distinct host handoffs; only an
    exact matched OFFICIAL_CLI target may enter the native execution gate.
    """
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
                      consume_receipt=consume_receipt,now=now,run=run,probe=probe) if ready else {
                          'results':[],'parallel_jobs_dispatched':0}
    out.update({r['id']:r for r in dispatch['results']})
    return {'results':[out[jid] for jid in planned],
            'parallel_jobs_dispatched':dispatch['parallel_jobs_dispatched'],'paid_api_fallback':False}
