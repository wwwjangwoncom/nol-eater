import { sha256Hex } from './vendor/sha256_preview.mjs';

const NS = 'http://www.w3.org/2000/svg';
const el = (name, attrs = {}, text = null) => {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== null) e.textContent = text;
  return e;
};

export const NODE_CATALOG = [
  {
    id: 'ingest.ci_log.v1',
    label: 'ingest.ci_log.v1',
    short: 'Ingest CI Log',
    role: 'source',
    inType: 'none',
    outType: 'json',
    parameterSchema: { jobs:{type:'integer',minimum:0,maximum:1000000,default:201}, failed:{type:'integer',minimum:0,maximum:1000000,default:3}, cache_hits:{type:'integer',minimum:0,maximum:1000000,default:198} },
    exec: (_input, params={}) => { const jobs=params.jobs??201,failed=params.failed??3,cache_hits=params.cache_hits??198; if(![jobs,failed,cache_hits].every(x=>Number.isSafeInteger(x)&&x>=0&&x<=1000000)||failed>jobs||cache_hits>jobs)throw {code:'INVALID_CI_COUNTS',expected:'0 <= failed, cache_hits <= jobs <= 1000000',observed:{jobs,failed,cache_hits}};return {jobs,failed,cache_hits,ts:'2026-12-28T00:00:00Z'}; }
  },
  {
    id: 'json.normalize.v1',
    label: 'json.normalize.v1',
    short: 'Normalize JSON',
    role: 'transform',
    inType: 'json',
    outType: 'canonical_json',
    exec: (input) => {
      if (!input || typeof input !== 'object') throw { code: 'CONTRACT_TYPE_MISMATCH', expected: 'object(json)', observed: typeof input };
      const sorted = {};
      for (const k of Object.keys(input).sort()) sorted[k] = input[k];
      return { canonical: JSON.stringify(sorted), keys: Object.keys(sorted).length, raw: sorted };
    }
  },
  {
    id: 'filter.anomaly.v1',
    label: 'filter.anomaly.v1',
    short: 'Filter Anomalies',
    role: 'transform',
    inType: 'canonical_json',
    outType: 'summary',
    exec: (input) => {
      if (!input || typeof input.canonical !== 'string') throw { code: 'MISSING_CANONICAL_FIELD', expected: 'canonical_json', observed: input };
      const r = input.raw || {};
      return { total_jobs: r.jobs ?? 0, anomalies: r.failed ?? 0, pass_rate: r.jobs ? +(((r.jobs - (r.failed || 0)) / r.jobs) * 100).toFixed(2) : 100, canonical: input.canonical };
    }
  },
  {
    id: 'hash.sha256.v1',
    label: 'hash.sha256.v1',
    short: 'Seal SHA-256',
    role: 'crypto',
    inType: 'any',
    outType: 'digest',
    exec: (input) => {
      const payload = typeof input === 'string' ? input : canonicalJSON(input ?? {});
      return { digest: sha256Hex(payload), bytes: new TextEncoder().encode(payload).length, runtime_llm_calls: 0 };
    }
  },
  {
    id: 'report.receipt.v1',
    label: 'report.receipt.v1',
    short: 'Emit Receipt',
    role: 'sink',
    inType: 'digest',
    outType: 'receipt',
    exec: (input) => {
      if (!input || !/^[a-f0-9]{64}$/.test(input.digest || '')) throw { code: 'INVALID_SHA256_INPUT', expected: '64-char hex digest', observed: input };
      return { status: 'VERIFIED', sealed_sha256: input.digest, bytes: input.bytes, runtime_llm_calls: 0 };
    }
  },
  {
    id: 'bug.corrupt_schema.v1',
    retrySafe: true,
    label: 'bug.corrupt_schema.v1',
    short: 'Buggy Node (Inject)',
    role: 'bug',
    inType: 'any',
    outType: 'corrupt',
    exec: () => {
      throw {
        code: 'SCHEMA_VIOLATION',
        expected_contract: 'canonical_json{jobs:int, failed:int}',
        observed_value: { jobs: 'NaN_CORRUPTED', payload: null },
        hint: 'Deterministic contract mismatch localized at bug.corrupt_schema.v1'
      };
    }
  },
  // Reviewed pure node implementations proposed by Gemini Helium Low; no external calls.
  {
    id:'value.number.v1',label:'Number Source',short:'Number',role:'source',inType:'none',outType:'number',
    parameterSchema:{value:{type:'integer',minimum:Number.MIN_SAFE_INTEGER,maximum:Number.MAX_SAFE_INTEGER,default:0}},
    exec:(_input,params)=>{const value=params?.value??0;if(!Number.isSafeInteger(value))throw {code:'INVALID_SAFE_INTEGER',expected:'safe integer',observed:value};return value;}
  },
  {
    id:'merge.add.v1',label:'Add Numbers',short:'Add',role:'merge',inType:'object',outType:'number',
    inPorts:[{name:'left',type:'number'},{name:'right',type:'number'}],
    exec:input=>{const {left,right}=input??{};if(!Number.isFinite(left)||!Number.isFinite(right))throw {code:'INVALID_OPERAND',expected:'finite numbers',observed:input};const sum=left+right;if(!Number.isFinite(sum))throw {code:'NON_FINITE_RESULT',expected:'finite number',observed:String(sum)};return sum;}
  },
  {
    id:'compare.number.v1',label:'Compare Numbers',short:'Compare',role:'compare',inType:'object',outType:'boolean',
    inPorts:[{name:'left',type:'number'},{name:'right',type:'number'}],
    parameterSchema:{op:{type:'enum',values:['lt','lte','eq','neq','gte','gt'],default:'gt'}},
    exec:(input,params)=>{const {left,right}=input??{};const op=params?.op??'gt';if(!Number.isFinite(left)||!Number.isFinite(right))throw {code:'INVALID_OPERAND',expected:'finite numbers',observed:input};switch(op){case 'lt':return left<right;case 'lte':return left<=right;case 'eq':return left===right;case 'neq':return left!==right;case 'gte':return left>=right;case 'gt':return left>right;default:throw {code:'INVALID_OPERATOR',expected:'lt|lte|eq|neq|gte|gt',observed:op};}}
  },
  {
    id:'condition.select.v1',label:'Select Branch Value',short:'Select',role:'select',inType:'object',outType:'number',
    inPorts:[{name:'condition',type:'boolean'},{name:'whenTrue',type:'number'},{name:'whenFalse',type:'number'}],
    exec:input=>{const {condition,whenTrue,whenFalse}=input??{};if(typeof condition!=='boolean')throw {code:'INVALID_CONDITION',expected:'boolean',observed:condition};const chosen=condition?whenTrue:whenFalse;if(!Number.isFinite(chosen))throw {code:'INVALID_BRANCH_VALUE',expected:'finite number',observed:chosen};return chosen;}
  },
  {
    id:'validate.range.v1',retrySafe:true,label:'Validate Range',short:'Validate',role:'validate',inType:'number',outType:'number',
    parameterSchema:{min:{type:'number',default:0},max:{type:'number',default:100}},
    exec:(input,params)=>{const min=params?.min??0,max=params?.max??100;if(!Number.isFinite(min)||!Number.isFinite(max)||min>max)throw {code:'INVALID_RANGE_PARAMS',expected:'finite min <= max',observed:{min,max}};if(!Number.isFinite(input))throw {code:'INVALID_NUMBER',expected:'finite number',observed:input};if(input<min||input>max)throw {code:'OUT_OF_RANGE',expected:`[${min}, ${max}]`,observed:input};return input;}
  },
  {
    id:'aggregate.sum.v1',label:'Sum Array',short:'Sum',role:'aggregate',inType:'array',outType:'number',
    exec:input=>{if(!Array.isArray(input))throw {code:'INVALID_ARRAY',expected:'array of finite numbers',observed:input};let total=0;for(const item of input){if(!Number.isFinite(item))throw {code:'INVALID_ELEMENT',expected:'finite number',observed:item};total+=item;if(!Number.isFinite(total))throw {code:'NON_FINITE_RESULT',expected:'finite number',observed:String(total)};}return total;}
  },
  {
    id:'collect.pair.v1',label:'Collect Pair',short:'Pair',role:'collect',inType:'object',outType:'array',
    inPorts:[{name:'left',type:'number'},{name:'right',type:'number'}],
    exec:input=>{const {left,right}=input??{};if(!Number.isFinite(left)||!Number.isFinite(right))throw {code:'INVALID_OPERAND',expected:'finite numbers',observed:input};return [left,right];}
  },
  {
    id:'fallback.select.v1',label:'Select Available Value',short:'Fallback',role:'fallback',inType:'object',outType:'any',recoverMissing:true,
    inPorts:[{name:'primary',type:'any'},{name:'fallback',type:'any'}],
    exec:input=>{if(Object.hasOwn(input,'primary'))return input.primary;if(Object.hasOwn(input,'fallback'))return input.fallback;throw {code:'FALLBACK_UNAVAILABLE',expected:'at least one available value',observed:null};}
  }
];

