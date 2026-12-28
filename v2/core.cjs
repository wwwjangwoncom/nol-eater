const {createHash}=require('node:crypto')
const enc=x=>Array.isArray(x)?'['+x.map(enc).join(',')+']':x!==null&&typeof x==='object'?'{'+Object.keys(x).sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b))).map(k=>JSON.stringify(k)+':'+enc(x[k])).join(',')+'}':JSON.stringify(x)
const sha=s=>createHash('sha256').update(s).digest('hex')
function check(b,e='INVALID'){if(!b)throw Error(e)}
function core(q){
 const op=q.op
 if(op==='init')return Object.keys(q.files).sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b))).map(path=>({id:'f'+sha(path).slice(0,16),path,op:'sha',value:q.files[path],deps:[]}))
 if(op==='lock')return sha(enc(q.manifest))
 if(op==='run'){const n=q.node;check(n.op==='sha');return {id:n.id,result:sha(n.value)}}
 if(op==='bench'){check(enc(q.before)===enc(q.after),'DIVERGED');return {same:true,count:q.after.length,digest:sha(enc(q.after))}}

 if(op==='mcp'){const h=sha(q.text);check(!('expected' in q)||h===q.expected,'HASH_MISMATCH');return {sha256:h}}

 if(op==='plan'){
  const deps=new Map(q.nodes.map(n=>[n.id,new Set(n.deps)])),layers=[]
  check(deps.size===q.nodes.length,'DUPLICATE')
  for(const ds of deps.values())for(const d of ds)check(deps.has(d),'ORPHAN')
  while(deps.size){
   const ready=[...deps.keys()].filter(k=>!deps.get(k).size).sort()
   check(ready.length,'CYCLE');layers.push(ready)
   for(const k of ready)deps.delete(k)
   for(const ds of deps.values())for(const d of ds)if(!deps.has(d))ds.delete(d)
  }
  return layers
 }
 if(op==='eval'){
  check(q.kind!=='fail','FAULT');check(['sha','join','check'].includes(q.kind))
  if(q.kind==='check')check(enc(q.inputs)===enc([q.value]),'FAULT')
  const s=q.value+q.inputs.join('')
  return q.kind==='sha'?sha(s):s
 }

 if(op==='trace_localize')return q.steps.find(r=>!r.ok||r.expected!==r.actual)?.id??null
 if(op==='cache_keys')return q.rows.map(r=>sha('v2.1:'+enc(r)))
 if(op==='prompt.codex_4lang_pack.v1'){
  const text='BASE '+q.base+'\nBRANCH '+q.branch+'\nPROTECT '+q.protected.join(',')+'\n'+q.contracts.join('\n')+'\nPython JS Rust C++ 4/4 SHA-256 or HOLD\nPrivate Drive + verify download + Notion '+q.db
  return {text,sha256:sha(text)}
 }
 if(op==='demo.visual_gate.v1'){
  for(const d of ['desktop','mobile'])for(const k of ['label_overlaps','clipping_count','console_errors','external_requests','missing_cta'])check(q.viewports[d][k]===0,'VISUAL_FAILURE')
  return 'PASS'
 }
 if(op==='community.engage_checklist.v1'){
  check(q.liked===true&&q.replied===true&&[true,'not_available'].includes(q.followed),'INCOMPLETE_ENGAGEMENT')
  return 'PASS'
 }
 if(op==='deploy.pages_safe.v1'){
  for(const p of q.changed_files)check(/^[A-Za-z0-9_./-]+$/.test(p)&&!p.split('/').some(v=>['','.','..','.git'].includes(v))&&q.allowed_paths.some(d=>d.endsWith('/')&&p.startsWith(d)),'PROTECTED_PATH_TOUCHED')
  check(q.changed_files.length&&q.visual_pass===true,'VISUAL_FAILURE')
  check(q.live_url.startsWith('https://')&&q.status===200&&q.expected_marker&&q.body.includes(q.expected_marker),'ROLLBACK_REQUIRED')
  return 'PASS'
 }

 if(op==='verify_pack'){
  const crypto=require('node:crypto'),msg=enc(q.manifest),h=sha(msg)
  check(h===q.sha256,'HASH_MISMATCH')
  try{
   const b=Buffer.from(q.public,'hex')
   check(b.length===65&&b[0]===4)
   const key=crypto.createPublicKey({key:{kty:'EC',crv:'P-256',x:b.subarray(1,33).toString('base64url'),y:b.subarray(33).toString('base64url')},format:'jwk'})
   check(crypto.verify('sha256',Buffer.from(msg),{key,dsaEncoding:'ieee-p1363'},Buffer.from(q.signature,'hex')))
  }catch{throw Error('BAD_SIGNATURE')}
  return h
 }
 if(op==='registry'){
  const m=new Map(Object.entries(q.entries))
  if(q.connect)m.set(q.name,q.digest);else m.delete(q.name)
  return Object.fromEntries(m)
 }

 if(op==='guard'){
  for(const p of q.paths)for(const t of p.split('/'))check(/^[A-Za-z0-9_-][A-Za-z0-9_.-]*$/.test(t)&&!t.endsWith('.')&&!/^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$/i.test(t),'PATH')
  check(['sha','join','check'].includes(q.kind),'DENIED')
  return 'PASS'
 }

 throw Error('INVALID')
}
function answer(line){
 try{return enc({ok:true,value:core(JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(line)))})}
 catch(e){return enc({ok:false,error:/^[A-Z_]+$/.test(e.message)?e.message:'INVALID'})}
}
let remainder=Buffer.alloc(0)
process.stdin.on('data',data=>{
 const buf=Buffer.concat([remainder,data])
 let i=0,j
 while((j=buf.indexOf(10,i))>=0){process.stdout.write(answer(buf.subarray(i,j))+'\n');i=j+1}
 remainder=buf.subarray(i)
})
process.stdin.on('end',()=>{if(remainder.length)process.stdout.write(answer(remainder)+'\n')})
