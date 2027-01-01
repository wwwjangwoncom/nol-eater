"""Bounded IDE-native task promotion, static design preview, and selective build.

No generated code is executed. AI mediation is one explicitly approved synthetic
mail task on a verified first-party subscription. Other work is deliberately HOLD.
"""
from __future__ import annotations
import base64, hashlib, json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
for trusted in (ROOT / 'tools', ROOT / 'src/cli'):
    if str(trusted) not in sys.path:
        sys.path.insert(0, str(trusted))
import wave1_task_capture as task
import wave1_capture_reuse as reuse
from repo_dag import Builder, valid_path
from repo_dag_host import stable_snapshot
from design_gate_browser import Markup, BrowserHold, MEASURE, FOCUS, SAFE_CSS, WIDTHS, HEIGHT, ORIGIN

MAX_FILE = 256_000
MAX_STATE = 1_000_000
HEX = re.compile(r'[0-9a-f]{64}\Z')
SCHEMA = 'nol.ide.task-promotion.v1'
MODEL = 'claude-sonnet-5-5'

class Rejected(ValueError): pass
class Held(ValueError): pass

def canonical(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')

def sha(v):
    return hashlib.sha256(v if isinstance(v, bytes) else canonical(v)).hexdigest()

def require(condition, reason):
    if not condition:
        raise Rejected(reason)

def keys(p, expected):
    require(type(p) is dict and set(p) == set(expected), 'invalid_payload_schema')

def linked(path):
    try:
        st=path.lstat()
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(st,'st_file_attributes',0)&0x400) or getattr(path,'is_junction',lambda:False)()

def trusted_dir(path):
    p=Path(path).absolute()
    require(all(not linked(x) for x in (p,*p.parents)), 'linked_directory_rejected')
    p=p.resolve(strict=True)
    require(p.is_dir(), 'not_directory')
    return p

def source_path(root, rel):
    require(valid_path(rel) and all(not part.startswith('.') for part in rel.split('/')), 'unsafe_relative_path')
    # Windows aliases (devices and trailing spaces/dots) are not file identities.
    require(all(part.rstrip(' .')==part and part.split('.')[0].upper() not in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))} for part in rel.split('/')), 'unsafe_path_alias')
    p=root.joinpath(*rel.split('/'))
    require(all(not linked(x) for x in (p,*[q for q in p.parents if q.is_relative_to(root)])), 'workspace_link_rejected')
    require(p.is_file() and p.resolve(strict=True).is_relative_to(root), 'missing_or_escaped_source')
    return p

def read_source(root, rel):
    p=source_path(root,rel);before=p.stat()
    require(before.st_size<=MAX_FILE, 'source_size_bound')
    with p.open('rb') as f: data=f.read(MAX_FILE+1)
    after=p.stat()
    require(len(data)<=MAX_FILE and len(data)==before.st_size and (before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns) and not linked(p), 'source_changed')
    return data

def state_read(path):
    require(not linked(path) and path.is_file() and path.stat().st_size<=MAX_STATE,'missing_or_invalid_state')
    raw=path.read_bytes();require(len(raw)<=MAX_STATE,'state_size_bound')
    o=json.loads(raw);keys(o,('body','sha256'));require(o['sha256']==sha(o['body']),'state_sha_mismatch')
    return o['body']