// Stable semantic serialization. Timing, cache residency and canvas positions never enter result proofs.
export function canonicalJSON(value) {
  if (value === null) return 'null';
  if (typeof value === 'string' || typeof value === 'boolean') return JSON.stringify(value);
  if (typeof value === 'number' && Number.isFinite(value)) return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(canonicalJSON).join(',') + ']';
  if (value && typeof value === 'object' && (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null)) {
    return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + canonicalJSON(value[k])).join(',') + '}';
  }
  throw { code: 'NON_JSON_VALUE', observed: typeof value };
}
const digest = v => sha256Hex(canonicalJSON(v));
const copy = v => JSON.parse(canonicalJSON(v));
const cmp=(a,b)=>a<b?-1:a>b?1:0;
const sortUid=(a,b)=>cmp(a?.uid,b?.uid);
const sortEdge=(a,b)=>cmp(a?.from,b?.from)||cmp(a?.to,b?.to)||cmp(a?.toPort||'',b?.toPort||'')||cmp(a?.id,b?.id);
// Lexicographic Kahn queue: deterministic tie-breaking, O(log V) insert/remove.
class MinHeap{constructor(compare=cmp){this.a=[];this.cmp=compare;}get size(){return this.a.length;}push(v){const a=this.a,c=this.cmp;a.push(v);let i=a.length-1;while(i>0){const p=(i-1)>>1;if(c(a[i],a[p])>=0)break;const t=a[i];a[i]=a[p];a[p]=t;i=p;}}pop(){const a=this.a,c=this.cmp;if(!a.length)return undefined;const top=a[0],last=a.pop();if(a.length){a[0]=last;let i=0;const n=a.length;while(true){const l=(i<<1)+1,r=l+1;let m=i;if(l<n&&c(a[l],a[m])<0)m=l;if(r<n&&c(a[r],a[m])<0)m=r;if(m===i)break;const t=a[i];a[i]=a[m];a[m]=t;i=m;}}return top;}}
function portsOf(d) {
  if (Array.isArray(d.inPorts)) return d.inPorts.map(p => typeof p==='string'?{name:p,type:'any'}:p);
  if (d.inPorts && typeof d.inPorts==='object') return Object.keys(d.inPorts).sort().map(name=>({name,type:d.inPorts[name]}));
  return d.inType==='none'?[]:[{name:'in',type:d.inType||'any'}];
}
const compatible=(src,dst)=>src===dst||src==='any'||dst==='any';
const plainObject=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
function paramsValid(def,params){
 if(!plainObject(params))return false;const schema=def?.parameterSchema;
 if(!schema)return true;
 for(const [k,v] of Object.entries(params)){if(!Object.hasOwn(schema,k))return false;const sp=schema[k];if((sp.type==='number'||sp.type==='integer')&&(!Number.isFinite(v)||(sp.type==='integer'&&!Number.isSafeInteger(v))||v<(sp.minimum??sp.min??-Infinity)||v>(sp.maximum??sp.max??Infinity)))return false;if(sp.type==='boolean'&&typeof v!=='boolean')return false;if(sp.type==='enum'&&!sp.values.includes(v))return false;}
 return true;
}
function safeObserved(value){try{return copy(value)}catch{return String(value)}}
function matchesType(type,value){
  if(type==='any')return value!==undefined;
  if(type==='none')return value===undefined;
  if(type==='number')return typeof value==='number'&&Number.isFinite(value);
  if(type==='boolean')return typeof value==='boolean';
  if(type==='string')return typeof value==='string';
  if(type==='array')return Array.isArray(value);
  if(type==='canonical_json')return plainObject(value)&&typeof value.canonical==='string';
  if(type==='digest')return plainObject(value)&&typeof value.digest==='string'&&/^[a-f0-9]{64}$/.test(value.digest);
  if(type==='json'||type==='summary'||type==='receipt'||type==='object')return plainObject(value);
  return value!==undefined; // custom type names use the declared graph contract
}
const errorInfo=e=>({error_code:e?.code||'RUNTIME_FAULT',expected_contract:e?.expected_contract||e?.expected||null,observed_value:e?.observed_value??e?.observed??(e instanceof Error?e.message:String(e))});
export function executeGraph({nodes=[],edges=[],catalog=NODE_CATALOG,cache=null,targets=null}={}) {
  const start=performance.now(), defs=new Map(catalog.map(d=>[d.id,d])), map=new Map(), incoming=new Map(), outgoing=new Map();
  const faults=[], trace=[], node_status=Object.create(null), edge_status=Object.create(null), outputs=Object.create(null), outHashes=new Map(), invalid=new Set(), seenEdge=new Set();
  const firstFaultByUid=new Map();
  let structural=false, executed=0, reused=0, execution_attempts=0;
  function fault(uid,code,expected=null,observed=null,extra={}){
    const def=map.get(uid);const f={tool:'trace_localize',status:'FAULT_LOCALIZED',fault_node_uid:uid,fault_node_id:def?.defId||null,error_code:code,expected_contract:expected,observed_value:safeObserved(observed),upstream_node_id:null,upstream_sha256:null,runtime_llm_calls:0,...extra};
    faults.push(f);if(uid!==null&&!firstFaultByUid.has(uid))firstFaultByUid.set(uid,f);return f;
  }
  const bad=(uid,code,expected,observed)=>{structural=true;if(uid!==null)invalid.add(uid);fault(uid,code,expected,observed)};
  if(!Array.isArray(nodes)){bad(null,'INVALID_NODE_LIST','array',typeof nodes);nodes=[];}
  if(!Array.isArray(edges)){bad(null,'INVALID_EDGE_LIST','array',typeof edges);edges=[];}
  for(const n of [...nodes].sort(sortUid)){
    if(!n||typeof n.uid!=='string'||!n.uid||map.has(n.uid)){bad(n?.uid??null,'DUPLICATE_OR_INVALID_NODE_UID',null,n?.uid??null);continue;}
    map.set(n.uid,n);incoming.set(n.uid,[]);outgoing.set(n.uid,[]);node_status[n.uid]='dormant';
    if(!defs.has(n.defId))bad(n.uid,'UNKNOWN_NODE_DEFINITION',null,n.defId);
    try{canonicalJSON(n.version??n.defId)}catch{bad(n.uid,'INVALID_NODE_VERSION','JSON',null)}
    if(n.retry_limit!==undefined&&(!Number.isInteger(n.retry_limit)||n.retry_limit<0||n.retry_limit>2||(n.retry_limit>0&&defs.get(n.defId)?.retrySafe!==true)))bad(n.uid,'INVALID_RETRY_POLICY','0..2 on explicitly retry-safe node',null);
    try{canonicalJSON(n.params??{});if(!paramsValid(defs.get(n.defId),n.params??{}))bad(n.uid,'INVALID_PARAMS','Declared parameter schema',null);}catch{bad(n.uid,'INVALID_PARAMS','JSON',null)}
  }
  const effective=[];
  for(const e of [...edges].sort(sortEdge)){
    if(!e||typeof e.id!=='string'||seenEdge.has(e.id)){bad(e?.to??null,'DUPLICATE_OR_INVALID_EDGE',null,e?.id??null);continue;}seenEdge.add(e.id);edge_status[e.id]='dormant';
    if(!map.has(e.from)||!map.has(e.to)){bad(map.has(e.to)?e.to:null,'UNKNOWN_EDGE_ENDPOINT',null,[e.from,e.to]);edge_status[e.id]='fault';continue;}
    const dest=defs.get(map.get(e.to).defId),src=defs.get(map.get(e.from).defId);if(!dest||!src){edge_status[e.id]='fault';continue;}
    const ports=portsOf(dest);const port=e.toPort||(ports.length===1?ports[0].name:null);const contract=ports.find(p=>p.name===port);
    const item={...e,toPort:port};incoming.get(e.to).push(item);outgoing.get(e.from).push(item);effective.push(item);
    if(!contract){bad(e.to,'EXPLICIT_INPUT_PORT_REQUIRED',ports.map(p=>p.name),port);edge_status[e.id]='fault';}
    else if(src.role!=='bug'&&!compatible(src.outType||'any',contract.type||'any')){bad(e.to,'CONTRACT_TYPE_MISMATCH',contract.type,src.outType);edge_status[e.id]='fault';}
  }
  const active=new Set();
  if(targets!==null){const stack=[...targets];while(stack.length){const u=stack.pop();if(active.has(u))continue;if(!map.has(u)){bad(null,'UNKNOWN_TARGET',null,u);continue;}active.add(u);for(const e of incoming.get(u))stack.push(e.from);}}
  else for(const e of effective){active.add(e.from);active.add(e.to);}
  // Invalid nodes are evidence of broken graph even if no connected valid edge exists.
  for(const u of invalid)if(map.has(u))active.add(u);
  for(const uid of [...active].sort(cmp)){
    if(invalid.has(uid))continue;
    const d=defs.get(map.get(uid).defId), ins=incoming.get(uid).filter(e=>active.has(e.from)); if(!d)continue;
    for(const p of portsOf(d)){
      const count=ins.filter(e=>e.toPort===p.name).length;
      if(count>1)bad(uid,'AMBIGUOUS_INPUT_PORT',p.name,count);
      else if(!count&&!p.optional)bad(uid,'MISSING_REQUIRED_INPUT',p.name,0);
    }
  }
  // Build independent weak components and deterministic Kahn order. Invalidity is local, not a global stop.
  const components=[], visited=new Set();
  for(const root of [...active].sort(cmp)){
    if(visited.has(root))continue;const todo=[root], ids=[];
    while(todo.length){const u=todo.pop();if(visited.has(u))continue;visited.add(u);ids.push(u);for(const e of [...incoming.get(u),...outgoing.get(u)]){const v=e.from===u?e.to:e.from;if(active.has(v)&&!visited.has(v))todo.push(v);}}
    ids.sort(cmp);components.push({id:ids[0],nodes:ids});
  }
  const degree=new Map([...active].map(u=>[u,incoming.get(u).filter(e=>active.has(e.from)).length]));
  const q=new MinHeap(cmp);for(const u of active)if(degree.get(u)===0)q.push(u);const order=[];
  while(q.size){const u=q.pop();order.push(u);for(const e of outgoing.get(u)){if(!active.has(e.to))continue;const n=degree.get(e.to)-1;degree.set(e.to,n);if(n===0)q.push(e.to);}}
  for(const uid of [...active].sort(cmp))if(degree.get(uid)>0)bad(uid,'CYCLE_OR_CYCLE_DEPENDENT','DAG',null);
  const skipped=(u,ins,reason)=>{node_status[u]='skipped';for(const e of ins)if(edge_status[e.id]!=='fault')edge_status[e.id]='skipped';trace.push({uid:u,node_id:map.get(u).defId,status:'SKIPPED',reason,elapsed_ms:0});};
  function runOne(uid,ins){
    const n=map.get(uid),d=defs.get(n.defId);
    if(invalid.has(uid)){node_status[uid]='fault';for(const e of ins)edge_status[e.id]='fault';trace.push({uid,node_id:n.defId,status:'FAULT',error:firstFaultByUid.get(uid)?.error_code||'INVALID_GRAPH',elapsed_ms:0});return;}
    const missing=ins.filter(e=>!outHashes.has(e.from));
    const recovery=d.recoverMissing===true&&missing.length===1&&ins.length===2&&missing.every(e=>e.toPort==='primary'&&node_status[e.from]==='fault'&&!invalid.has(e.from));
    if(missing.length&&!recovery){skipped(uid,ins,'UPSTREAM_UNAVAILABLE');return;}
    const p=portsOf(d);const provenance=ins.map(e=>({from:e.from,node_id:map.get(e.from).defId,port:e.toPort,input_sha256:outHashes.get(e.from)??null}));
    const values=Object.create(null);for(const e of ins)if(outHashes.has(e.from))values[e.toPort]=copy(outputs[e.from]);
    const input=p.length===0?undefined:p.length===1?values[p[0].name]:Object.fromEntries(Object.entries(values));
    const key=digest({uid,defId:n.defId,version:n.version??d.version??d.id,params:n.params??{},retry_limit:n.retry_limit??0,inputs:provenance});const nt=performance.now();
    try{
      for(const pt of p)if(Object.hasOwn(values,pt.name)&&!matchesType(pt.type||'any',values[pt.name]))throw {code:'CONTRACT_TYPE_MISMATCH',expected:pt.type,observed:typeof values[pt.name]};
      let out, h, hit=false,attempt_count=0;
      if(cache instanceof Map&&d.cacheable!==false&&cache.has(key)){
        const entry=cache.get(key);if(entry&&/^[a-f0-9]{64}$/.test(entry.sha||'')&&digest(entry.value)===entry.sha){out=copy(entry.value);h=entry.sha;hit=true;}else cache.delete(key);
      }
      if(!hit){executed++;const limit=n.retry_limit??0;while(true){attempt_count++;execution_attempts++;try{out=d.exec(input,copy(n.params??{}));break;}catch(err){if(attempt_count>limit)throw Object.assign(Error('Execution failed'),errorInfo(err),{code:err?.code||'RUNTIME_FAULT',expected:err?.expected_contract||err?.expected,observed:err?.observed_value??err?.observed,attempt_count});}}if(!matchesType(d.outType||'any',out))throw {code:'OUTPUT_CONTRACT_TYPE_MISMATCH',expected:d.outType,observed:typeof out};out=copy(out);h=digest(out);if(cache instanceof Map&&d.cacheable!==false)cache.set(key,{sha:h,value:copy(out)});}
      else reused++;
      outputs[uid]=out;outHashes.set(uid,h);node_status[uid]='ok';for(const e of ins)edge_status[e.id]=outHashes.has(e.from)?'active':'skipped';
      trace.push({uid,node_id:n.defId,status:recovery?'RECOVERED':hit?'REUSED':'OK',output_sha256:h,provenance,cache_key:key,attempt_count,recovery,elapsed_ms:+(performance.now()-nt).toFixed(3)});
    }catch(err){
      const info=errorInfo(err),actual=provenance.length===1?provenance[0]:null;node_status[uid]='fault';for(const e of ins)edge_status[e.id]='fault';
      fault(uid,info.error_code,info.expected_contract||d.inType,info.observed_value,{upstream_node_id:actual?.node_id||null,upstream_sha256:actual?.input_sha256||null,upstream:provenance,attempt_count:err?.attempt_count??1,elapsed_ms:+(performance.now()-nt).toFixed(3)});
      trace.push({uid,node_id:n.defId,status:'FAULT',error:info.error_code,provenance,attempt_count:err?.attempt_count??1,elapsed_ms:+(performance.now()-nt).toFixed(3)});
    }
  }

  const ordered=new Set(order);
  const sortInputs=uid=>incoming.get(uid).filter(e=>active.has(e.from)).sort((a,b)=>cmp(a.toPort||'',b.toPort||'')||sortEdge(a,b));
  const lazy=uid=>map.get(uid)?.defId==='condition.select.v1';
  if(!order.some(lazy)){
    for(const uid of order)runOne(uid,sortInputs(uid));
  }else{
    // Static validation above still sees every edge. Pull only demanded values:
    // a condition is resolved before selecting its one data port.
    const done=new Set(),lazyComponents=new Set();
    for(const component of components)if(component.nodes.some(lazy))for(const u of component.nodes)lazyComponents.add(u);
    const targetSet=targets!==null?new Set(targets):null;
    // Keep independent eager components in the original Kahn order.
    // In a lazy component, a valid ancestor leading only to a cycle is also a
    // root, preserving execution of unaffected acyclic work and fault evidence.
    const roots=new Set(order.filter(u=>targetSet?targetSet.has(u):
      !outgoing.get(u).some(e=>active.has(e.to)&&ordered.has(e.to))));
    for(const root of order){
      if(!lazyComponents.has(root)){runOne(root,sortInputs(root));done.add(root);continue;}
      if(!roots.has(root))continue;
      const stack=[{uid:root,phase:0}];
      while(stack.length){
        const f=stack.pop(),u=f.uid;
        if(done.has(u)||!ordered.has(u))continue;
        const all=sortInputs(u);
        if(invalid.has(u)){runOne(u,all);done.add(u);continue;}
        if(f.phase===0){
          const ins=lazy(u)?all.filter(e=>e.toPort==='condition'):all;
          stack.push({uid:u,phase:lazy(u)?1:2,ins});
          for(let i=ins.length-1;i>=0;i--)stack.push({uid:ins[i].from,phase:0});
        }else if(f.phase===1){
          const condition=all.find(e=>e.toPort==='condition');
          const val=condition&&outputs[condition.from];
          // Faulting condition blocks both data arms (neither is evaluated).
          const selected=typeof val==='boolean'?(val?'whenTrue':'whenFalse'):null;
          const arm=all.filter(e=>e.toPort===selected);
          const ins=all.filter(e=>e.toPort==='condition'||e.toPort===selected);
          stack.push({uid:u,phase:2,ins});
          for(let i=arm.length-1;i>=0;i--)stack.push({uid:arm[i].from,phase:0});
        }else{
          runOne(u,f.ins);done.add(u);
        }
      }
    }
    // Invalid dormant subgraphs must remain fault evidence, without execution.
    for(const u of order)if(invalid.has(u)&&!done.has(u))runOne(u,sortInputs(u));
  }
  for(const uid of [...active].sort(cmp))if(!ordered.has(uid)){node_status[uid]='fault';trace.push({uid,node_id:map.get(uid).defId,status:'FAULT',error:'CYCLE_OR_CYCLE_DEPENDENT',elapsed_ms:0});}
  for(const c of components)c.status=c.nodes.some(u=>node_status[u]==='fault')?'FAULT':c.nodes.some(u=>node_status[u]==='skipped')?'HOLD':'PASS';
  const status=structural?'INVALID_GRAPH':faults.length?'FAULT_LOCALIZED':active.size?'PASS':'NO_ACTIVE_PIPELINE';
  // A malformed non-JSON field must not crash the error receipt itself.
  const topologyValue=(v,uid)=>{if(!invalid.has(uid))return v;try{canonicalJSON(v);return v}catch{return {invalid_json_type:typeof v}}};
  const topology_sha256=digest({nodes:[...map.values()].sort(sortUid).map(n=>({uid:n.uid,defId:topologyValue(n.defId,n.uid),version:topologyValue(n.version??defs.get(n.defId)?.version??n.defId,n.uid),params:topologyValue(n.params??{},n.uid),retry_limit:topologyValue(n.retry_limit??0,n.uid)})),edges:effective.map(e=>({from:e.from,to:e.to,toPort:e.toPort})).sort(sortEdge)});
  const semanticFaults=faults.map(({elapsed_ms,...f})=>f);
  const result_sha256=digest({status,outputs:Object.fromEntries([...outHashes].sort(([a],[b])=>cmp(a,b))),faults:semanticFaults.map(f=>({uid:f.fault_node_uid,code:f.error_code,expected:f.expected_contract,observed:f.observed_value,upstream:f.upstream||[]})),blocked:Object.keys(node_status).filter(u=>node_status[u]==='skipped').sort(cmp)});
  return {status,nodes_executed:executed,execution_attempts,nodes_reused:reused,nodes_dormant:Object.values(node_status).filter(v=>v==='dormant').length,edges_active:Object.values(edge_status).filter(v=>v==='active').length,elapsed_ms:+(performance.now()-start).toFixed(3),result_sha256,topology_sha256,runtime_llm_calls:0,trace,fault:faults[0]||null,faults,components,outputs,node_status,edge_status};
}
export function createLiveRunner({ svgEl, paletteEl, toastEl, onReceipt, onTraceFault }) {
  const catalogMap = new Map(NODE_CATALOG.map(n => [n.id, n]));
  let nodes = [
    { uid: 'n1', defId: 'ingest.ci_log.v1', x: 130, y: 210 },
    { uid: 'n2', defId: 'json.normalize.v1', x: 390, y: 210 },
    { uid: 'n3', defId: 'hash.sha256.v1', x: 650, y: 210 },
    { uid: 'n4', defId: 'report.receipt.v1', x: 910, y: 210 }
  ];
  let edges = [
    { id: 'e1', from: 'n1', to: 'n2' },
    { id: 'e2', from: 'n2', to: 'n3' },
    { id: 'e3', from: 'n3', to: 'n4' }
  ];
  let pendingFrom = null;
  let pendingTarget = null;
  let autoFit = true;
  let dragging = null;
  let lastRun = null;
  let uidSeq = 10;

  const edgeLayer = el('g', { id: 'wireEdges' });
  const tempLayer = el('g', { id: 'wireTemp' });
  const nodeLayer = el('g', { id: 'wireNodes' });
  svgEl.replaceChildren(edgeLayer, tempLayer, nodeLayer);

  // Compact native controls are an opt-in equivalent for dense SVG actions.
  // The geometry and original direct pointer/keyboard paths remain intact.
  const accessHost=typeof paletteEl?.closest==='function' ? paletteEl.closest('.wire-toolbar') : null;
  const makeHtml=(tag,label)=>{const e=document.createElement(tag);if(label)e.textContent=label;return e};
  let access=null;
  if(accessHost){
    const details=makeHtml('details'),summary=makeHtml('summary','Graph actions / 그래프 작업');
    details.className='wire-access-actions';details.append(summary);
    const panel=makeHtml('div');panel.className='wire-access-panel';details.append(panel);
    function field(label){const box=makeHtml('label',label),select=makeHtml('select');select.setAttribute('aria-label',label);box.append(select);panel.append(box);return select}
    function action(label,fn){const button=makeHtml('button',label);button.type='button';button.addEventListener('click',fn);panel.append(button);return button}
    const from=field('Output node / 출력 노드'),to=field('Input port / 입력 포트');
    const attach=action('Connect / 연결',()=>{if(!from.value||!to.value)return;const [uid,port]=JSON.parse(to.value);connect(from.value,uid,port)});
    const edge=field('Wire / 연결선');const disconnect=action('Detach / 연결 해제',()=>{if(edge.value)detach(edge.value)});
    const node=field('Node / 노드');const remove=action('Remove / 제거',()=>{if(node.value)removeNode(node.value)});
    access={details,from,to,attach,edge,disconnect,node,remove};
    details.addEventListener('toggle',()=>refreshAccess());accessHost.append(details);
  }
  function refreshAccess(){
    if(!access?.details.open)return;
    function fill(select,entries){const prior=select.value;select.replaceChildren();for(const [value,label] of entries){const opt=makeHtml('option',label);opt.value=value;select.append(opt)}if(entries.some(x=>x[0]===prior))select.value=prior}
    const listed=nodes.map(n=>[n.uid,`${n.uid}: ${n.defId}`]);
    fill(access.from,listed);fill(access.node,listed);
    fill(access.to,nodes.flatMap(n=>portsOf(catalogMap.get(n.defId)).map(p=>[JSON.stringify([n.uid,p.name]),`${n.uid}: ${n.defId} / ${p.name}`])));
    fill(access.edge,edges.map(e=>[e.id,`${e.from} → ${e.to}${e.toPort?' / '+e.toPort:''}`]));
    access.attach.disabled=!access.from.options.length||!access.to.options.length;access.remove.disabled=!listed.length;access.disconnect.disabled=!access.edge.options.length;
  }


  function showToast(msg, kind = 'info') {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.dataset.kind = kind;
    toastEl.hidden = false;
  }

  function addNode(defId) {
    if(!catalogMap.has(defId))return null;
    const existing = nodes.find(n => n.defId === defId);
    if (existing && defId === 'bug.corrupt_schema.v1') {
      showToast('Bug node already injected on canvas', 'warn');
      return existing;
    }
    let uid;do{uid='n'+(++uidSeq);}while(nodes.some(n=>n.uid===uid));
    const col = nodes.length % 3;
    const row = Math.floor(nodes.length / 3);
    const node = { uid, defId, x: 180 + col * 290, y: 150 + row * 190 };
    nodes.push(node);
    lastRun=null;
    showToast(`Added ${defId} — connect ports to install`, 'install');
    draw();
    return node;
  }

  function removeNode(uid) {
    nodes = nodes.filter(n => n.uid !== uid);
    edges = edges.filter(e => e.from !== uid && e.to !== uid);
    if (pendingFrom === uid) pendingFrom = null;
    if(pendingTarget?.uid===uid)pendingTarget=null;
    lastRun=null;
    showToast(`Removed node ${uid} (detached all edges)`, 'detach');
    draw();
  }

  function connect(fromUid,toUid,toPort=null) {
    const from=nodes.find(n=>n.uid===fromUid),to=nodes.find(n=>n.uid===toUid);
    if(!from||!to||fromUid===toUid)return false;
    const source=catalogMap.get(from.defId),dest=catalogMap.get(to.defId),ports=portsOf(dest);
    const port=toPort||(ports.length===1?ports[0].name:null),contract=ports.find(p=>p.name===port);
    if(!contract||!compatible(source.outType||'any',contract.type||'any')){showToast('Input port or type mismatch','warn');return false;}
    if(edges.some(e=>e.to===toUid&&(e.toPort||(ports.length===1?ports[0].name:null))===port)){showToast('Input already connected: detach first','warn');return false;}
    const reach=new Set([toUid]);const todo=[toUid];while(todo.length){const u=todo.pop();for(const e of edges)if(e.from===u&&!reach.has(e.to)){reach.add(e.to);todo.push(e.to);}}
    if(reach.has(fromUid)){showToast('Cycle rejected · DAG required','warn');return false;}
    edges.push({id:`e_${fromUid}_${toUid}_${port}`,from:fromUid,to:toUid,toPort:port});lastRun=null;
    showToast(`Installed: ${from.defId} → ${to.defId}.${port}`, 'install');draw();return true;
  }
  function detach(edgeId) {
    const e = edges.find(x => x.id === edgeId);
    if (!e) return;
    edges = edges.filter(x => x.id !== edgeId);
    lastRun=null;
    const a = nodes.find(n => n.uid === e.from)?.defId || e.from;
    const b = nodes.find(n => n.uid === e.to)?.defId || e.to;
    showToast(`Detached (Uninstalled): ${a} ✕ ${b}`, 'detach');
    draw();
  }

  function injectBugNode() {
    // Remove old bug node if any, inject between n2 and n3 (or first active edge)
    const oldBug = nodes.find(n => n.defId === 'bug.corrupt_schema.v1');
    if (oldBug) removeNode(oldBug.uid);
    const targetEdge = edges[1] || edges[0];
    let bugUid;do{bugUid='n'+(++uidSeq);}while(nodes.some(n=>n.uid===bugUid));
    if (targetEdge) {
      const a = nodes.find(n => n.uid === targetEdge.from);
      const b = nodes.find(n => n.uid === targetEdge.to);
      const bx = a && b ? Math.round((a.x + b.x) / 2) : 520;
      const by = a && b ? Math.round((a.y + b.y) / 2) + 125 : 340;
      nodes.push({ uid: bugUid, defId: 'bug.corrupt_schema.v1', x: bx, y: by });
      edges = edges.filter(e => e.id !== targetEdge.id);
      edges.push({ id: `e_${targetEdge.from}_${bugUid}`, from: targetEdge.from, to: bugUid });
      edges.push({ id: `e_${bugUid}_${targetEdge.to}`, from: bugUid, to: targetEdge.to });
    } else {
      nodes.push({ uid: bugUid, defId: 'bug.corrupt_schema.v1', x: 520, y: 340 });
    }
    showToast('Injected bug.corrupt_schema.v1 — click RUN to trace_localize', 'warn');
    draw();
    return runPipeline();
  }

  function resetPipeline() {
    nodes = [
      { uid: 'n1', defId: 'ingest.ci_log.v1', x: 130, y: 210 },
      { uid: 'n2', defId: 'json.normalize.v1', x: 390, y: 210 },
      { uid: 'n3', defId: 'hash.sha256.v1', x: 650, y: 210 },
      { uid: 'n4', defId: 'report.receipt.v1', x: 910, y: 210 }
    ];
    edges = [
      { id: 'e1', from: 'n1', to: 'n2' },
      { id: 'e2', from: 'n2', to: 'n3' },
      { id: 'e3', from: 'n3', to: 'n4' }
    ];
    pendingFrom = null;
    pendingTarget=null;
    lastRun = null;
    showToast('Pipeline reset to 4-node verified chain', 'info');
    draw();
  }

  function loadPreset(preset) {
    nodes = preset.nodes.map(n => ({ ...n }));
    edges = preset.edges.map(e => ({ ...e }));
    pendingFrom = null;
    pendingTarget=null;
    lastRun = null;
    showToast(`Loaded preset: ${preset.title}`, 'install');
    draw();
    return runPipeline();
  }

  const executionCache = new Map();
  function runPipeline(targets=null) {
    lastRun=executeGraph({nodes,edges,cache:executionCache,targets});
    draw();
    if(lastRun.fault){showToast(`${lastRun.status}: ${lastRun.fault.error_code}`, 'fault');onTraceFault?.(lastRun.fault,lastRun);}
    else if(lastRun.status==='PASS'){showToast(`RUN PASS · ${lastRun.elapsed_ms} ms · SHA ${lastRun.result_sha256.slice(0,12)}`, 'ok');onReceipt?.(lastRun);}
    else {showToast(lastRun.status,'warn');onReceipt?.(lastRun);}
    return lastRun;
  }
  function svgPoint(evt) {
    const pt = svgEl.createSVGPoint();
    pt.x = evt.clientX;
    pt.y = evt.clientY;
    return pt.matrixTransform(svgEl.getScreenCTM().inverse());
  }

  function draw() {
    refreshAccess();
    edgeLayer.replaceChildren();
    nodeLayer.replaceChildren();
    tempLayer.replaceChildren();

    const statusByNode = new Map();
    if (lastRun) {
      for (const [uid,status] of Object.entries(lastRun.node_status||{})) statusByNode.set(uid,status);
    }

    const nodeByUid = new Map();
    for(const n of nodes)if(!nodeByUid.has(n.uid))nodeByUid.set(n.uid,n);
    for (const e of edges) {
      const a = nodeByUid.get(e.from);
      const b = nodeByUid.get(e.to);
      if (!a || !b) continue;
      const x1 = a.x + 92, y1 = a.y;
      const targetPorts=portsOf(catalogMap.get(b.defId));const targetIndex=targetPorts.findIndex(p=>p.name===(e.toPort||targetPorts[0]?.name));
      const x2 = b.x - 92, y2 = b.y + (Math.max(0,targetIndex)-(targetPorts.length-1)/2)*18;
      const mx = (x1 + x2) / 2;
      const d = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
      const st = lastRun?.edge_status?.[e.id] || 'idle';
      const path = el('path', {
        d,
        class: `wire-edge wire-${st}`,
        'data-edge-id': e.id,
        role: 'button',
        tabindex: 0,
        'aria-label': `Detach wire ${a.defId} to ${b.defId}`
      });
      path.append(el('title', {}, `Click wire to detach (${a.defId} → ${b.defId})`));
      const detachByAction=ev=>{ev.stopPropagation();detach(e.id);if(ev.type==='keydown')svgEl.querySelector('.wire-edge, .wire-port')?.focus()};
      path.addEventListener('click', detachByAction);
      path.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();detachByAction(ev)}});
      const visual=el('path',{d,class:`wire-edge-visible wire-${st}`,'aria-hidden':'true'});
      edgeLayer.append(path,visual);
    }

    for (const n of nodes) {
      const def = catalogMap.get(n.defId) || { label: n.defId, short: n.defId, role: 'transform' };
      const st = statusByNode.get(n.uid) || 'idle';
      const g = el('g', {
        class: `wire-node wire-role-${def.role} wire-state-${st}`,
        'data-uid': n.uid,
        'data-def-id': n.defId,
        transform: `translate(${n.x} ${n.y})`
      });

      const rect = el('rect', { x: -92, y: -34, width: 184, height: 68, rx: 12 });
      const title = el('text', { class: 'wn-title', x: 0, y: -17 }, def.short);
      const sub = el('text', { class: 'wn-sub', x: 0, y: 6 }, def.id);
      const badgeText = st === 'dormant' ? 'DORMANT' : st === 'skipped' ? 'SKIPPED' : st === 'fault' ? 'FAULT · TRACE' : st === 'ok' ? 'VERIFIED · 0 LLM' : def.role.toUpperCase();
      const badge = el('text', { class: 'wn-badge', x: 0, y: 27 }, badgeText);
      // Each label has an opaque, local rectangle behind its exact glyphs.
      // Keep the original text and node geometry; the plates drag like the node.
      const labelParts=[title,sub,badge].map(text=>{
        const host=el('g',{class:'wire-label'}),plate=el('rect',{class:'wire-label-plate'});
        host.append(plate,text);return {host,plate,text};
      });

      const ports=portsOf(def);
      const inPorts=ports.map((p,i)=>el('circle',{
        class:`wire-port port-in${pendingTarget?.uid===n.uid&&pendingTarget.port===p.name?' port-armed':''}`,
        cx:-92,cy:(i-(ports.length-1)/2)*18,r:8,'data-port':'in','data-port-name':p.name,'data-uid':n.uid,
        role:'button',tabindex:0,'aria-label':`Input port ${p.name} of ${def.id} (${p.type})`
      }));
      const outPort=el('circle',{
        class:`wire-port port-out${pendingFrom===n.uid?' port-armed':''}`,cx:92,cy:0,r:8,'data-port':'out','data-uid':n.uid,
        role:'button',tabindex:0,'aria-label':`Output port of ${def.id}`
      });
      // Detach/remove mini button
      const delBtn = el('g', { class: 'wn-del', transform: 'translate(78 -24)', role: 'button', tabindex: 0, 'aria-label': `Remove ${def.id}` });
      delBtn.append(el('rect', { x:-10, y:-13, width:20, height:24, rx:0 }), el('text', { x: 0, y: 3.5 }, '×'));
      const removeByAction=ev=>{ev.stopPropagation();removeNode(n.uid);if(ev.type==='keydown')svgEl.querySelector('.wn-del, .wire-port')?.focus()};
      delBtn.addEventListener('click',removeByAction);
      delBtn.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();removeByAction(ev)}});

      function onOut(ev){ev.stopPropagation();if(pendingTarget){const target=pendingTarget;pendingTarget=null;pendingFrom=null;connect(n.uid,target.uid,target.port);}else{pendingFrom=pendingFrom===n.uid?null:n.uid;showToast(pendingFrom?`Output ${def.id} armed · choose input`:'Wiring cancelled','info');}draw();}
      outPort.addEventListener('click',onOut);
      outPort.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();onOut(ev);}});
      inPorts.forEach((port,i)=>{function onIn(ev){ev.stopPropagation();if(pendingFrom){const from=pendingFrom;pendingFrom=null;pendingTarget=null;connect(from,n.uid,ports[i].name);}else{pendingTarget=pendingTarget?.uid===n.uid&&pendingTarget.port===ports[i].name?null:{uid:n.uid,port:ports[i].name};showToast(pendingTarget?`Input ${def.id}.${ports[i].name} armed · choose output`:'Wiring cancelled','info');}draw();}port.addEventListener('click',onIn);port.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();onIn(ev);}});});
      // Drag to move node
      const startDrag=ev=>{
        const pt = svgPoint(ev);
        dragging = { uid: n.uid, ox: pt.x - n.x, oy: pt.y - n.y };
        svgEl.setPointerCapture?.(ev.pointerId);
      };
      rect.addEventListener('pointerdown', startDrag);
      for(const part of labelParts)part.plate.addEventListener('pointerdown',startDrag);
      g.append(rect, ...labelParts.map(x=>x.host), ...inPorts, outPort, delBtn);
      nodeLayer.append(g);
      for(const {plate,text} of labelParts){
        if(typeof text.getBBox!=='function')continue;
        const b=text.getBBox();
        for(const [key,value] of Object.entries({x:b.x-1,y:b.y-1,width:b.width+2,height:b.height+2}))plate.setAttribute(key,String(value));
      }
    }

    // Auto-frame viewBox with generous padding so 0 clipped on desktop & mobile
    if (autoFit && nodes.length) {
      const minX = Math.min(...nodes.map(n => n.x)) - 135;
      const maxX = Math.max(...nodes.map(n => n.x)) + 135;
      const minY = Math.min(...nodes.map(n => n.y)) - 85;
      const maxY = Math.max(...nodes.map(n => n.y)) + 85;
      svgEl.setAttribute('viewBox', `${minX} ${minY} ${Math.max(520, maxX - minX)} ${Math.max(320, maxY - minY)}`);
    }
  }

  svgEl.addEventListener('pointermove', ev => {
    if (!dragging) return;
    const pt = svgPoint(ev);
    const n = nodes.find(x => x.uid === dragging.uid);
    if (!n) return;
    n.x = Math.round(pt.x - dragging.ox);
    n.y = Math.round(pt.y - dragging.oy);
    draw();
  });
  svgEl.addEventListener('pointerup', () => { dragging = null; });

  // Render palette buttons
  if (paletteEl) {
    paletteEl.replaceChildren();
    for (const def of NODE_CATALOG.filter(n => n.role !== 'bug')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'palette-chip';
      btn.textContent = `+ ${def.short}`;
      btn.title = `Add ${def.id} to workbench`;
      btn.addEventListener('click', () => addNode(def.id));
      paletteEl.append(btn);
    }
  }

  function replaceGraph(graph){
    if(!graph||!Array.isArray(graph.nodes)||!Array.isArray(graph.edges)||graph.nodes.length>10000||graph.edges.length>50000)return false;
    let nextNodes,nextEdges;try{nextNodes=copy(graph.nodes);nextEdges=copy(graph.edges);}catch{return false;}
    const m=new Map();for(const n of nextNodes){if(typeof n.uid!=='string'||!n.uid||m.has(n.uid)||!catalogMap.has(n.defId)||!paramsValid(catalogMap.get(n.defId),n.params??{})||(n.retry_limit!==undefined&&(!Number.isInteger(n.retry_limit)||n.retry_limit<0||n.retry_limit>2||(n.retry_limit>0&&catalogMap.get(n.defId)?.retrySafe!==true)))||!Number.isFinite(n.x)||!Number.isFinite(n.y))return false;m.set(n.uid,n);}
    const keys=new Set(),targetKeys=new Set(),degrees=new Map(nextNodes.map(n=>[n.uid,0])),outs=new Map(nextNodes.map(n=>[n.uid,[]]));
    for(const e of nextEdges){if(typeof e.id!=='string'||keys.has(e.id)||!m.has(e.from)||!m.has(e.to)||e.from===e.to)return false;keys.add(e.id);const d=catalogMap.get(m.get(e.to).defId),src=catalogMap.get(m.get(e.from).defId),ps=portsOf(d),p=e.toPort||(ps.length===1?ps[0].name:null),contract=ps.find(x=>x.name===p);const k=canonicalJSON([e.to,p]);if(!contract||targetKeys.has(k)||!compatible(src.outType||'any',contract.type||'any'))return false;targetKeys.add(k);e.toPort=p;degrees.set(e.to,degrees.get(e.to)+1);outs.get(e.from).push(e.to);}
    const q=[...degrees].filter(([,v])=>v===0).map(([u])=>u);let count=0;while(q.length){const u=q.pop();count++;for(const v of outs.get(u)){degrees.set(v,degrees.get(v)-1);if(!degrees.get(v))q.push(v);}}if(count!==nextNodes.length)return false;
    nodes=nextNodes;edges=nextEdges;pendingFrom=null;pendingTarget=null;lastRun=null;draw();return true;
  }
  function setNodeParams(uid,params){const n=nodes.find(x=>x.uid===uid);const d=n&&catalogMap.get(n.defId);if(!n||!d||!paramsValid(d,params)||Object.keys(params).some(k=>!Object.hasOwn(d.parameterSchema||{},k)))return false;n.params=copy(params);lastRun=null;draw();return true;}
  function moveNodes(moves){const list=Array.isArray(moves)?moves:Object.entries(moves||{}).map(([uid,p])=>({uid,...p}));for(const p of list){const n=nodes.find(x=>x.uid===p.uid);if(!n||!Number.isFinite(p.x)||!Number.isFinite(p.y))return false;}for(const p of list){const n=nodes.find(x=>x.uid===p.uid);n.x=p.x;n.y=p.y;}draw();return true;}
  draw();
  return {
    addNode,connect,detach,removeNode,injectBugNode,resetPipeline,loadPreset,runPipeline,
    runSubset:targets=>runPipeline(targets),replaceGraph,setNodeParams,moveNodes,render:draw,
    setAutoFit:value=>{autoFit=!!value;if(autoFit)draw();},clearCache:()=>executionCache.clear(),
    getState:()=>({nodeCount:nodes.length,edgeCount:edges.length,nodes:copy(nodes),edges:copy(edges),lastRun})
  };
}