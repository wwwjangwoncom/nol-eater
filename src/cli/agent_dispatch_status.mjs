import {pyHash as sha} from './automation_js_canonical.mjs';
export const INVENTORY='agent.model_inventory.v1',DISPATCH='agent.dispatch_status.v1';
export const FAILURE='agent.dispatch_failure_gate.v1';
export const IDS={[FAILURE]:'Classify supplied failures; only verified no-turn initialization may propose fallback',[INVENTORY]:'Normalize official model list and shared quota evidence',[DISPATCH]:'Report observed job progress without inventing active states'};
const PROVIDERS=['antigravity','claude','codex','gemini'];
const LIST_SOURCES={antigravity:'agy_models',claude:'claude_official_models',codex:'codex_official_models',gemini:'gemini_official_models'};
const STATES=['assigned','preflight','running','completed','failed','HOLD','indeterminate'];
const KINDS={assigned:'assignment',preflight:'official_preflight',running:'process_heartbeat',completed:'process_result',failed:'process_result',HOLD:'gate_decision',indeterminate:'observation_error'};
const TRANS={null:['assigned','HOLD','indeterminate'],assigned:['preflight','HOLD','indeterminate'],preflight:['running','completed','failed','HOLD','indeterminate'],running:['running','completed','failed','HOLD','indeterminate'],HOLD:['preflight','indeterminate'],indeterminate:['preflight','running','completed','failed','HOLD'],completed:[],failed:[]};
const req=x=>{if(!x)throw Error('Invalid bounded dispatch evidence')};
function exact(x,k){req(x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.split(' ').length&&k.split(' ').every(y=>Object.hasOwn(x,y)))}
function arr(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function num(x,l=0,h=Number.MAX_SAFE_INTEGER){req(Number.isSafeInteger(x)&&x>=l&&x<=h);return x}
function flag(x){req(typeof x==='boolean');return x}
function tri(x){req(x===null||typeof x==='boolean');return x}
function mat(x,p){req(typeof x==='string'&&new RegExp('^(?:'+p+')$').exec(x)?.[0]===x);return x}
const token=x=>mat(x,'[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}'),digest=x=>mat(x,'[0-9a-f]{64}');
function en(x,a){req(typeof x==='string'&&a.includes(x));return x}
function seal(x){Object.assign(x,{advisory_only:true,external_actions:0,extra_llm_calls:0});x.result_sha256=sha(x);return x}
const fresh=(now,then,ttl)=>0<=now-then&&now-then<=ttl;
const sortBy=(a,k)=>a.sort((x,y)=>x[k]<y[k]?-1:x[k]>y[k]?1:0);
function inventory(d){
 exact(d,'as_of providers');const now=num(d.as_of),providers=[],seen=new Set();
 for(const p of arr(d.providers,4)){
  exact(p,'provider source observed_at source_sha256 official verified authenticated overage_disabled models quotas');
  const pid=en(p.provider,PROVIDERS);req(!seen.has(pid));seen.add(pid);req(p.source===LIST_SOURCES[pid]);
  const ts=num(p.observed_at),h=digest(p.source_sha256),official=flag(p.official),verified=flag(p.verified),auth=tri(p.authenticated),overage=tri(p.overage_disabled),qs=new Map(),models=[],mseen=new Set();
  for(const q of arr(p.quotas,32)){
   exact(q,'group_id remaining_bp observed_at evidence_sha256 verified');
   const qid=token(q.group_id);req(!qs.has(qid));const at=num(q.observed_at),qh=digest(q.evidence_sha256),qv=flag(q.verified),bp=q.remaining_bp===null?null:num(q.remaining_bp,0,10000);
   qs.set(qid,{group_id:qid,remaining_bp:qv&&fresh(now,at,300000)?bp:null,observed_at:at,evidence_sha256:qh,verified:qv,fresh:fresh(now,at,300000)});
  }
  for(const m of arr(p.models,128)){
   exact(m,'model_id listed available route_verified quota_group_ids');
   const mid=token(m.model_id);req(!mseen.has(mid));mseen.add(mid);
   const listed=flag(m.listed),available=tri(m.available),rverified=flag(m.route_verified),groups=arr(m.quota_group_ids,16).map(token);req(new Set(groups).size===groups.length);
   const reason=[];
   if(!official||!verified||!fresh(now,ts,600000))reason.push('listing_unverified_or_stale');
   if(!listed)reason.push('not_listed');
   if(available!==true||!rverified)reason.push('model_route_unverified');
   if(auth!==true)reason.push('authentication_unverified');
   if(overage!==true)reason.push('overage_not_verified_disabled');
   if(!groups.length||groups.some(g=>!qs.has(g)||qs.get(g).remaining_bp===null))reason.push('quota_unknown_or_stale');
   else if(groups.some(g=>qs.get(g).remaining_bp===0))reason.push('quota_exhausted');
   models.push({model_id:mid,listed,availability:available,status:reason.length?'HOLD':'ELIGIBLE_REVIEW_ONLY',reasons:reason,quota_group_ids:groups.sort()});
  }
  providers.push({provider:pid,source:p.source,source_sha256:h,observed_at:ts,official,verified,authenticated:auth,overage_disabled:overage,models:sortBy(models,'model_id'),quotas:[...qs.keys()].sort().map(q=>qs.get(q))});
 }
 return seal({node:INVENTORY,as_of:now,providers:sortBy(providers,'provider'),quota_accounting:'shared group balances are never added or multiplied by model count',evidence_scope:'caller supplied official-source attestations; not independently fetched'});
}
function dispatch(d){
 exact(d,'as_of inventory_input jobs');const now=num(d.as_of),inv=inventory(d.inventory_input);req(inv.as_of===now);
 const eligible=new Map();for(const p of inv.providers)for(const m of p.models)eligible.set(p.provider+'|'+m.model_id,m.status);
 const jobs=[],seen=new Set();
 for(const j of arr(d.jobs,128)){
  exact(j,'job_id provider model_id scope source_sha256 receipts');
  const jid=token(j.job_id);req(!seen.has(jid));seen.add(jid);const pid=en(j.provider,PROVIDERS),mid=token(j.model_id),scope=token(j.scope),source=digest(j.source_sha256);
  let state=null,at=null,proof=null,usage=null,last=-1,reason='no_verified_receipt',malformed=false;
  for(const r of arr(j.receipts,256)){
   exact(r,'job_id provider model_id scope source_sha256 observed_at state evidence_kind evidence_sha256 verified receipt_sha256 usage');
   const t=num(r.observed_at),st=en(r.state,STATES),kind=en(r.evidence_kind,Object.values(KINDS)),eh=digest(r.evidence_sha256),rh=digest(r.receipt_sha256),ver=flag(r.verified);
   const candidate={job_id:token(r.job_id),provider:en(r.provider,PROVIDERS),model_id:token(r.model_id),scope:token(r.scope),source_sha256:digest(r.source_sha256),observed_at:t,state:st,evidence_kind:kind,evidence_sha256:eh,verified:ver};
   let u=r.usage;if(u!==null){exact(u,'input_tokens output_tokens verified evidence_sha256');u={input_tokens:u.input_tokens===null?null:num(u.input_tokens),output_tokens:u.output_tokens===null?null:num(u.output_tokens),verified:flag(u.verified),evidence_sha256:digest(u.evidence_sha256)}}
   candidate.usage=u;
   if(rh!==sha(candidate)||!ver||t>now||t<=last||kind!==KINDS[st]||['job_id','provider','model_id','scope','source_sha256'].some(k=>candidate[k]!==j[k])||!TRANS[state].includes(st)){malformed=true;reason='receipt_mismatch_invalid_transition_or_unverified';break}
   state=st;at=t;last=t;proof=eh;usage=u!==null&&u.verified?u:null;reason='verified_supplied_receipt';
  }
  if(malformed||state===null){state='indeterminate';at=null;proof=null;usage=null}
  else if(state==='running'&&!fresh(now,at,120000)){state='indeterminate';reason='stale_process_heartbeat';usage=null}
  jobs.push({job_id:jid,provider:pid,model_id:mid,scope,source_sha256:source,state,observed_at:at,evidence_sha256:proof,usage,reason,current_model_eligibility:eligible.get(pid+'|'+mid)||'HOLD'});
 }
 return seal({node:DISPATCH,as_of:now,inventory_sha256:inv.result_sha256,jobs:sortBy(jobs,'job_id'),evidence_scope:'caller supplied receipts only; no process monitoring or execution'});
}
function failure(d){
 exact(d,'as_of inventory_input job_id source_sha256 provider model_id failure_receipt fallback_provider fallback_model_id fallback_approved prior_fallbacks');
 const now=num(d.as_of),inv=inventory(d.inventory_input);req(inv.as_of===now);
 const jid=token(d.job_id),source=digest(d.source_sha256),pid=en(d.provider,PROVIDERS),mid=token(d.model_id),fb=en(d.fallback_provider,PROVIDERS),fm=token(d.fallback_model_id),approved=flag(d.fallback_approved),attempts=num(d.prior_fallbacks,0,100);
 const r=d.failure_receipt;exact(r,'job_id source_sha256 provider model_id observed_at stage error_category turn_started completion_known external_effects_verified_none spend_verified_zero verified evidence_sha256 receipt_sha256');
 const c={job_id:token(r.job_id),source_sha256:digest(r.source_sha256),provider:en(r.provider,PROVIDERS),model_id:token(r.model_id),observed_at:num(r.observed_at),stage:en(r.stage,['preflight','initialization','turn','unknown']),error_category:en(r.error_category,['authentication','rate_limit','initialization','execution','unknown']),turn_started:tri(r.turn_started),completion_known:tri(r.completion_known),external_effects_verified_none:flag(r.external_effects_verified_none),spend_verified_zero:flag(r.spend_verified_zero),verified:flag(r.verified),evidence_sha256:digest(r.evidence_sha256)};
 const matched=digest(r.receipt_sha256)===sha(c)&&c.verified&&fresh(now,c.observed_at,300000)&&['job_id','source_sha256','provider','model_id'].every(k=>c[k]===d[k]);
 let classification='uncertain_completion';
 if(matched){
  if(c.stage==='preflight'&&c.turn_started===false)classification=c.error_category==='authentication'?'auth':c.error_category==='rate_limit'?'rate_limit':'preflight';
  else if(c.stage==='initialization'&&c.error_category==='initialization'&&c.turn_started===false&&c.completion_known===true)classification='initialization_no_turn';
  else if(c.stage==='turn'&&c.turn_started===true&&c.completion_known===true)classification='post_turn_failure';
 }
 const elig=inv.providers.find(p=>p.provider===fb)?.models.find(m=>m.model_id===fm)?.status||'HOLD';
 const ready=classification==='initialization_no_turn'&&c.external_effects_verified_none&&c.spend_verified_zero&&fb!==pid&&approved&&attempts===0&&elig==='ELIGIBLE_REVIEW_ONLY';
 return seal({node:FAILURE,job_id:jid,source_sha256:source,provider:pid,model_id:mid,classification,receipt_matched:matched,fallback_status:ready?'REVIEW_ONLY':'HOLD',fallback_candidate:ready?{provider:fb,model_id:fm}:null,retry_authorized:false,inventory_sha256:inv.result_sha256,evidence_scope:'caller supplied verified receipt only; no retry or model execution'});
}
export function describe(id){req(Object.hasOwn(IDS,id));return {id,description:IDS[id],advisory_only:true}}
export function run(id,d){req(Object.hasOwn(IDS,id));return id===INVENTORY?inventory(d):id===FAILURE?failure(d):dispatch(d)}