"""Explicit read-only GitHub Actions observation host; no dispatch, retry or cancellation."""
import argparse,hashlib,json,pathlib,re,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'/'cli'))
from ci_runner_observation import run, NODE, head, text, OS

def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def exact(x,keys):
    if type(x) is not dict or set(x)!=set(keys.split()):raise ValueError('invalid observation plan')
def positive(x):
    if type(x) is not int or not 0<x<=2**53-1:raise ValueError('invalid identifier')
    return x

def get(path):
    # Explicit GET only; require authenticated gh configuration, never read or expose token.
    p=subprocess.run(['gh','api','--method','GET',path],capture_output=True,timeout=45,check=False)
    if p.returncode or len(p.stdout)>8*1024*1024:raise ValueError('GitHub read-only observation unavailable or oversized')
    return json.loads(p.stdout)

def observe(plan):
    exact(plan,'repository runs');repo=plan['repository']
    if type(repo) is not str or re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}',repo) is None or repo.split('/')[1] in ('.','..'):raise ValueError('invalid repository')
    if type(plan['runs']) is not list or not 1<=len(plan['runs'])<=16:raise ValueError('bounded explicit runs required')
    allowed={x['case_id'] for x in json.loads((ROOT/'tools/selfhost_dev_graph.json').read_bytes())['tests']}
    # Validate every explicit identity and binding before any network request.
    seen=set();binding_keys=set();total=0
    for spec in plan['runs']:
        exact(spec,'id attempt head_sha workflow bindings');rid=positive(spec['id']);attempt=positive(spec['attempt']);head(spec['head_sha']);text(spec['workflow'])
        if not 1<=attempt<=1000 or (rid,attempt) in seen:raise ValueError('duplicate/invalid run attempt')
        seen.add((rid,attempt))
        if type(spec['bindings']) is not list:raise ValueError('invalid bindings')
        total+=len(spec['bindings'])
        if total>256:raise ValueError('bounded bindings required')
        for b in spec['bindings']:
            exact(b,'test_id job_id check os_label step_name');positive(b['job_id']);text(b['check']);text(b['step_name'])
            if type(b['test_id']) is not str or b['test_id'] not in allowed or type(b['os_label']) is not str or OS.fullmatch(b['os_label']) is None:raise ValueError('invalid expected step binding')
            key=(rid,attempt,b['job_id'],b['test_id'],b['step_name'])
            if key in binding_keys:raise ValueError('duplicate expected step binding')
            binding_keys.add(key)
    started=int(time.time()*1000);runs=[];bindings=[]
    for spec in plan['runs']:
        exact(spec,'id attempt head_sha workflow bindings');rid=positive(spec['id']);attempt=positive(spec['attempt'])
        base=f'repos/{repo}/actions/runs/{rid}/attempts/{attempt}';r=get(base)
        if (r['id'],r['run_attempt'],r['head_sha'],r['name'])!=(rid,attempt,spec['head_sha'],spec['workflow']):raise ValueError('run identity differs from explicit plan')
        listed=get(base+'/jobs?per_page=100');raw=listed['jobs']
        if type(raw) is not list or listed['total_count']!=len(raw) or len(raw)>100:raise ValueError('complete bounded official job listing required')
        jobs=[]
        for j in raw:
            steps=j['steps']
            if steps is None and j['status'] in {'queued','waiting','requested','pending'}:steps=[]
            if type(steps) is not list:raise ValueError('official steps unavailable')
            jobs.append({'id':j['id'],'run_id':j['run_id'],'attempt':j['run_attempt'],'head_sha':j['head_sha'],'name':j['name'],'status':j['status'],'conclusion':j['conclusion'],'labels':j['labels'],'steps':[{k:step[k] for k in ('number','name','status','conclusion')} for step in steps]})
        runs.append({'id':rid,'attempt':attempt,'head_sha':r['head_sha'],'workflow':r['name'],'status':r['status'],'conclusion':r['conclusion'],'jobs':jobs})
        if type(spec['bindings']) is not list or len(spec['bindings'])>512:raise ValueError('bounded bindings required')
        for b in spec['bindings']:
            exact(b,'test_id job_id check os_label step_name')
            if b['test_id'] not in allowed:raise ValueError('test id not in existing selfhost DAG')
            bindings.append({'run_id':rid,'attempt':attempt,'head_sha':spec['head_sha'],'workflow':spec['workflow'],**b})
    observed=int(time.time()*1000)
    data={'repository':repo,'as_of':observed,'runs':runs,'bindings':bindings};result=run(NODE,data)
    source_hashes={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ('src/cli/ci_runner_observation.py','tools/ci_runner_observe.py','tools/selfhost_dev_graph.json')}
    envelope={'source_sha256':source_hashes,'plan_sha256':hashlib.sha256(canonical(plan)).hexdigest(),'source':'official GitHub Actions API via gh GET only','observation_interval_ms':[started,observed],'snapshot_sha256':hashlib.sha256(canonical(data)).hexdigest(),'input':data,'result':result,'external_mutations':0,'runtime_llm_calls':0}
    envelope['receipt_sha256']=hashlib.sha256(canonical(envelope)).hexdigest();return envelope

def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',required=True,type=pathlib.Path);p.add_argument('--out',required=True,type=pathlib.Path);a=p.parse_args()
    if a.out.exists():raise ValueError('receipt path already exists')
    with a.plan.open('rb') as f:data=f.read(256*1024+1)
    if len(data)>256*1024:raise ValueError('observation plan too large')
    result=observe(json.loads(data))
    with a.out.open('xb') as f:f.write(canonical(result)+b'\n')
    print(json.dumps({'receipt_sha256':result['receipt_sha256'],'snapshot_sha256':result['snapshot_sha256'],'runs':len(result['input']['runs']),'bindings':len(result['input']['bindings']),'external_mutations':0}))
if __name__=='__main__':main()
