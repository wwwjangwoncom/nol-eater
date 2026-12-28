"""Actual isolated Python/JS list, inspect, reuse, execution and conflict regression."""
import json,sys,subprocess,pathlib,hashlib
R=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(R/'tools'))
from registry_merge_plan import plan
from copy import deepcopy
from registry_growth_check import verify_registry_growth
C={'python':[sys.executable,'nol.py'],'javascript':['node','nol.mjs']}
def call(backend,args,data=None):
    raw=None if data is None else json.dumps(data,ensure_ascii=False).encode()
    p=subprocess.run(C[backend]+args,input=raw,capture_output=True,cwd=R,timeout=30)
    out=json.loads(p.stdout);assert p.returncode==0,(backend,args,out);return out
d=json.loads((R/'docs/benchmarks/universe-integration/source-map.json').read_text())
expected={(r['backend'],r['id']):r for r in d['plan']['add']}
registry={b:call(b,['list','--automation'])for b in C}
current=[]
for b,v in registry.items():
 for x in v['nodes']:
    n=x['id'];pin=x['source_sha256'];mm=[m for m,h in v['automation_source_sha256'].items()if h==pin];assert len(mm)==1
    current.append(dict(id=n,backend=b,module=mm[0],source_sha256=pin))
baseline_path=R/'fixtures/universe_integration/baseline-36b5622.json'
baseline_bytes=baseline_path.read_bytes()
assert hashlib.sha256(baseline_bytes).hexdigest()=='5ab1037a6a6c9438480cd159941dfdc3bd13afa07c488662ca84324647f515eb'
baseline=json.loads(baseline_bytes)
assert baseline['source_commit']=='36b56228a036f4c89f1a6b86bcfbd47308a805a9'
assert baseline['counts']=={'python':48,'javascript':42}
growth=verify_registry_growth(baseline['rows'],current,lambda b,id:call(b,['inspect',id]))
# Negative regression probes use synthetic mutations and never call real provider.
def rejected(rows):
    def supplied_inspect(b,id):
        x=next(x for x in rows if (x['backend'],x['id'])==(b,id))
        return {'id':id,'backend':b+'-automation','source_sha256':x['source_sha256']}
    try:verify_registry_growth(baseline['rows'],rows,supplied_inspect)
    except AssertionError:return
    raise AssertionError('growth regression accepted')
rejected(current+[current[0]])
old=baseline['rows'][0];rejected([x for x in current if (x['backend'],x['id'])!=(old['backend'],old['id'])])
rejected([dict(x,source_sha256='0'*64) if x==old else x for x in current])
badrow=dict(current[0],id='test.growth.v1',module='../bad.py');rejected(current+[badrow])
newrow={'id':'test.growth.v1','backend':'python','module':'test_growth.py','source_sha256':'f'*64}
try:verify_registry_growth(baseline['rows'],baseline['rows']+[newrow],lambda b,id:{'id':id,'backend':b+'-automation','source_sha256':'e'*64})
except AssertionError:pass
else:raise AssertionError('mismatched new inspect accepted')

assert plan(current,list(expected.values()))['status']=='PASS' and len(plan(current,list(expected.values()))['reuse'])==28
bad=deepcopy(list(expected.values())[0]);bad['source_sha256']='0'*64
assert plan(current,[bad])['status']=='HOLD'
fixtures={}
for p in sorted((R/'fixtures/launch_phase2a').glob('*.json'))+sorted((R/'fixtures/launch_supplement').glob('*.json')): fixtures[p.stem]=json.loads(p.read_text())
fixtures['launch.preflight_check.v1']={'channel':'github','draft':'An original synthetic draft','logged_in':True,'account_verified':True,'prior_posts':[]}
fixtures['launch.channel_capability_check.v1']={'channel':'youtube','http_status':200,'phone_verified':True,'clickable_links':True,'custom_thumbnail':True,'account_age_days':None,'required_age_days':None,'link_count':None,'max_links':None}
s={'observed_at_ms':1000000,'github':{'stars':2,'forks':1,'issues':0},'youtube_oembed':True,'comments':[]}
fixtures['launch.post_monitor.v1']={'previous':s,'current':{**s,'observed_at_ms':8200000}}
fixtures['mail.reply_extract.v1']={'mailbox':'gmail','sender':'Notifications <notice@updates.itch.io>','subject':'New reply','text':'','html':'<a href="https://itch.io/post/12345">Reply</a> <a href="https://itch.io/t/54321/test-topic">Topic</a>','sender_authenticated':True,'prior_dedup_sha256':[]}
fixtures['community.reply_fetch.v1']={'platform':'github','reply_url':'https://github.com/owner/repo/issues/12#issuecomment-234','source_url':'https://api.github.com/repos/owner/repo/issues/comments/234','source_kind':'public_api','http_status':200,'public_observation':True,'reply':{'reply_id':'234','author':'synthetic-user','content':'Synthetic public reply.','created_at':'2026-12-28T00:00:00Z','parent_title':'Synthetic issue','parent_url':'https://github.com/owner/repo/issues/12'}}
assert set(fixtures)=={id for b,id in expected},(set(fixtures),{id for b,id in expected})
rows=[]
for id,v in sorted(fixtures.items()):
 meta={'signature':id,'completed_runs':3,'locale':'en'}
 values=[]
 for b in C:
    desc=call(b,['inspect',id]);assert desc['source_sha256']==expected[b,id]['source_sha256']
    reuse=call(b,['preflight','--workflow',json.dumps(meta)])
    assert reuse['route']=='VERIFIED_REUSE' and reuse['node_id']==id and reuse['extra_llm_calls']==0
    a=call(b,['run',id,'--input','-'],v)
    z=call(b,['run','auto','--input','-','--workflow',json.dumps(meta)],v)
    assert a['result_sha256']==z['result_sha256'] and a['result']==z['result'] and a['extra_llm_calls']==z['extra_llm_calls']==0
    values.append(a)
 assert values[0]['result']==values[1]['result'] and values[0]['result_sha256']==values[1]['result_sha256']
 rows.append({'node_id':id,'actual_call_count':8,'result_sha256':values[0]['result_sha256'],'verified_reuse':True})
out={'status':'PASS','nodes':len(rows),'actual_cli_calls':2+sum(x['actual_call_count']for x in rows),'python_js_parity':len(rows),'growth':growth,'actual_growth_inspect_calls':growth['new_inspect_calls'],'native':'HOLD','rows':rows,'runtime_llm_calls':0}
print(json.dumps(out));(R/'docs/benchmarks/universe-integration/registry-reuse-results.json').write_bytes(json.dumps(out,indent=2).encode()+b'\n')
