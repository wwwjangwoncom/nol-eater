"""Real CLI integration smoke incl approved supplemental nodes and held evidence."""
import ast,hashlib,json,os,sys,subprocess
from pathlib import Path
R=Path(__file__).resolve().parents[2]
def call(cmd,i,v):
    p=subprocess.run(cmd+['run',i,'--input','-'],cwd=R,input=json.dumps(v,ensure_ascii=False).encode(),capture_output=True,timeout=30,env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'})
    return p.returncode,json.loads(p.stdout)
def ck(i,v,expected=None,rust=False):
    py=call([sys.executable,'-B','nol.py'],i,v);js=call(['node','nol.mjs'],i,v)
    assert py[0]==js[0]==0 and py[1]['result_sha256']==js[1]['result_sha256'],(i,py,js)
    r=py[1]['result']['value'];assert py[1]['extra_llm_calls']==js[1]['extra_llm_calls']==0
    if expected is not None:assert r.get('state',r.get('status',r.get('route')))==expected,(i,r)
    if rust:
        p=subprocess.run([sys.executable,'-B','nol.py','run',i,'--input','-','--backend','rust'],cwd=R,input=json.dumps(v,ensure_ascii=False).encode(),capture_output=True,timeout=30,env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'})
        a=json.loads(p.stdout);assert p.returncode==0 and a['result_sha256']==py[1]['result_sha256'] and a['extra_llm_calls']==0,(i,a,py)
    return {'node_id':i,'result_sha256':py[1]['result_sha256'],'actual_backends':3 if rust else 2}
a='a'*64;b='b'*64
cases=[
 ('meta.repeat_detect_nudge.v1',{'phase':'before_reply','workflow_signature':a,'completed_runs':[{'workflow_signature':a,'execution_sha256':b}],'manual_steps':[],'existing_node':None,'decision':{'workflow_signature':a,'state':'none'},'always_offer':True},'OFFER',True),
 ('task.eta_progress.v1',{'stages':[{'id':'a','depends_on':[],'status':'completed','actual_ms':120,'elapsed_ms':None,'history_ms':[]},{'id':'b','depends_on':['a'],'status':'pending','actual_ms':None,'elapsed_ms':None,'history_ms':[100,200,300]}]},None,True),
 ('task.eta_progress.v1',{'stages':[{'id':'a','depends_on':[],'status':'blocked','actual_ms':None,'elapsed_ms':None,'history_ms':[]}]},'HOLD',True),
 ('dev.native_pin_manifest.v1',{'backend':'rust','existing':{'src/main.rs':a},'sources':[{'path':'src/main.rs','previous':a,'observed':b,'approved':b}]},'PASS',False),
 ('dev.native_pin_manifest.v1',{'backend':'rust','existing':{'src/main.rs':a},'sources':[{'path':'src/main.rs','previous':a,'observed':b,'approved':a}]},'HOLD',False),
 ('qa.test_result_aggregate.v1',{'expected':[{'node_id':'qa.test.v1','backend':'python','case_id':'A'},{'node_id':'qa.test.v1','backend':'rust','case_id':'A'}],'observed':[{'node_id':'qa.test.v1','backend':'python','case_id':'A','status':'PASS','evidence_sha256':a}]},None,False)]
for p in sorted((R/'fixtures/launch_phase2a').glob('*.json')):
    v=json.loads(p.read_text(encoding='utf8'));cases.append((p.stem,v,None,True))
rows=[ck(*c) for c in cases]
print(json.dumps({'status':'PASS','actual_cli_calls':sum(r['actual_backends'] for r in rows),'rows':rows},ensure_ascii=False))

