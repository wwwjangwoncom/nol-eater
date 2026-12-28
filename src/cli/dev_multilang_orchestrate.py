"""Public-safe, bounded NOL four-language planning + fixed local fixture runner.
No arbitrary command/prompt/path inputs. No external/model invocation.
"""
import concurrent.futures as cf
import hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

NODE='dev.multilang.orchestrate.v1'
IDS={NODE:'Plan four isolated language slots and explicitly run fixed offline backend fixtures'}
BASE='0bedaf48d93a930d0009c0b54d308a21172de392'
GRADER='16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208'
ROOT=Path(__file__).resolve().parents[2]
PINS={'src/grader/grader_worker.mjs':GRADER,'src/cli/registry.json':'112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87','src/cli/native/nol_rust.rs':'1565338830e4a1f5adcfdf7dda16704be71aca17be06cbe50fcdb6626c07548e','src/cli/native/nol_cpp.cpp':'68844186de95bdeecd3c7a87b8e56ddbf0eb90a676928b7bede84ea6fa15fd1e'}
LANGS=('python','javascript','rust','cpp')
LABELS={'python':'Python','javascript':'JavaScript','rust':'Rust','cpp':'C++'}
PREFIXES={'codex':['codex','exec'],'claude':['claude','-p'],'antigravity':['agy','--print'],'gemini':['gemini','-p']}
# Independent fixture input and expected results; no caller-provided code, flags or prompts.
FIXTURES=(('demo.add_one.v1','+',21.0,1.0,22),('demo.double.v1','*',21.0,2.0,42))

def sha(x):return hashlib.sha256(x if isinstance(x,bytes) else x.encode('utf-8')).hexdigest()
def canonical(x,ascii=False):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=ascii,allow_nan=False)
def require(x,msg='Invalid bounded orchestrator input'):
    if not x:raise ValueError(msg)
def exact(x,keys):require(type(x) is dict and set(x)==set(keys),'Unexpected or missing fields')
def hex64(x):return type(x) is str and re.fullmatch(r'[a-f0-9]{64}',x) is not None

def check_baseline():
    for name,h in PINS.items():
        p=ROOT/name
        try:
            valid=p.is_file() and not p.is_symlink() and sha(p.read_bytes())==h
        except OSError: valid=False
        require(valid,'Protected baseline pin mismatch')
    return dict(PINS)

def validate_route(r):
    if r is None:return None
    exact(r,['route','selected','reasons','alternatives','next_fallback','evidence_scope','advisory_only','external_actions','extra_llm_calls','result_sha256'])
    require(r['route'] in ('NOL_NODE','DIRECT_DOT','OFFICIAL_CLI','HOLD') and r['advisory_only'] is True and type(r['extra_llm_calls']) in (int,float) and r['extra_llm_calls']==0 and type(r['external_actions']) in (int,float) and r['external_actions']==0 and hex64(r['result_sha256']))
    body={k:v for k,v in r.items() if k!='result_sha256'}
    # NOL JSON ingress deliberately parses numbers as binary64. Route contracts emit these
    # exact integer counters; normalize only the two strict zero counters for the source hash.
    body['extra_llm_calls']=0;body['external_actions']=0
    require(sha(canonical(body,True))==r['result_sha256'],'Routing evidence hash mismatch')
    if r['route']=='OFFICIAL_CLI':require(r['selected'] in PREFIXES,'Unknown official provider')
    if r['route']=='HOLD':require(r['selected'] is None)
    if r['route']=='DIRECT_DOT':require(r['selected']=='dot')
    if r['route']=='NOL_NODE':require(type(r['selected']) is str and re.fullmatch(r'[a-z][a-z0-9_.-]{1,120}\.v1',r['selected']) is not None and r['selected']!=NODE,'Invalid route target')
    return {'route':r['route'],'selected':r['selected'],'evidence_sha256':r['result_sha256'],'caller_attested_only':True}

