"""NOL self-host local validation graph driver: host effects explicit, leaf logic locked.
Only fixed reviewed tests and official metadata commands. No model turns, push or merge.
"""
from __future__ import annotations
import argparse, concurrent.futures, hashlib, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
GRAPH=Path(__file__).with_name('selfhost_dev_graph.json')
HEX=re.compile(r'[0-9a-f]{40}\Z')
PATH=re.compile(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z')
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
def sha(x):return hashlib.sha256(x if isinstance(x,bytes) else canonical(x)).hexdigest()
def check(ok,msg):
    if not ok:raise ValueError(msg)
def command(args,cwd,timeout=120,input_bytes=None):
    t=time.monotonic()
    env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','SYSTEMDRIVE','PROGRAMDATA','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','XDG_CACHE_HOME','XDG_CONFIG_HOME','LANG','LC_ALL','CODEX_HOME'}}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8',GIT_TERMINAL_PROMPT='0')
    try:
        source={'stdin':subprocess.DEVNULL} if input_bytes is None else {'input':input_bytes}
        p=subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,shell=False,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),**source)
        return p.returncode,p.stdout,p.stderr,round((time.monotonic()-t)*1000,3)
    except subprocess.TimeoutExpired as e:
        return None,e.stdout or b'',e.stderr or b'',round((time.monotonic()-t)*1000,3)
def git(repo,*args):
    code,out,err,_=command(['git','--no-optional-locks','-C',str(repo),*args],repo,30)
    check(code==0,'git_read_failed');return out
def path(p):return type(p) is str and len(p)<=240 and PATH.fullmatch(p) and all(q not in ('.','..') and not q.startswith('.') for q in p.split('/'))
def head(repo):return git(repo,'rev-parse','HEAD').decode('ascii').strip()
def clean(repo):return not git(repo,'status','--porcelain=v1','--untracked-files=all')
def tree(repo,rev):
    check(HEX.fullmatch(rev),'commit_sha_required')
    rows={}
    for row in git(repo,'ls-tree','-r','-z',rev).split(b'\0'):
        if not row:continue
        meta,p=row.split(b'\t',1);mode,kind,obj=meta.decode('ascii').split();name=p.decode('utf-8')
        rows[name]=(mode,kind,obj)
    return rows
def manifest(repo,m,paths):
    entries=[]
    for p in sorted(paths):
        if p not in m:continue
        check(path(p),'unsupported_changed_path')
        mode,kind,obj=m[p];check(kind=='blob' and mode in ('100644','100755'),'unsupported_git_object')
        entries.append((p,obj))
    ids=sorted({obj for _,obj in entries})
    if not ids:return []
    code,out,err,_=command(['git','--no-optional-locks','-C',str(repo),'cat-file','--batch'],repo,45,input_bytes=('\n'.join(ids)+'\n').encode('ascii'))
    check(code==0 and len(out)<=64_000_000,'blob_batch_failed_or_bound')
    pos=0;digests={}
    for oid in ids:
        e=out.find(b'\n',pos);check(e>=0,'blob_batch_header')
        actual_oid,kind,size=out[pos:e].decode('ascii').split()
        n=int(size);check(actual_oid==oid and kind=='blob' and 0<=n<=20_000_000,'blob_batch_identity')
        body=out[e+1:e+1+n];pos=e+1+n
        check(len(body)==n and out[pos:pos+1]==b'\n','blob_batch_length')
        digests[oid]=sha(body);pos+=1
    check(pos==len(out),'blob_batch_trailing')
    return [{'path':p,'sha256':digests[oid]} for p,oid in entries]
def actual(repo,rows):
    for row in rows:
        p=repo.joinpath(*row['path'].split('/'))
        check(p.is_file() and not p.is_symlink() and p.resolve()==p and sha(p.read_bytes())==row['sha256'],'checkout_source_mismatch')
def load_graph():
    g=json.loads(GRAPH.read_text(encoding='utf-8'))
    expected=g.pop('graph_sha256');check(sha(g)==expected,'graph_reference_hash_mismatch')
    g['graph_sha256']=expected
    check(g['schema']=='nol.dev-validation-graph.v1' and g['host_driver_sha256']==sha(Path(__file__).read_bytes()),'graph_contract')
    return g

