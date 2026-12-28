/** Digest-only local repeat detection for actually completed pinned compound plans. */
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {nolInspect,nolRun,errorObject} from './nol_core.mjs'

const digest=value=>crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex')
const HASH=/^[0-9a-f]{64}$/
const fail=(code,message)=>{throw Object.assign(Error(message),{code})}
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..')
export const DEFAULT_HISTORY=path.join(ROOT,'.nol-workflow')
const own=(x,k)=>Object.hasOwn(x,k)
const isObject=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)
function shape(obj,keys){return isObject(obj)&&Object.keys(obj).length===keys.length&&keys.every(k=>own(obj,k))}
function checkPlan(plan){
 if(!shape(plan,['steps','locale'])||!Array.isArray(plan.steps)||plan.steps.length<2||plan.steps.length>16||!['ko','en'].includes(plan.locale))fail('COMPOUND_SCHEMA','Expected 2–16 steps and locale ko/en')
 return plan.steps.map((step,i)=>{
  if(!isObject(step)||typeof step.node_id!=='string'||step.node_id.length>128||step.node_id==='notion.chat_room.v1')fail('COMPOUND_SCHEMA','Invalid or side-effect-sensitive node')
  if(shape(step,['node_id','input']))return {node_id:step.node_id,input:step.input,link:'literal'}
  if(i>0&&shape(step,['node_id','from_previous'])&&step.from_previous===true&&step.node_id.startsWith('demo.'))return {node_id:step.node_id,link:'previous_numeric'}
  fail('COMPOUND_SCHEMA','Each step requires literal input or a numeric previous result for demo nodes')
 })
}
function readHistory(dir){
 const file=path.join(dir,'history.json')
 let stat
 try{stat=fs.lstatSync(file)}catch(e){if(e.code==='ENOENT')return {};throw e}
 if(!stat.isFile()||stat.isSymbolicLink())fail('HISTORY_INTEGRITY','History must be a regular file')
 if(fs.statSync(file).size>1024*1024)fail('HISTORY_INTEGRITY','History exceeds bound')
 let data
 try{data=JSON.parse(fs.readFileSync(file,'utf8'))}catch{fail('HISTORY_INTEGRITY','History is not valid JSON')}
 if(!shape(data,['format','counts'])||data.format!=='nol-compound-history/1'||!isObject(data.counts)||Object.keys(data.counts).length>4096)fail('HISTORY_INTEGRITY','Invalid history schema')
 for(const [k,v] of Object.entries(data.counts))if(!HASH.test(k)||!Number.isSafeInteger(v)||v<1||v>1000000)fail('HISTORY_INTEGRITY','Invalid history count')
 return data.counts
}
function record(dir,signature){
 fs.mkdirSync(dir,{mode:0o700,recursive:true})
 if(!fs.lstatSync(dir).isDirectory()||fs.lstatSync(dir).isSymbolicLink())fail('HISTORY_INTEGRITY','History directory must not be a symlink')
 let lock
 const lockfile=path.join(dir,'write.lock')
 try{lock=fs.openSync(lockfile,'wx',0o600)}catch{fail('HISTORY_BUSY','History locked; retry after current operation')}
 const temporary=path.join(dir,'history.'+crypto.randomUUID()+'.tmp')
 try{
  const counts=readHistory(dir)
  if(!own(counts,signature)&&Object.keys(counts).length>=4096)fail('HISTORY_FULL','Local history capacity reached')
  counts[signature]=Math.min(1000000,(counts[signature]||0)+1)
  const fd=fs.openSync(temporary,'wx',0o600)
  try{fs.writeFileSync(fd,JSON.stringify({format:'nol-compound-history/1',counts}));fs.fsyncSync(fd)}finally{fs.closeSync(fd)}
  fs.renameSync(temporary,path.join(dir,'history.json'))
  return counts[signature]
 }finally{
  if(fs.existsSync(temporary))fs.unlinkSync(temporary)
  fs.closeSync(lock)
  fs.unlinkSync(lockfile)
 }
}
export async function runCompound(plan,{historyDir=DEFAULT_HISTORY}={}){
 const steps=checkPlan(plan)
 // Inspect every pinned node before running any step. Plans contain only deterministic local registry calls.
 const pins=[]
 for(const step of steps){
  const desc=await nolInspect(step.node_id)
  if(!HASH.test(desc.source_sha256??''))fail('INTEGRITY','Invalid verified node source hash')
  pins.push({node_id:step.node_id,source_sha256:desc.source_sha256,link:step.link})
 }
 const signature=digest({format:'nol-compound/1',steps:pins})
 const results=[]
 for(const [i,step] of steps.entries()){
  let input=step.input
  if(step.link==='previous_numeric'){
   const prior=results[i-1].result
   if(prior.type!=='number'||!Number.isFinite(prior.value))fail('COMPOUND_LINK','Previous result is not numeric')
   input={version:'1.0.0',value:prior.value}
  }
  const result=await nolRun(step.node_id,input)
  if(result.node_id!==step.node_id||!HASH.test(result.result_sha256??'')||result.extra_llm_calls!==0)fail('INTEGRITY','Unverified compound result')
  results.push(result)
 }
 // No input, output, raw plan, account metadata, or free text is persisted.
 const completed_runs=record(historyDir,signature)
 return {status:'COMPLETED',workflow_signature:signature,completed_runs,count_source:'local_success_ledger',node_suggestion:completed_runs>2?(plan.locale==='ko'?'놀이터에 추가할까요?':'Add this as a reusable NOL-EATER node?'):null,results,
 result_sha256:digest({signature,result_hashes:results.map(r=>r.result_sha256)}),extra_llm_calls:0,paid_calls_authorized:false}
}
export function compoundError(e){return errorObject(e)}
