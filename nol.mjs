#!/usr/bin/env node
import {nolList,nolInspect,nolRun,nolResolve,errorObject} from './src/cli/nol_core.mjs'
try{
 const [command,id,flag,value,...extra]=process.argv.slice(2)
 let out
 if(command==='list'&&!id)out=nolList()
 else if(command==='inspect'&&id&&!flag)out=nolInspect(id)
 else if((command==='resolve'||command==='preflight')&&id==='--workflow'&&flag!==undefined&&!value&&!extra.length){
  let workflow;try{workflow=JSON.parse(flag)}catch{throw Object.assign(Error('Workflow must be valid JSON'),{code:'JSON'})}
  out=await nolResolve(workflow)
 }else if(command==='run'&&id&&flag==='--input'&&value!==undefined&&(extra.length===0||(extra.length===2&&extra[0]==='--workflow'))){
  let input
  try{input=JSON.parse(value)}catch{throw Object.assign(Error('Input must be valid JSON'),{code:'JSON'})}
  let workflow
  if(extra.length){try{workflow=JSON.parse(extra[1])}catch{throw Object.assign(Error('Workflow must be valid JSON'),{code:'JSON'})}}
  out=await nolRun(id,input,workflow)
 }else throw Object.assign(Error('Usage: nol list | nol inspect <node-id> | nol preflight --workflow <json> | nol run <node-id|auto> --input <json> [--workflow <json>]'),{code:'USAGE'})
 process.stdout.write(JSON.stringify(out)+'\n')
}catch(e){process.stdout.write(JSON.stringify(errorObject(e))+'\n');process.exitCode=1}
