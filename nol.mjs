#!/usr/bin/env node
import {nolList,nolInspect,nolRun,errorObject} from './src/cli/nol_core.mjs'
try{
 const [command,id,flag,value,...extra]=process.argv.slice(2)
 let out
 if(command==='list'&&!id)out=nolList()
 else if(command==='inspect'&&id&&!flag)out=nolInspect(id)
 else if(command==='run'&&id&&flag==='--input'&&value!==undefined&&!extra.length){
  let input
  try{input=JSON.parse(value)}catch{throw Object.assign(Error('Input must be valid JSON'),{code:'JSON'})}
  out=await nolRun(id,input)
 }else throw Object.assign(Error('Usage: nol list | nol inspect <node-id> | nol run <node-id> --input <json>'),{code:'USAGE'})
 process.stdout.write(JSON.stringify(out)+'\n')
}catch(e){process.stdout.write(JSON.stringify(errorObject(e))+'\n');process.exitCode=1}
