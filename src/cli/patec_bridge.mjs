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

