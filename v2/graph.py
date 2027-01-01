from concurrent.futures import ThreadPoolExecutor
from .host import *

def evaluate(qs):
    if os.getenv('NOL_BACKEND','python')=='python':return list(map(answer,qs))
    p=subprocess.run(commands()[os.environ['NOL_BACKEND']],input=b''.join(map(raw,qs)),capture_output=True,check=True,timeout=180)
    out=list(map(parse,p.stdout.splitlines()))
    check(len(out)==len(qs))
    return out

def execute(data,project,workers=1):
    check(set(data)<={'nodes','expected'})
    nodes=data['nodes']
    check(1<=workers<=16 and isinstance(nodes,list) and 0<len(nodes)<=20000)
    for n in nodes:
        check(set(n)=={'id','op','value','deps'} and re.fullmatch('[A-Za-z0-9_-]{1,96}',n['id']))
        check(isinstance(n['value'],str) and n['op'] in ('join','sha','check','fail'))
        check(isinstance(n['deps'],list) and len(n['deps'])==len(set(n['deps'])))
    layers=call('plan',nodes=nodes)
    by_id={n['id']:n for n in nodes}
    values={}
    state=project.path('graph.json')
    previous={}
    environment=cache_environment()
    if state.exists():
        old=read(state)
        if old.get('cache_schema')==CACHE_SCHEMA and old.get('environment_sha256')==environment:
            check(old['digest']==sha(enc([CACHE_SCHEMA,environment,old['keys'],old['values']])),'CORRUPT')
            previous=old['keys']
    keys={}
    executed=[]
    expected=data.get('expected',{})
    check(set(expected)<=set(by_id))
    with ThreadPoolExecutor(workers) as pool:
        for layer in layers:
            signatures=[[CACHE_SCHEMA,environment,by_id[k],[keys[d] for d in by_id[k]['deps']]] for k in layer]
            keys.update(zip(layer,call('cache_keys',rows=signatures)))
            active=[]
            for k in layer:
                if previous.get(k)==keys[k] and (k not in expected or expected[k]==old['values'][k]):values[k]=old['values'][k]
                else:active.append(k)
            layer=active
            if not layer:continue
            executed.extend(layer)
            qs=[]
            for k in layer:
                n=by_id[k]
                inputs=[values[d] for d in n['deps']]
                check(len(n['value'])+sum(map(len,inputs))<=1000000,'LIMIT')
                qs.append(dict(op='eval',kind=n['op'],value=n['value'],inputs=inputs))
            if workers==1 or len(qs)==1:
                results=evaluate(qs)
            else:
                batches=[qs[i::workers] for i in range(min(workers,len(qs)))]
                results=[None]*len(qs)
                for i,part in enumerate(pool.map(evaluate,batches)):results[i::workers]=part
            steps=[dict(id=k,ok=r['ok'],actual=r.get('value'),expected=expected.get(k,r.get('value'))) for k,r in zip(layer,results)]
            if any(not s['ok'] or s['actual']!=s['expected'] for s in steps):
                fault=call('trace_localize',steps=steps)
                return dict(ok=False,error='ROLLBACK',first_fault=fault,committed=False)
            for k,r in zip(layer,results):values[k]=r['value']
    check(cache_environment()==environment,'ENVIRONMENT_CHANGED')
    if executed or previous.keys()!=keys.keys():
        write(state,dict(keys=keys,values=values,cache_schema=CACHE_SCHEMA,environment_sha256=environment,digest=sha(enc([CACHE_SCHEMA,environment,keys,values]))))
    return dict(ok=True,layers=layers,values=values,executed=executed,reused=len(nodes)-len(executed),cache_schema=CACHE_SCHEMA,environment_sha256=environment)

def run(args):
    check(len(args)<=1)
    data=parse(sys.stdin.buffer.read(64000001))
    result=execute(data,Project('.'),int(args[0]) if args else 1)
    return result
