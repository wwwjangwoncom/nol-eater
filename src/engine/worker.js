// Requests are data only. Nested workers may not delegate or call bridges.
self.onmessage=async({data:job})=>{
 try{
  const host=localHost(nolVM);host.verified=job.known
  host.parallel=(sub,items)=>pool(items,input=>new Promise((yes,no)=>{
   const w=new Worker(self.location.href)
   w.onmessage=({data})=>{w.terminate();data.error?no(Error(data.error)):yes(data.ok.result)}
   w.onerror=()=>{w.terminate();no(Error('병렬 작업 실패'))}
   w.postMessage({...sub,input})
  }))
  host.bridge=(key,value)=>{
   if(key==='input.file'&&typeof job.file==='string')return job.file
   if(key==='js.trim'&&typeof value==='string')return value.trim()
   throw Error('로컬 CLI 연결 필요 · '+key)
  }
  const ok=job.rust?await wasmRun(job,host,Uint8Array.from(atob(nativeBytes),c=>c.charCodeAt(0))):await NOL.execute(job,host)
  self.postMessage({ok})
 }catch(e){self.postMessage({error:String(e.message||e).slice(0,500)})}
}
