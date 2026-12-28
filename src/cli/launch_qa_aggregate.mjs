// Independent deterministic JavaScript receipt aggregator; no tests are performed.
import {pyHash} from './automation_js_canonical.mjs';
const NODE='qa.test_result_aggregate.v1';
export const IDS={[NODE]:'Aggregate exact expected test cases and supplied execution receipts'};
const keys=['node_id','backend','case_id'];
const backends=new Set(['python','javascript','rust','cpp']);
const statuses=new Set(['PASS','FAIL','HOLD']);
const must=x=>{if(!x)throw Error('Invalid test result aggregate input')};
const exact=(x,k)=>x!==null&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.length&&k.every(v=>Object.hasOwn(x,v));
const re=(x,rx)=>typeof x==='string'&&rx.exec(x)?.[0]===x;
function key(r,observed=false){
 must(exact(r,observed?[...keys,'status','evidence_sha256']:keys));
 must(re(r.node_id,/^[a-z][a-z0-9_.-]{1,120}\.v1$/)&&backends.has(r.backend)&&re(r.case_id,/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$/));
 if(observed)must(statuses.has(r.status)&&re(r.evidence_sha256,/^[a-f0-9]{64}$/));
 return [r.node_id,r.backend,r.case_id].join('\u0000');
}
function counts(rows){const p=rows.filter(r=>r.status==='PASS').length,f=rows.filter(r=>r.status==='FAIL').length,h=rows.filter(r=>r.status==='HOLD').length,m=rows.filter(r=>!r.observed).length;
 return {expected:rows.length,observed:rows.length-m,passed:p,failed:f,held:h,missing:m,status:f?'FAIL':h?'HOLD':'PASS'};}
export function run(node,data){
 must(node===NODE&&exact(data,['expected','observed']));const {expected,observed}=data;
 must(Array.isArray(expected)&&expected.length>=1&&expected.length<=2000&&Array.isArray(observed)&&observed.length<=expected.length);
 const want=new Map(),got=new Map();
 for(const r of expected){const k=key(r);must(!want.has(k));want.set(k,r)}
 for(const r of observed){const k=key(r,true);must(want.has(k)&&!got.has(k));got.set(k,r)}
 const rows=[...want.keys()].sort().map(k=>{const receipt=got.get(k);return {...want.get(k),status:receipt?receipt.status:'HOLD',evidence_sha256:receipt?receipt.evidence_sha256:null,observed:!!receipt}});
 const group=field=>[...new Set(rows.map(r=>r[field]))].sort().map(k=>({[field]:k,...counts(rows.filter(r=>r[field]===k))}));
 const result={totals:counts(rows),by_backend:group('backend'),by_node:group('node_id'),cases:rows,evidence_summary_sha256:pyHash(rows),advisory_only:true,actual_tests_performed:0,external_actions:0,extra_llm_calls:0,evidence_scope:'caller-supplied receipts; hashes checked for syntax, not source authenticity'};
 return {...result,result_sha256:pyHash(result)};
}
export function describe(node_id){must(node_id===NODE);return {id:NODE,name:'QA test result aggregate',description:IDS[NODE],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded expected case keys and supplied receipt hashes',output:'advisory counts and canonical evidence digest'},capabilities:{file:false,network:false,env:false,time:false,random:false,state:false},backend:'javascript',extra_llm_calls:0};}
