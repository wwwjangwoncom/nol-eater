import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {performance} from 'node:perf_hooks'
const WORKFLOW_PIN='3bcef67664adaeb6e41647a87b1b5460cd03f4c9f5db1886861b77e66ba5a44e'
const AUTOMATION_JS_PINS={"patec_bridge.mjs":"2f9006a5c72498d286a412c2f65d88c371aebc816464590233e8afbe92bb53ee","qa_node_role_gate.mjs":"173979186949781e63795cf5c0eba2c07e303311f3ec82f0ffdc298c4c743126","agent_bridge.mjs":"640b510e458e055674450fbf6d803d9549f62c5e103ef0c80c47ca5d655e1c7b","repo_dag.mjs":"597c3781759b3f77362d2b2fd3bc81169d021c04834938716897dd630df1730f","repo_checkout_integrity.mjs":"47331834f27a936e1459e905aea5988af9f496cb1e33a3923c8c7574de435e4e","notion_chat_room.mjs":"bab0671e6afac36c36da049a465ad8ca351a3e1b1782adef0c40e00e94515aa7","promo_idea_capture.mjs":"d935f363cefd5d50d6f5647dcdf6b5732a8e2ab33615bf2ebb77140027a72bf4","automation_js_canonical.mjs":"940ae94af1e8ffcceb00cddadfdd4a3b7956ee812b6b125db7ba247fd79d3f02","automation_priority.mjs":"08b1daa4dfbee9ac20926b5ff50015070574bb10de5f2975ba506fc8a50ac421","automation_calendar_lead.mjs":"93069dd6dbe50a3d3cc5d0551cd2568739ecf7dfae9f2ff4659df14cced4f36a","automation_secondary.mjs":"154ad5a04f22c921bcc7f3aa8f090798410b0a39ac2c953b40ccd79d326a07fc","agent_dispatch_status.mjs":"bc0cc44ce9ac16263e91c2d97d96a00dd15e75ef2938d3a1d9f00f61bbda6bc2","agent_catalog_refresh.mjs":"02ae617e3fa57e426eeb042cabdbb85fcc8430df4dcbcf5e0fac05eb03e4e7b8","debug_node_replay.mjs":"3c5025992a9197c9fdfeb97826a2a5443a6cd227167859d6d08537ae985c44f5","repo_snapshot_delta.mjs":"84dbd66bb893fc260632f03af792067a5a3524e1f87e204645ef4e7f588a8827","launch_phase1.mjs":"db3bf9ecf239913cb6301c7fcb8c64f14b5caf85fc8ef52a09d1d9936c4dfbb4","launch_publish.mjs":"9432131b81867552f4db44b997a7cf6ce3bee5bd9c5ae16470eee3b1453d4d1e","launch_phase2a.mjs":"4c79685f0ef2a880c52dff0b09369619d8bff35e7fc839375f92a50b04330d4e","launch_phase2b.mjs":"2ce563688ea7ce09438cee6c67507f6c861c6bd804ccfa8df460f370e46e08a7","launch_eta_progress.mjs":"04617bd2de2e19c224bedbdc71740ef6f4eb8e60fd33eb8a52dd046adeaa9847","launch_meta_nudge.mjs":"e612da9e0bb37478f421d42befde2a1593cdb59fd8510d06ecc86a43cb50b055","launch_integration_gate.mjs":"2482aa13e10ced6035014e0cbc19c361b5beed996ef99fadab71bd3853935683","launch_native_pin_gate.mjs":"d55b0fa15c1e193f1e1c3d75c42b7e40bff089bad8f7da032ba81946896100d4","launch_qa_aggregate.mjs":"7abbad40d4342dd8549723aa6d2af8f1eac65332f75db90caab9aaa1e9884406","community_reply.mjs":"1b33268a2445e8e815465947fb007881b2b23ef121090d4df7ded3ef94b42248","registry_lod_adapter.mjs":"2029e5e136a5a624b96a32837309195338256e9e951d095883b7b83d570a9e90"}
const CORE_PIN='01cb84d3fa8fdbbe5f952bf4082734c38bc44f1f66660b239a1389284cd4b32d'

