async function registry(r,bucket){
 const url=new URL(r.url),id=url.searchParams.get('id'),prefix='parts/1/'
 const reply=(obj,status=200)=>Response.json(obj,{status,headers:{'cache-control':'no-store'}})
 if(!bucket)return reply({error:'온라인 저장소 연결 필요'},503)
 if(id&&!/^@[a-f0-9]{64}$/.test(id))return reply({error:'주소 오류'},400)
 if(r.method==='GET'){
  if(id){
   const item=await bucket.get(prefix+id)
   return item?reply(await item.json()):reply({error:'부품 없음'},404)
  }
  const page=await bucket.list({prefix,limit:60,include:['customMetadata'],cursor:url.searchParams.get('cursor')||undefined})
  return reply({items:page.objects.map(o=>({id:o.key.slice(prefix.length),name:o.customMetadata?.title||'NOL'})),cursor:page.truncated?page.cursor:null})
 }
 if(r.method!=='POST'||r.headers.get('x-nol')!=='1'||r.headers.get('origin')!==url.origin)return reply({error:'등록 권한 없음'},403)
 if(Number(r.headers.get('content-length')??Infinity)>500000)return reply({error:'500KB 제한'},413)
 const p=await r.json()
 if(p.format!=='nol/0.1'||typeof p.source!=='string'||typeof p.name!=='string'||!p.name.trim()||p.name.length>80||!p.library||Object.keys(p.library).length>127)return reply({error:'형식 오류'},400)
 const addr=async s=>'@'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode('NOL/0.1\n'+s))),n=>n.toString(16).padStart(2,'0')).join('')
 for(const [key,s] of [[p.id,p.source],...Object.entries(p.library)])if(typeof s!=='string'||s.length>60000||key!==await addr(s))return reply({error:'주소 불일치'},400)
 const obj=await bucket.put(prefix+p.id,JSON.stringify({name:p.name,id:p.id,format:p.format,source:p.source,library:p.library}),{onlyIf:{etagDoesNotMatch:'*'},customMetadata:{title:encodeURIComponent(p.name)}})
 return reply({id:p.id,created:!!obj})
}
