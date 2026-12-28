import json,sys,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[2]
def run(cmd,i):
    p=subprocess.run(cmd+['run','dev.source_pin_manifest.v1','--input',json.dumps(i)],cwd=root,capture_output=True,text=True,encoding='utf-8')
    return p.returncode,json.loads(p.stdout)
a='a'*64;b='b'*64
cases=[({'pairs':[{'stem':'abc','python_sha256':a,'javascript_sha256':b,'reviewed':True}],'existing':{}},'PASS',0),({'pairs':[{'stem':'abc','python_sha256':a,'javascript_sha256':b,'reviewed':False}],'existing':{}},'HOLD',0),({'pairs':[{'stem':'abc','python_sha256':a,'javascript_sha256':b,'reviewed':True}],'existing':{'abc.py':b}},'HOLD',0),({'pairs':[{'stem':'../abc','python_sha256':a,'javascript_sha256':b,'reviewed':True}],'existing':{}},'SCHEMA',1)]
for i,state,rc in cases:
    p=run([sys.executable,'-B','nol.py'],i);j=run(['node','nol.mjs'],i)
    assert p[0]==j[0]==rc,(p,j)
    if rc==0:
        assert p[1]['result_sha256']==j[1]['result_sha256'] and p[1]['result']['value']['state']==state and p[1]['extra_llm_calls']==j[1]['extra_llm_calls']==0
    else: assert p[1]['error']['code']==j[1]['error']['code']==state
print('4 fixtures x 2 real CLI = 8/8; no external actions')

