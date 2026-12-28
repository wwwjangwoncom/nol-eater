"""Offline replay of the recorded 3-node fixture; does not call a model or overwrite evidence."""
import json,hashlib,subprocess,sys,time,statistics
from pathlib import Path
D=Path(__file__).resolve().parent; REPO=D.parents[2]
f=json.loads((D/'fixture.json').read_text(encoding='utf-8'))
expected=json.loads((D/'expected.json').read_text(encoding='utf-8'))
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(x):return hashlib.sha256((x if isinstance(x,bytes) else canon(x).encode())).hexdigest()
def node(id,data):
    st=time.perf_counter();p=subprocess.run([sys.executable,'-B',str(REPO/'nol.py'),'run',id,'--input',canon(data)],cwd=REPO,capture_output=True,text=True,encoding='utf-8',timeout=30);wall=(time.perf_counter()-st)*1000
    if p.returncode: raise RuntimeError('NOL node failed: '+id+' '+p.stderr[:300])
    x=json.loads(p.stdout);return x['result']['value'],{'node':id,'wall_ms':wall,'reported_node_ms':x.get('duration_ms'),'raw_sha256':sha(p.stdout.encode()),'value_sha256':sha(x['result']['value']),'extra_llm_calls':x.get('extra_llm_calls')}
def chain():
    t=time.perf_counter();a,la=node('mail.triage_filter.v1',f['mail']);b,lb=node('notion.poll_diff.v1',f['notion'])
    lookup={('mail',m['id']):m['subject'] for m in a['passed']};lookup.update({('notion',m['row']['id']):m['row']['title'] for m in b['changes']})
    items=[{**m,'title':lookup[(m['source'],m['id'])]} for m in f['metadata'] if (m['source'],m['id']) in lookup]
    c,lc=node('briefing.rank_pack.v1',{'today':f['today'],'items':items})
    out={'mail_passed':[m['id'] for m in a['passed']],'mail_blocked':[m['id'] for m in a['blocked']],'notion_changed':[{'id':m['row']['id'],'kind':m['kind']} for m in b['changes']],'ranked':[{k:m[k] for k in ('source','id','title','d_day','rank')} for m in c['ranked']]}
    return {'wall_ms':(time.perf_counter()-t)*1000,'nodes':[la,lb,lc],'output':out,'semantic_sha256':sha(out),'extra_llm_calls':0}
if __name__=='__main__':
 rows=[]
 for i in range(3):
  x=chain();assert x['output']==expected and x['extra_llm_calls']==0
  assert all(n['extra_llm_calls']==0 for n in x['nodes'])
  rows.append({'wall_ms':x['wall_ms'],'semantic_sha256':x['semantic_sha256'],'extra_llm_calls':0})
 print(json.dumps({'correct':3,'runs':rows,'median_ms':statistics.median(x['wall_ms'] for x in rows)},indent=2))
