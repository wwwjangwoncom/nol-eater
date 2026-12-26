import {Worker,isMainThread,parentPort} from 'node:worker_threads'
import {createVerifier} from './impact.mjs'
if(!isMainThread&&parentPort){
 const verify=createVerifier()
 parentPort.on('message',async data=>{
  try{parentPort.postMessage({ok:true,...await verify(data)})}
  catch(e){parentPort.postMessage({ok:false,error:String(e.message).slice(0,300)})}
 })
}
export function verificationSession(){
 let worker,idle,busy=false
 function close(){
  clearTimeout(idle)
  if(worker)worker.terminate()
  worker=null
 }
 async function request(data){
  if(busy)throw Object.assign(Error('Verification in progress'),{status:409})
  clearTimeout(idle)
  const w=worker??=new Worker(new URL(import.meta.url),{execArgv:[],resourceLimits:{maxOldGenerationSizeMb:256}})
  busy=true
  try{
   return await new Promise((resolve,reject)=>{
    const failed=err=>{cleanup();close();reject(err)}
    const exited=()=>failed(Error('Verification interrupted'))
    const done=result=>{cleanup();idle=setTimeout(close,90000);idle.unref();resolve(result)}
    const timer=setTimeout(()=>failed(Error('Verification timeout')),30000)
    function cleanup(){
     clearTimeout(timer)
     w.off('exit',exited);w.off('error',failed);w.off('message',done)
    }
    w.once('message',done);w.once('error',failed);w.once('exit',exited)
    try{w.postMessage(data)}catch(e){failed(e)}
   })
  }finally{busy=false}
 }
 return {request,close}
}
