import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {fileURLToPath} from 'node:url'
import {portable,service,wire} from './runtime.mjs'
export async function nativeRun(job,host){
 const {data,...meta}=await portable(job)
 const bin=process.platform==='win32'?'./nol-native.exe':'./nol-native'
 const child=spawn(fileURLToPath(new URL(bin,import.meta.url)),[],{stdio:['pipe','pipe','inherit'],windowsHide:true})
 const timer=setTimeout(()=>child.kill(),11000)
 const send=b=>{const n=Buffer.alloc(4);n.writeUInt32LE(b.length);child.stdin.write(n);child.stdin.write(b)}
 child.stdin.on('error',()=>{})
 try{
  await new Promise((yes,no)=>child.once('spawn',yes).once('error',no))
  send(data)
  for await(const line of createInterface({input:child.stdout})){
   if(line.startsWith('@'))send(wire(await service(job,host,JSON.parse(line.slice(1)))))
   else{const out=JSON.parse(line);if(out.error)throw Error(out.error);return {...meta,...out}}
  }
  throw Error('native execution stopped')
 }finally{clearTimeout(timer);child.kill()}
}