const registryPath=path.join(path.dirname(fileURLToPath(import.meta.url)),'registry.json')
const PIN='112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87'
const sha=value=>crypto.createHash('sha256').update(value).digest('hex')
const fileHash=bytes=>sha(bytes.toString('utf8').replace(/\r\n/g,'\n'))
const fail=(code,message)=>{throw Object.assign(new Error(message),{code})}
const srcRoot=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..')
function verifyCore(){
 const entries=[]
 for(const dir of ['engine','universe']){
  for(const name of fs.readdirSync(path.join(srcRoot,dir)).filter(x=>/\.(?:js|mjs|cjs)$/.test(x)).sort()){
   const rel='src/'+dir+'/'+name
   entries.push(rel+'\0'+fileHash(fs.readFileSync(path.join(srcRoot,dir,name)))+'\n')
  }
 }
 if(sha(entries.join(''))!==CORE_PIN)fail('INTEGRITY','Pinned execution core SHA-256 mismatch')
}
function registry(){
 verifyCore()
 const raw=fs.readFileSync(registryPath)
 if(fileHash(raw)!==PIN)fail('INTEGRITY','Pinned registry SHA-256 mismatch')
 const data=JSON.parse(raw.toString('utf8'))
 if(data.format!=='nol-cli-registry/1'||!Array.isArray(data.nodes))fail('INTEGRITY','Invalid registry format')
 const ids=new Set()
 for(const n of data.nodes){
  if(!n||typeof n.id!=='string'||ids.has(n.id)||!n.id.match(/^demo\.[a-z_]+\.v1$/))fail('INTEGRITY','Invalid node ID')
  ids.add(n.id)
  if(Object.values(n.capabilities||{}).some(Boolean))fail('INTEGRITY','Node requires forbidden capabilities')
  if(typeof n.source!=='string'||typeof n.inputSource!=='string')fail('INTEGRITY','Missing pinned source')
 }
 return data
}
function get(id){
 const data=registry()
 const node=data.nodes.find(n=>n.id===id)
 if(!node)fail('UNKNOWN_NODE','Node is not in the pinned registry')
 return {data,node}
}
function describe(n){
 return {id:n.id,name:n.name,description:n.description,universe:'NOL-EATER CLI verified examples',version:n.version,ports:n.ports,contracts:{input:n.ports.input,output:n.ports.output},source_sha256:sha(n.source),capabilities:n.capabilities}
}
export function nolList(){return {registry_sha256:PIN,universe:'NOL-EATER CLI verified examples',nodes:registry().nodes.map(describe)}}
async function automationRegistry(){
 const dir=path.dirname(fileURLToPath(import.meta.url));const result=new Map()
 for(const [name,pin] of Object.entries(AUTOMATION_JS_PINS)){let file=path.join(dir,name);if(fs.lstatSync(file).isSymbolicLink()||!fs.lstatSync(file).isFile()||fileHash(fs.readFileSync(file))!==pin)fail('INTEGRITY','Automation JS source SHA-256 mismatch')}
 for(const [name,pin] of Object.entries(AUTOMATION_JS_PINS)){
  if(name==='automation_js_canonical.mjs')continue
  const module=await import('./'+name)
  for(const id of Object.keys(module.IDS??{})){if(!/^[a-z][a-z0-9_.-]{1,120}\.v1$/.test(id)||result.has(id))fail('INTEGRITY','Duplicate or invalid automation node ID');result.set(id,{module,pin})}
 }return result
}
const automationDescribe=(id,entry)=>({...entry.module.describe(id),id,source_sha256:entry.pin,backend:'javascript-automation',extra_llm_calls:0})
export async function nolAutomationList(){const a=await automationRegistry();return {automation_source_sha256:AUTOMATION_JS_PINS,nodes:[...a.keys()].sort().map(id=>automationDescribe(id,a.get(id)))}}
export function nolInspect(id){return id.startsWith('demo.')?describe(get(id).node):(async()=>{const a=await automationRegistry();if(!a.has(id))fail('UNKNOWN_NODE','Node not in JS automation registry');return automationDescribe(id,a.get(id))})()}
function boundedAutomation(data){
 let stack=[[data,0]],count=0;while(stack.length){const [v,d]=stack.pop();if(d>30||++count>30000)fail('SCHEMA','Automation input too large');if(typeof v==='string'&&Array.from(v).length>32768)fail('SCHEMA','Automation string too large');if(typeof v==='number'&&!Number.isFinite(v))fail('SCHEMA','Non-finite automation value');if(v&&typeof v==='object'){if(!Array.isArray(v)&&Object.keys(v).some(k=>['__proto__','prototype','constructor'].includes(k)))fail('SCHEMA','Forbidden field');for(const x of Object.values(v))stack.push([x,d+1])}}
}
async function runAutomation(id,input){const a=await automationRegistry();if(!a.has(id))fail('UNKNOWN_NODE','Node not in JS automation registry');boundedAutomation(input);if(typeof a.get(id).module.runReceipt==='function')return a.get(id).module.runReceipt(id,input);const t=performance.now();try{const value=a.get(id).module.run(id,input),{pyHash}=await import('./automation_js_canonical.mjs');return {node_id:id,result:{type:'object',value},result_sha256:pyHash(value),duration_ms:Math.round((performance.now()-t)*1000)/1000,backend:'javascript-automation',extra_llm_calls:0}}catch(e){fail('SCHEMA','Invalid bounded automation input')}}