def save_once(path, body):
    require(not linked(path),'state_link_rejected')
    if path.exists():
        require(state_read(path)==body,'state_collision')
        return
    data=canonical({'body':body,'sha256':sha(body)})
    require(len(data)<=MAX_STATE,'state_size_bound')
    tmp=path.with_suffix('.tmp')
    require(not linked(tmp),'state_temp_link_rejected')
    with tmp.open('xb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)

def subscription_env():
    # Only OS/runtime paths needed for normal locally authenticated CLI startup.
    allowed={'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP','SYSTEMDRIVE','PROGRAMFILES','PROGRAMFILES(X86)'}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    return env

def claude_cmd():
    # Standard installed launcher, fixed arguments only. No arbitrary command or shell text.
    path=shutil.which('claude.exe') or shutil.which('claude.cmd') if os.name=='nt' else shutil.which('claude')
    if not path: raise Held('subscription_cli_unavailable')
    return Path(path).absolute()

def cli_call(path, args, prompt=None, timeout=120):
    env=subscription_env()
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    try:
        r=subprocess.run([str(path),*args], input=prompt, text=True, encoding='utf-8', errors='strict', capture_output=True, timeout=timeout, env=env, cwd=ROOT, shell=False, creationflags=flags, check=False)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise Held('subscription_cli_unavailable_or_timeout') from None
    if r.returncode!=0 or len(r.stdout.encode('utf-8'))>MAX_STATE:
        raise Held('subscription_cli_nonzero_or_bound')
    try:return json.loads(r.stdout)
    except ValueError:raise Held('subscription_cli_non_json') from None

def ai_plan(fixture):
    path=claude_cmd()
    auth=cli_call(path,['auth','status'],timeout=15)
    if not (type(auth) is dict and auth.get('loggedIn') is True and auth.get('authMethod')=='claude.ai' and auth.get('apiProvider')=='firstParty' and auth.get('subscriptionType') in {'pro','max','team','enterprise'}):
        raise Held('subscribed_first_party_auth_not_verified')
    # Only the bundled public synthetic data goes to the model. Never source/user mailbox.
    prompt=('Synthetic task: preserve the input data exactly and choose one existing locked node '
            'from mail.triage_filter.v1 (mail triage), slack.thread_diff.v1 (thread diff), '
            'design.a11y_audit.v1 (contrast). The task is buyer email triage, important sender '
            'priority and no-reply/newsletter exclusion. Return ONLY JSON with keys node_id,input. '
            'Do not generate code or use tools. Input: '+canonical(fixture['input']).decode('utf-8'))
    start=time.perf_counter()
    reply=cli_call(path,['-p','--model',MODEL,'--tools','','--permission-mode','plan','--output-format','json','--no-session-persistence'],prompt,timeout=120)
    elapsed=round((time.perf_counter()-start)*1000,3)
    if type(reply) is not dict or reply.get('is_error') is not False or reply.get('subtype')!='success':
        raise Held('subscription_model_result_unverified')
    usages=reply.get('modelUsage')
    if type(usages) is not dict or set(usages)!={MODEL}:raise Held('actual_model_identity_unverified')
    # Usage is provider-reported; never infer billing or price. Only actual numeric fields copied.
    raw_usage=reply.get('usage'); usage=None
    if type(raw_usage) is dict:
        usage={k:v for k,v in raw_usage.items() if k in {'input_tokens','output_tokens','cache_creation_input_tokens','cache_read_input_tokens'} and type(v) is int and v>=0}
    try:plan=json.loads(reply['result'])
    except (ValueError,TypeError,KeyError):raise Held('model_plan_non_json') from None
    require(plan==fixture,'model_plan_mismatch')
    evidence={'provider':'Claude Code subscription','model':MODEL,'auth_method':'claude.ai','prompt_sha256':sha(prompt.encode()),'response_sha256':sha(canonical(reply)),'usage':usage,'elapsed_ms':elapsed,'authorized_synthetic':True}
    return plan,evidence

def node_result(n,payload):
    # Existing CLI's finite subprocess uses a fixed sanitized environment and no API keys.
    r=reuse.cli(['run',n,'--input','-'],canonical(payload).decode())
    value=r.get('result',{}).get('value')
    require(r.get('node_id')==n and r.get('extra_llm_calls')==0 and r.get('result_sha256')==sha(value),'node_receipt_mismatch')
    return r

class InnovationService:
    def __init__(self,workspace:Path,state_dir:Path):
        self.root=trusted_dir(workspace)
        state=Path(state_dir).absolute()
        require(all(not linked(x) for x in (state,*state.parents)), 'linked_state_directory')
        state.mkdir(parents=True,exist_ok=True)
        self.state=trusted_dir(state)
        self.task_state=self.state/'locked-mail';self.task_state.mkdir(exist_ok=True)
        self.task_state=trusted_dir(self.task_state)
        self.lock=threading.RLock();self.builder=Builder()

    def dispatch(self,action,payload):
        start=time.perf_counter()
        try:
            with self.lock:
                if action=='ai-capture':result=self.capture(payload)
                elif action=='ai-reuse':result=self.reuse(payload)
                elif action=='design':result=self.design(payload)
                elif action=='impact':result=self.impact(payload)
                else:raise Rejected('unknown_innovation_action')
        except Held as e:result={'status':'HOLD','reason':str(e)}
        except (Rejected,ValueError,TypeError,KeyError,UnicodeError,OSError,reuse.Fail) as e:
            # Only own bounded error codes are exposed; raw backend/host errors can contain paths.
            reason=str(e) if isinstance(e,(Rejected,Held)) else 'innovation_contract_or_runtime_error'
            result={'status':'REJECT','reason':reason}
        result.setdefault('elapsed_ms',round((time.perf_counter()-start)*1000,3))
        return result

    def capture(self,p):
        keys(p,('task_id','approved'));require(p['task_id']=='mail-triage' and p['approved'] is True,'explicit_synthetic_approval_required')
        fixture=next(f['plan'] for f in task.fixtures() if f['plan']['node_id']=='mail.triage_filter.v1')
        plan,evidence=ai_plan(fixture)
        expected=task.validate(plan) # independent oracle, exact vetted synthetic input
        actual=task.run(self.task_state,'capture',plan)
        require(actual['status']=='CAPTURED' and actual['result_sha256']==sha(expected),'locked_node_capture_mismatch')
        # A new reusable graph identity references existing immutable node, not duplicated code.
        graph={'schema':SCHEMA,'role':'synthetic_mail_triage','version':'1.0.0','node_reference':actual['reference'],'input_contract':{'kind':'exact_vetted_synthetic_fixture','sha256':sha(plan['input']),'generalization':'HOLD'},'result_contract':{'sha256':sha(expected)},'plan_sha256':sha(plan),'edges':[{'from':'input','to':actual['reference']['node_id']},{'from':actual['reference']['node_id'],'to':'output'}]}
        gid=sha(graph);save_once(self.state/('graph-'+gid+'.json'),graph)
        body={'schema':SCHEMA,'graph_id':gid,'plan':plan,'verified_output':expected,'locked_receipt':actual,'ai_evidence':evidence}
        cid=sha(body);save_once(self.state/('capture-'+cid+'.json'),body)
        return {'status':'CAPTURED','capture_id':cid,'model':evidence['model'],'provider':evidence['provider'],'usage':evidence['usage'],'plan_sha256':sha(plan),'node_reference':actual['reference'],'reference':actual['reference'],'graph_reference':{'id':gid,'version':graph['version'],'sha256':gid},'result_sha256':sha(expected),'receipt_sha256':cid,'verified_output':expected,'runtime_llm_calls':1,'generalization':'HOLD','execution_scope':'approved synthetic task, existing locked node, no generated code'}

    def reuse(self,p):
        keys(p,('capture_id',));cid=p['capture_id'];require(type(cid) is str and HEX.fullmatch(cid),'invalid_capture_id')
        body=state_read(self.state/('capture-'+cid+'.json'));require(sha(body)==cid and body['schema']==SCHEMA,'capture_identity_mismatch')
        gid=body['graph_id'];require(type(gid) is str and HEX.fullmatch(gid),'invalid_graph_id')
        graph=state_read(self.state/('graph-'+gid+'.json'));require(sha(graph)==gid and graph['schema']==SCHEMA,'graph_identity_mismatch')
        plan=body['plan'];expected=task.validate(plan);require(expected==body['verified_output'] and graph['plan_sha256']==sha(plan) and graph['result_contract']['sha256']==sha(expected),'graph_contract_mismatch')
        r=task.run(self.task_state,'reuse',plan)
        require(r['status']=='VERIFIED_REUSE' and r['result_sha256']==sha(expected) and r['reference']==graph['node_reference'] and r['runtime_llm_calls']==0,'locked_reuse_mismatch')
        # Actual second deterministic invocation, not a claimed cache hit or reused fixture string.
        actual=node_result(plan['node_id'],plan['input']);require(actual['result']['value']==expected,'repeat_output_mismatch')
        return {'status':'VERIFIED_REUSE','capture_id':cid,'graph_reference':{'id':gid,'version':graph['version'],'sha256':gid},'reference':r['reference'],'verified_output':expected,'result_sha256':sha(expected),'receipt_sha256':cid,'equal':True,'runtime_llm_calls':0,'generalization':'HOLD'}

    def impact(self,p):
        keys(p,('paths',));paths=p['paths'];require(type(paths) is list and 1<=len(paths)<=128 and all(type(x) is str for x in paths) and len({x.casefold() for x in paths})==len(paths),'invalid_impact_paths')
        for rel in paths:source_path(self.root,rel)
        rows=stable_snapshot(self.root,paths);r=self.builder.build(rows)
        if r['status']!='PASS':return {**r,'scope':'restricted declared NOL-DEPS only; arbitrary source graph HOLD'}
        cold=Builder().build(rows,force_full=True)
        if cold['status']!='PASS' or cold['output_sha256']!=r['output_sha256'] or rows!=stable_snapshot(self.root,paths):
            self.builder=Builder();raise Held('cold_equality_or_source_stability_failed')
        return {**r,'cold_equal':True,'source_sha256':sha(rows),'scope':'actual restricted declared NOL-DEPS; no arbitrary source execution'}

    def design(self,p):
        keys(p,('path','style_paths'));path=p['path'];styles=p['style_paths'];require(type(path) is str and Path(path).suffix.lower() in {'.html','.htm'} and type(styles) is list and len(styles)<=12 and all(type(x) is str and Path(x).suffix.lower()=='.css' for x in styles) and len({x.casefold() for x in [path,*styles]})==len(styles)+1,'invalid_design_paths')
        paths=[path,*styles]; snapshots={rel:read_source(self.root,rel) for rel in paths}
        text={k:v.decode('utf-8') for k,v in snapshots.items()};source_sha=sha({k:sha(v) for k,v in snapshots.items()})
        diagnostics=[];measurements=[];preview=None;external=[];pairs={}
        def diag(code,message,where=path,line=None):
            diagnostics.append({'code':code,'path':where,'line':line,'message':message})
        try:
            parser=Markup();parser.feed(text[path]);parser.close()
            # Disallow script/inline styles by Markup; allowlisted CSS only, no assets/imports.
            for rel in styles:
                css=text[rel]
                if re.search(r'\burl\s*\(|@import\b|expression\s*\(',css,re.I):raise BrowserHold('unsupported_css_external_asset')
                for block in re.findall(r'\{([^{}]*)\}',css):
                    for declaration in block.split(';'):
                        if declaration.strip():
                            prop=declaration.split(':',1)[0].strip().lower()
                            if not (prop.startswith('--nol-') or prop in SAFE_CSS):raise BrowserHold('unsupported_css_property')
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                cfg={'headless':True,'args':['--disable-background-networking'],'env':subscription_env()}
                if not Path(pw.chromium.executable_path).is_file():
                    choices=[Path(os.environ[k])/'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(k)]+[Path('/usr/bin/chromium'),Path('/usr/bin/google-chrome'),Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')]
                    exe=next((str(x) for x in choices if x.is_file()),None)
                    if not exe:raise BrowserHold('browser_executable_unavailable')
                    cfg['executable_path']=exe
                browser=pw.chromium.launch(**cfg)
                try:
                    for scheme in ('light','dark'):
                        for width in WIDTHS:
                            context=browser.new_context(viewport={'width':width,'height':HEIGHT},device_scale_factor=1,color_scheme=scheme,java_script_enabled=False,service_workers='block',accept_downloads=False)
                            try:
                                def route(r):
                                    u=urlsplit(r.request.url);k=unquote(u.path.lstrip('/'))
                                    if u.scheme=='http' and u.netloc=='nol-static.invalid' and not u.query and k in snapshots and r.request.method=='GET':
                                        r.fulfill(status=200,content_type=('text/css' if k.endswith('.css') else 'text/html')+'; charset=utf-8',body=snapshots[k])
                                    else:external.append('blocked');r.abort()
                                context.route('**/*',route)
                                page=context.new_page();page.goto(ORIGIN+'/'+quote(path),wait_until='load',timeout=10000)
                                m=page.evaluate(MEASURE)
                                for bad in m['bad']:diag(bad,f'{scheme} {width}px: {bad}; inspect rendered layout and source.')
                                for c in m['controls']:
                                    if min(c['width'],c['height'])<24:diag('touch_target_below_minimum',f'{scheme} {width}px: control below 24 CSS px.')
                                seen=[]
                                for _ in m['controls']:
                                    page.keyboard.press('Tab');f=page.evaluate(FOCUS)
                                    if not f.get('ok') or f['index'] in seen:diag('keyboard_focus_unverified',f'{scheme} {width}px: verify sequential keyboard focus.');break
                                    seen.append(f['index']);m['pairs'].append(f['pair'])
                                for pair in m['pairs']:
                                    key=(pair['foreground'],pair['background'],pair['textSize']);pairs[key]=pair
                                measurements.append({'width':width,'scheme':scheme,'visible_text_nodes':m['texts'],'controls':len(m['controls']),'keyboard_focus_count':len(seen),'horizontal_overflow':'horizontal_overflow' in m['bad']})
                                if preview is None and width==800:
                                    png=page.screenshot(type='png',animations='disabled',timeout=10000)
                                    if len(png)<=2_500_000:preview=base64.b64encode(png).decode('ascii')
                            finally:context.close()
                finally:browser.close()
            if external:raise BrowserHold('blocked_external_or_unlisted_request')
            if not pairs or len(pairs)>200:raise BrowserHold('contrast_measurement_unavailable_or_bound')
            checks=[{'id':'actual-'+str(i+1),**pairs[k]} for i,k in enumerate(sorted(pairs))]
            receipt=node_result('design.a11y_audit.v1',{'checks':checks})
            for row in receipt['result']['value'].get('colorPairs',[]):
                if row.get('passAA') is False:
                    fg=row.get('foreground','');bg=row.get('background','');where=path;line=None
                    for rel in styles:
                        match=next((i for i,t in enumerate(text[rel].splitlines(),1) if isinstance(fg,str) and fg.lower() in t.lower()),None)
                        if match is not None:where=rel;line=match;break
                    diag('contrast_AA_FAIL',f'Actual contrast {row.get("ratioExact",row.get("ratio"))}:1 for {fg} on {bg}; adjust foreground/background to required {row.get("requiredAA")}:1.',where,line)
            unsupported=any(d['code'].startswith(('unknown','unsupported','unmeasured','no_explicit','keyboard')) for d in diagnostics)
            status='HOLD' if unsupported else 'FAIL' if diagnostics else 'PASS_STATIC'
            require(len(measurements)==2*len(WIDTHS),'incomplete_browser_measurements')
        except (BrowserHold, ImportError) as e:
            status='HOLD';diag('static_scope_unverified',str(e) if isinstance(e,BrowserHold) else 'Browser dependency unavailable.');preview=None
        except Exception:
            status='HOLD';diag('browser_execution_unverified','Static browser measurement could not complete.');preview=None
        if any(read_source(self.root,rel)!=raw for rel,raw in snapshots.items()):raise Held('source_changed_after_design_measurement')
        result={'status':status,'source_sha256':source_sha,'diagnostics':diagnostics,'measurements':measurements,'network_calls':0,'external_request_attempts':len(external),'runtime_llm_calls':0,'scope':'actual scoped static HTML/CSS Chromium, not universal WCAG or arbitrary dynamic UI'}
        if preview:result['preview_sha256']=sha(base64.b64decode(preview))
        result['result_sha256']=sha(result);result['preview_png_base64']=preview
        return result
