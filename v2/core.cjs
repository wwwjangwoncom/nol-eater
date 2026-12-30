function exactIntegerToken(token){
 const [mant,exp='0']=token.toLowerCase().split('e');const [whole,frac='']=mant.replace(/^-/,'').split('.');
 let digits=(whole+frac).replace(/^0+/,'');if(!digits)return true;
 const shift=Number(exp)-frac.length;if(!Number.isSafeInteger(shift))return false;
 if(shift<0){const n=-shift;if(n>digits.length||!/^0*$/.test(digits.slice(digits.length-n)))return false;digits=digits.slice(0,digits.length-n)}
 else{if(digits.length+shift>16)return false;digits+='0'.repeat(shift)}
 return digits.length<16||(digits.length===16&&digits<='9007199254740991');
}
// After JSON.parse validates grammar, scan literal object keys before information is lost.
function uniqueJSON(raw,exact=false){
 const stack=[];let i=0;
 while(i<raw.length){const c=raw[i];
  if(c==='{'){stack.push(new Set());i++;continue}
  if(c==='}'){stack.pop();i++;continue}
  if(exact&&/[0-9-]/.test(c)){const start=i++;while(i<raw.length&&/[0-9.eE+-]/.test(raw[i]))i++;if(!exactIntegerToken(raw.slice(start,i)))throw Error('INVALID');continue}
  if(c!=='"'){i++;continue}
  const start=i++;while(i<raw.length){const c=raw[i++];if(c==='\\'){i++;continue}if(c==='"')break}
  let j=i;while(/[ \n\r\t]/.test(raw[j]||''))j++;
  if(raw[j]===':'){const k=JSON.parse(raw.slice(start,i));const keys=stack.at(-1);if(!keys||keys.has(k))throw Error('INVALID');keys.add(k)}
 }
}
function parseUnique(raw){const q=JSON.parse(raw);uniqueJSON(raw,q&&typeof q==='object'&&(q.op==='canonical.v1'||'canonical_version' in q));return q}

const {createHash}=require('node:crypto')
const enc=x=>Array.isArray(x)?'['+x.map(enc).join(',')+']':x!==null&&typeof x==='object'?'{'+Object.keys(x).sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b))).map(k=>JSON.stringify(k)+':'+enc(x[k])).join(',')+'}':JSON.stringify(x)
const sha=s=>createHash('sha256').update(s).digest('hex')
function check(b,e='INVALID'){if(!b)throw Error(e)}
function checkScalar(s){
 check(typeof s==='string')
 for(let i=0;i<s.length;i++){
  const c=s.charCodeAt(i)
  if(c>=0xD800&&c<=0xDBFF){check(i+1<s.length&&s.charCodeAt(i+1)>=0xDC00&&s.charCodeAt(i+1)<=0xDFFF);i++}
  else check(c<0xDC00||c>0xDFFF)
 }
}
function canonV1(x){
 if(x===null)return 'null'
 if(typeof x==='boolean')return x?'true':'false'
 if(typeof x==='number'){check(Number.isSafeInteger(x));return String(x===0?0:x)}
 if(typeof x==='string'){checkScalar(x);return JSON.stringify(x)}
 if(Array.isArray(x))return '['+x.map(canonV1).join(',')+']'
 if(typeof x==='object'){
  const keys=Object.keys(x)
  for(const k of keys)checkScalar(k)
  keys.sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b)))
  return '{'+keys.map(k=>JSON.stringify(k)+':'+canonV1(x[k])).join(',')+'}'
 }
 throw Error('INVALID')
}
function evalFrameV1(val,inputs){
 check(typeof val==='string'&&Array.isArray(inputs)&&inputs.every(x=>typeof x==='string'))
 checkScalar(val);for(const x of inputs)checkScalar(x)
 const h=createHash('sha256')
 h.update('NOL-EVAL-SHA-FRAME-V1:')
 const vb=Buffer.from(val,'utf8')
 h.update(String(vb.length)+':')
 h.update(vb)
 h.update(String(inputs.length)+':')
 for(const x of inputs){
  const xb=Buffer.from(x,'utf8')
  h.update(String(xb.length)+':')
  h.update(xb)
 }
 return h.digest('hex')
}
function core(q){
 const op=q.op
 if(op==='init')return Object.keys(q.files).sort((a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b))).map(path=>({id:'f'+sha(path).slice(0,16),path,op:'sha',value:q.files[path],deps:[]}))
 if(op==='canonical.v1'){check('value' in q);const c=canonV1(q.value);return {canonical:c,sha256:sha(c)}}
 if(op==='lock'){
  if('canonical_version' in q){check(q.canonical_version==='v1');return sha(canonV1(q.manifest))}
  return sha(enc(q.manifest))
 }
 if(op==='run'){const n=q.node;check(n.op==='sha');return {id:n.id,result:sha(n.value)}}
 if(op==='bench'){check(enc(q.before)===enc(q.after),'DIVERGED');return {same:true,count:q.after.length,digest:sha(enc(q.after))}}

 if(op==='mcp'){const h=sha(q.text);check(!('expected' in q)||h===q.expected,'HASH_MISMATCH');return {sha256:h}}

 if(op==='plan'){
  const deps=new Map(q.nodes.map(n=>[n.id,new Set(n.deps)])),layers=[]
  check(deps.size===q.nodes.length,'DUPLICATE')
  const adj=new Map(),indeg=new Map()
  for(const k of deps.keys())adj.set(k,[])
  for(const [k,ds] of deps){
   indeg.set(k,ds.size)
   for(const d of ds){check(deps.has(d),'ORPHAN');adj.get(d).push(k)}
  }
  const cmp=(a,b)=>Buffer.compare(Buffer.from(a),Buffer.from(b))
  let ready=[...indeg.keys()].filter(k=>indeg.get(k)===0).sort(cmp),visited=0
  while(ready.length){
   layers.push(ready);visited+=ready.length
   const next=[]
   for(const u of ready)for(const v of adj.get(u)){
    const deg=indeg.get(v)-1
    indeg.set(v,deg)
    if(deg===0)next.push(v)
   }
   ready=next.sort(cmp)
  }
  check(visited===deps.size,'CYCLE')
  return layers
 }
 if(op==='eval'){
  if('hash_version' in q){
   check(q.hash_version==='framed-v1')
   check(typeof q.value==='string'&&Array.isArray(q.inputs)&&q.inputs.every(x=>typeof x==='string'))
   check(q.kind!=='fail','FAULT');check(['sha','join','check'].includes(q.kind))
   if(q.kind==='check')check(enc(q.inputs)===enc([q.value]),'FAULT')
   if(q.kind==='sha')return evalFrameV1(q.value,q.inputs)
   return q.value+q.inputs.join('')
  }
  check(q.kind!=='fail','FAULT');check(['sha','join','check'].includes(q.kind))
  if(q.kind==='check')check(enc(q.inputs)===enc([q.value]),'FAULT')
  const s=q.value+q.inputs.join('')
  return q.kind==='sha'?sha(s):s
 }

 if(op==='trace_localize')return q.steps.find(r=>!r.ok||r.expected!==r.actual)?.id??null
 if(op==='cache_keys'){
  if('canonical_version' in q){check(q.canonical_version==='v1');return q.rows.map(r=>sha('v2.1:'+canonV1(r)))}
  return q.rows.map(r=>sha('v2.1:'+enc(r)))
 }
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
 try{return enc({ok:true,value:core(parseUnique(new TextDecoder('utf8',{fatal:true}).decode(line)))})}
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