function validateInput(n,input){
 if(!input||typeof input!=='object'||Array.isArray(input))fail('SCHEMA','Input must be an object')
 const keys=Object.keys(input)
 if(keys.length!==2||!keys.includes('version')||!keys.includes('value'))fail('SCHEMA','Input requires only version and value')
 if(input.version!==n.version)fail('VERSION','Input version does not match the pinned contract')
 if(typeof input.value!=='number'||!Number.isFinite(input.value))fail('SCHEMA','Value must be a finite number')
 if(keys.some(k=>k==='__proto__'||k==='constructor'||k==='prototype'))fail('SCHEMA','Forbidden key')
}
function canonical(value){
 if(value===null||typeof value!=='object')return JSON.stringify(value)
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']'
 return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}'
}
export async function nolResolve(workflow,requestedId='auto'){
 const p=path.join(path.dirname(fileURLToPath(import.meta.url)),'workflow_reuse.mjs')
 if(fileHash(fs.readFileSync(p))!==WORKFLOW_PIN)fail('INTEGRITY','Pinned workflow routing source SHA-256 mismatch')
 const demos=registry().nodes, automation=await automationRegistry()
 const verifiedIds=new Set([...demos.map(n=>n.id),...automation.keys()])
 let candidate, catalog=[]
 if(workflow && typeof workflow==='object' && Object.hasOwn(workflow,'candidate')){
  const {candidate: c,...meta}=workflow;workflow=meta;candidate=c
  if(candidate===null)fail('WORKFLOW_SCHEMA','Semantic candidate must be an object')
  const descriptions=new Map(demos.map(n=>[n.id,n]))
  for(const [id,e] of automation)descriptions.set(id,automationDescribe(id,e))
  for(const id of [...verifiedIds].sort()){
   const n=descriptions.get(id), ports=n.ports??{}, descriptor={id,name:Array.from(n.name||id.split('.').slice(0,-1).join('.')).slice(0,128).join(''),tags:id.split('.').slice(0,-1).slice(0,16),description:Array.from(n.description||n.role||'').slice(0,1024).join('')}
   for(const direction of ['input','output'])if(typeof ports[direction]==='string'&&ports[direction])descriptor[direction+'_signature']='sha256:'+sha(ports[direction])
   catalog.push(descriptor)
  }
 }
 const {resolveWorkflow}=await import('./workflow_reuse.mjs')
 return resolveWorkflow(workflow,verifiedIds,requestedId,candidate,catalog)
}
const PATEC_JS_IDS = new Set([
 'p_bench.patec_3way.v1',
 'p_bench.lead_extract.v1',
 'p_bench.notice_extract.v1',
 'p_bench.mail_extract.v1',
 'p_bench.quote_extract.v1'
]);

