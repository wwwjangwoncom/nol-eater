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
AUTOMATION_FIXTURES={'briefing.rank_pack.v1': ('fixtures/automation_secondary/briefing.rank_pack.v1.json', '180ab3addc21bf7253489971c8fa967937e8076d80cb8e4fffec64a36034dfb7', '5ad6c9b1589b915ff91b3026541e9cd5667f2206833caeb6d4cadeaf544cb29f'), 'calendar.event_check.v1': ('fixtures/automation_secondary/calendar.event_check.v1.json', '36d43db1ffec78497e1e375f9133102a7179fb99516726456aef88555efa4455', 'c034a55e777a43de10e99e81054ceb4d351fc2c973e96e3ff2a00cc988da7dad'), 'customs.shipment_verify.v1': ('fixtures/automation_secondary/customs.shipment_verify.v1.json', 'ec23f8e262190a2a5fb5013b034e2a3f4fd2fecefd944fe9bb1cdecb1d3c17bc', 'ac20e81293bc097c7de6ac49781a3221b0cdfbb991de88e4a9d43461cc3e8e4e'), 'daily.midnight_stats.v1': ('fixtures/automation_secondary/daily.midnight_stats.v1.json', '9338a824f5e91c35f91ebc809887055f33976a0e981f1ddc615a2c990ad78d19', 'b5e17f82238a4e2d884777745823151aa35ef76618d72f496089230649fd5f0c'), 'deals.board_html.v1': ('fixtures/automation_secondary/deals.board_html.v1.json', '662396d6582a73355cb9f01632d5068cebb3c6abbca56260937f1312e45d89bc', '1afcb79b735afd9f0704201590527dccecb22e04e61962ef54a39a487b4a0c49'), 'mail.triage_filter.v1': ('fixtures/automation_priority/mail.json', '8ddd441b84d932a4cef9fc1aeb126bc4efdf49707bba276db19b20079121a72a', '034cae8257011cacc24356ef5d6768f4520772fd91acf5859b0fead26c625472'), 'notion.chat_room.v1': ('fixtures/notion_chat_room/poll.json', 'ddc746067096ab40ce9951ec55069986993432d2d5da776a7ab12f0db53306ec', 'f30df53623346deb45b29107c4f2a6f7319e4a3a49b5ff39cde6bce9ccbc872c'), 'notion.poll_diff.v1': ('fixtures/automation_priority/notion.json', 'c24f9647d6b37f4c25dc319fc0ded60d776cd2842b2821a600c7d97fcf536d0d', 'a08428f8e34a3b8771907b97e21a7549c4cd710e39845598aad9f783a1c08a03'), 'patec.lead_filter.v1': ('fixtures/automation_secondary/patec.lead_filter.v1.json', '7c9f27ef6554118bf8823dfb5001d0ca7d5ef28cb33ac9ee2872866c1fd71678', '2fe4d71b70cd90c7999ca130f9d4ce0412eff5aa5eaaddf602a7b4c3fc3a434c'), 'patec.outro_contact_check.v1': ('fixtures/automation_secondary/patec.outro_contact_check.v1.json', '18a93303c86ce637d28add98a65e43fc2d3f351c0b93c69796f837fecda41878', 'd0ece896be853eee0549f853f5b628055db1755b4bf94dcaae8e9b29fce5fce9'), 'promo.idea_capture.v1': ('fixtures/promo_idea_capture/synthetic.json', 'e75b7357f9669747e902c9b808d75f7e966d8214207b2697665af03119d7dafe', '9b3a43abef76b09b2441f37e39c8c78174cfe282218bb2869480a4cbe9ab7bf3'), 'radar.metrics_diff.v1': ('fixtures/automation_priority/radar.json', '508627e80bee4bbb26757fad9669dde351101fc59465d09765322db236615c4a', 'c72ae3bdd7d8edf8d13a62cf373b8d63762333a92d68091b3030bc4aa1b001e7'), 'slack.thread_diff.v1': ('fixtures/automation_priority/slack.json', 'adb3bcf57f276ef1e8b017a6da65854586297ac2439fd490c182d7e4b2342745', '7470f4ee87fb101bf7d6a1333b2d58040ab67d7519e0010e9888c1d133fd2174')}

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
    mode=data['mode'];profile=data['task_profile'];require(mode in ('plan','fixture_execute','automation_fixture_execute','cli_dispatch_plan') and profile in ('backend_fixture_validation','multilang_implementation'))
    require(mode not in ('fixture_execute','automation_fixture_execute') or profile=='backend_fixture_validation','Only fixed backend fixtures can execute')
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
    if mode in ('fixture_execute','automation_fixture_execute'):
        if not p['local_temp_write']:reasons.append('TEMP_WRITE_NOT_AUTHORIZED')
        if not p['local_subprocess']:reasons.append('LOCAL_SUBPROCESS_NOT_AUTHORIZED')
    if mode=='cli_dispatch_plan' and not p['official_cli_plan']:reasons.append('OFFICIAL_CLI_PLAN_NOT_AUTHORIZED')
    body={'node_id':NODE,'task_profile':profile,'mode':mode,'protected_baseline':base,'permissions':p,'slots':slots,'execution_blockers':reasons,'parallel_slots':4,'merge_policy':'verify each isolated result and compare contracts; never modify protected main','actual_cli_model_invocation':False,'extra_llm_calls':0,'additional_cost_usd':0,'external_actions':0}
    return {**body,'plan_sha256':sha(canonical(body))}

