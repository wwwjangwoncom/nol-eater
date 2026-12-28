import json,subprocess,sys,copy,os,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
data=json.loads((ROOT/'fixtures/multilang/execute-automation-fixtures.json').read_text())
def run(v):
 p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.multilang.orchestrate.v1','--input',json.dumps(v)],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=120,env={**os.environ,'PYTHONUTF8':'0','PYTHONIOENCODING':'cp949'});assert p.returncode==0,p.stdout
 return json.loads(p.stdout)['result']['value']
blocked=copy.deepcopy(data);blocked['permissions']['local_subprocess']=False;assert run(blocked)['execution'] is None
out=run(data);e=out['execution']
assert e['automation_nodes']==13 and e['jobs'][0]['matched']==13

# Every available lane must match the independently pinned 13 hashes even with
# a hostile parent locale; missing native artifacts remain explicit HOLD.
if shutil.which('node'): assert e['jobs'][1]['matched']==13,e['jobs'][1]
native=ROOT/'src/cli/native/bin'
for index,name in ((2,'rust'),(3,'cpp')):
 binary=native/('nol_automation_'+name+('.exe' if os.name=='nt' else ''))
 manifest=native/('automation_'+name+'.json')
 job=e['jobs'][index]
 if binary.is_file() and manifest.is_file(): assert job['matched']==13,job
 elif not binary.exists() and not manifest.exists(): assert job['held']==13 and not job['failed'],job
assert len(e['jobs'])==4 and out['actual_llm_cli_invocations']==0 and out['additional_cost_usd']==0
assert e['status']==('all_four_pass' if all(j['matched']==13 for j in e['jobs']) else 'hold_backend_missing_or_failed')
print(json.dumps({'status':'PASS','execution_status':e['status'],'slots':[{k:j.get(k) for k in ['slot_id','status','matched','held','failed']} for j in e['jobs']],'peak_concurrent_subprocesses':e['max_concurrent_subprocesses'],'semantic_sha256':e['fixture_semantic_sha256'],'extra_llm_calls':0},indent=2))