function snapshotAutomationJsPins() {
 const dir = path.dirname(fileURLToPath(import.meta.url));
 return Object.entries(AUTOMATION_JS_PINS).map(([name, pin]) => {
  const file = path.join(dir, name);
  let raw;
  try {
   const st = fs.lstatSync(file);
   if (st.isSymbolicLink() || !st.isFile()) fail('INTEGRITY', 'Untrusted batch registry path');
   raw = fs.readFileSync(file);
  } catch (e) {
   fail('INTEGRITY', 'Unreadable batch registry source');
  }
  if (fileHash(raw) !== pin) fail('INTEGRITY', 'Pinned batch registry source SHA mismatch');
  return { name, file, raw, rawSha: sha(raw) };
 });
}

function verifyAutomationJsSnapshotUnchanged(before, after, errMsg = 'Automation JS registry verification failed after execution') {
 if (after.length !== before.length || after.some((v, i) => v.name !== before[i].name || v.rawSha !== before[i].rawSha)) {
  fail('INTEGRITY', errMsg);
 }
}

async function loadVerifiedPatecBridgeFromSnapshot(before) {
 const bridge = before.find(n => n.name === 'patec_bridge.mjs');
 if (!bridge) fail('INTEGRITY', 'Missing pinned PATEC bridge source');
 // Verified source uses built-in node: imports only. Preserve original import.meta.url
 // and append a per-snapshot rawSha fragment/comment or evaluate exact verified bytes
 // via base64 data URL so no second file read or stale unverified module is used.
 const code = bridge.raw.toString('utf8').replace(/import\.meta\.url/g, JSON.stringify(pathToFileURL(bridge.file).href));
 const module = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
 return module;
}

async function runPatecJsSingle(id, input) {
 const before = snapshotAutomationJsPins();
 const module = await loadVerifiedPatecBridgeFromSnapshot(before);
 if (!Object.hasOwn(module.IDS, id)) fail('INTEGRITY', 'PATEC bridge node snapshot identity mismatch');
 boundedAutomation(input);
 // Single JS bridge continues to call runReceipt(id, input), preserving its existing
 // default native-auto dispatch and exact single-record output/receipt contract.
 const out = await module.runReceipt(id, input);
 const after = snapshotAutomationJsPins();
 verifyAutomationJsSnapshotUnchanged(before, after, 'Automation JS registry verification failed after single execution');
 return out;
}
export async function nolRun(id,input,workflow){
 let resolution=null
 if(workflow!==undefined){
  resolution=await nolResolve(workflow,id)
  if(!resolution.node_id)return {status:resolution.route==='SEMANTIC_REVIEW_REQUIRED'?'SEMANTIC_REVIEW_REQUIRED':'BUILD_REQUIRED',result:null,node_suggestion:resolution.node_suggestion,workflow_resolution:resolution,extra_llm_calls:0}
  id=resolution.node_id
 }
 if(typeof id==='string'&&PATEC_JS_IDS.has(id)){const result=await runPatecJsSingle(id,input);return resolution?{...result,node_suggestion:null,workflow_resolution:resolution}:result}
 if(!id.startsWith('demo.')){const result=await runAutomation(id,input);return resolution?{...result,node_suggestion:null,workflow_resolution:resolution}:result}
 const {node:n}=get(id)
 validateInput(n,input)
 const {UniverseStore}=await import('../universe/universe.mjs')
 const universe=new UniverseStore({graphMode:'geometry',name:'NOL-EATER CLI verified examples'})
 const ingressId=n.id+'.input'
 await universe.createNode({id:ingressId,name:n.name+' input',source:n.inputSource,kind:'program'})
 await universe.createNode({id:n.id,name:n.name,source:n.source,kind:'program'})
 await universe.connectNodes(ingressId,n.id,'pipe',{program:'main'})
 const started=performance.now()
 const out=await universe.runGeometry(ingressId,{input,program:'main',grant:[],useCache:false,persistState:false,useRust:false})
 const duration_ms=Math.round((performance.now()-started)*1000)/1000
 const value=out.result
 if(typeof value!=='number'||!Number.isFinite(value))fail('RESULT','Result is not a finite number')
 const result={node_id:id,result:{type:'number',value},result_sha256:sha(canonical(value)),duration_ms,backend:out.backend,extra_llm_calls:0}
 return resolution?{...result,node_suggestion:null,workflow_resolution:resolution}:result
}
export function errorObject(e){return {error:{code:e?.code||'EXECUTION',message:String(e?.message||e)}}}

