import {nativeRun} from './native.mjs'
import {NOL,localHost,nolVM,pool} from './runtime.mjs'
import {Worker,isMainThread,parentPort,workerData} from 'node:worker_threads'
import {spawn} from 'node:child_process'
import fs from 'node:fs'
import {join,basename} from 'node:path'
import readline from 'node:readline'
const read=p=>fs.readFileSync(p,'utf8')
function child(command,data,protocol){
 if(!Array.isArray(command)||!command.length||command.some(x=>typeof x!=='string'))throw Error('command[] required')
 return new Promise((resolve,reject)=>{
  const worker=spawn(command[0],command.slice(1),{shell:false,stdio:['pipe','pipe','ignore']})
  const timeout=setTimeout(()=>finish(Error('bridge timeout')),8000)
  let done=false,buf='',size=0
  function finish(err,r){if(!done){done=true;clearTimeout(timeout);worker.kill();err?reject(err):resolve(r)}}
  worker.on('error',finish)
  worker.stdin.on('error',e=>finish(e))
  worker.stdout.setEncoding('utf8')
  worker.stdout.on('data',chunk=>{
   size+=chunk.length
   if(size>1000000)return finish(Error('bridge output too large'))
   buf+=chunk
   if(protocol){
    while(buf.includes('\n')){
     const i=buf.indexOf('\n'),line=buf.slice(0,i);buf=buf.slice(i+1)
     try{
      const msg=JSON.parse(line)
      if(msg.error)return finish(Error(msg.error.message))
      if(msg.id===1){
       send({method:'notifications/initialized'})
       send({id:2,method:'tools/call',params:{name:protocol,arguments:data}})
      }
      if(msg.id===2)return msg.result?.isError?finish(Error('tool error')):finish(null,msg.result)
     }catch(e){finish(e)}
    }
   }
  })
  const send=msg=>worker.stdin.write(JSON.stringify({jsonrpc:'2.0',...msg})+'\n')
  if(protocol)send({id:1,method:'initialize',params:{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'nol',version:'0.1'}}})
  else worker.stdin.end(JSON.stringify(data)+'\n')
  worker.on('close',code=>{
   if(done)return
   try{if(protocol||code)throw Error('bridge exited '+code);finish(null,JSON.parse(buf))}catch(e){finish(e)}
  })
 })
}
async function bridge(config,name,x){
 if(!Object.hasOwn(config,name))throw Error('Unregistered bridge '+name)
 const b=config[name]
 switch(b.kind){
  case 'cli':return child(b.command,x)
  case 'mcp':return child(b.command,x,b.tool)
  case 'text':{if(fs.statSync(b.path).size>300000)throw Error('file too large');return read(b.path)}
  case 'sql':{
   const {DatabaseSync}=await import('node:sqlite')
   const db=new DatabaseSync(b.path,{readOnly:true,allowExtension:false})
   try{return db.prepare(b.query).all(...x)}finally{db.close()}
  }
  case 'rest':{
   const url=new URL(b.url)
   if(url.protocol!=='https:'&&!(url.protocol==='http:'&&['127.0.0.1','[::1]'].includes(url.hostname)))throw Error('Only HTTPS or loopback')
   const r=await fetch(url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(x),redirect:'error',signal:AbortSignal.timeout(5000)})
   if(!r.ok)throw Error('HTTP '+r.status)
   let out='',decoder=new TextDecoder()
   for await(const block of r.body){out+=decoder.decode(block,{stream:true});if(out.length>300000)throw Error('response too large')}
   return JSON.parse(out+decoder.decode())
  }
  case 'js':return (await import(new URL(b.url,import.meta.url)))[b.fn](x)
  default:throw Error('Unsupported bridge')
 }
}
function isolated(job,config={},time=12000){
 return new Promise((resolve,reject)=>{
  const worker=new Worker(new URL(import.meta.url),{workerData:{job,config},resourceLimits:{maxOldGenerationSizeMb:96}})
  const timer=setTimeout(()=>{worker.terminate();reject(Error('time limit'))},time)
  worker.once('message',m=>{clearTimeout(timer);worker.terminate();m.error?reject(Error(m.error)):resolve(m.ok)})
  worker.once('error',e=>{clearTimeout(timer);reject(e)})
  worker.once('exit',code=>{clearTimeout(timer);if(code)reject(Error('worker exit '+code))})
 })
}
async function stdio(){
 const reader=readline.createInterface({input:process.stdin})
 for await(const line of reader){
  let m
  const reply=obj=>console.log(JSON.stringify({jsonrpc:'2.0',id:m?.id??null,...obj}))
  try{
   m=JSON.parse(line)
   if(m.id===undefined)continue
   if(m.method==='initialize')reply({result:{protocolVersion:'2025-06-18',capabilities:{tools:{}},serverInfo:{name:'nol',version:'0.1'}}})
   else if(m.method==='tools/list')reply({result:{tools:['nol_run','nol_test'].map(name=>({name,inputSchema:{type:'object',properties:{source:{type:'string'},input:{}},required:['source']}}))}})
   else if(m.method==='tools/call'&&['nol_run','nol_test'].includes(m.params.name)){
    const {source,input=null}=m.params.arguments
    const result=await isolated({source,input,mode:m.params.name==='nol_run'?'run':'test'})
    reply({result:{content:[{type:'text',text:JSON.stringify(result)}]}})
   }else if(m.method==='ping')reply({result:{}})
   else reply({error:{code:-32601,message:'Unknown method'}})
  }catch(e){reply({error:{code:-32603,message:e.message}})}
 }
}
if(!isMainThread){
 const {job,config}=workerData,host=localHost(nolVM)
 host.parallel=(sub,xs)=>pool(xs,async input=>(await isolated({...sub,input})).result)
 host.bridge=(name,x)=>bridge(config,name,x)
 try{parentPort.postMessage({ok:job.native?await nativeRun(job,host):await NOL.execute(job,host)})}
 catch(e){parentPort.postMessage({error:e.message})}
}else try{
 const [cmd,path,...args]=process.argv.slice(2)
 const flag=k=>args.find(x=>x.startsWith('--'+k+'='))?.slice(k.length+3)
 if(cmd==='mcp')await stdio()
 else if(['publish','pull'].includes(cmd)){
  const folder=flag('dir')
  if(!folder)throw Error('--dir=folder required')
  const pulling=cmd==='pull'
  if(pulling&&(!/^@[a-f0-9]{64}$/.test(path)||!flag('out')?.endsWith('.nolpkg')))throw Error('pull @address --out=part.nolpkg')
  const from=pulling?join(folder,path.slice(1)+'.nolpkg'):path
  if(fs.statSync(from).size>1500000)throw Error('package too large')
  const raw=read(from),pkg=from.endsWith('.nolpkg')?JSON.parse(raw):{source:raw,name:basename(from)}
  const {root,programs,caps}=await NOL.resolve(pkg.source,pkg.library)
  if((pulling&&root!==path)||(from.endsWith('.nolpkg')&&(pkg.id!==root||pkg.format!=='nol/0.1')))throw Error('package address mismatch')
  const library={}
  for(const [id,p] of programs){
   if(!p.tests.length)throw Error('Each part requires tests')
   if(id!==root)library[id]=p.source
  }
  const check=await isolated({source:pkg.source,library,mode:'test'})
  const out=pulling?flag('out'):join(folder,root.slice(1)+'.nolpkg')
  const data=JSON.stringify({format:'nol/0.1',id:root,name:String(pkg.name||root),source:pkg.source,library})
  if(Buffer.byteLength(data)>1500000)throw Error('package too large')
  fs.writeFileSync(out,data,{flag:'wx'})
  console.log(JSON.stringify({id:root,out,caps,checks:check.checks}))
 }
 else if(['run','test','inspect','rust','wasm'].includes(cmd)){
  const raw=read(path),pkg=path.endsWith('.nolpkg')?JSON.parse(raw):{source:raw}
  const {source,library={}}=pkg
  if(path.endsWith('.nolpkg')&&(pkg.format!=='nol/0.1'||pkg.id!==await NOL.address(source)))throw Error('package address mismatch')
  if(cmd==='rust'||cmd==='wasm'){
   const kernel=NOL.compile(source).fns.get(flag('fn'))?.kernel
   if(!kernel)throw Error('Use --fn=kernelName')
   process.stdout.write(cmd==='rust'?kernel.rust+'\n':kernel.bytes)
  }else{
   const file=flag('state'),cfg=flag('config')
   const state=file&&fs.existsSync(file)?JSON.parse(read(file)):{}
   const input=flag('input')?JSON.parse(read(flag('input'))):JSON.parse(flag('json')??'null')
   const out=await isolated({source,library,input,native:args.includes('--native')&&cmd!=='inspect',mode:cmd,event:flag('event'),state,grant:flag('allow')?.split(',')||[]},cfg?JSON.parse(read(cfg)):{})
   if(file&&cmd==='run'){
    const temp=file+'.'+process.pid+'.tmp'
    fs.writeFileSync(temp,JSON.stringify(out.state),{flag:'wx',mode:0o600});fs.renameSync(temp,file)
   }
   console.log(JSON.stringify(out,null,2))
  }
 }else throw Error('node cli.mjs run|test|inspect|rust|wasm program.nol [--json=...] or node cli.mjs mcp')
}catch(e){console.error(e.message);process.exitCode=1}
