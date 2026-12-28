import copy,json,pathlib,subprocess,sys
root=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'src/cli'))
import agent_catalog_refresh as m
import agent_catalog_host as h
NOW=1700000000000
old=dict(provider='antigravity',source='agy_models',observed_at=NOW-1000,binary_version='1.1.0',binary_sha256='a'*64,source_sha256='b'*64,catalog_complete=True,source_verified=True,authenticated=True,overage_disabled=True,models=[dict(id='gemini-old-low',route_id='gemini-old-low',efforts=['low'],default_effort='low',listed=True,route_verified=True,quota_group_ids=['gemini-5h'])],quotas=[dict(group_id='gemini-5h',observed_at=NOW-1000,remaining_bp=8000,evidence_sha256='c'*64,verified=True)])
new=copy.deepcopy(old);new['observed_at']=NOW;new['binary_version']='1.2.0';new['binary_sha256']='d'*64;new['models'][0]['id']='gemini-future-medium';new['models'][0]['route_id']='gemini-future-medium'
def payload(a=old,b=new):return dict(as_of=NOW,prior=[copy.deepcopy(a)],current=[copy.deepcopy(b)])
cases=[]
def add(name,d,check=None):cases.append((name,copy.deepcopy(d),check))
add('add_remove_version',payload(),lambda a:a['providers'][0]['added_ids']==['gemini-future-medium'] and a['providers'][0]['removed_ids']==['gemini-old-low'] and a['providers'][0]['version_changed'])
d=payload();d['current'][0]['catalog_complete']=False;d['current'][0]['source_verified']=False;d['current'][0]['models']=[];add('partial_not_removal',d,lambda a:a['providers'][0]['comparison_status']=='HOLD' and not a['providers'][0]['removed_ids'])
d=payload(old,old);d['current'][0]['models'][0]['efforts'].append('high');add('effort_change',d,lambda a:a['providers'][0]['changed_models']==[{'id':'gemini-old-low','fields':['efforts']}])
d=payload(old,old);d['current'][0]['models'][0]['quota_group_ids']=['new-group'];add('alias_unknown',d,lambda a:a['providers'][0]['current_catalog']['models'][0]['status']=='HOLD')
d=payload();d['current'][0]['quotas'][0]['observed_at']=NOW-300001;add('stale_quota',d,lambda a:a['providers'][0]['current_catalog']['models'][0]['status']=='HOLD')
d=payload();d['current'][0]['observed_at']=NOW-600001;add('stale_list',d,lambda a:a['providers'][0]['current_catalog']['models'][0]['status']=='HOLD')
d=payload();d['current'][0]['overage_disabled']=None;add('unknown_overage',d,lambda a:a['providers'][0]['current_catalog']['models'][0]['status']=='HOLD')
d=payload();d['current'][0]['models'][0]['route_verified']=False;add('listed_not_routed',d,lambda a:a['providers'][0]['current_catalog']['models'][0]['status']=='HOLD')
d=payload();d['current'][0]['models'].append(copy.deepcopy(d['current'][0]['models'][0]));add('duplicate_model',d,'invalid')
d=payload();d['current'][0]['quotas'].append(copy.deepcopy(d['current'][0]['quotas'][0]));add('duplicate_group',d,'invalid')
d=payload();d['current']=[];add('provider_missing',d,lambda a:a['providers'][0]['comparison_status']=='HOLD' and a['providers'][0]['current_catalog'] is None)
d=payload();d['prior']=[];add('first_snapshot',d,lambda a:a['providers'][0]['comparison_status']=='HOLD' and not a['providers'][0]['added_ids'])
# host parsers accept novel official ID; do not infer access, reject malformed listing.
p=h.agy_models(b'gemini-9-future-xhigh\tNovel Model (XHigh)\nother-provider-new\tNovel Name\n')
assert [x['id'] for x in p]==['gemini-9-future-xhigh','other-provider-new'] and p[1]['quota_group_ids']==[] and not p[0]['route_verified']
try:h.agy_models(b'bad row');raise AssertionError('accepted malformed listing')
except ValueError:pass
try:h.refresh(False);raise AssertionError('unapproved host call')
except PermissionError:pass
js="import {run} from './src/cli/agent_catalog_refresh.mjs';let b='';for await(const c of process.stdin)b+=c;try{console.log(JSON.stringify(run('agent.catalog_refresh_diff.v1',JSON.parse(b))))}catch(e){process.exitCode=2}"
rows=[]
for n,d,ch in cases:
 try:a=m.run(m.NODE,d)
 except ValueError:a=None
 p=subprocess.run(['node','--input-type=module','-e',js],cwd=root,input=json.dumps(d).encode(),capture_output=True)
 b=json.loads(p.stdout) if p.returncode==0 else None
 assert a==b,(n,a,b,p.stderr)
 if ch=='invalid':assert a is None
 else:assert ch(a),n;assert a['result_sha256']==m.sha({k:v for k,v in a.items() if k!='result_sha256'})
 rows.append(dict(name=n,sha256=None if a is None else a['result_sha256'],result='reject' if a is None else 'match'))
f=root/'fixtures/catalog_refresh';f.mkdir(exist_ok=True)
(f/'vectors.json').write_text(json.dumps([dict(name=n,data=d) for n,d,c in cases],indent=2),encoding='utf8')
(f/'results.json').write_text(json.dumps(dict(scenarios=len(rows),checks=len(rows)*2,host_parser_checks=3,rows=rows),indent=2),encoding='utf8')
print(len(rows),'scenarios',len(rows)*2,'checks, plus three host parser/gate checks')