class NodeGraph:
    def __init__(self,graph):
        self.graph=graph;self.cache={};self.events=[];self.pins={r['node_id']:r['source_sha256'] for r in graph['node_references']}
        for node,pin in self.pins.items():
            code,out,_,_=command([sys.executable,'-B',str(ROOT/'nol.py'),'inspect',node],ROOT)
            check(code==0 and json.loads(out)['source_sha256']==pin,'locked_node_reference_mismatch')
    def run(self,node,inp,cached=False):
        check(node in self.pins,'unknown_graph_reference')
        key=sha({'domain':'nol.pure-dev-cache.v1','graph':self.graph['graph_sha256'],'node':node,'pin':self.pins[node],'input':inp})
        if cached and key in self.cache:
            value,result_hash=self.cache[key]
            check(sha(value)==result_hash,'pure_cache_integrity')
            self.events.append({'node_id':node,'input_sha256':sha(inp),'result_sha256':result_hash,'mode':'verified_pure_cache_reuse','runtime_llm_calls':0})
            return json.loads(canonical(value))
        body=canonical(inp)
        check(len(body)<=2_000_000,'cli_input_bound')
        code,out,err,ms=command([sys.executable,'-B',str(ROOT/'nol.py'),'run',node,'--input','-'],ROOT,input_bytes=body)
        check(code==0,'locked_node_execution_failed')
        row=json.loads(out);value=row['result']['value']
        check(row['node_id']==node and row['extra_llm_calls']==0 and row['result_sha256']==sha(value),'invalid_node_receipt')
        result_hash=sha(value)
        self.events.append({'node_id':node,'input_sha256':sha(inp),'result_sha256':result_hash,'nol_result_sha256':row['result_sha256'],'execution_ms':ms,'mode':'actual_nol_cli','runtime_llm_calls':0})
        if cached:self.cache[key]=(json.loads(canonical(value)),result_hash)
        return value