def prepare(data):
    exact(data,['mode','task_profile','baseline','permissions','routing_evidence'])
    mode=data['mode'];profile=data['task_profile'];require(mode in ('plan','fixture_execute','cli_dispatch_plan') and profile in ('backend_fixture_validation','multilang_implementation'))
    require(mode!='fixture_execute' or profile=='backend_fixture_validation','Only fixed backend fixtures can execute')
    require(mode!='cli_dispatch_plan' or profile=='multilang_implementation','CLI planning requires implementation profile')
    base=data['baseline'];exact(base,['commit','grader_sha256']);require(base['commit']==BASE and base['grader_sha256']==GRADER,'Frozen baseline required')
    p=data['permissions'];exact(p,['local_read','local_temp_write','local_subprocess','official_cli_plan','model_cli_execute','max_additional_spend_usd'])
    require(all(type(p[k]) is bool for k in p if k!='max_additional_spend_usd') and type(p['max_additional_spend_usd']) in (int,float) and p['max_additional_spend_usd']==0 and p['model_cli_execute'] is False,'No paid or model execution authorized by this node')
    p={**p,'max_additional_spend_usd':0}
    exact(data['routing_evidence'],LANGS);routes={k:validate_route(data['routing_evidence'][k]) for k in LANGS}
    slots=[]
    for k in LANGS:
        r=routes[k]
        slot={'slot_id':'slot.'+k,'language':LABELS[k],'backend':k,'independent_output_scope':'temporary-slot/'+k,'proposed_isolated_worktree_label':'work/'+k,'prerequisites':[],'route_evidence':r,'dispatch':None,'implementation_status':'hold_missing_routing_evidence' if profile=='multilang_implementation' and r is None else 'plan_only'}
        if mode=='cli_dispatch_plan':
            if p['official_cli_plan'] and p['local_read'] and r and r['route']=='OFFICIAL_CLI':
                # Command prefix is an allowlisted advisory plan only, not a prompt or invocation.
                slot['dispatch']={'official_provider':r['selected'],'argv_prefix':PREFIXES[r['selected']],'execution':'hold_for_separate_current_authorization_and_verified_cli_availability','shell':False,'max_additional_spend_usd':0}
            else:slot['implementation_status']='hold_missing_routing_or_permissions'
        slots.append(slot)
    reasons=[]
    if not p['local_read']:reasons.append('LOCAL_READ_NOT_AUTHORIZED')
    if mode=='fixture_execute':
        if not p['local_temp_write']:reasons.append('TEMP_WRITE_NOT_AUTHORIZED')
        if not p['local_subprocess']:reasons.append('LOCAL_SUBPROCESS_NOT_AUTHORIZED')
    if mode=='cli_dispatch_plan' and not p['official_cli_plan']:reasons.append('OFFICIAL_CLI_PLAN_NOT_AUTHORIZED')
    body={'node_id':NODE,'task_profile':profile,'mode':mode,'protected_baseline':base,'permissions':p,'slots':slots,'execution_blockers':reasons,'parallel_slots':4,'merge_policy':'verify each isolated result and compare contracts; never modify protected main','actual_cli_model_invocation':False,'extra_llm_calls':0,'additional_cost_usd':0,'external_actions':0}
    return {**body,'plan_sha256':sha(canonical(body))}

class FixtureError(Exception):pass

def env():
    # No API keys, tokens or arbitrary caller env are passed through.
    keep=('PATH','SystemRoot','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','HOME','USERPROFILE','LANG','LC_ALL','RUSTUP_HOME','CARGO_HOME','INCLUDE','LIB','LIBPATH','VCINSTALLDIR','VCToolsInstallDir','WindowsSdkDir','WindowsSDKVersion','UniversalCRTSdkDir','UCRTVersion','VSINSTALLDIR','COMSPEC')
    return {**{k:os.environ[k] for k in keep if k in os.environ},'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1','CARGO_NET_OFFLINE':'true'}

