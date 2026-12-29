import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {performance} from 'node:perf_hooks';
import {createHash} from 'node:crypto';
const root=fileURLToPath(new URL('../../',import.meta.url));
const cli=fileURLToPath(new URL('../../nol.py',import.meta.url));
const dispatch='p_bench.patec_3way.v1';
const tasks=Object.fromEntries(['lead','notice','mail','quote'].map(t=>['p_bench.'+t+'_extract.v1',t]));
export const IDS=Object.freeze({[dispatch]:true,...tasks});
const shape=(v,keys)=>v && typeof v==='object' && !Array.isArray(v) && Object.keys(v).sort().join('|')===keys.sort().join('|');
export function describe(id){if(!Object.hasOwn(IDS,id))throw Error('unknown PATEC node');return {role:id===dispatch?'dispatch to independent task extractors':'synthetic '+tasks[id]+' contract extraction',version:1,input:id===dispatch?{task:'string',text:'string'}:{text:'string'},graph_refs:id===dispatch?Object.keys(tasks):[],supported_backends:['rust-ffi','python-fallback'],bridge:'local Python CLI; no remote/browser execution'};}
const fail=(code,message)=>{throw Object.assign(Error(message),{code})};
export function runReceipt(id,data){
 if(!Object.hasOwn(IDS,id)||!shape(data,id===dispatch?['task','text']:['text']))fail('SCHEMA','Invalid PATEC input');
 const t=performance.now(), executables=process.platform==='win32'?['python','python3']:['python3','python'];
 let p;
 for(const exe of executables){
  p=spawnSync(exe,['-B',cli,'run',id,'--input','-','--backend','native-auto'],{input:JSON.stringify(data),encoding:'utf8',cwd:root,timeout:90000,maxBuffer:1024*1024,windowsHide:true});
  if(p.error?.code==='ENOENT')continue;break;
 }
 if(p?.error)fail('EXECUTION','Local Python native bridge unavailable');
 let obj;try{obj=JSON.parse(p.stdout)}catch{fail('EXECUTION','Invalid local bridge response')}
 if(p.status!==0){const c=obj?.error?.code;fail(['SCHEMA','INTEGRITY','EXECUTION','UNSUPPORTED'].includes(c)?c:'EXECUTION','Local native bridge rejected request')}
 const v=obj?.result?.value, receipt=obj?.native_receipt;
 if(obj.node_id!==id||!shape(v,['label'])||typeof v.label!=='string'||obj.extra_llm_calls!==0||!receipt||!['rust-ffi','python-automation'].includes(obj.backend)||receipt.actual_backend!==obj.backend||obj.result_sha256!==createHash('sha256').update(JSON.stringify({label:v.label})).digest('hex'))fail('INTEGRITY','Local bridge result verification failed');
 return {...obj,duration_ms:Math.round((performance.now()-t)*1000)/1000,native_receipt:{...receipt,local_bridge:'python-cli',child_duration_ms:obj.duration_ms}};
}
export function run(id,data){return runReceipt(id,data).result.value;}
const BACKENDS=Object.freeze({python:['python-automation'],rust:['rust-ffi'],'native-auto':['rust-ffi','python-automation']});
export function runBatchReceipt(id,items,backend='native-auto'){
 if(!Object.hasOwn(IDS,id))fail('UNKNOWN_NODE','Unknown PATEC node');
 if(!Object.hasOwn(BACKENDS,backend))fail('SCHEMA','Invalid backend');
 if(!Array.isArray(items)||items.length<1||items.length>10000)fail('SCHEMA','Batch input must be a non-empty array of at most 10000 items');
 const reqKeys=id===dispatch?['task','text']:['text'];
 for(const item of items){
  if(!shape(item,reqKeys))fail('SCHEMA','Invalid PATEC batch item');
 }
 const payload=JSON.stringify(items);
 if(Buffer.byteLength(payload,'utf8')>2000000)fail('SCHEMA','Canonical batch payload exceeds 2MB');
 const t=performance.now(),executables=process.platform==='win32'?['python','python3']:['python3','python'];
 let p;
 for(const exe of executables){
  p=spawnSync(exe,['-B',cli,'run-batch',id,'--input','-','--backend',backend],{input:payload,encoding:'utf8',cwd:root,timeout:90000,maxBuffer:16*1024*1024,windowsHide:true});
  if(p.error?.code==='ENOENT')continue;break;
 }
 if(p?.error)fail('EXECUTION','Local Python native bridge unavailable');
 let obj;try{obj=JSON.parse(p.stdout)}catch{fail('EXECUTION','Invalid local bridge response')}
 if(p.status!==0){const c=obj?.error?.code;fail(['SCHEMA','INTEGRITY','EXECUTION','UNSUPPORTED'].includes(c)?c:'EXECUTION','Local native bridge rejected request')}
 const rows=obj?.rows,receipt=obj?.native_receipt,allowed=BACKENDS[backend];
 if(!obj||typeof obj!=='object'||Array.isArray(obj)||obj.node_id!==id||obj.count!==items.length||!Array.isArray(rows)||rows.length!==items.length||obj.extra_llm_calls!==0||typeof obj.duration_ms!=='number'||!Number.isFinite(obj.duration_ms)||obj.duration_ms<0||!receipt||typeof receipt!=='object'||Array.isArray(receipt)||!allowed.includes(obj.backend)||receipt.actual_backend!==obj.backend||receipt.requested_backend!==backend||receipt.batch_size!==items.length||typeof obj.result_sha256!=='string'||!/^[0-9a-f]{64}$/.test(obj.result_sha256))fail('INTEGRITY','Local bridge batch metadata verification failed');
 const agg=createHash('sha256');
 for(let i=0;i<rows.length;i++){
  const row=rows[i],res=row?.result,val=res?.value;
  if(!row||typeof row!=='object'||Array.isArray(row)||!res||typeof res!=='object'||Array.isArray(res)||res.type!=='object'||!shape(val,['label'])||typeof val.label!=='string'||typeof row.result_sha256!=='string'||!/^[0-9a-f]{64}$/.test(row.result_sha256))fail('INTEGRITY','Local bridge batch row schema verification failed');
  const canon=JSON.stringify({label:val.label});
  const rowSha=createHash('sha256').update(canon).digest('hex');
  if(row.result_sha256!==rowSha)fail('INTEGRITY','Local bridge batch row SHA-256 mismatch');
  agg.update(canon+'\n');
 }
 if(obj.result_sha256!==agg.digest('hex'))fail('INTEGRITY','Local bridge batch aggregate SHA-256 mismatch');
 return {...obj,duration_ms:Math.round((performance.now()-t)*1000)/1000,native_receipt:{...receipt,local_bridge:'python-cli',requested_backend:backend,child_duration_ms:obj.duration_ms}};
}