# Role boundaries: graph specifies source dependencies; host maps fixed case ID to
# reviewed, non-network synthetic tests. No shell/commands accepted from callers.
CASES={
  'debugger_service':['tests/ide/test_debugger_service.py'],
  'debugger_browser':['tests/ide/test_debugger_browser.py','--out','{out}'],
  'project_search':['tests/test_ide_project_search.py'],
  'project_tests':['tests/test_ide_project_tests.py'],
  'project_browser':['tests/test_ide_project_tools_browser.py'],
  'session_restore':['tests/test_ide_session_restore.py'],
  'session_browser':['tests/test_ide_session_restore_browser.py'],
  'design_static':['tools/design_gate.py','check-projects','--project','{repo}','--require-browser'],
  'design_dynamic':['tests/ide/test_ide_design_replay.py','--out','{out}'],
  'node_selection':['tests/test_dev_test_selection.py'],
  'repo_dag':['tests/test_repo_dag.py'],
  'lsp_core':['tests/test_ide_lsp.py'],
  'lsp_providers':['tests/test_ide_lsp_providers.py'],
  'language_static':['tests/test_ide_languages.py'],
  'extension_service':['tests/ide/test_extension_service.py'],
  'extension_browser':['tests/ide/test_ide_extension_browser.py', '--out', '{out}'],
  'backend_security':['tests/test_ide_backend_security.py'],
  'terminal_containment':['tests/test_ide_terminal_containment.py'],
  'innovation_service':['tests/ide/test_innovation_service.py'],
  'sustained_workload':['tests/ide/test_ide_sustained_workload.py', '--out', '{out}'],
  'design_v11':['tests/ide/test_ide_v11_design_replay.py', '--out', '{out}'],
  'ide_e2e_hosted':['tests/ide/test_ide_v1_e2e.py', '--out', '{out}', '--hosted'],
  'nol_ref_cli':['tests/test_nol_ref_cli.py'],
  'nol_ref_browser':['tests/ide/test_nol_ref_browser.py'],
  'nol_ref_acceptance':['tests/test_nol_reference_acceptance.py'],
  'git_transport':['tests/test_git_push_transport_preflight.py'],
  'design_registry':['tests/test_ide_v1_design_registry.py'],
  'fabric_http':['tests/test_ide_node_fabric.py'],
  'fabric_acceptance':['tests/test_ide_node_fabric_acceptance.py'],
  'fabric_browser':['tests/ide/test_ide_node_fabric_browser.py'],
  'sealed_acceptance':['tests/test_nol_reference_sealed_acceptance.py'],
  'composer_first_build':['tests/test_nol_first_build_composer.py'],
  'snapshot_query_node':['tests/test_ide_snapshot_query_node.py'],
  'cpp_dap_browser':['tests/test_ide_cpp_dap_browser.py'],
  'ref_proof':['tests/test_nol_ref_proof.py'],
  'ref_artifact':['tests/test_nol_ref_artifact.py'],
  'ref_patterns':['tests/test_nol_ref_patterns.py'],
  'universe_catalog_discovery':['tests/test_nol_universe_catalog_discovery.py'],
  'manifest_coverage':['tests/test_selfhost_manifest_coverage.py'],
  'geometry_acceptance':['tests/test_nol_reference_geometry_acceptance.py'],
  'sealed_results':['tests/test_nol_ref_sealed.py'],
  'snapshot_service':['tests/test_ide_project_search_snapshot.py'],
  'snapshot_browser':['tests/test_ide_project_snapshot_browser.py'],
  'dap_ci_fixture':['-m','unittest','discover','-s','tests','-p','test_ide_dap_ci_fixture.py','-v'],
  'dap_service':['-m','unittest','discover','-s','tests','-p','test_ide_multi_dap.py','-v'],
  'dap_node_bridge':['-m','unittest','discover','-s','tests','-p','test_ide_node_dap_bridge.py','-v'],
  'dap_browser':['tests/test_ide_multilang_debugger_browser.py'],

}
def owned_test_command(args,repo,timeout=300):
    import signal
    sys.path.insert(0,str(ROOT))
    job=None;proc=None;confirmed=False;t=time.monotonic()
    env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','SYSTEMDRIVE','PROGRAMDATA','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','LANG','LC_ALL'}}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8',GIT_TERMINAL_PROMPT='0')
    out=b'';err=b'';code=None
    try:
        if os.name=='nt':
            from src.ide.win_job import Job
            from src.ide.debugger import DebuggerService
            sys.path.insert(0,str(ROOT/'src'/'ide'))
            from server import WIN_GATE
            job=Job()
            proc=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-I','-S','-B','-c',WIN_GATE],cwd=repo,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,creationflags=subprocess.CREATE_NO_WINDOW)
            job.assign(proc)
            gate=canonical([args,args[0]])+b'\n'
        else:
            proc=subprocess.Popen(args,cwd=repo,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,start_new_session=True)
            gate=None
        try:
            out,err=proc.communicate(input=gate,timeout=timeout);code=proc.returncode
        except subprocess.TimeoutExpired:
            code=None
        finally:
            if job:
                job.terminate();confirmed=DebuggerService._windows_job_empty(job)
            elif proc:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:pass
                confirmed=not _posix_alive(proc.pid)
            if proc.poll() is None:
                try:proc.kill();proc.wait(timeout=3)
                except (OSError,subprocess.TimeoutExpired):confirmed=False
            if code is None:
                try:out,err=proc.communicate(timeout=3)
                except subprocess.TimeoutExpired:confirmed=False
    except (OSError,ValueError,ImportError,subprocess.SubprocessError):
        code=None;confirmed=False
    finally:
        if job:
            try:job.close()
            except OSError:confirmed=False
        if proc:
            for pipe in (proc.stdin,proc.stdout,proc.stderr):
                if pipe:
                    try:pipe.close()
                    except OSError:pass
    return code,out,err,round((time.monotonic()-t)*1000,3),confirmed