// JSON.parse alone silently accepts duplicate keys; Python CLI rejects them.
// First parse the syntax, then scan the same valid text and reject duplicate object names.
export function parseStrictJson(raw){
 let result;try{result=JSON.parse(raw)}catch{fail('JSON','Input must be valid JSON')}
 let i=0;const ws=()=>{while(i<raw.length&&/\s/.test(raw[i]))i++};
 function string(){const start=i++;while(i<raw.length){const c=raw[i++];if(c==='\\'){i++;continue}if(c==='"')return JSON.parse(raw.slice(start,i))}fail('JSON','Input must be valid JSON')}
 function scan(depth){if(depth>200)fail('JSON','Input too deeply nested');ws();if(raw[i]==='"'){string();return}if(raw[i]==='{'){i++;ws();const keys=new Set();if(raw[i]==='}'){i++;return}while(true){ws();const k=string();if(keys.has(k))fail('JSON','Input must be valid JSON');keys.add(k);ws();i++;scan(depth+1);ws();if(raw[i++]==='}')return}}if(raw[i]==='['){i++;ws();if(raw[i]===']'){i++;return}while(true){scan(depth+1);ws();if(raw[i++]===']')return}}while(i<raw.length&&!/[\s,}\]]/.test(raw[i]))i++}
 scan(0);return result
}
export async function nolRunBatch(id,items,backend=undefined){
 if(typeof id!=='string'||!id)fail('SCHEMA','Node ID must be a non-empty string');
 if(backend===undefined)backend=id==='p_bench.patec_3way.v1'?'native-auto':'python';
 if(!['python','rust','native-auto'].includes(backend))fail('SCHEMA','Backend must be python, rust, or native-auto');
 if(!Array.isArray(items)||items.length<1||items.length>10000)fail('SCHEMA','Batch input must be a non-empty array of at most 10000 items');
 const before=snapshotAutomationJsPins();
 const module=await loadVerifiedPatecBridgeFromSnapshot(before);
 if(!Object.hasOwn(module.IDS,id))fail('UNSUPPORTED','Batch execution is only supported for PATEC bridge nodes');
 for(const item of items)boundedAutomation(item);
 if(Buffer.byteLength(canonical(items),'utf8')>2000000)fail('SCHEMA','Canonical batch input exceeds 2MB');
 const out=await module.runBatchReceipt(id,items,backend);
 const after=snapshotAutomationJsPins();
 verifyAutomationJsSnapshotUnchanged(before,after,'Automation JS registry verification failed after batch execution');
 return out;
}
