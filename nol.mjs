#!/usr/bin/env node
import {runCompound} from './src/cli/compound_history.mjs'
import {nolList,nolAutomationList,nolInspect,nolRun,nolResolve,errorObject,parseStrictJson} from './src/cli/nol_core.mjs'
const isRoomInvocation=()=>{const args=process.argv.slice(2);if(args[0]!=='run')return false;if(args[1]==='notion.chat_room.v1')return true;if(args[1]==='auto'&&args.includes('--workflow')){try{return JSON.parse(args[args.indexOf('--workflow')+1])?.signature==='notion.chat_room.v1'}catch{}}return false};
try{
 const [command,id,flag,value,...extra]=process.argv.slice(2)
 let out
 if(command==='compound'&&id==='--plan'&&flag!==undefined&&!value&&!extra.length&&flag.length<=1000000)out=await runCompound(parseStrictJson(flag))
 else if(command==='list'&&!id)out=nolList()
 else if(command==='list'&&id==='--automation'&&!flag)out=await nolAutomationList()
 else if(command==='inspect'&&id&&!flag)out=await nolInspect(id)
 else if((command==='resolve'||command==='preflight')&&id==='--workflow'&&flag!==undefined&&!value&&!extra.length){
  let workflow;try{workflow=parseStrictJson(flag)}catch{throw Object.assign(Error('Workflow must be valid JSON'),{code:'JSON'})}
  out=await nolResolve(workflow)
 }else if(command==='run'&&id&&flag==='--input'&&value!==undefined&&(extra.length===0||(extra.length===2&&extra[0]==='--workflow'))){
  let input
  try{
   let raw=value;
   if(value==='-'){
    const chunks=[];let size=0;
    for await(const c of process.stdin){size+=c.length;if(size>2000000)throw Error('Input too large');chunks.push(c)}
    raw=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks));
   }
   if(Buffer.byteLength(raw,'utf8')>2000000)throw Error('Input too large');
   input=parseStrictJson(raw)
  }catch{throw Object.assign(Error('Input must be valid JSON'),{code:'JSON'})}
  let workflow
  if(extra.length){try{workflow=parseStrictJson(extra[1])}catch{throw Object.assign(Error('Workflow must be valid JSON'),{code:'JSON'})}}
  out=await nolRun(id,input,workflow)
 }else throw Object.assign(Error('Usage: nol list | nol inspect <node-id> | nol preflight --workflow <json> | nol run <node-id|auto> --input <json> [--workflow <json>]'),{code:'USAGE'})
 process.stdout.write(JSON.stringify(out)+'\n')
 if(out?.node_id==='notion.chat_room.v1'&&out?.result?.value?.quiet===true)process.exitCode=1
}catch(e){process.stdout.write(JSON.stringify(errorObject(e))+'\n');process.exitCode=isRoomInvocation()?2:1}
