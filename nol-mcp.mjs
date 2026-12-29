#!/usr/bin/env node
import readline from 'node:readline'
import {runCompound} from './src/cli/compound_history.mjs'
import {nolList,nolAutomationList,nolInspect,nolRun,nolResolve,errorObject,parseStrictJson} from './src/cli/nol_core.mjs'
const workflowSchema={type:'object',properties:{signature:{type:'string'},completed_runs:{type:'integer',minimum:0,maximum:1000000},locale:{type:'string'}},required:['signature','completed_runs'],additionalProperties:false}
const tools=[
 {name:'nol_list',description:'List pinned local nodes and contracts; automation=true lists native JS automation gates.',inputSchema:{type:'object',properties:{automation:{type:'boolean'}},additionalProperties:false}},
 {name:'nol_inspect',description:'Inspect a pinned local node.',inputSchema:{type:'object',properties:{node_id:{type:'string'}},required:['node_id'],additionalProperties:false}},
 {name:'nol_run',description:'Run a pinned local node, or resolve an explicit workflow with node_id=auto and optional preflight=true. No model calls.',inputSchema:{type:'object',properties:{node_id:{type:'string'},input:{type:'object'},workflow:workflowSchema,preflight:{type:'boolean'},compound:{type:'object',description:'Explicit local 2–16 step compound plan; successful structure digests are counted locally.'}},required:['node_id','input'],additionalProperties:false}},
 {name:'nol_run_batch',description:'Run a pinned PATEC native bridge node across a batch of 1–10000 items via single subprocess execution. No workflow or model calls.',inputSchema:{type:'object',properties:{node_id:{type:'string'},items:{type:'array',minItems:1,maxItems:10000,items:{type:'object'}},backend:{type:'string',enum:['python','rust','native-auto']}},required:['node_id','items'],additionalProperties:false}}
]
const send=x=>process.stdout.write(JSON.stringify(x)+'\n')
const rpcError=(id,code,message)=>({jsonrpc:'2.0',id,error:{code,message}})
async function handle(req){
 if(!req||req.jsonrpc!=='2.0'||typeof req.method!=='string')return rpcError(req?.id??null,-32600,'Invalid Request')
 const {id,method,params={}}=req
 if(id===undefined&&method==='notifications/initialized')return
 if(id===undefined)return
 if(method==='initialize'){
  if(!params||typeof params!=='object')return rpcError(id,-32602,'Invalid params')
  return {jsonrpc:'2.0',id,result:{protocolVersion:params.protocolVersion||'2025-03-26',capabilities:{tools:{}},serverInfo:{name:'nol-local',version:'0.1.0'}}}
 }
 if(method==='ping')return {jsonrpc:'2.0',id,result:{}}
 if(method==='tools/list')return {jsonrpc:'2.0',id,result:{tools}}
 if(method==='tools/call'){
  if(!params||typeof params!=='object'||typeof params.name!=='string')return rpcError(id,-32602,'Invalid params')
  const a=params.arguments||{}
  if(!a||typeof a!=='object'||Array.isArray(a))return rpcError(id,-32602,'Invalid params')
  let result
  try{
   if(params.name==='nol_list'&&Object.keys(a).every(k=>k==='automation')&&(!Object.hasOwn(a,'automation')||typeof a.automation==='boolean'))result=a.automation?await nolAutomationList():nolList()
   else if(params.name==='nol_inspect'&&typeof a.node_id==='string'&&Object.keys(a).length===1)result=await nolInspect(a.node_id)
   else if(params.name==='nol_run'&&a.node_id==='compound'&&Object.keys(a).length===3&&Object.hasOwn(a,'input')&&a.input&&typeof a.input==='object'&&!Array.isArray(a.input)&&Object.keys(a.input).length===0&&Object.hasOwn(a,'compound')&&JSON.stringify(a.compound).length<=1000000)result=await runCompound(a.compound)
   else if(params.name==='nol_run'&&typeof a.node_id==='string'&&Object.hasOwn(a,'input')&&Object.keys(a).every(k=>['node_id','input','workflow','preflight'].includes(k))&&(!Object.hasOwn(a,'preflight')||typeof a.preflight==='boolean')&&(!a.preflight||Object.hasOwn(a,'workflow'))){
     result=a.preflight?await nolResolve(a.workflow,a.node_id):await nolRun(a.node_id,a.input,a.workflow)
   }
   else if(params.name==='nol_run_batch'&&typeof a.node_id==='string'&&Array.isArray(a.items)&&Object.keys(a).every(k=>['node_id','items','backend'].includes(k))&&(!Object.hasOwn(a,'backend')||['python','rust','native-auto'].includes(a.backend))){
     const {nolRunBatch}=await import('./src/cli/nol_core.mjs')
     result=await nolRunBatch(a.node_id,a.items,a.backend)
   }
   else if(!tools.some(t=>t.name===params.name))return rpcError(id,-32602,'Unknown tool')
   else return rpcError(id,-32602,'Invalid tool arguments')
   return {jsonrpc:'2.0',id,result:{content:[{type:'text',text:JSON.stringify(result)}],structuredContent:result,isError:false}}
  }catch(e){return {jsonrpc:'2.0',id,result:{content:[{type:'text',text:JSON.stringify(errorObject(e))}],structuredContent:errorObject(e),isError:true}}}
 }
 return rpcError(id,-32601,'Method not found')
}
const lines=readline.createInterface({input:process.stdin,crlfDelay:Infinity})
for await(const line of lines){
 let req
 try{req=parseStrictJson(line)}catch{send(rpcError(null,-32700,'Parse error'));continue}
 try{const result=await handle(req);if(result)send(result)}
 catch(e){send(rpcError(req?.id??null,-32603,'Internal error'))}
}
