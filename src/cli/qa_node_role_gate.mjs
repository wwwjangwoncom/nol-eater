// Deterministic metadata gate; no arbitrary code evaluation or semantic proof.
import {pyHash} from './automation_js_canonical.mjs';
export const NODE='qa.node_role_gate.v1',IDS={[NODE]:'Check declared leaf responsibility and typed composite boundaries'};
const CATS=['file','network','process','state','env','time','random','llm'];
function req(x){if(!x)throw Error('Invalid bounded node role evidence')}
const record=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
function obj(x,k){req(record(x)&&Object.keys(x).sort().join(' ')===k.split(' ').sort().join(' '))}
function arr(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function token(x){req(typeof x==='string'&&/^[A-Za-z][A-Za-z0-9_.:@^+-]{0,119}$(?![\s\S])/.test(x));return x}
function node(x){req(typeof x==='string'&&/^[a-z][a-z0-9_.-]{1,120}\.v1$(?![\s\S])/.test(x));return x}
function digest(x){req(typeof x==='string'&&/^[a-f0-9]{64}$(?![\s\S])/.test(x));return x}
function bool(x){req(typeof x==='boolean');return x}
function ports(x){const d=new Map;for(const p of arr(x,32)){obj(p,'name type');const n=token(p.name);req(!d.has(n));d.set(n,token(p.type))}return d}
function caps(x){obj(x,CATS.join(' '));return Object.fromEntries(CATS.map(k=>[k,bool(x[k])]))}
export function describe(i){req(i===NODE);return {id:i,description:IDS[i],version:'1.0.0',capabilities:{network:false,file:false,process:false,state:false,llm:false}}}
export function run(i,x){
 req(i===NODE);obj(x,'descriptor declaration review');const d=x.descriptor;req(record(d)&&Object.keys(d).length<=32);
 const ident=node(d.id);let source=d.source_sha256??null;req(source===null||typeof source==='string');source=source?digest(source):null;
 const a=x.declaration,review=x.review,reasons=[];let kind=null,count=null,role=null,effect=null,declhash=null;
 if(a===null)reasons.push('DECLARATION_MISSING');
 else{
  req(record(a));kind=a.kind;req(['leaf','composite'].includes(kind));declhash=pyHash(a);
  if(kind==='leaf'){
   obj(a,'kind mode roles operations effect capabilities inputs outputs');ports(a.inputs);ports(a.outputs);
   const roles=arr(a.roles,16).map(token),ops=arr(a.operations,16).map(token);req(new Set(roles).size===roles.length&&new Set(ops).size===ops.length);
   if(roles.length!==1)reasons.push('LEAF_ROLE_COUNT');if(ops.length!==1)reasons.push('LEAF_OPERATION_COUNT');role=roles.length===1?roles[0]:null;count=ops.length;
   const mode=a.mode;effect=a.effect;req(['pure','advisory','host'].includes(mode)&&['pure',...CATS].includes(effect));
   const actual=caps(a.capabilities),active=CATS.filter(k=>actual[k]);
   if(mode==='pure'&&(effect!=='pure'||active.length))reasons.push('PURE_EFFECT_MISMATCH');
   if(mode==='advisory'&&active.length)reasons.push('ADVISORY_EFFECT_EXECUTION');
   if(mode==='host'&&(effect==='pure'||active.length!==1||active[0]!==effect))reasons.push('HOST_EFFECT_MISMATCH');
   const obs=d.capabilities??null;
   if(obs===null)reasons.push('DESCRIPTOR_CAPABILITIES_MISSING');else{req(record(obs)&&Object.keys(obs).length<=24&&Object.values(obs).every(v=>typeof v==='boolean'));if(Object.entries(obs).some(([k,v])=>!CATS.includes(k)||actual[k]!==v)||active.some(k=>obs[k]!==true))reasons.push('DESCRIPTOR_CAPABILITIES_MISMATCH')}
  }else{
   obj(a,'kind nodes edges inputs outputs');const ns=new Map;
   for(const c of arr(a.nodes,64)){obj(c,'id source_sha256 expected_source_sha256 gate_result_sha256 gate_status identity_verified inputs outputs');const n=node(c.id);req(n!==ident&&!ns.has(n));const same=digest(c.source_sha256)===digest(c.expected_source_sha256),verified=bool(c.identity_verified);
    if(!same||!verified)reasons.push('CONSTITUENT_IDENTITY_UNVERIFIED');if(c.gate_result_sha256===null||c.gate_status!=='PASS_METADATA')reasons.push('CONSTITUENT_GATE_UNVERIFIED');if(c.gate_result_sha256!==null)digest(c.gate_result_sha256);req(['PASS_METADATA','HOLD','UNKNOWN'].includes(c.gate_status));ns.set(n,[ports(c.inputs),ports(c.outputs)])}
   count=ns.size;req(count>=1);const followers=new Map([...ns.keys()].map(n=>[n,new Set])),incoming=new Map([...ns.keys()].map(n=>[n,0])),drivers=new Set,edges=new Set;
   const key=(...args)=>JSON.stringify(args);
   for(const e of arr(a.edges,256)){obj(e,'from_node from_port to_node to_port');let f=node(e.from_node),t=node(e.to_node),fp=token(e.from_port),tp=token(e.to_port),k=key(f,fp,t,tp);req(!edges.has(k));edges.add(k);
    if(!ns.has(f)||!ns.has(t)||f===t||!ns.get(f)[1].has(fp)||!ns.get(t)[0].has(tp)){reasons.push('COMPOSITE_EDGE_INVALID');continue}
    if(ns.get(f)[1].get(fp)!==ns.get(t)[0].get(tp))reasons.push('COMPOSITE_PORT_TYPE_MISMATCH');
    const driver=key(t,tp);if(drivers.has(driver))reasons.push('COMPOSITE_MULTIPLE_DRIVERS');drivers.add(driver);
    if(!followers.get(f).has(t)){followers.get(f).add(t);incoming.set(t,incoming.get(t)+1)}
   }
   let frontier=[...ns.keys()].filter(n=>incoming.get(n)===0),visited=0;while(frontier.length){const f=frontier.pop();visited++;for(const t of followers.get(f)){incoming.set(t,incoming.get(t)-1);if(incoming.get(t)===0)frontier.push(t)}}if(visited!==count)reasons.push('COMPOSITE_CYCLE');
   for(const [direction,idx] of [['inputs',0],['outputs',1]]){const boundary=new Set;for(const p of arr(a[direction],32)){obj(p,'name type node_id port');const n=token(p.name);req(!boundary.has(n));boundary.add(n);const ty=token(p.type),nd=node(p.node_id),pn=token(p.port);if(!ns.has(nd)||ns.get(nd)[idx].get(pn)!==ty)reasons.push('COMPOSITE_BOUNDARY_TYPE_MISMATCH');if(idx===0){const k=key(nd,pn);if(drivers.has(k))reasons.push('COMPOSITE_MULTIPLE_DRIVERS');drivers.add(k)}}}
   if([...ns].some(([n,[inp]])=>[...inp.keys()].some(p=>!drivers.has(key(n,p)))))reasons.push('COMPOSITE_INPUT_UNWIRED');
  }
 }
 if(source===null)reasons.push('SOURCE_PIN_MISSING');
 if(review===null)reasons.push('SEMANTIC_REVIEW_MISSING');else{obj(review,'status source_sha256 declaration_sha256 evidence_sha256');req(['verified','unverified'].includes(review.status));const rs=digest(review.source_sha256),rd=digest(review.declaration_sha256);digest(review.evidence_sha256);if(review.status!=='verified')reasons.push('SEMANTIC_REVIEW_UNVERIFIED');if(rs!==source||rd!==declhash)reasons.push('REVIEW_PIN_MISMATCH')}
 const v={status:reasons.length?'HOLD':'PASS_METADATA',node_id:ident,kind,role,effect,operation_or_constituent_count:count,declaration_sha256:declhash,reasons:[...new Set(reasons)].sort(),evidence_scope:'caller-supplied declaration and reviewed hash binding; no semantic proof or independent attestation',semantic_single_role_proven:false,external_actions:0,extra_llm_calls:0};return {...v,result_sha256:pyHash(v)}
}
