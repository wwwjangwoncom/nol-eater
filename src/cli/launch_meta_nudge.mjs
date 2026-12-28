import {pyHash} from './automation_js_canonical.mjs';
const NODE='meta.repeat_detect_nudge.v1';
export const IDS={[NODE]:'Suggest reusable NOL node using bounded observed execution evidence'};
function require(x){if(!x)throw Error('Invalid repeat-nudge input')}
function fields(v,k){require(v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x)))}
function digest(v){require(typeof v==='string'&&/^[a-f0-9]{64}$(?![\s\S])/.test(v));return v}
function identifier(v){require(typeof v==='string'&&/^[a-z][a-z0-9_.-]{0,127}$(?![\s\S])/.test(v));return v}
function flag(v){require(typeof v==='boolean');return v}
function arr(v,n){require(Array.isArray(v)&&v.length<=n);return v}
export function run(id,v){
 require(id===NODE);fields(v,['phase','workflow_signature','completed_runs','manual_steps','existing_node','decision','always_offer']);
 require(['before_reply','work_completion'].includes(v.phase));const sig=digest(v.workflow_signature),always=flag(v.always_offer);
 const done=new Set(),allRuns=new Set();
 for(const row of arr(v.completed_runs,1000)){fields(row,['workflow_signature','execution_sha256']);const w=digest(row.workflow_signature),e=digest(row.execution_sha256),k=w+e;require(!allRuns.has(k));allRuns.add(k);if(w===sig)done.add(e)}
 const groups=new Map(),seen=new Set();
 for(const row of arr(v.manual_steps,1000)){fields(row,['workflow_signature','step_signature','execution_sha256']);const w=digest(row.workflow_signature),step=digest(row.step_signature),e=digest(row.execution_sha256),k=w+step+e;require(!seen.has(k));seen.add(k);if(w===sig){if(!groups.has(step))groups.set(step,new Set());groups.get(step).add(e)}}
 const maxManual=Math.max(0,...[...groups.values()].map(s=>s.size));
 const ex=v.existing_node;let reuse=null;
 if(ex!==null){fields(ex,['node_id','workflow_signature','source_sha256','verified']);identifier(ex.node_id);digest(ex.source_sha256);const w=digest(ex.workflow_signature),verified=flag(ex.verified);if(w===sig&&verified)reuse=ex.node_id}
 const d=v.decision;fields(d,['workflow_signature','state']);const w=digest(d.workflow_signature);let state=d.state;require(['none','approved','rejected','deferred','pending'].includes(state));if(w!==sig)state='none';
 let route,reason,picker=null;
 if(reuse!==null){route='VERIFIED_REUSE';reason='exact_verified_node_supplied'}
 else if(state==='approved'){route='APPROVED_BUILD_PENDING';reason='approval_already_recorded'}
 else if(['rejected','deferred','pending'].includes(state)){route='NO_NUDGE';reason='decision_already_recorded'}
 else if(done.size>=3||maxManual>=2||(always&&(done.size>0||maxManual>0))){
  route='OFFER';reason=done.size>=3?'repeated_completed_work':maxManual>=2?'repeated_manual_step':'always_offer_with_observation';
  picker={question:'놀이터에 추가할까요?',options:[{label:'놀이터에 추가',value:'add'},{label:'이번에는 제외',value:'skip'}]}
 }else{route='NO_NUDGE';reason='insufficient_observed_repetition'}
 const result={phase:v.phase,workflow_signature:sig,route,reason,verified_node_id:reuse,completed_run_count:done.size,max_manual_step_repeat:maxManual,always_offer:always,current_decision:state,picker,observation_scope:'caller_supplied_canonical_evidence_only',runtime_interception:false,automatic_invocation:false,external_actions:0,extra_llm_calls:0};
 return {...result,result_sha256:pyHash(result)}
}
export function describe(id){require(id===NODE);return {id,name:IDS[NODE],description:IDS[NODE],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded canonical workflow evidence and current decision',output:'advisory repeat decision and optional picker payload'},capabilities:Object.fromEntries(['file','network','env','time','random','state'].map(k=>[k,false])),backend:'javascript',extra_llm_calls:0}}
