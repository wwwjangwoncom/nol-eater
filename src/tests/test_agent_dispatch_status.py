import copy,json,subprocess,sys,pathlib
root=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'src/cli'))
import agent_dispatch_status as m
NOW=1700000000000
def model(x,g,available=True,verified=True):return dict(model_id=x,listed=True,available=available,route_verified=verified,quota_group_ids=g)
def quota(g,bp=8700,offset=0):return dict(group_id=g,remaining_bp=bp,observed_at=NOW-offset,evidence_sha256='c'*64,verified=True)
def provider(pid,models,qs):return dict(provider=pid,source=m.LIST_SOURCES[pid],observed_at=NOW,source_sha256='d'*64,official=True,verified=True,authenticated=True,overage_disabled=True,models=models,quotas=qs)
i=dict(as_of=NOW,providers=[provider('antigravity',[model('synthetic-neon',['weekly','5h']),model('synthetic-carbon',['weekly','5h']),model('synthetic-claude',['thirdparty']),model('synthetic-orchestrator',['weekly','5h'],None,False)],[quota('weekly'),quota('5h'),quota('thirdparty',0)]),provider('codex',[model('synthetic-codex',['5h'])],[quota('5h')])])
j=dict(job_id='job-1',provider='codex',model_id='synthetic-codex',scope='source.review',source_sha256='e'*64,receipts=[])
def receipt(j,state,ts,usage=None):
 x={k:j[k] for k in ('job_id','provider','model_id','scope','source_sha256')}
 x.update(observed_at=ts,state=state,evidence_kind=m.KINDS[state],evidence_sha256='f'*64,verified=True,usage=usage)
 x['receipt_sha256']=m.sha(x);return x
def chain(*states,offset=50,usage=None):
 x=copy.deepcopy(j);x['receipts']=[receipt(x,k,NOW-offset-10*(len(states)-n),usage if n==len(states)-1 else None) for n,k in enumerate(states)];return x
def dispatch(x):return dict(as_of=NOW,inventory_input=copy.deepcopy(i),jobs=[x])
def fail():
 x=dict(as_of=NOW,inventory_input=copy.deepcopy(i),job_id=j['job_id'],source_sha256=j['source_sha256'],provider=j['provider'],model_id=j['model_id'],fallback_provider='antigravity',fallback_model_id='synthetic-neon',fallback_approved=True,prior_fallbacks=0)
 r={k:x[k] for k in ('job_id','source_sha256','provider','model_id')};r.update(observed_at=NOW-1,stage='initialization',error_category='initialization',turn_started=False,completion_known=True,external_effects_verified_none=True,spend_verified_zero=True,verified=True,evidence_sha256='a'*64)
 r['receipt_sha256']=m.sha(r);x['failure_receipt']=r;return x
def reseal(r):
 r['receipt_sha256']=m.sha({k:v for k,v in r.items() if k!='receipt_sha256'})
cases=[]
def add(name,node,d,check=None):cases.append((name,node,copy.deepcopy(d),check))
add('shared_quota',m.INVENTORY,i,lambda a:len(a['providers'][0]['quotas'])==3 and sum(x['status']=='ELIGIBLE_REVIEW_ONLY' for x in a['providers'][0]['models'])==2)
d=copy.deepcopy(i);d['providers'][0]['quotas'][0]['observed_at']=NOW-300001;add('stale_quota',m.INVENTORY,d,lambda a:all(x['status']=='HOLD' for x in a['providers'][0]['models']))
d=copy.deepcopy(i);d['providers'][0]['overage_disabled']=None;add('unknown_overage',m.INVENTORY,d,lambda a:all(x['status']=='HOLD' for x in a['providers'][0]['models']))
d=copy.deepcopy(i);d['providers'][0]['verified']=False;add('unverified_list',m.INVENTORY,d,lambda a:all(x['status']=='HOLD' for x in a['providers'][0]['models']))
d=copy.deepcopy(i);d['providers'][0]['quotas'].append(d['providers'][0]['quotas'][0]);add('duplicate_quota',m.INVENTORY,d,'invalid')
d=copy.deepcopy(i);d['providers'][0]['models'][0]['model_id']='x\r';add('bad_model_id',m.INVENTORY,d,'invalid')
for state,states in [('indeterminate',()),('assigned',('assigned',)),('preflight',('assigned','preflight')),('running',('assigned','preflight','running')),('completed',('assigned','preflight','running','completed')),('failed',('assigned','preflight','running','failed')),('HOLD',('assigned','HOLD'))]:
 add('state_'+state,m.DISPATCH,dispatch(chain(*states)),lambda a,s=state:a['jobs'][0]['state']==s)
