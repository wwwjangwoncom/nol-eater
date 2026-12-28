"""Operator-approved read-only official catalog metadata adapter; Windows fixed locations only."""
import hashlib,json,math,os,pathlib,queue,re,subprocess,threading,time
from agent_catalog_refresh import run,NODE,SOURCES
TOKEN=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
MAX_OUTPUT=2*1024*1024
def ms():return int(time.time()*1000)
def h(raw):return hashlib.sha256(raw).hexdigest()
def safe(x):return isinstance(x,str) and TOKEN.fullmatch(x) is not None
def file_hash(p):
    x=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):x.update(b)
    return x.hexdigest()
def clean_env():
    # No API-key/override route: auth remains official existing subscription client only.
    deny={'OPENAI_API_KEY','ANTHROPIC_API_KEY','GEMINI_API_KEY','GOOGLE_API_KEY','OPENAI_BASE_URL','ANTHROPIC_BASE_URL','GOOGLE_APPLICATION_CREDENTIALS','CODEX_HOME','OPENAI_ORG_ID','OPENAI_PROJECT_ID','ANTIGRAVITY_API_KEY','MODEL_PROVIDER'}
    return {k:v for k,v in os.environ.items() if k.upper() not in deny}
def cmd(exe,args,seconds=25):
    try:
        p=subprocess.run([str(exe),*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=clean_env(),timeout=seconds,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode!=0 or len(p.stdout)>MAX_OUTPUT:return None
        return p.stdout
    except (OSError,subprocess.TimeoutExpired):return None
def agy_path():
    # Only official known installation path, not PATH or caller-supplied executable.
    candidate=pathlib.Path(os.environ.get('LOCALAPPDATA',''))/'agy/bin/agy.exe'
    if candidate.is_file() and candidate.is_absolute() and candidate.resolve()==candidate:return candidate
    return None
def codex_path():
    # Query installed package identity, resolving changes after official updates.
    ps=pathlib.Path(r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe')
    raw=cmd(ps,['-NoProfile','-NonInteractive','-Command',"(Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1).InstallLocation"],15)
    if not raw:return None
    p=pathlib.Path(raw.decode('utf-8','replace').strip())
    if not re.fullmatch(r'C:\\Program Files\\WindowsApps\\OpenAI\.Codex_[0-9.]+_(?:x64|arm64)__2p2nqsd0c76g0',str(p),re.I):return None
    candidate=p/'app/resources/codex.exe'
    if candidate.is_file() and candidate.resolve()==candidate:return candidate
    return None
def blank(pid):return dict(provider=pid,source=SOURCES[pid],observed_at=ms(),binary_version=None,binary_sha256=None,source_sha256=None,catalog_complete=False,source_verified=False,authenticated=None,overage_disabled=None,models=[],quotas=[])
def version(raw):
    if not raw:return None
    parts=raw.decode('utf-8','replace').strip().split();v=parts[-1] if parts else None
    return v if safe(v) else None
def model(mid,route=None,efforts=None,default=None,groups=None):
    return dict(id=mid,route_id=route or mid,efforts=efforts or [],default_effort=default,listed=True,route_verified=False,quota_group_ids=groups or [])
def agy_models(raw):
    # Official current output tab-separated ID and display title, not an ID allowlist.
    rows=[];seen=set()
    for line in raw.decode('utf-8').splitlines():
        if not line.strip():continue
        cells=line.split('\t')
        if len(cells)!=2 or not safe(cells[0]) or not cells[1].strip() or cells[0] in seen:raise ValueError('unexpected AGY listing format')
        mid=cells[0];seen.add(mid)
        # Only effort labels explicitly present at end of ID. Metadata remains not proof of route.
        m=re.search(r'-(low|medium|high|xhigh|max|none)$',mid)
        ef=[m.group(1)] if m else []
        groups=[] # known family aliases, never per-model separate quota.
        if 'orchestrator' not in mid.lower():
            if mid.startswith('gemini-'):groups=['gemini-weekly','gemini-5h']
            elif mid.startswith(('claude-','gpt-')):groups=['thirdparty-weekly','thirdparty-5h']
        rows.append(model(mid,efforts=ef,default=ef[0] if ef else None,groups=groups))
    if not rows or len(rows)>256:raise ValueError('empty or excessive AGY listing')
    return rows
def agy_quotas(raw,at):
    if not raw:return []
    j=json.loads(raw.decode('utf-8'))
    if j.get('status',j.get('command',{}).get('status'))!='SUCCESS':return []
    aliases={'Gemini Models':{'gemini-weekly':'gemini-weekly','gemini-5h':'gemini-5h'},'Claude and GPT models':{'3p-weekly':'thirdparty-weekly','3p-5h':'thirdparty-5h'}}
    out=[];seen=set()
    for g in j.get('command',{}).get('data',{}).get('groups',[]):
        for b in g.get('buckets',[]):
            k=aliases.get(g.get('name'),{}).get(b.get('id'));r=b.get('remaining_fraction')
            if k is None:continue
            if k in seen:raise ValueError('duplicate quota')
            seen.add(k)
            if type(r) not in (int,float) or not math.isfinite(r) or not 0<=r<=1 or b.get('disabled') is True:continue
            out.append(dict(group_id=k,observed_at=at,remaining_bp=math.floor(r*10000),evidence_sha256=h(raw),verified=True))
    return out
def agy_snapshot():
    out=blank('antigravity');exe=agy_path()
    if not exe:return out
    settings=json.dumps({'useG1Credits':False,'modelProvider':''},separators=(',',':'));prefix=['--settings',settings]
    try:
        out['binary_sha256']=file_hash(exe);out['binary_version']=version(cmd(exe,['--version']))
        raw=cmd(exe,prefix+['models']);quota=cmd(exe,prefix+['usage','--json']);at=ms();out['observed_at']=at
        if raw and out['binary_version']:
            out.update(source_sha256=h(raw),models=agy_models(raw),catalog_complete=True,source_verified=True,authenticated=True)
        out['quotas']=agy_quotas(quota,at)
        # Session override for these metadata commands only is not proof of future model spend.
        out['overage_disabled']=None
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.TimeoutExpired):out.update(catalog_complete=False,source_verified=False,models=[],quotas=[])
    return out
def rpc(exe):
    p=subprocess.Popen([str(exe),'app-server','--listen','stdio://'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=clean_env(),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    q=queue.Queue(maxsize=256)
    def reader():
        try:
            for line in p.stdout:
                if len(line)>MAX_OUTPUT:raise ValueError('oversize RPC')
                q.put_nowait(json.loads(line.decode('utf-8')))
        except Exception:pass
    threading.Thread(target=reader,daemon=True).start()
    def send(obj):
        raw=json.dumps(obj,separators=(',',':')).encode()+b'\n';p.stdin.write(raw);p.stdin.flush()
    def ask(i,method,params):
        send(dict(jsonrpc='2.0',id=i,method=method,params=params));until=time.monotonic()+20
        while time.monotonic()<until:
            try:r=q.get(timeout=max(0.01,until-time.monotonic()))
            except queue.Empty:return None
            if r.get('id')==i:return r.get('result')
        return None
    try:
        if ask(1,'initialize',{'clientInfo':{'name':'nol-catalog-refresh','version':'1.0'}}) is None:return None,None
        send({'jsonrpc':'2.0','method':'initialized','params':{}})
        listing=ask(2,'model/list',{'limit':100,'includeHidden':False})
        quota=ask(3,'account/rateLimits/read',{})
        # One bounded page, no invented complete result if pagination remains.
        return listing,quota
    finally:
        try:p.terminate();p.wait(timeout=5)
        except (OSError,subprocess.TimeoutExpired):
            try:p.kill();p.wait(timeout=5)
            except (OSError,subprocess.TimeoutExpired):pass
def rpc_hash(x):return h(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())
def codex_models(r):
    if type(r) is not dict or r.get('nextCursor') not in (None,False,'') or not isinstance(r.get('data'),list):raise ValueError('incomplete model list')
    out=[];seen=set()
    for x in r['data']:
        mid=x.get('id');route=x.get('model')
        if not safe(mid) or not safe(route) or mid in seen:raise ValueError('invalid model ID')
        if x.get('hidden') is True:continue
        seen.add(mid)
        ef=[e.get('reasoningEffort') for e in x.get('supportedReasoningEfforts',[])]
        if any(not safe(e) for e in ef) or len(set(ef))!=len(ef):raise ValueError('invalid effort')
        default=x.get('defaultReasoningEffort')
        if default is not None and default not in ef:raise ValueError('unlisted default effort')
        out.append(model(mid,route,ef,default,['codex-primary','codex-secondary']))
    if not out or len(out)>256:raise ValueError('empty or excessive models')
    return out
def codex_quotas(r,at):
    if type(r) is not dict:return []
    b=r.get('rateLimitsByLimitId',{}).get('codex') or r.get('rateLimits')
    if type(b) is not dict or b.get('limitId') not in ('codex',None):return []
    result=[]
    for k in ('primary','secondary'):
        x=b.get(k)
        if not isinstance(x,dict):continue
        u=x.get('usedPercent')
        if type(u) not in (int,float) or not math.isfinite(u) or not 0<=u<=100:continue
        result.append(dict(group_id='codex-'+k,observed_at=at,remaining_bp=math.floor((100-u)*100),evidence_sha256=rpc_hash(r),verified=True))
    return result
def codex_snapshot():
    out=blank('codex');exe=codex_path()
    if not exe:return out
    try:
        out['binary_sha256']=file_hash(exe);out['binary_version']=version(cmd(exe,['--version']))
        # Status may be official stderr; capture privately, export only verified boolean.
        a=subprocess.run([str(exe),'login','status'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=clean_env(),timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        status=(a.stdout+b'\n'+a.stderr).lower()
        out['authenticated']=True if a.returncode==0 and b'logged in using chatgpt' in status and len(status)<=MAX_OUTPUT else None
        l,q=rpc(exe);at=ms();out['observed_at']=at
        if l and out['binary_version']:
            out.update(source_sha256=rpc_hash(l),models=codex_models(l),catalog_complete=True,source_verified=True)
        out['quotas']=codex_quotas(q,at)
        out['overage_disabled']=None
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.TimeoutExpired):out.update(catalog_complete=False,source_verified=False,models=[],quotas=[])
    return out
def refresh(operator_approved=False):
    if operator_approved is not True:raise PermissionError('explicit operator metadata refresh approval required')
    if os.name!='nt':raise RuntimeError('trusted Windows host paths only')
    return [agy_snapshot(),codex_snapshot(),blank('claude'),blank('gemini')]
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser(description='Read-only official model metadata; no model turns')
    a.add_argument('--approved-metadata-refresh',action='store_true');args=a.parse_args()
    snapshots=refresh(args.approved_metadata_refresh)
    now=ms();print(json.dumps({'snapshots':snapshots,'result':run(NODE,{'as_of':now,'prior':[],'current':snapshots})},ensure_ascii=False,sort_keys=True,separators=(',',':')))