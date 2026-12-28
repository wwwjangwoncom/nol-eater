import fs from 'node:fs'
const policy=JSON.parse(fs.readFileSync(new URL('./policy.json',import.meta.url)))
export const ids=policy.nodes
const fail=error=>({ok:false,status:'HOLD',error})
const pass={ok:true,status:'PASS'}
const nonblank=v=>typeof v==='string' && v.trim().length>0

function parity(x){
  const hashes=[]
  for(const lang of ['python','js','rust','cpp']){
    const r=x.languages?.[lang]
    if(r?.exit_code!==0 || typeof r.output_sha256!=='string' || !r.output_sha256)
      return fail('MISSING_LANGUAGE_PARITY')
    hashes.push(r.output_sha256)
  }
  if(new Set(hashes).size!==1 || !/^[a-f0-9]{64}$/.test(hashes[0]))return fail('HASH_MISMATCH')
  return {...pass,verified:4,output_sha256:hashes[0]}
}

function offer(x){
  const flags=['repeated_action','manual_rule','new_gate','already_nol','small_talk','has_nol_offer_button']
  if(flags.some(k=>k in x && typeof x[k]!=='boolean'))return fail('INVALID_INPUT')
  return (x.repeated_action||x.manual_rule||x.new_gate) && !x.already_nol && !x.small_talk && !x.has_nol_offer_button
    ? fail('MISSING_NOL_OFFER') : pass
}

function rawUrls(body){
  const clean=body.replace(/\[([^\]\n]+)\]\(https?:\/\/[^()\s]+\)/gi,'$1')
  return (clean.match(/https?:\/\//gi)||[]).length
}

function weight(body){
  const text=body.replace(/https?:\/\/[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:\/[A-Za-z0-9_./~%?&=+#-]*)?/g,'x'.repeat(23))
  if(/https?:\/\/|www\.|[\u200d\ufe0e\ufe0f\u20e3\u{1f3fb}-\u{1f3ff}\u{1f1e6}-\u{1f1ff}]/u.test(text))return -1
  let sum=0
  for(const ch of text){
    const n=ch.codePointAt(0)
    sum+=n<=4351 || (n>=8192&&n<=8205) || (n>=8208&&n<=8223) || (n>=8242&&n<=8247)?1:2
  }
  return sum
}

function media(x,pack){
  const {channel,format:fmt,body='',alt,width,height,bytes}=x
  const [max_width,max_height,max_bytes,limit,formats]=policy.channels[channel]
  if(!['mp4','png','gif'].includes(fmt))return fail('UNSUPPORTED_FORMAT')
  const format=channel==='peerlist' && fmt==='mp4'?'png':fmt
  if(!formats.includes(format))return fail('UNSUPPORTED_FORMAT')
  const raw_url_count=rawUrls(body)
  if(channel==='hashnode' && raw_url_count)return fail('RAW_URL')
  const warn=channel==='youtube' && x.phone_verified!==true
  const out={...pass,channel,format,raw_url_count,action:fmt===format?'KEEP':'PNG_CARD',
    warnings:warn?['PHONE_UNVERIFIED_LINKS_NOT_CLICKABLE']:[],thumbnail:warn?'AUTO':'DEFAULT'}
  if(!pack)return out
  if(!nonblank(body)||!nonblank(alt))return fail('MISSING_TEXT')
  if(![width,height,bytes].every(v=>Number.isSafeInteger(v)&&v>0))return fail('INVALID_INPUT')
  const count=channel==='x'?weight(body):body.length
  if(count<0)return fail('WEIGHT_REVIEW')
  if(limit && count>limit)return fail('TEXT_LIMIT')
  if(format===fmt && bytes>max_bytes)return fail('SIZE_LIMIT')
  if(format===fmt && (width>max_width || height>max_height))out.action='RESIZE'
  return {...out,body,alt,count,limit,max_width,max_height,max_bytes,status:out.action==='KEEP'?'READY':'CONVERT'}
}

function publish(x){
  const {channel:c,body,title,owner,sha}=x
  if(typeof c!=='string')return fail('INVALID_INPUT')
  if(c==='x'||x.metered!==false)return fail('METERED_OR_UNKNOWN')
  if(!['github_discussions','github_profile_readme','hashnode'].includes(c))return fail('NO_API')
  if(!['api_available','authenticated','token_available','write_scope'].every(k=>x[k]===true))
    return fail('UNVERIFIED_ACCESS')
  if(c==='hashnode' && x.pro!==true)return fail('PRO_REQUIRED')
  if(typeof body!=='string'||typeof title!=='string')return fail('INVALID_INPUT')
  if(!nonblank(body)||!nonblank(title))return fail('MISSING_TEXT')
  let url,payload
  if(c==='github_profile_readme'){
    if(!nonblank(owner)||!nonblank(sha)||!/^[a-zA-Z0-9-]{1,39}$/.test(owner)||!/^[a-f0-9]{40}$/.test(sha))
      return fail('INVALID_INPUT')
    url='https://api.github.com/repos/'+owner+'/'+owner+'/contents/README.md'
    payload={message:title,content:Buffer.from(body).toString('base64'),sha}
  }else{
    const hash=c==='hashnode'
    if(hash && rawUrls(body))return fail('RAW_URL')
    const input=hash?{publicationId:x.publication_id,title,contentMarkdown:body}
      :{repositoryId:x.repository_id,categoryId:x.category_id,title,body}
    if(!Object.values(input).every(nonblank))return fail('INVALID_INPUT')
    url=hash?'https://gql.hashnode.com':'https://api.github.com/graphql'
    payload={query:hash?policy.hashnode:policy.github,variables:{input}}
  }
  return {ok:true,status:'READY',published:false,url,payload,method:c==='github_profile_readme'?'PUT':'POST'}
}

export function cli(args){
  let result
  try{
    const [cmd,id,flag,value]=args
    if(cmd==='list' && args.length===2)result={ok:true,nodes:ids}
    else if(cmd==='inspect' && args.length===2)result={ok:true,id}
    else{
      if(cmd!=='run'||args.length!==4||flag!=='--input')throw Error()
      const bytes=value==='-'?fs.readFileSync(0):Buffer.from(value)
      if(bytes.length>2000000)throw Error()
      const x=JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(bytes))
      if(!x||typeof x!=='object'||Array.isArray(x))throw Error()
      result=[parity,offer,x=>media(x,false),x=>media(x,true),publish][ids.indexOf(id)](x)
    }
  }catch{result=fail('INVALID_INPUT')}
  const sort=(_,v)=>v && typeof v==='object' && !Array.isArray(v)
    ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v
  process.stdout.write(JSON.stringify(result,sort)+'\n')
  process.exitCode=result.ok?0:2
}
