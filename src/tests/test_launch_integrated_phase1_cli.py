"""Exercise actual CLI with pinned source modules and stdin, not only direct function imports."""
import concurrent.futures as cf, hashlib,json,os,subprocess,sys
from pathlib import Path
R=Path(__file__).resolve().parents[2];sys.path.insert(0,str(R/'src/cli'))
import launch_phase1,launch_publish
from launch_phase1 import run as phase1
from launch_publish import run as publish
def invoke(cmd,node,value):
    b=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
    p=subprocess.run(cmd+['run',node,'--input','-'],cwd=R,input=b,capture_output=True,timeout=60,env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'})
    return p.returncode,json.loads(p.stdout)
def case(c):
    name,node,data,oracle=c
    try: expected=oracle(node,data)
    except (ValueError,TypeError,KeyError): expected=None
    a=invoke([sys.executable,'-B','nol.py'],node,data); b=invoke(['node','nol.mjs'],node,data)
    lane=None
    if '--rust' in sys.argv:
        raw=json.dumps(data,ensure_ascii=False).encode()
        proc=subprocess.run([sys.executable,'-B','nol.py','run',node,'--input','-','--backend','rust'],cwd=R,input=raw,capture_output=True,timeout=60,env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'})
        lane=(proc.returncode,json.loads(proc.stdout))
    if expected is None:
        assert a[0]==b[0]==1 and a[1]['error']['code']==b[1]['error']['code']=='SCHEMA',(name,a,b)
        if lane: assert lane[0]==1 and lane[1]['error']['code']=='SCHEMA',(name,lane)
        return name,'expected_reject'
    assert a[0]==b[0]==0,(name,a,b)
    assert a[1]['result']['value']==b[1]['result']['value']==expected,(name,a[1]['result']['value'],b[1]['result']['value'],expected)
    assert a[1]['result_sha256']==b[1]['result_sha256'] and a[1]['extra_llm_calls']==b[1]['extra_llm_calls']==0,(name,a,b)
    if lane: assert lane[0]==0 and lane[1]['result_sha256']==a[1]['result_sha256'] and lane[1]['extra_llm_calls']==0,(name,lane)
    return name,'matched'
p=[(x['name'],x['node_id'],x['input'],phase1) for x in json.loads((R/'src/tests/launch_phase1_vectors.json').read_text(encoding='utf8'))]
q=[(x['name'],x['node'],x['data'],publish) for x in json.loads((R/'fixtures/launch_publish/vectors.json').read_text(encoding='utf8'))]
# The large case exercises actual stdin (over Windows argument length) and the node-specific bound.
d=json.loads((R/'fixtures/launch_publish/vectors.json').read_text(encoding='utf8'))[0]['data']
d['body']='A'*40000; d['source_sha256']=launch_publish.sha({k:v for k,v in d.items() if k in ('repo','tag','commit','title','body','discussion','assets')})
q.append(('large_release_stdin',launch_publish.RELEASE,d,publish))
if __name__=='__main__':
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        rows=list(ex.map(case,p+q))
    print(json.dumps({'state':'PASS','cases':len(rows),'actual_cli_calls':(3 if '--rust' in sys.argv else 2)*len(rows),'expected_rejects':sum(a[1]=='expected_reject' for a in rows),'matched':sum(a[1]=='matched' for a in rows),'extra_llm_calls':0},ensure_ascii=False))