class FixtureError(Exception):pass

def env():
    # No API keys, tokens or arbitrary caller env are passed through.
    keep=('PATH','SystemRoot','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','HOME','USERPROFILE','LANG','LC_ALL','RUSTUP_HOME','CARGO_HOME','INCLUDE','LIB','LIBPATH','VCINSTALLDIR','VCToolsInstallDir','WindowsSdkDir','WindowsSDKVersion','UniversalCRTSdkDir','UCRTVersion','VSINSTALLDIR','COMSPEC')
    return {**{k:os.environ[k] for k in keep if k in os.environ},'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1','PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8','CARGO_NET_OFFLINE':'true'}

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


def fixed_automation_jobs():
    """Four concurrent runtime slots; expected semantic hashes pinned, never false-green."""
    base=check_baseline();origin=time.monotonic_ns();barrier=threading.Barrier(4)
    payloads={}
    for node,(relative,expected_source,expected_result) in AUTOMATION_FIXTURES.items():
        file=ROOT/relative
        require(file.is_file() and not file.is_symlink() and file.resolve()==file,'Fixed fixture path mismatch')
        raw=file.read_bytes().replace(b"\r\n",b"\n")
        require(sha(raw)==expected_source,'Fixed fixture SHA mismatch')
        payloads[node]=(raw.decode('utf-8'),expected_result)
    def now():return round((time.monotonic_ns()-origin)/1e6,3)
    def worker(k,folder):
        barrier.wait(timeout=15);started=now();intervals=[];rows=[]
        exe=shutil.which('node') if k=='javascript' else sys.executable
        expected_backend={'python':'python-automation','javascript':'javascript-automation','rust':'rust-native-automation','cpp':'cpp-automation'}[k]
        if not exe:return {'slot_id':'slot.'+k,'status':'hold_backend_missing','start_ms':started,'end_ms':now(),'process_intervals':[],'fixtures':[],'matched':0,'held':len(payloads),'failed':0}
        for node,(payload,want) in payloads.items():
            args=[exe,str(ROOT/('nol.mjs' if k=='javascript' else 'nol.py')),'run',node,'--input',payload]
            if k in ('rust','cpp'):args.extend(['--backend',k])
            t=now();status='failed';reason='FIXED_JOB_FAILED'
            try:
                proc=subprocess.run(args,cwd=folder,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,env=env(),timeout=30,check=False)
                if len(proc.stdout)>2*1024*1024:raise FixtureError('OUTPUT_LIMIT')
                j=json.loads(proc.stdout.decode('utf-8'))
                value=j.get('result',{}).get('value')
                # JavaScript JSON wire serialization erases integral-looking float type; the deal
                # contract explicitly preserves binary64 input distance/radius for its hash.
                if k=='javascript' and node=='deals.board_html.v1' and isinstance(value,dict):
                    if 'radius_km' in json.loads(payload):value['radius_km']=float(value['radius_km'])
                    for card in value['cards']:card['distance_km']=float(card['distance_km'])
                if proc.returncode==0 and j.get('node_id')==node and j.get('backend')==expected_backend and j.get('extra_llm_calls')==0 and j.get('result_sha256')==want and isinstance(value,dict) and sha(canonical(value))==want:
                    status='pass';reason=None
                elif j.get('error',{}).get('code')=='UNSUPPORTED':status='hold';reason='NATIVE_BACKEND_UNAVAILABLE'
            except UnicodeError:reason='INVALID_UTF8_CHILD_OUTPUT'
            except OSError:reason='SPAWN_FAILED'
            except subprocess.TimeoutExpired:reason='TIMEOUT'
            except FixtureError:reason='OUTPUT_LIMIT'
            except (ValueError,KeyError,TypeError):reason='INVALID_CHILD_RESULT'
            intervals.append({'phase':node,'start_ms':t,'end_ms':now()})
            rows.append({'node_id':node,'status':status,'result_sha256':want if status=='pass' else None,'reason':reason})
        matched=sum(r['status']=='pass' for r in rows);held=sum(r['status']=='hold' for r in rows);failed=len(rows)-matched-held
        return {'slot_id':'slot.'+k,'status':'pass' if matched==len(rows) else 'hold_or_failed','start_ms':started,'end_ms':now(),'process_intervals':intervals,'fixtures':rows,'matched':matched,'held':held,'failed':failed}
    with tempfile.TemporaryDirectory(prefix='nol-multilang-gates-') as temp:
        dirs={k:Path(temp)/k for k in LANGS}
        for p in dirs.values():p.mkdir()
        with cf.ThreadPoolExecutor(max_workers=4) as pool:
            futures={k:pool.submit(worker,k,dirs[k]) for k in LANGS}
            jobs=[futures[k].result() for k in LANGS]
    check_baseline()
    events=[(i[k],d) for j in jobs for i in j['process_intervals'] for k,d in [('start_ms',1),('end_ms',-1)]]
    active=peak=0
    for _,d in sorted(events,key=lambda x:(x[0],x[1])):active+=d;peak=max(peak,active)
    semantic=[{'slot_id':j['slot_id'],'status':j['status'],'fixtures':j['fixtures']} for j in jobs]
    return {'status':'all_four_pass' if all(j['status']=='pass' for j in jobs) else 'hold_backend_missing_or_failed','jobs':jobs,'automation_nodes':len(payloads),'actual_parallel_subprocess_observed':peak>=2,'max_concurrent_subprocesses':peak,'all_output_slots_isolated':True,'temporary_outputs_cleaned':True,'protected_source_pins_before_after_equal':base,'fixture_semantic_sha256':sha(canonical(semantic)),'elapsed_ms':now(),'no_model_calls':True,'network_attempted_by_runner':False}

def run(ident,data):
    require(ident==NODE);plan=prepare(data)
    if data['permissions']['local_read']:check_baseline()
    if data['mode'] in ('fixture_execute','automation_fixture_execute') and not plan['execution_blockers']:
        return {'plan':plan,'execution':fixed_jobs() if data['mode']=='fixture_execute' else fixed_automation_jobs(),'actual_llm_cli_invocations':0,'extra_llm_calls':0,'additional_cost_usd':0}
    return {'plan':plan,'execution':None,'status':'hold' if plan['execution_blockers'] else 'advisory_plan_only','actual_llm_cli_invocations':0,'extra_llm_calls':0,'additional_cost_usd':0}

def describe(ident):
    require(ident==NODE);return {'id':ident,'description':IDS[ident],'version':'1.0.0','backend':'python-automation','capabilities':{'file':True,'time':True,'process':True,'network':False,'llm':False,'state':False},'execution_policy':'explicit permission-gated fixed offline fixtures only; model CLI argv prefixes advisory only'}