add('stale_heartbeat',m.DISPATCH,dispatch(chain('assigned','preflight','running',offset=120001)),lambda a:a['jobs'][0]['state']=='indeterminate')
add('skip_assignment',m.DISPATCH,dispatch(chain('running')),lambda a:a['jobs'][0]['state']=='indeterminate')
add('terminal_reopen',m.DISPATCH,dispatch(chain('assigned','preflight','completed','running')),lambda a:a['jobs'][0]['state']=='indeterminate')
d=chain('assigned','preflight','running');d['receipts'][-1]['source_sha256']='0'*64;reseal(d['receipts'][-1]);add('wrong_source',m.DISPATCH,dispatch(d),lambda a:a['jobs'][0]['state']=='indeterminate')
d=chain('assigned','preflight','running');d['receipts'][-1]['receipt_sha256']='0'*64;add('bad_receipt_hash',m.DISPATCH,dispatch(d),lambda a:a['jobs'][0]['state']=='indeterminate')
d=chain('assigned','preflight','running');d['receipts'][-1]['observed_at']=NOW+1;reseal(d['receipts'][-1]);add('future_heartbeat',m.DISPATCH,dispatch(d),lambda a:a['jobs'][0]['state']=='indeterminate')
d=chain('assigned','preflight','completed',usage=dict(input_tokens=0,output_tokens=27,verified=True,evidence_sha256='a'*64));add('verified_usage',m.DISPATCH,dispatch(d),lambda a:a['jobs'][0]['usage']['output_tokens']==27)
d=chain('assigned','preflight','completed',usage=dict(input_tokens=0,output_tokens=27,verified=False,evidence_sha256='a'*64));add('unknown_usage',m.DISPATCH,dispatch(d),lambda a:a['jobs'][0]['usage'] is None)
add('fallback_review',m.FAILURE,fail(),lambda a:a['classification']=='initialization_no_turn' and a['fallback_status']=='REVIEW_ONLY' and not a['retry_authorized'])
for name,edit,classification in [
 ('uncertain_turn',{'turn_started':None},'uncertain_completion'),('unconfirmed_completion',{'completion_known':None},'uncertain_completion'),('auth',{'stage':'preflight','error_category':'authentication'},'auth'),('rate_limit',{'stage':'preflight','error_category':'rate_limit'},'rate_limit'),('post_turn',{'stage':'turn','error_category':'execution','turn_started':True},'post_turn_failure'),('unknown_spend',{'spend_verified_zero':False},'initialization_no_turn'),('unknown_effects',{'external_effects_verified_none':False},'initialization_no_turn')]:
 d=fail();d['failure_receipt'].update(edit);reseal(d['failure_receipt']);add(name,m.FAILURE,d,lambda a,c=classification:a['classification']==c and a['fallback_status']=='HOLD')
d=fail();d['fallback_approved']=False;add('no_approval',m.FAILURE,d,lambda a:a['fallback_status']=='HOLD')
d=fail();d['prior_fallbacks']=1;add('retry_exhausted',m.FAILURE,d,lambda a:a['fallback_status']=='HOLD')
d=fail();d['fallback_provider']='codex';d['fallback_model_id']='synthetic-codex';add('same_provider',m.FAILURE,d,lambda a:a['fallback_status']=='HOLD')
d=fail();d['fallback_model_id']='synthetic-claude';add('exhausted_fallback',m.FAILURE,d,lambda a:a['fallback_status']=='HOLD')
js="import {run} from './src/cli/agent_dispatch_status.mjs';let b='';for await(const c of process.stdin)b+=c;try{let x=JSON.parse(b);console.log(JSON.stringify(run(x.node,x.data)))}catch(e){process.exitCode=2}"
rows=[]
for name,n,d,ch in cases:
 try:a=m.run(n,d)
 except ValueError:a=None
 p=subprocess.run(['node','--input-type=module','-e',js],cwd=root,input=json.dumps(dict(node=n,data=d)).encode(),capture_output=True)
 b=json.loads(p.stdout) if p.returncode==0 else None
 assert a==b,(name,a,b,p.stderr)
 if ch=='invalid':assert a is None
 else:
  assert ch(a),name
  assert a['result_sha256']==m.sha({k:v for k,v in a.items() if k!='result_sha256'})
  assert a['external_actions']==a['extra_llm_calls']==0
 rows.append(dict(name=name,node=n,sha256=None if a is None else a['result_sha256'],result='reject' if a is None else 'match'))
out=root/'fixtures/agent_dispatch_status';out.mkdir(exist_ok=True)
(out/'vectors.json').write_text(json.dumps([dict(name=name,node=n,data=d) for name,n,d,ch in cases],indent=2),encoding='utf8')
(out/'results.json').write_text(json.dumps(dict(scenarios=len(rows),checks=len(rows)*2,rows=rows),indent=2),encoding='utf8')
print(f'{len(rows)} scenarios, {len(rows)*2} checks, all match')