def fixed_jobs():
    base=check_baseline();origin=time.monotonic_ns();barrier=threading.Barrier(4);expected=[{'node_id':n,'result':out,'result_sha256':sha(str(out))} for n,op,v,x,out in FIXTURES]
    def now():return round((time.monotonic_ns()-origin)/1e6,3)
    def worker(k,folder):
        intervals=[];raw_hashes=[];rows=[];barrier.wait(timeout=15);started=now();tool='python' if k=='python' else ('node' if k=='javascript' else 'rustc' if k=='rust' else 'g++')
        exe=sys.executable if k=='python' else shutil.which(tool)
        if k=='cpp' and exe is None:
            # Fixed alternate compiler names only; the caller must initialize the trusted
            # official Developer Shell externally if MSVC is installed but not on PATH.
            alternatives=('clang++','cl.exe') if os.name=='nt' else ('clang++',)
            for candidate in alternatives:
                candidate_exe=shutil.which(candidate)
                if candidate_exe is not None: tool,exe=candidate,candidate_exe;break
        if exe is None:return {'slot_id':'slot.'+k,'status':'unsupported_tool_missing','tool':tool,'start_ms':started,'end_ms':now(),'process_intervals':[],'fixtures':[],'error_code':'TOOL_NOT_FOUND'}
        def invoke(argv,label,timeout):
            try:
                proc=subprocess.Popen(argv,cwd=folder,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,env=env())
                start=now()
                try: out,err=proc.communicate(timeout=timeout)
                except subprocess.TimeoutExpired:proc.kill();proc.communicate();raise FixtureError('TIMEOUT')
                finally: intervals.append({'phase':label,'start_ms':start,'end_ms':now()})
            except OSError:raise FixtureError('SPAWN_FAILED') from None
            if proc.returncode!=0:raise FixtureError('NONZERO_EXIT')
            if len(out)>65536 or len(err)>65536:raise FixtureError('OUTPUT_LIMIT')
            raw_hashes.append({'phase':label,'stdout_sha256':sha(out)})
            return out.decode('utf-8')
        try:
            binary=folder/('fixture.exe' if os.name=='nt' else 'fixture')
            if k=='rust':invoke([exe,'--edition=2021','-O',str(ROOT/'src/cli/native/nol_rust.rs'),'-o',str(binary)],'compile',90)
            if k=='cpp':
                if tool=='cl.exe':invoke([exe,'/nologo','/EHsc','/std:c++17','/O2','/fp:precise','/Fo:'+str(folder/'fixture.obj'),'/Fe:'+str(binary),str(ROOT/'src/cli/native/nol_cpp.cpp')],'compile',90)
                else:invoke([exe,'-std=c++17','-O2','-fno-fast-math',str(ROOT/'src/cli/native/nol_cpp.cpp'),'-o',str(binary)],'compile',90)
            for n,op,v,operand,out in FIXTURES:
                payload=canonical({'version':'1.0.0','value':v})
                if k in ('python','javascript'):
                    argv=[exe,'-B',str(ROOT/'nol.py'),'run',n,'--input',payload] if k=='python' else [exe,str(ROOT/'nol.mjs'),'run',n,'--input',payload]
                    j=json.loads(invoke(argv,n,20));require(j['node_id']==n and j['result']['type']=='number' and j['result']['value']==out and j['result_sha256']==sha(str(out)) and j['extra_llm_calls']==0,'Fixture mismatch')
                else:
                    response=invoke([str(binary),op,struct.pack('>d',v).hex(),struct.pack('>d',operand).hex()],n,20).strip();require(response==struct.pack('>d',out).hex(),'Fixture mismatch')
                rows.append({'node_id':n,'result':out,'result_sha256':sha(str(out))})
            require(rows==expected,'Fixture mismatch')
            return {'slot_id':'slot.'+k,'status':'pass','tool':tool,'start_ms':started,'end_ms':now(),'process_intervals':intervals,'fixtures':rows,'fixture_result_sha256':sha(canonical(rows)),'raw_stdout_hashes':raw_hashes,'binary_sha256':sha(binary.read_bytes()) if k in ('rust','cpp') else None}
        except (FixtureError,ValueError,KeyError,TypeError,UnicodeError,IndexError):
            return {'slot_id':'slot.'+k,'status':'failed','tool':tool,'start_ms':started,'end_ms':now(),'process_intervals':intervals,'fixtures':rows,'error_code':'FIXED_JOB_FAILED'}
    with tempfile.TemporaryDirectory(prefix='nol-multilang-fixture-') as temp:
        dirs={k:Path(temp)/k for k in LANGS}
        for p in dirs.values():p.mkdir()
        with cf.ThreadPoolExecutor(max_workers=4) as pool:
            futures={k:pool.submit(worker,k,dirs[k]) for k in LANGS}
            jobs=[futures[k].result() for k in LANGS]
    check_baseline();events=[]
    for j in jobs:
        for i in j['process_intervals']:events.extend([(i['start_ms'],1),(i['end_ms'],-1)])
    active=peak=0
    for _,d in sorted(events,key=lambda x:(x[0],x[1])):active+=d;peak=max(peak,active)
    semantic=[{'slot_id':j['slot_id'],'status':j['status'],'fixtures':j['fixtures']} for j in jobs]
    return {'status':'all_four_pass' if all(j['status']=='pass' for j in jobs) else 'hold_backend_missing_or_failed','jobs':jobs,'max_concurrent_subprocesses':peak,'actual_parallel_subprocess_observed':peak>=2,'all_output_slots_isolated':True,'temporary_outputs_cleaned':True,'protected_source_pins_before_after_equal':base,'fixture_semantic_sha256':sha(canonical(semantic)),'elapsed_ms':now(),'no_model_calls':True,'network_attempted_by_runner':False}

def run(ident,data):
    require(ident==NODE);plan=prepare(data)
    if data['permissions']['local_read']:check_baseline()
    if data['mode']=='fixture_execute' and not plan['execution_blockers']:
        return {'plan':plan,'execution':fixed_jobs(),'actual_llm_cli_invocations':0,'extra_llm_calls':0,'additional_cost_usd':0}
    return {'plan':plan,'execution':None,'status':'hold' if plan['execution_blockers'] else 'advisory_plan_only','actual_llm_cli_invocations':0,'extra_llm_calls':0,'additional_cost_usd':0}

def describe(ident):
    require(ident==NODE);return {'id':ident,'description':IDS[ident],'version':'1.0.0','backend':'python-automation','capabilities':{'file':True,'time':True,'process':True,'network':False,'llm':False,'state':False},'execution_policy':'explicit permission-gated fixed offline fixtures only; model CLI argv prefixes advisory only'}