def _posix_alive(pid):
    import signal
    try:os.killpg(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True

def run_case(repo,case,source_bind,evidence,run_id):
    check(case in CASES,'unknown_test_case')
    folder=evidence/run_id/case;folder.mkdir(parents=True,exist_ok=False)
    args=[str(folder/'artifacts') if x=='{out}' else str(repo) if x=='{repo}' else x for x in CASES[case]]
    # Actual fixed trusted local tests; never use cached prior test PASS.
    code,out,err,ms,cleanup=owned_test_command([sys.executable,'-B',*args],repo,300)
    (folder/'stdout.bin').write_bytes(out);(folder/'stderr.bin').write_bytes(err)
    status='HOLD' if not cleanup or code is None else 'PASS' if code==0 else 'FAIL'
    if code==0 and case=='ide_e2e_hosted':status='HOLD' # live subscription invocation intentionally not authorized
    # Preserve explicit machine-reported HOLD instead of converting process exit0 into release PASS.
    if code in (0,2):
        for line in reversed(out.decode('utf-8','replace').splitlines()):
            try:summary=json.loads(line)
            except (ValueError,TypeError):continue
            if type(summary) is dict and summary.get('status') in ('HOLD','HOLD_EXTERNAL','HOLD_ENV'):status='HOLD'
            elif type(summary) is list and any(type(x) is dict and str(x.get('status','')).startswith('HOLD') for x in summary):status='HOLD'
            break
    if code==0 and b'OK (skipped=' in out+err:status='HOLD'
    if case=='design_static' and code!=0:
        try:
            if json.loads(err)['status']=='HOLD':status='HOLD'
        except (ValueError,KeyError,TypeError):pass
    rec={'case_id':case,'command':['python','-B',*CASES[case]],'source_sha256':source_bind,'exit_code':code,'status':status,'stdout_sha256':sha(out),'stderr_sha256':sha(err),'elapsed_ms':ms,'actual_execution':True,'owned_cleanup_confirmed':cleanup,'runtime_llm_calls':0}
    # Preserve actual receipt and log identity; do not embed untrusted logs in report.
    rec['receipt_sha256']=sha(rec);(folder/'receipt.json').write_bytes(canonical(rec)+b'\n')
    return rec

def restricted_demo(graph):
    from tempfile import TemporaryDirectory
    sys.path.insert(0,str(ROOT/'src'/'cli'))
    from repo_dag import make_source
    from repo_dag_host import stable_snapshot
    paths=['leaf.py','consumer.py','independent.py']
    with TemporaryDirectory(prefix='nol-selfhost-dag-') as t:
        root=Path(t)
        for p,n,deps in [('leaf.py',3,[]),('consumer.py',7,['leaf.py']),('independent.py',11,[])]:
            (root/p).write_text(make_source('python',n,deps),encoding='utf-8',newline='\n')
        before=stable_snapshot(root,paths)
        ix=graph.run('repo.graph_index.v1',{'files':before},cached=True);check(ix['status']=='READY','restricted_index')
        repeat=graph.run('repo.graph_index.v1',{'files':before},cached=True);check(ix==repeat,'pure_reuse_mismatch')
        # Two actual disk writes/readbacks, then literal NOL snapshot and build nodes.
        changed=make_source('python',5,[]);(root/'leaf.py').write_text(changed,encoding='utf-8',newline='\n')
        after=stable_snapshot(root,paths)
        delta=graph.run('repo.snapshot_delta.v1',{'prior':before,'prior_sha256':sha(before),'event_status':'controlled_transaction','events':[{'op':'upsert','path':'leaf.py','source':changed}]})
        check(delta['status']=='READY' and delta['snapshot']==after,'snapshot_delta_mismatch')
        warm=graph.run('build.incremental_dag.v1',{'before':before,'after':before},cached=True)
        inc=graph.run('build.incremental_dag.v1',{'before':before,'after':after},cached=True)
        verify=graph.run('build.incremental_dag.v1',{'before':before,'after':after},cached=True)
        check(inc==verify and inc['parity'] and inc['incremental']['executed']==['leaf.py','consumer.py'] and inc['incremental']['cache_hits']==['independent.py'],'selective_build_mismatch')
        check(warm['incremental']['executed']==[],'warm_cache_mismatch')
        return {'scope':'actual files, restricted NOL-DEPS arithmetic only','same_input_sha256':ix['result_sha256'],'delta_snapshot_sha256':delta['snapshot_sha256'],'warm_hits':warm['incremental']['cache_hits'],'changed_executed':inc['incremental']['executed'],'changed_cache_hits':inc['incremental']['cache_hits'],'cold_parity':inc['parity'],'changed_output_sha256':inc['incremental']['output_sha256']}

def official_models(graph,evidence):
    scratch=tempfile.TemporaryDirectory(prefix='nol-official-metadata-',ignore_cleanup_errors=True)
    try:code,out,err,ms=command([sys.executable,'-B',str(ROOT/'src/cli/agent_catalog_host.py'),'--approved-metadata-refresh'],Path(scratch.name),120)
    finally:scratch.cleanup()
    if code!=0:return {'status':'HOLD','reason':'official_metadata_unavailable','exit_code':code,'runtime_llm_calls':0}
    d=json.loads(out);snapshots=d['snapshots'];now=d['result']['as_of']
    # The independently locked catalog reducer is called by the actual CLI too.
    result=graph.run('agent.catalog_refresh_diff.v1',{'as_of':now,'prior':[],'current':snapshots})
    check(result==d['result'],'catalog_reducer_parity')
    r={'status':'OBSERVED_METADATA_ONLY','providers':[{'provider':p['provider'],'models':len(p['models']),'authenticated':p['authenticated'],'catalog_complete':p['catalog_complete'],'overage_disabled':p['overage_disabled']} for p in snapshots],'catalog_result_sha256':sha(result),'elapsed_ms':ms,'runtime_llm_calls':0,'dispatch_authorized':False}
    (evidence/'model-roster-sanitized.json').write_bytes(canonical({'snapshots':snapshots,'result':result})+b'\n')
    return r

def fresh_checkout(repo,commit,target,rows):
    code,_,_,_=command(['git','clone','--no-hardlinks','--no-checkout',str(repo),str(target)],repo,120)
    check(code==0,'isolated_clone_failed')
    code,_,_,_=command(['git','-C',str(target),'switch','--detach',commit],target,60)
    check(code==0 and head(target)==commit and clean(target),'isolated_checkout_failed')
    actual(target,rows)
    return target

def execute_selected(repo,current,after,selected,source_bind,evidence,run_id):
    # Existing repo_dag benchmark regenerates tracked evidence; never let it mutate
    # the validated checkout or another test's input. Other tests use fresh clone.
    fresh=[]
    with tempfile.TemporaryDirectory(prefix='nol-selfhost-validation-',ignore_cleanup_errors=True) as t:
        temp=Path(t).resolve()
        main=[c for c in selected if c!='repo_dag']
        if main:
            checkout=fresh_checkout(repo,current,temp/'parallel',after)
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                fresh.extend(pool.map(lambda c:run_case(checkout,c,source_bind,evidence,run_id),main))
            actual(checkout,after);check(head(checkout)==current and clean(checkout),'unexpected_test_source_mutation')
        if 'repo_dag' in selected:
            checkout=fresh_checkout(repo,current,temp/'dag',after)
            rec=run_case(checkout,'repo_dag',source_bind,evidence,run_id)
            delta=git(checkout,'status','--porcelain=v1','--untracked-files=all').decode('utf-8').splitlines()
            check(all(x==' M docs/benchmarks/t13-dag/raw-receipts.json' for x in delta),'unexpected_dag_test_source_mutation')
            actual(checkout,after)
            body={k:v for k,v in rec.items() if k!='receipt_sha256'}
            body['generated_evidence_writes']=['docs/benchmarks/t13-dag/raw-receipts.json'] if delta else []
            if delta:
                raw=(checkout/'docs/benchmarks/t13-dag/raw-receipts.json').read_bytes()
                (evidence/run_id/'repo_dag'/'generated-receipt.json').write_bytes(raw)
                body['generated_evidence_sha256']=sha(raw)
            rec={**body,'receipt_sha256':sha(body)}
            (evidence/run_id/'repo_dag'/'receipt.json').write_bytes(canonical(rec)+b'\n')
            fresh.append(rec)
    return sorted(fresh,key=lambda r:r['case_id'])

def validate(repo,base,evidence,repeat=2,metadata=True):
    check(repo.is_dir() and repo.resolve()==repo,'repository_path')
    check(clean(repo),'validation_requires_clean_disposable_checkout')
    g=load_graph();ng=NodeGraph(g)
    check(1<=repeat<=2,'repeat_bound')
    current=head(repo);old=tree(repo,base);new=tree(repo,current)
    changed={p for p in set(old)|set(new) if old.get(p)!=new.get(p)}
    depmap=g['tests'];paths=changed|{p for t in depmap for p in t['dependency_paths']}
    before=manifest(repo,old,paths);after=manifest(repo,new,paths);actual(repo,after)
    payload={'before':before,'after':after,'tests':depmap}
    pure=ng.run('dev.test_selection.v1',payload,cached=True)
    repeated=ng.run('dev.test_selection.v1',payload,cached=True);check(pure==repeated,'selection_cache_mismatch')
    selected=pure['selected_cases'];selected=[x['case_id'] if isinstance(x,dict) else x for x in selected]
    check(all(c in CASES for c in selected),'unexpected_case')
    # No cached test result passes; each pass is a fresh execution. Shared explicit dependency binding.
    source_bind=sha({'commit':current,'inventory':after,'graph_sha256':g['graph_sha256']})
    evidence.mkdir(parents=True,exist_ok=False)
    try:model=official_models(ng,evidence) if metadata else {'status':'HOLD','reason':'metadata_not_requested','runtime_llm_calls':0}
    except (ValueError,KeyError,TypeError,OSError):model={'status':'HOLD','reason':'official_metadata_or_reducer_unverified','runtime_llm_calls':0}
    demo=restricted_demo(ng)
    rows=[]
    for i in range(repeat):
        fresh=execute_selected(repo,current,after,selected,source_bind,evidence,'run-'+str(i+1))
        actual(repo,after);check(head(repo)==current and clean(repo),'source_changed_during_tests')
        expected=[{'node_id':'dev.test_selection.v1','backend':'python','case_id':c} for c in selected]
        observed=[{'node_id':'dev.test_selection.v1','backend':'python','case_id':r['case_id'],'status':r['status'],'evidence_sha256':r['receipt_sha256']} for r in fresh]
        agg=ng.run('qa.test_result_aggregate.v1',{'expected':expected,'observed':observed}) if expected else None
        rows.append({'actual_test_runs':fresh,'aggregate':agg,'no_cached_test_pass':True})
    overall='PASS_SCOPED' if pure['status']=='READY' and selected and all(r['aggregate']['totals']['status']=='PASS' for r in rows) else 'FAIL' if any(x['status']=='FAIL' for r in rows for x in r['actual_test_runs']) else 'HOLD'
    branch=git(repo,'branch','--show-current').decode('utf-8').strip()
    plan={'status':'REVIEW_ONLY' if overall=='PASS_SCOPED' and branch.startswith('feat/') else 'HOLD','source_commit':current,'base_commit':base,'branch':branch,'target':'main','remote_push_authorized':False,'merge_authorized':False,'force_authorized':False}
    report={'schema':'nol.selfhost-dev-receipt.v1','status':overall,'graph_sha256':g['graph_sha256'],'source_sha256':source_bind,'source_commit':current,'base_commit':base,'pure_selection':pure,'model_roster':model,'restricted_dag':demo,'runs':rows,'node_execution_receipts':ng.events,'branch_plan':plan,'runtime_llm_calls':0,'external_write_actions':0,'scope':'declared source-to-test dependency map; not complete arbitrary code dependency or release certification; official metadata read only'}
    report['receipt_sha256']=sha(report);(evidence/'receipt.json').write_bytes(canonical(report)+b'\n');return report

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--repo',type=Path,required=True);ap.add_argument('--base',required=True);ap.add_argument('--evidence',type=Path,required=True);ap.add_argument('--repeat',type=int,default=2);ap.add_argument('--no-model-metadata',action='store_true');a=ap.parse_args()
    try:
        repo=a.repo.resolve();out=a.evidence.resolve();check(not out.is_relative_to(repo) and not out.is_relative_to(ROOT),'evidence_outside_source')
        r=validate(repo,a.base,out,a.repeat,not a.no_model_metadata)
        print(json.dumps({k:r[k] for k in ('status','graph_sha256','source_commit','receipt_sha256','branch_plan','runtime_llm_calls')},ensure_ascii=True));return 0 if r['status']=='PASS_SCOPED' else 1 if r['status']=='FAIL' else 2
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print(json.dumps({'status':'HOLD','reason':str(e) if isinstance(e,ValueError) else type(e).__name__}));return 2
if __name__=='__main__':raise SystemExit(main())
