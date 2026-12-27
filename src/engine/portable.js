function wire(value){
 const chunks=[],enc=new TextEncoder()
 function add(v){
  if(v==null||typeof v==='boolean'){chunks.push([v==null?0:v?2:1]);return}
  if(typeof v==='number'){const a=new Uint8Array(9);a[0]=3;new DataView(a.buffer).setFloat64(1,v,true);chunks.push(a);return}
  const t=typeof v==='string'?4:Array.isArray(v)?5:6
  const a=t===4?enc.encode(v):t===5?v:Object.entries(v)
  const h=new Uint8Array(5);h[0]=t;new DataView(h.buffer).setUint32(1,a.length,true);chunks.push(h)
  if(t===4)chunks.push(a);else if(t===5)a.forEach(add);else for(const [k,x] of a){add(k);add(x)}
 }
 add(value)
 const size=chunks.reduce((n,c)=>n+c.length,0)
 if(size>16000000)throw Error('packet size')
 const data=new Uint8Array(size);let i=0
 for(const c of chunks){data.set(c,i);i+=c.length}return data
}
async function portable(job){
 const {root,programs}=await NOL.resolve(job.source,job.library)
 const mods={},tests=[]
 for(const [id,p] of programs){
  const skip=id!==root&&job.known?.includes(id)
  mods[id]={main:p.main,fn:Object.fromEntries([...p.fns].map(([k,v])=>[k,[v.args,v.code]])),on:Object.fromEntries(p.events),use:Object.fromEntries(p.imports),then:p.chain,test:skip?[]:p.tests.map(t=>t.code)}
  if(!skip)tests.push(...p.tests.map(t=>t.name))
 }
 return {tests,id:root,visited:Object.keys(mods),reused:job.known?.length||0,data:wire({mods,id:root,input:job.input,state:job.state,event:job.event,mode:job.mode})}
}
function service(job,host,[k,args]){
 if(k==='bridge'){
  if(job.mode==='test'||!job.grant?.includes(args[0]))throw Error('권한 없음')
  return host.bridge(...args)
 }
 if(k==='parse')return JSON.parse(args[0])
 if(k==='wait'){
  const n=args[0];if(!Number.isInteger(n)||n<0||n>3000)throw Error('wait')
  return new Promise(resolve=>setTimeout(()=>resolve(n),n))

 }
 if(k==='table'||k==='mail')return host[k](...args)
 throw Error('unknown host request')
}
async function wasmRun(job,host,bytes){
 const {data,...meta}=await portable(job),decoder=new TextDecoder()
 const replies=[];let waited=0
 for(;;){let cursor=0,pending=null
 const str=(ptr,len)=>decoder.decode(new Uint8Array(vm.memory.buffer,ptr,len))
 const vm=new WebAssembly.Instance(new WebAssembly.Module(bytes),{env:{request(p,n,d){
  const req=JSON.parse(str(p,n))
  if(cursor===replies.length){
   if(req[0]==='wait'&&((waited+=req[1][0])>3000||cursor>128))throw Error('wait limit')
   const next=service(job,host,req)
   if(next?.then){pending=next;throw Error('suspend')}
   replies.push(next)
  }
  const result=replies[cursor++]
  const b=wire(result);if(b.length>2000000)throw Error('host size')
  new Uint8Array(vm.memory.buffer,d,b.length).set(b);return b.length
 }}}).exports
 const p=vm.alloc(data.length);new Uint8Array(vm.memory.buffer,p,data.length).set(data)
 let r;try{r=vm.run(p,data.length)}catch(e){if(!pending)throw e;replies.push(await pending);continue}
 const out=JSON.parse(str(Number(r>>32n),Number(r&0xffffffffn)))
 if(out.error)throw Error(out.error)
 return {...meta,...out}
 }
}
