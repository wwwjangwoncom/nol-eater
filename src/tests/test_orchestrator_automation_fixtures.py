import json,subprocess,sys,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
data=json.loads((ROOT/'fixtures/multilang/execute-automation-fixtures.json').read_text())
def run(v):
 p=subprocess.run([sys.executable,str(ROOT/'nol.py'),'run','dev.multilang.orchestrate.v1','--input',json.dumps(v)],cwd=ROOT,capture_output=True,text=True,timeout=120);assert p.returncode==0,p.stdout
 return json.loads(p.stdout)['result']['value']
blocked=copy.deepcopy(data);blocked['permissions']['local_subprocess']=False;assert run(blocked)['execution'] is None
out=run(data);e=out['execution']
assert e['automation_nodes']==13 and e['jobs'][0]['matched']==13
assert len(e['jobs'])==4 and out['actual_llm_cli_invocations']==0 and out['additional_cost_usd']==0
assert e['status']==('all_four_pass' if all(j['matched']==13 for j in e['jobs']) else 'hold_backend_missing_or_failed')
print(json.dumps({'status':'PASS','execution_status':e['status'],'slots':[{k:j.get(k) for k in ['slot_id','status','matched','held','failed']} for j in e['jobs']],'peak_concurrent_subprocesses':e['max_concurrent_subprocesses'],'semantic_sha256':e['fixture_semantic_sha256'],'extra_llm_calls':0},indent=2))
