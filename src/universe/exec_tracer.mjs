import fs from 'node:fs'
import path from 'node:path'
import {NOL,localHost,nolVM} from '../engine/runtime.mjs'

/**
 * Execution Trace Recorder (STEP 4 -> STEP 6 material)
 * - Toggleable (`enabled`), bounded file size (`maxBytes`), scrubs secrets/PII keys.
 * - Executes a star-node chain step-by-step and records:
 *   nodeId, address (version), call order (seq), input, output, elapsedMs.
 */

const SECRET_KEY_RX=/(password|passwd|secret|token|apikey|api_key|auth|credential|ssn|phone|email|card)/i

function scrubSensitive(val,depth=0){
 if(depth>12||val===null||val===undefined)return val
 if(typeof val==='string'){
  if(/^(sk-|AIza|nvapi-|AQ\.|ghp_|Bearer\s)/i.test(val.trim()))return '[REDACTED]'
  return val.length>500?val.slice(0,500)+'…':val
 }
 if(typeof val!=='object')return val
 if(Array.isArray(val))return val.slice(0,100).map(x=>scrubSensitive(x,depth+1))
 const out={}
 for(const [k,v] of Object.entries(val)){
  out[k]=SECRET_KEY_RX.test(k)?'[REDACTED]':scrubSensitive(v,depth+1)
 }
 return out
}

export class ExecutionTracer{
 constructor(logPath,{enabled=true,maxBytes=512*1024}={}){
  this.logPath=logPath
  this.enabled=enabled
  this.maxBytes=maxBytes
  fs.mkdirSync(path.dirname(logPath),{recursive:true})
 }

 setEnabled(flag){this.enabled=!!flag}

 _appendRecord(record){
  if(!this.enabled)return false
  const line=JSON.stringify(record)+'\n'
  if(fs.existsSync(this.logPath)){
   const size=fs.statSync(this.logPath).size
   if(size+Buffer.byteLength(line,'utf8')>this.maxBytes){
    // Rolling trim: keep newest half within maxBytes cap
    const lines=fs.readFileSync(this.logPath,'utf8').trim().split('\n')
    const kept=lines.slice(Math.floor(lines.length/2)).join('\n')+'\n'
    fs.writeFileSync(this.logPath,kept,'utf8')
   }
  }
  fs.appendFileSync(this.logPath,line,'utf8')
  return true
 }

 /**
  * Execute an ordered pipeline of star-nodes (or single entry node following live pipe edges)
  * and record exact call order, node ID, version address, input, output, elapsedMs.
  */
 async runTracedPipeline(universe,nodeIds,{appName='app',input=null}={}){
  const tAll=performance.now()
  const library=universe.buildLibraryMap()
  const steps=[]
  let curVal=input
  for(let seq=0;seq<nodeIds.length;seq++){
   const id=nodeIds[seq]
   const node=universe.nodes.get(id)
   if(!node)throw Error('실행할 노드를 찾을 수 없습니다: '+id)
   // Strip `then` wiring when stepping node-by-node so each node's exact input/output is captured
   const singleSrc=node.source.split('\n').filter(l=>!/^\s*then\s+/.test(l)).join('\n')
   const t0=performance.now()
   const out=(await NOL.execute({source:singleSrc,library,input:curVal},localHost(nolVM))).result
   const elapsedMs=Math.round((performance.now()-t0)*1000)/1000
   steps.push({
    seq:seq+1,
    nodeId:node.id,
    nodeName:node.name,
    address:node.address,
    versionNum:node.versionNum||1,
    input:scrubSensitive(curVal),
    output:scrubSensitive(out),
    elapsedMs
   })
   curVal=out
  }
  const trace={
   traceId:'tr_'+Date.now()+'_'+Math.floor(Math.random()*10000),
   appName,
   startedAt:new Date().toISOString(),
   totalMs:Math.round((performance.now()-tAll)*1000)/1000,
   steps
  }
  this._appendRecord(trace)
  return {result:curVal,trace}
 }

 readTraces(){
  if(!fs.existsSync(this.logPath))return []
  return fs.readFileSync(this.logPath,'utf8').trim().split('\n').filter(Boolean).map(l=>JSON.parse(l))
 }
}
