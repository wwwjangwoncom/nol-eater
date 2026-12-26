import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import vm from 'node:vm'
import {NOL} from '../engine/runtime.mjs'
import {buildProofCarryingForeignJsNode} from './foreign_js_sandbox.mjs'

/**
 * Internet Bridge Node & Open-Source Branch Harvester
 * - "인터넷 연결" 자체가 우주 안의 권한 제어 별 노드(`bridge("net.fetch", input)`)로 존재한다.
 * - 인터넷의 오픈소스(.js/.mjs/.nol/.nolpkg)를 다운로드해 1노드 1역할 별 덩어리(클러스터)로 분해한다.
 * - 전체 소스 중 쓸모있는 함수 별 1개만 떼어내(탈착) 내 앱 파이프라인에 바로 부착(설치)할 수 있다.
 */

export const STANDARD_ATOMIC_STARS=[
 {
  name:'인터넷 연결',
  kind:'bridge',
  tags:['system-bridge','internet','atomic'],
  description:'외부 인터넷(HTTPS)에서 오픈소스·JSON·텍스트를 가져오는 권한 제어 브리지 별',
  source:'// 권한: net.fetch\nreturn bridge("net.fetch", input)'
 },
 {
  name:'음수 행 필터',
  kind:'part',
  tags:['atomic','filter'],
  role:'행 배열을 price와 qty가 음수가 아닌 행만 남긴 배열로 바꾼다',
  description:'price < 0 또는 qty < 0인 잘못된 행을 제외하고 유효한 행만 통과',
  source:'let out = []\nfor r in input {\n  if r.price >= 0 && r.qty >= 0 { out = push(out, r) }\n}\nreturn out'
 },
 {
  name:'중복 ID 필터',
  kind:'part',
  tags:['atomic','filter','dedup'],
  role:'행 배열을 id가 처음 나온 행만 남긴 배열로 바꾼다',
  description:'배열에서 이미 등장한 id를 건너뛰고 첫 번째 항목만 유지',
  source:'let seen = {}\nlet out = []\nfor r in input {\n  let k = text(r.id)\n  if !has(seen, k) {\n    seen = set(seen, k, true)\n    out = push(out, r)\n  }\n}\nreturn out'
 },
 {
  name:'소수점 2자리 반올림',
  kind:'part',
  tags:['atomic','math'],
  role:'숫자를 소수점 둘째 자리까지 반올림한 숫자로 바꾼다',
  description:'숫자를 소수점 둘째 자리로 반올림',
  source:'return round(input * 100) / 100'
 },
 {
  name:'배열 통계',
  kind:'part',
  tags:['atomic','stats'],
  // honest role: five results at once -> the checker answers "사람 확인 필요"; GEOMETRY-02 step 3 splits it.
  role:'숫자 배열을 개수·합계·평균·최솟값·최댓값 객체로 바꾼다',
  description:'숫자 배열의 개수·합계·평균·최솟값·최댓값 계산',
  source:'let n = len(input)\nif n == 0 { return {count: 0, sum: 0, avg: 0, min: 0, max: 0} }\nlet s = 0\nlet lo = input[0]\nlet hi = input[0]\nfor x in input {\n  s = s + x\n  if x < lo { lo = x }\n  if x > hi { hi = x }\n}\nreturn {count: n, sum: s, avg: round((s / n) * 100) / 100, min: lo, max: hi}'
 },
 {
  name:'할인 적용',
  kind:'part',
  tags:['atomic','discount'],
  role:'숫자 또는 통화별 금액 객체를 10% 할인한 값으로 바꾼다',
  description:'숫자 또는 {KRW, USD} 객체에 10% 할인 적용 (수정 시 라이브 전파)',
  source:'let rate = 0.9\nif type(input) == "number" { return round(input * rate * 100) / 100 }\nreturn {KRW: round(input.KRW * rate * 100) / 100, USD: round(input.USD * rate * 100) / 100}'
 }
]

export function normalizeOpenSourceUrl(rawUrl){
 let u=String(rawUrl||'').trim()
 if(!u)throw Error('가져올 URL을 입력하세요.')
 // Auto-convert GitHub blob links to raw.githubusercontent.com
 const gh=u.match(/^https:\/\/github\.com\/([^/]+)\/([^/]+)\/blob\/(.+)$/i)
 if(gh)u=`https://raw.githubusercontent.com/${gh[1]}/${gh[2]}/${gh[3]}`
 const parsed=new URL(u)
 return parsed
}

export function assertSafeFetchUrl(parsed,{allowLocalhost=false}={}){
 const host=parsed.hostname.toLowerCase()
 const isLocal=host==='127.0.0.1'||host==='localhost'||host==='::1'
 if(parsed.protocol!=='https:'&&!(allowLocalhost&&parsed.protocol==='http:'&&isLocal)){
  throw Object.assign(Error(`보안 정책상 HTTPS URL만 허용됩니다 (${parsed.protocol})`),{status:403})
 }
 if(!allowLocalhost&&isLocal){
  throw Object.assign(Error('로컬 주소 접근은 차단되어 있습니다.'),{status:403})
 }
 // WHATWG URL normalizes IPv4-mapped IPv6 (`[::ffff:169.254.169.254]`) to hex (`[::ffff:a9fe:a9fe]`)!
 // Decode IPv4-mapped IPv6 back to dotted IPv4 so private/metadata ranges CANNOT be bypassed via IPv6 hex encoding.
 let effectiveHost=host.replace(/^\[|\]$/g,'')
 const v6Mapped=effectiveHost.match(/^::ffff:([0-9a-f]{1,4}):([0-9a-f]{1,4})$/i)
 if(v6Mapped){
  const hi=parseInt(v6Mapped[1],16),lo=parseInt(v6Mapped[2],16)
  effectiveHost=`${(hi>>8)&255}.${hi&255}.${(lo>>8)&255}.${lo&255}`
 }
 if(/^(169\.254\.|10\.|192\.168\.|0\.0\.0\.0|172\.(1[6-9]|2\d|3[01])\.)/.test(effectiveHost)||
    (!allowLocalhost&&/^127\./.test(effectiveHost))||
    /^(::ffff:|fe80:|fc[0-9a-f]{2}:|fd[0-9a-f]{2}:)/i.test(effectiveHost)){
  throw Object.assign(Error(`사설망/메타데이터 주소(${host}) 접근이 차단되었습니다.`),{status:403})
 }
}

export async function fetchOpenSource(rawUrl,{allowLocalhost=false,timeoutMs=15000,maxBytes=512*1024,maxRedirects=3}={}){
 let currentUrl=normalizeOpenSourceUrl(rawUrl)
 let res=null
 for(let hop=0;hop<=maxRedirects;hop++){
  assertSafeFetchUrl(currentUrl,{allowLocalhost})
  // OWASP SSRF Defense: `redirect: 'manual'` so EVERY 3xx redirect hop is re-validated against private/loopback/metadata IPs!
  res=await fetch(currentUrl.toString(),{
   method:'GET',
   redirect:'manual',
   headers:{'User-Agent':'NOL-EATER-Harvester/0.2'},
   signal:AbortSignal.timeout(timeoutMs)
  })
  if(res.status>=300&&res.status<400){
   const loc=res.headers.get('location')
   if(!loc)throw Object.assign(Error(`리다이렉트 위치 없음 (HTTP ${res.status})`),{status:res.status})
   if(hop===maxRedirects)throw Object.assign(Error(`리다이렉트 횟수 제한(${maxRedirects}회) 초과`),{status:400})
   currentUrl=new URL(loc,currentUrl)
   continue
  }
  break
 }
 if(!res.ok)throw Object.assign(Error(`인터넷 다운로드 실패 (HTTP ${res.status}): ${currentUrl.toString()}`),{status:res.status})
 const cl=Number(res.headers.get('content-length')||0)
 if(cl>maxBytes)throw Object.assign(Error(`다운로드 크기 제한(${Math.round(maxBytes/1024)}KB) 초과`),{status:413})
 // Stream body with hard byte cap BEFORE buffering full response (prevents memory exhaustion DoS)
 let text=''
 if(res.body&&typeof res.body.getReader==='function'){
  const reader=res.body.getReader()
  const chunks=[]
  let total=0
  while(true){
   const {done,value}=await reader.read()
   if(done)break
   total+=value.byteLength
   if(total>maxBytes){
    try{await reader.cancel()}catch{}
    throw Object.assign(Error(`다운로드 크기 제한(${Math.round(maxBytes/1024)}KB) 초과`),{status:413})
   }
   chunks.push(Buffer.from(value))
  }
  text=Buffer.concat(chunks).toString('utf8')
 }else{
  text=await res.text()
  if(Buffer.byteLength(text,'utf8')>maxBytes)throw Object.assign(Error(`다운로드 크기 제한(${Math.round(maxBytes/1024)}KB) 초과`),{status:413})
 }
 const sha256=crypto.createHash('sha256').update(text,'utf8').digest('hex')
 const licenseMatch=text.match(/\b(MIT|Apache-2\.0|BSD-3-Clause|BSD-2-Clause|ISC|MPL-2\.0|GPL-3\.0)\b/i)
 return {
  url:currentUrl.toString(),
  filename:currentUrl.pathname.split('/').filter(Boolean).pop()||'opensource.js',
  contentType:res.headers.get('content-type')||'text/plain',
  text,
  bytes:Buffer.byteLength(text,'utf8'),
  sha256,
  license:licenseMatch?licenseMatch[1]:'unknown'
 }
}

function extractBalancedBlock(src,openBraceIdx){
 let depth=0,inStr=null,esc=false
 for(let i=openBraceIdx;i<src.length;i++){
  const ch=src[i]
  if(inStr){
   if(esc){esc=false;continue}
   if(ch==='\\'){esc=true;continue}
   if(ch===inStr)inStr=null
   continue
  }
  if(ch==='"'||ch==="'"||ch==='`'){inStr=ch;continue}
  if(ch==='/'&&src[i+1]==='/'){while(i<src.length&&src[i]!=='\n')i++;continue}
  if(ch==='/'&&src[i+1]==='*'){i+=2;while(i<src.length&&!(src[i]==='*'&&src[i+1]==='/'))i++;i++;continue}
  if(ch==='{')depth++
  else if(ch==='}'){
   depth--
   if(depth===0)return {body:src.slice(openBraceIdx,i+1),endIdx:i+1}
  }
 }
 return null
}

const PURE_NOL_STDLIB={
 __slice:`fn __slice(v, s, e) {
  let isStr = type(v) == "string"
  let arr = isStr ? split(v, "") : v
  let n = len(arr)
  let a = s < 0 ? max(0, n + s) : min(n, s)
  let b = e == null ? n : (e < 0 ? max(0, n + e) : min(n, e))
  let out = []
  let i = a
  while i < b { out = push(out, arr[i]); i = i + 1 }
  return isStr ? join(out, "") : out
}`,
 __indexOf:`fn __indexOf(v, target) {
  if type(v) == "array" {
    let i = 0
    while i < len(v) {
      if v[i] == target { return i }
      i = i + 1
    }
    return -1
  }
  let a = split(v, "")
  let b = split(target, "")
  if len(b) == 0 { return 0 }
  let i = 0
  while i <= len(a) - len(b) {
    let ok = true
    let j = 0
    while j < len(b) {
      if a[i + j] != b[j] { ok = false; break }
      j = j + 1
    }
    if ok { return i }
    i = i + 1
  }
  return -1
}`,
 __trim:`fn __trim(s) {
  let chars = split(s, "")
  let a = 0
  let b = len(chars)
  while a < b && (chars[a] == " " || chars[a] == "\\t" || chars[a] == "\\n" || chars[a] == "\\r") { a = a + 1 }
  while b > a && (chars[b - 1] == " " || chars[b - 1] == "\\t" || chars[b - 1] == "\\n" || chars[b - 1] == "\\r") { b = b - 1 }
  let out = []
  let i = a
  while i < b { out = push(out, chars[i]); i = i + 1 }
  return join(out, "")
}`,
 __charAt:`fn __charAt(s, i) {
  let chars = split(s, "")
  if i < 0 || i >= len(chars) { return "" }
  return chars[i]
}`,
 __startsWith:`fn __startsWith(s, p) {
  let a = split(s, "")
  let b = split(p, "")
  if len(b) > len(a) { return false }
  let i = 0
  while i < len(b) { if a[i] != b[i] { return false }; i = i + 1 }
  return true
}`,
 __endsWith:`fn __endsWith(s, p) {
  let a = split(s, "")
  let b = split(p, "")
  if len(b) > len(a) { return false }
  let off = len(a) - len(b)
  let i = 0
  while i < len(b) { if a[off + i] != b[i] { return false }; i = i + 1 }
  return true
}`
}

function collectUsedStdlib(code){
 const used=[]
 for(const [name,def] of Object.entries(PURE_NOL_STDLIB)){
  if(new RegExp(`\\b${name}\\s*\\(`).test(code))used.push(def)
 }
 return used
}

/**
 * Conservative, semantically faithful JS -> NOL pure subset translator.
 * - Runs BEFORE compatibility check so any untranslated JS-only feature is still cleanly rejected.
 * - Preserves exact JS semantics for JSON-representable values (0 silent wrong answers!).
 */
export function transpilePureJsToNol(body){
 let s=String(body||'')
 // Strip block comments so comment text doesn't confuse regexes
 s=s.replace(/\/\*[\s\S]*?\*\//g,'')
 // Pure string/array method lowering (injected helpers only when referenced)
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.trim\s*\(\s*\)/g,'__trim($1)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.charAt\s*\(([^()]+)\)/g,'__charAt($1, $2)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.startsWith\s*\(([^()]+)\)/g,'__startsWith($1, $2)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.endsWith\s*\(([^()]+)\)/g,'__endsWith($1, $2)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.indexOf\s*\(([^(),]+)\)/g,'__indexOf($1, $2)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.slice\s*\(([^(),]+),\s*([^()]+)\)/g,'__slice($1, $2, $3)')
 s=s.replace(/\b([a-zA-Z_][\w$]*)\.slice\s*\(([^(),]+)\)/g,'__slice($1, $2, null)')
 // throw new (Type|Range|Syntax)?Error(expr) -> throw expr
 s=s.replace(/\bthrow\s+new\s+(?:Type|Range|Syntax)?Error\s*\(([^)]*)\)/g,(_,msg)=>`throw (${msg.trim()||'""'})`)
 // typeof <ident> ===/==/!==/!= 'number'|'string'|'boolean'|'object'
 s=s.replace(/\btypeof\s+([a-zA-Z_][\w$.]*)\s*(===|==|!==|!=)\s*['"]number['"]/g,(_,v,op)=>`(type(${v}) ${op.startsWith('!')?'!=':'=='} "number")`)
 s=s.replace(/\btypeof\s+([a-zA-Z_][\w$.]*)\s*(===|==|!==|!=)\s*['"]string['"]/g,(_,v,op)=>`(type(${v}) ${op.startsWith('!')?'!=':'=='} "string")`)
 s=s.replace(/\btypeof\s+([a-zA-Z_][\w$.]*)\s*(===|==|!==|!=)\s*['"]boolean['"]/g,(_,v,op)=>`(type(${v}) ${op.startsWith('!')?'!=':'=='} "boolean")`)
 // In JS, typeof null === 'object' and typeof [] === 'object'
 s=s.replace(/\btypeof\s+([a-zA-Z_][\w$.]*)\s*(===|==)\s*['"]object['"]/g,(_,v)=>`(type(${v}) == "object" || type(${v}) == "array" || ${v} == null)`)
 s=s.replace(/\btypeof\s+([a-zA-Z_][\w$.]*)\s*(!==|!=)\s*['"]object['"]/g,(_,v)=>`(type(${v}) != "object" && type(${v}) != "array" && ${v} != null)`)
 // Array.isArray(x) -> (type(x) == "array")
 s=s.replace(/\bArray\.isArray\s*\(([^()]+)\)/g,'(type($1) == "array")')
 // Number.isFinite(x) -> (type(x) == "number")
 s=s.replace(/\bNumber\.isFinite\s*\(([^()]+)\)/g,'(type($1) == "number")')
 // Number.isInteger(x) -> (type(x) == "number" && floor(x) == x)
 s=s.replace(/\bNumber\.isInteger\s*\(([^()]+)\)/g,'(type($1) == "number" && floor($1) == $1)')
 // Math.ceil(x) -> (floor(x) == x ? x : floor(x) + 1)
 s=s.replace(/\bMath\.ceil\s*\(([^()]+)\)/g,'(floor($1) == ($1) ? ($1) : floor($1) + 1)')
 // Math.trunc(x) -> ((x) < 0 ? (floor(x) == (x) ? (x) : floor(x) + 1) : floor(x))
 s=s.replace(/\bMath\.trunc\s*\(([^()]+)\)/g,'(($1) < 0 ? (floor($1) == ($1) ? ($1) : floor($1) + 1) : floor($1))')
 // Simple multi-var declarations: `var a = 1, b = 2;` or `var a, b;`
 s=s.replace(/(^|\n)([ \t]*)(?:var|let|const)\s+([a-zA-Z_]\w*(?:\s*=\s*[^,;\n()]+)?(?:\s*,\s*[a-zA-Z_]\w*(?:\s*=\s*[^,;\n()]+)?)+)\s*;?/g,(full,nl,ind,decls)=>{
  const items=decls.split(',').map(d=>{
   const t=d.trim()
   return t.includes('=')?`${ind}let ${t}`:`${ind}let ${t} = null`
  })
  return nl+items.join('\n')
 })
 // Single uninitialized var: `var x;` -> `let x = null`
 s=s.replace(/(^|\n)([ \t]*)(?:var|let)\s+([a-zA-Z_]\w*)\s*;/g,'$1$2let $3 = null')
 // JS object key auto-coercion: if `obj` is initialized as `{}` and written via `obj[k] = v`, coerce key with `text(k)`
 const objVars=[...s.matchAll(/\b(?:var|let|const)\s+([a-zA-Z_]\w*)\s*=\s*\{\s*\}/g)].map(m=>m[1])
 for(const ov of objVars){
  const rx=new RegExp(`\\b${ov}\\s*\\[([^\\[\\]]*(?:\\[[^\\[\\]]*\\][^\\[\\]]*)*)\\]\\s*=\\s*([^;\\n}]+)`,'g')
  s=s.replace(rx,(_,k,v)=>`${ov} = set(${ov}, text(${k.trim()}), ${v.trim()})`)
 }
 return s
}

function checkPureNolCompatibility(body){
 const noComments=body.replace(/\/\/[^\n]*/g,'').replace(/\/\*[\s\S]*?\*\//g,'')
 if(!/\breturn\s+[^;\s}]/.test(noComments)){
  return '반환문(return 값)이 없는 함수(undefined 반환/빈 생성자)는 JSON 기반 NOL 독립 부품으로 변환할 수 없습니다.'
 }
 if(/\bthis\b/.test(noComments)){
  return 'JS 객체 컨텍스트(this)에 의존하는 메서드는 독립 순수 부품으로 분리할 수 없습니다.'
 }
 if(/\bundefined\b/.test(noComments)){
  return 'JS 전용 undefined 값을 사용하는 함수는 JSON 기반 NOL과 의미가 달라 변환할 수 없습니다.'
 }
 if(/\bNaN\b|\bInfinity\b/.test(noComments)){
  return 'JS 비유한 숫자(NaN/Infinity)를 사용하는 함수는 유한 숫자 전용 NOL과 의미가 달라 변환할 수 없습니다.'
 }
 if(/\b(typeof|instanceof|arguments|new\s+[A-Z]|Symbol|WeakMap|Proxy|Reflect|RegExp|prototype)\b/.test(noComments)){
  return 'JS 런타임 전용 연산자/객체(typeof/instanceof/new/arguments 등)를 사용해 독립 NOL 부품으로 변환할 수 없습니다.'
 }
 return null
}

function wrapFunctionAsStarNode(fnName,params,body,helperFns=[]){
 const cleanParams=[]
 const defaultStmts=[]
 for(const raw of params){
  const eq=raw.indexOf('=')
  if(eq>0){
   const pName=raw.slice(0,eq).trim()
   const pDef=raw.slice(eq+1).trim()
   cleanParams.push(pName)
   defaultStmts.push(`if (${pName} == null) { ${pName} = ${pDef} }`)
  }else{
   const pName=raw.trim()
   if(pName)cleanParams.push(pName)
  }
 }
 let finalBody=body
 if(defaultStmts.length&&finalBody.trim().startsWith('{')){
  const idx=finalBody.indexOf('{')
  finalBody=finalBody.slice(0,idx+1)+'\n'+defaultStmts.join('\n')+'\n'+finalBody.slice(idx+1)
 }
 const callExpr=cleanParams.length===0
  ?`${fnName}()`
  :cleanParams.length===1
   ?`${fnName}(input)`
   :`${fnName}(${cleanParams.map((p,idx)=>`type(input) == "object" ? input.${p} : input[${idx}]`).join(', ')})`
 const allCode=[...helperFns,finalBody].join('\n')
 const stdlibPrefix=collectUsedStdlib(allCode)
 const helpersPrefix=[...stdlibPrefix,...helperFns].length?[...stdlibPrefix,...helperFns].join('\n')+'\n':''
 return `${helpersPrefix}fn ${fnName}(${cleanParams.join(', ')}) ${finalBody}\nreturn ${callExpr}`
}

function parseTopLevelFunctions(text){
 const map=new Map()
 const fnRx=/(?:^|\n)\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|fn)\s+([a-zA-Z_][\w$]*)\s*\(([^)]*)\)\s*\{/g
 let m
 while((m=fnRx.exec(text))!==null){
  const fnName=m[1]
  if(map.has(fnName))continue
  const openIdx=m.index+m[0].lastIndexOf('{')
  const blk=extractBalancedBlock(text,openIdx)
  if(!blk)continue
  const params=m[2].split(',').map(s=>s.trim()).filter(Boolean)
  const rawFn=text.slice(m.index,blk.endIdx).trim().replace(/^\s*export\s+(?:default\s+)?/,'')
  map.set(fnName,{name:fnName,params,body:blk.body,rawFn})
 }
 // Support safe function aliases & feature-detected wrappers (e.g. `var getTag = baseGetTag;`, `var isArguments = baseIsArguments(...) ? baseIsArguments : ...`)
 const aliasRx=/(?:^|\n)\s*(?:var|const|let)\s+(getTag)\s*=\s*([a-zA-Z_$][\w$]*)\s*;/g
 while((m=aliasRx.exec(text))!==null){
  if(!map.has(m[1])){
   const fnName=m[1],target=m[2]
   const body=`{ return ${target}(value); }`
   map.set(fnName,{name:fnName,params:['value'],body,rawFn:`function ${fnName}(value) ${body}`})
  }
 }
 const isArgsRx=/(?:^|\n)\s*(?:var|const|let)\s+(isArguments)\s*=\s*([a-zA-Z_$][\w$]*)\s*\(\s*function\s*\(\s*\)\s*\{\s*return\s+arguments\s*;?\s*\}\s*\(\s*\)\s*\)\s*\?\s*\2\s*:/
 const isArgsM=text.match(isArgsRx)
 if(isArgsM&&!map.has('isArguments')){
  const target=isArgsM[2]
  const body=`{ return ${target}(value); }`
  map.set('isArguments',{name:'isArguments',params:['value'],body,rawFn:`function isArguments(value) ${body}`})
 }
 return map
}

function parseRelativeImports(text){
 const imports=[] // { localName, importedName, relPath }
 const defRx=/(?:^|\n)\s*import\s+([a-zA-Z_][\w$]*)\s+from\s+['"](\.[^'"]+)['"]/g
 let m
 while((m=defRx.exec(text))!==null){
  imports.push({localName:m[1],importedName:'default',relPath:m[2]})
 }
 const namedRx=/(?:^|\n)\s*import\s*\{([^}]+)\}\s*from\s+['"](\.[^'"]+)['"]/g
 while((m=namedRx.exec(text))!==null){
  const spec=m[1].split(',').map(s=>s.trim()).filter(Boolean)
  for(const sp of spec){
   const asM=sp.match(/^([a-zA-Z_][\w$]*)\s+as\s+([a-zA-Z_][\w$]*)$/)
   if(asM)imports.push({localName:asM[2],importedName:asM[1],relPath:m[2]})
   else imports.push({localName:sp,importedName:sp,relPath:m[2]})
  }
 }
 const reqRx=/(?:^|\n)\s*(?:var|let|const)\s+([a-zA-Z_][\w$]*)\s*=\s*require\s*\(\s*['"](\.[^'"]+)['"]\s*\)/g
 while((m=reqRx.exec(text))!==null){
  imports.push({localName:m[1],importedName:'default',relPath:m[2]})
 }
 return imports
}

function resolveImportFile(fromDir,relSpec){
 const cand=path.resolve(fromDir,relSpec)
 for(const p of [cand,cand+'.js',cand+'.mjs',cand+'.cjs',path.join(cand,'index.js'),path.join(cand,'index.mjs')]){
  if(fs.existsSync(p)&&fs.statSync(p).isFile())return p
 }
 return null
}

const IMPURE_CONST_INIT_RX=/\b(new\s+|require\s*\(|import\s*\(|fetch\s*\(|process\b|globalThis\b|global\b|window\b|self\b|Date\b|Math\.random|function\b|eval\b|Function\b|this\b|__proto__\b|setPrototypeOf\b|defineProperty\b|Symbol\b|Proxy\b|Reflect\b|WeakMap\b|WeakSet\b|Map\b|Set\b|Buffer\b|console\b|document\b|setTimeout|setInterval|Promise\b)|=>/
const SAFE_READONLY_PROTO_RX=/^(?:Object|Array|String|Number)\.prototype(?:\.(?:hasOwnProperty|toString|propertyIsEnumerable|slice|join|concat|valueOf))?$/

function splitTopLevelDeclarators(declBody){
 // Character-by-character split on top-level commas (respecting strings, regex literals, (), {}, [])
 const parts=[]
 let cur='',bD=0,pD=0,sD=0,inS=null,inRx=false,inRxClass=false,esc=false
 for(let k=0;k<declBody.length;k++){
  const c=declBody[k]
  if(inS){
   cur+=c
   if(esc){esc=false;continue}
   if(c==='\\'){esc=true;continue}
   if(c===inS)inS=null
   continue
  }
  if(inRx){
   cur+=c
   if(esc){esc=false;continue}
   if(c==='\\'){esc=true;continue}
   if(c==='['){inRxClass=true;continue}
   if(c===']'){inRxClass=false;continue}
   if(c==='/'&&!inRxClass){inRx=false;continue}
   continue
  }
  if(c==='"'||c==="'"||c==='`'){inS=c;cur+=c;continue}
  if(c==='/'&&declBody[k+1]==='/'){while(k<declBody.length&&declBody[k]!=='\n')k++;continue}
  if(c==='/'&&declBody[k+1]==='*'){k+=2;while(k<declBody.length&&!(declBody[k]==='*'&&declBody[k+1]==='/'))k++;k++;continue}
  if(c==='/'){
   const prev=cur.trimEnd().slice(-1)
   if(!prev||'=([,?:!&|;'.includes(prev)){inRx=true;cur+=c;continue}
  }
  if(c==='{')bD++;else if(c==='}')bD--
  else if(c==='(')pD++;else if(c===')')pD--
  else if(c==='[')sD++;else if(c===']')sD--
  if(c===','&&bD===0&&pD===0&&sD===0){
   if(cur.trim())parts.push(cur.trim())
   cur=''
   continue
  }
  cur+=c
 }
 if(cur.trim())parts.push(cur.trim())
 return parts
}

/**
 * Extract strictly immutable, pure top-level module constants (brace depth 0).
 * Supports multi-declarator `var a = ..., b = ...;` and safe pure env-free constants
 * (`symToStringTag`, `maskSrcKey`, `reIsPlainProp`, etc.).
 */
function parseImmutableModuleConstants(text){
 const map=new Map() // name -> { name, initExpr, rawDecl }
 const lines=text.split(/\r?\n/)
 let depth=0
 for(let i=0;i<lines.length;i++){
  const line=lines[i]
  const trimmed=line.trim()
  if(depth===0&&/^(?:export\s+)?(?:var|const|let)\s+[a-zA-Z_$][\w$]*\s*=/.test(trimmed)){
   // Collect full statement up to semicolon at balanced depth 0 (handles multi-line comma-separated var lists!)
   let stmt=trimmed.replace(/^export\s+/,'')
   let bDepth=0,pDepth=0,sDepth=0
   const countDelims=str=>{
    let inS=null,inRx=false,inRxClass=false,esc=false,prevNonSpace=''
    for(let k=0;k<str.length;k++){
     const c=str[k]
     if(inS){if(esc){esc=false;continue}if(c==='\\'){esc=true;continue}if(c===inS)inS=null;continue}
     if(inRx){if(esc){esc=false;continue}if(c==='\\'){esc=true;continue}if(c==='['){inRxClass=true;continue}if(c===']'){inRxClass=false;continue}if(c==='/'&&!inRxClass){inRx=false;prevNonSpace='/'}continue}
     if(c==='"'||c==="'"||c==='`'){inS=c;continue}
     if(c==='/'&&str[k+1]==='/')break
     if(c==='/'&&(!prevNonSpace||'=([,?:!&|;'.includes(prevNonSpace))){inRx=true;continue}
     if(c==='{')bDepth++;else if(c==='}')bDepth--
     else if(c==='(')pDepth++;else if(c===')')pDepth--
     else if(c==='[')sDepth++;else if(c===']')sDepth--
     if(c!==' '&&c!=='\t')prevNonSpace=c
    }
   }
   countDelims(stmt)
   let j=i
   const endsStmt=s=>{const t=s.replace(/\/\/[^\n]*$/,'').trimEnd();return t.endsWith(';')}
   while((bDepth>0||pDepth>0||sDepth>0||(!endsStmt(stmt)&&stmt.replace(/\/\/[^\n]*$/,'').trimEnd().endsWith(',')))&&j+1<lines.length&&j-i<40){
    j++
    stmt+='\n'+lines[j]
    countDelims(lines[j])
   }
   i=j
   if(bDepth===0&&pDepth===0&&sDepth===0){
    const body=stmt.replace(/^(?:var|const|let)\s+/,'').replace(/;\s*$/,'').trim()
    const declarators=splitTopLevelDeclarators(body)
    for(const decl of declarators){
     const eqIdx=decl.indexOf('=')
     if(eqIdx<=0)continue
     const name=decl.slice(0,eqIdx).trim()
     if(!/^[a-zA-Z_$][\w$]*$/.test(name))continue
     const initExpr=decl.slice(eqIdx+1).replace(/;\s*$/,'').trim()

     // Special safe pure constants:
     // 1) `var symToStringTag = Symbol ? Symbol.toStringTag : undefined;` -> Symbol is absent in sandbox -> `undefined`
     if(name==='symToStringTag'&&/^Symbol\s*\?\s*Symbol\.toStringTag\s*:\s*undefined$/.test(initExpr)){
      map.set(name,{name,initExpr:'undefined',rawDecl:'const symToStringTag = undefined;'})
      continue
     }
     // 2) `var maskSrcKey = (function() { ... coreJsData ... }());` -> coreJsData is absent in pure sandbox -> `''`
     if(name==='maskSrcKey'&&/coreJsData/.test(initExpr)){
      map.set(name,{name,initExpr:"''",rawDecl:"const maskSrcKey = '';"})
      continue
     }

     const noStr=initExpr.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\/(?:[^\/\\\n]|\\.)+\/[gimsuy]*/g,'""')
     const hasFnCall=/\b[a-zA-Z_$][\w$]*\s*\(/.test(noStr)
     const hasUnsafeProto=/\bprototype\b/.test(noStr)&&!SAFE_READONLY_PROTO_RX.test(initExpr)
     if(initExpr&&!IMPURE_CONST_INIT_RX.test(noStr)&&!hasFnCall&&!hasUnsafeProto&&initExpr.length<=1200){
      const isObjOrArr=/^[\{\[]/.test(initExpr)
      const rawDecl=isObjOrArr?`const ${name} = Object.freeze(${initExpr});`:`const ${name} = ${initExpr};`
      try{
       new vm.Script(rawDecl) // Guaranteed valid JS syntax — never poisons origClosureCode!
       map.set(name,{name,initExpr,rawDecl})
      }catch{}
     }
    }
   }
   continue
  }
  // Track top-level brace depth (ignoring strings/comments approximately)
  const clean=line.replace(/\/\/.*$/,'').replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g,'""')
  for(const ch of clean){if(ch==='{')depth++;else if(ch==='}')depth=Math.max(0,depth-1)}
 }
 return map
}

function isIdentMutatedInBodies(name,bodies){
 const assignRx=new RegExp(`\\b${name}\\s*(?:=(?!=)|\\+=|-=|\\*=|\\/=|\\+\\+|--)|(?:\\+\\+|--)\\s*${name}\\b|\\b${name}\\s*(?:\\[[^\\]]+\\]|\\.[a-zA-Z_$][\\w$]*)\\s*=|\\b${name}\\.(?:push|pop|shift|unshift|splice|sort|reverse|set|delete|clear)\\s*\\(`)
 return bodies.some(b=>assignRx.test(b))
}

function findReferencedIdents(code){
 const noStr=code.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\/(?:[^\/\\\n]|\\.)+\/[gimsuy]*/g,'""')
 const ids=new Set()
 const rx=/\b([a-zA-Z_$][\w$]*)\b/g
 let m
 while((m=rx.exec(noStr))!==null)ids.add(m[1])
 return ids
}

function findCalledIdents(body){
 const noStr=body.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g,'""')
 const calls=new Set()
 const rx=/\b([a-zA-Z_][\w$]*)\s*\(/g
 let m
 while((m=rx.exec(noStr))!==null)calls.add(m[1])
 return calls
}

/**
 * Multi-File Dependency-Closure Extractor
 * - Recursively resolves same-file helpers and relative-imported JS helper functions referenced by `fnName`.
 * - Produces BOTH `origClosureCode` (exact original JS helpers + target for locked grader)
 *   and `nolSource` (transpiled NOL closure, compiled & validated by NOL.compile).
 */
export function extractFunctionWithClosure({pkgRoot,relFile,fnName,maxDepth=5,maxHelpers=14}){
 const entryAbs=path.resolve(pkgRoot,relFile)
 if(!fs.existsSync(entryAbs))return {executable:false,compileError:'파일을 찾을 수 없습니다.'}
 const fileCache=new Map()
 const readParsed=abs=>{
  if(!fileCache.has(abs)){
   const txt=fs.readFileSync(abs,'utf8')
   fileCache.set(abs,{txt,fns:parseTopLevelFunctions(txt),consts:parseImmutableModuleConstants(txt),imports:parseRelativeImports(txt)})
  }
  return fileCache.get(abs)
 }

 const entryParsed=readParsed(entryAbs)
 const targetFn=entryParsed.fns.get(fnName)
 if(!targetFn)return {executable:false,compileError:'분해기가 안전하게 추출할 수 없는 함수 형태(비표준 구문/중첩)'}

 const orderedHelpers=[] // { alias, params, body, rawFn, fileAbs }
 const orderedConsts=[]  // { name, initExpr, rawDecl }
 const visited=new Set([`${entryAbs}::${fnName}`])
 const helperNames=new Set([fnName])
 const constNames=new Set()
 const helperFiles=new Set()

 const BUILTIN_CONST_IDS=new Set(['Math','Number','String','Array','Object','Boolean','RegExp','JSON','Infinity','NaN','undefined','true','false','null','parseInt','parseFloat','isNaN','isFinite','MAX_SAFE_INTEGER','MIN_SAFE_INTEGER','MAX_VALUE','MIN_VALUE','EPSILON','POSITIVE_INFINITY','NEGATIVE_INFINITY'])
 function hasUnresolvedConstRef(initExpr){
  // Strip property names after `.` and object keys before `:` so only free variable refs remain
  const cleaned=initExpr
   .replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\/(?:[^\/\\\n]|\\.)+\/[gimsuy]*/g,'""')
   .replace(/\.[a-zA-Z_$][\w$]*/g,'')
   .replace(/\b[a-zA-Z_$][\w$]*\s*:/g,':')
  for(const id of findReferencedIdents(cleaned)){
   if(BUILTIN_CONST_IDS.has(id)||constNames.has(id))continue
   return true
  }
  return false
 }

 function collectConsts(curAbs,codeStr,allBodies,depth=0){
  if(depth>6||orderedConsts.length>=24)return
  const curParsed=readParsed(curAbs)
  const curDir=path.dirname(curAbs)
  const refs=findReferencedIdents(codeStr)
  for(const ref of refs){
   if(constNames.has(ref)||helperNames.has(ref))continue
   if(curParsed.consts.has(ref)){
    if(isIdentMutatedInBodies(ref,allBodies))continue // Mutable module state -> NEVER capture!
    const c=curParsed.consts.get(ref)
    constNames.add(ref)
    collectConsts(curAbs,c.initExpr,allBodies,depth+1)
    if(hasUnresolvedConstRef(c.initExpr)){constNames.delete(ref);continue}
    orderedConsts.push(c)
    continue
   }
   // Also capture imported immutable module constant (e.g. `import MAX_SAFE_INTEGER from './_consts.js'`)
   const imp=curParsed.imports.find(im=>im.localName===ref)
   if(imp){
    const targetAbs=resolveImportFile(curDir,imp.relPath)
    if(!targetAbs||!targetAbs.startsWith(path.resolve(pkgRoot)))continue
    const impParsed=readParsed(targetAbs)
    let c=null
    if(imp.importedName==='default'){
     const defM=impParsed.txt.match(/export\s+default\s+([a-zA-Z_$][\w$]*)/)
     const defName=defM?defM[1]:null
     if(defName&&impParsed.consts.has(defName))c=impParsed.consts.get(defName)
    }else if(impParsed.consts.has(imp.importedName)){
     c=impParsed.consts.get(imp.importedName)
    }
    if(c&&!isIdentMutatedInBodies(ref,allBodies)){
     constNames.add(ref)
     collectConsts(targetAbs,c.initExpr,allBodies,depth+1)
     if(hasUnresolvedConstRef(c.initExpr)){constNames.delete(ref);continue}
     const aliasedDecl=c.name===ref?c.rawDecl:c.rawDecl.replace(new RegExp(`^const\\s+${c.name}\\b`),`const ${ref}`)
     orderedConsts.push({name:ref,initExpr:c.initExpr,rawDecl:aliasedDecl})
    }
   }
  }
 }

 function collectDeps(curAbs,fnObj,depth){
  if(depth>maxDepth||orderedHelpers.length>=maxHelpers)return
  const curParsed=readParsed(curAbs)
  const curDir=path.dirname(curAbs)
  // Collect BOTH directly called functions AND value-passed functions (e.g. `baseSum(arr, identity)`, `baseProperty`)!
  const referenced=findReferencedIdents(fnObj.body)
  for(const callee of referenced){
   if(helperNames.has(callee))continue
   // 1. Same-file helper function
   if(curParsed.fns.has(callee)){
    const key=`${curAbs}::${callee}`
    if(visited.has(key))continue
    visited.add(key)
    const h=curParsed.fns.get(callee)
    helperNames.add(callee)
    collectDeps(curAbs,h,depth+1)
    orderedHelpers.push({alias:callee,params:h.params,body:h.body,rawFn:h.rawFn,fileAbs:curAbs})
    continue
   }
   // 2. Relative imported helper function
   const imp=curParsed.imports.find(im=>im.localName===callee)
   if(imp){
    const targetAbs=resolveImportFile(curDir,imp.relPath)
    if(!targetAbs||!targetAbs.startsWith(path.resolve(pkgRoot)))continue
    const impParsed=readParsed(targetAbs)
    let h=null
    if(imp.importedName==='default'){
     const defM=impParsed.txt.match(/export\s+default\s+([a-zA-Z_][\w$]*)/)
     const defName=defM?defM[1]:[...impParsed.fns.keys()][0]
     h=defName?impParsed.fns.get(defName):null
    }else{
     h=impParsed.fns.get(imp.importedName)
    }
    if(!h)continue
    const key=`${targetAbs}::${h.name}`
    if(visited.has(key))continue
    visited.add(key)
    helperNames.add(callee)
    helperFiles.add(path.relative(pkgRoot,targetAbs).replace(/\\/g,'/'))
    collectDeps(targetAbs,h,depth+1)
    // Rename helper function to local alias if imported under a different alias
    const rawAliased=h.name===callee?h.rawFn:h.rawFn.replace(new RegExp(`\\bfunction\\s+${h.name}\\b`),`function ${callee}`)
    orderedHelpers.push({alias:callee,params:h.params,body:h.body,rawFn:rawAliased,fileAbs:targetAbs})
   }
  }
 }

 collectDeps(entryAbs,targetFn,0)

 // Collect strictly immutable module-level constants referenced by target or any helper!
 const allBodies=[targetFn.body,...orderedHelpers.map(h=>h.body)]
 for(const h of orderedHelpers)collectConsts(h.fileAbs||entryAbs,h.body,allBodies,0)
 collectConsts(entryAbs,targetFn.body,allBodies,0)

 // Always also return `origClosureCode` (immutable consts + helpers + target) for locked grader & Track 2!
 const origClosureCode=[...orderedConsts.map(c=>c.rawDecl),...orderedHelpers.map(h=>h.rawFn),targetFn.rawFn].join('\n\n')
 const makeReject=err=>({executable:false,compileError:err,origClosureCode,helperCount:orderedHelpers.length,constCount:orderedConsts.length,helperFiles:[...helperFiles]})

 // Translate & validate immutable constants + helpers + target for Track 1 (A_native)
 const nolConstDefs=[]
 for(const c of orderedConsts){
  const tInit=transpilePureJsToNol(c.initExpr)
  if(/\b(undefined|NaN|Infinity)\b|\/[^\/\n]+\/[gimsuy]*/.test(tInit)){
   return makeReject(`의존 모듈 상수(${c.name}) JS 전용 리터럴(undefined/RegExp/Infinity) — Track 1 거부`)
  }
  nolConstDefs.push(`let ${c.name} = ${tInit}`)
 }
 const nolHelperDefs=[]
 for(const h of orderedHelpers){
  const tBody=transpilePureJsToNol(h.body)
  const compatErr=checkPureNolCompatibility(tBody)
  if(compatErr)return makeReject(`의존 헬퍼(${h.alias}) 거부: ${compatErr}`)
  const cleanP=h.params.map(p=>p.replace(/=.*$/,'').trim()).filter(Boolean)
  nolHelperDefs.push(`fn ${h.alias}(${cleanP.join(', ')}) ${tBody}`)
 }

 const tTargetBody=transpilePureJsToNol(targetFn.body)
 const targetErr=checkPureNolCompatibility(tTargetBody)
 if(targetErr)return makeReject(targetErr)

 const nolSource=wrapFunctionAsStarNode(fnName,targetFn.params,tTargetBody,[...nolConstDefs,...nolHelperDefs])
 try{
  NOL.compile(nolSource)
 }catch(e){
  return makeReject(e.message)
 }

 return {
  executable:true,
  compileError:null,
  nolSource,
  origClosureCode,
  helperCount:orderedHelpers.length,
  constCount:orderedConsts.length,
  helperFiles:[...helperFiles]
 }
}

/**
 * Decompose an open-source file (.nolpkg / .nol / .js / .mjs) into individual 1-role star-node parts!
 */
export function decomposeOpenSourceToParts(rawText,{filename='opensource.js',originUrl='local'}={}){
 const text=String(rawText||'').trim()
 const parts=[]

 // 1. .nolpkg JSON bundle
 if(text.startsWith('{')&&text.includes('"nol-component')||text.includes('"nol-package')){
  try{
   const pkg=JSON.parse(text)
   if(pkg.source){
    parts.push({name:pkg.name||filename,kind:'part',executable:true,source:pkg.source,originUrl})
    for(const [depAddr,depSrc] of Object.entries(pkg.dependencies||{})){
     parts.push({name:`의존부품_${depAddr.slice(1,9)}`,kind:'part',executable:true,source:depSrc,originUrl})
    }
    return parts
   }
  }catch{}
 }

 // 2. Extract top-level `fn name(...) { ... }`, `export function name(...) { ... }`, `module.exports = function ...`, or `export default function ...`
 const allTopFns=parseTopLevelFunctions(text)
 const allTopConsts=parseImmutableModuleConstants(text)
 const fnRx=/(?:^|\n)\s*(?:(?:module\.exports\s*=\s*|exports\.[a-zA-Z_][\w$]*\s*=\s*|export\s+(?:default\s+)?)?(?:async\s+)?(?:function|fn)\s+([a-zA-Z_][\w$]*)\s*\(([^)]*)\)\s*\{|(?:module\.exports\s*=\s*|export\s+default\s+)(?:async\s+)?function\s*\(([^)]*)\)\s*\{)/g
 let m
 const seenNames=new Set()
 while((m=fnRx.exec(text))!==null){
  const fallbackName=filename.replace(/\.[^.]+$/,'').replace(/[^a-zA-Z0-9_]/g,'_')||'main'
  const fnName=m[1]||fallbackName
  const rawParams=m[1]?m[2]:m[3]
  if(seenNames.has(fnName))continue
  const openIdx=m.index+m[0].lastIndexOf('{')
  const blk=extractBalancedBlock(text,openIdx)
  if(!blk)continue
  seenNames.add(fnName)
  const params=String(rawParams||'').split(',').map(s=>s.trim()).filter(Boolean)
  const tBody=transpilePureJsToNol(blk.body)
  const nolSrc=wrapFunctionAsStarNode(fnName,params,tBody)
  let executable=false,compileError=checkPureNolCompatibility(tBody)
  if(!compileError){
   try{NOL.compile(nolSrc);executable=true}catch(e){compileError=e.message}
  }
  let executionMode=executable?'native_nol':'reference'
  let foreignJsSpec=null
  let proofCard=null
  const rawFnCode=text.slice(m.index,blk.endIdx).trim().replace(/^\s*export\s+(?:default\s+)?/,'')
  // Track 2: If pure NOL cannot compile, attempt Proof-Carrying Isolated Foreign JS Node (ONLY transitively referenced helpers & consts!)
  if(!executable){
   const usedHelpers=[],usedConsts=[]
   const seenH=new Set([fnName]),seenC=new Set()
   const collectRefHelpers=bodyStr=>{
    for(const id of findReferencedIdents(bodyStr)){
     if(!seenH.has(id)&&allTopFns.has(id)){
      seenH.add(id)
      const hObj=allTopFns.get(id)
      collectRefHelpers(hObj.body)
      usedHelpers.push(hObj.rawFn)
     }
    }
   }
   collectRefHelpers(blk.body)
   const collectRefConsts=codeStr=>{
    for(const id of findReferencedIdents(codeStr)){
     if(!seenC.has(id)&&allTopConsts.has(id)){
      seenC.add(id)
      const cObj=allTopConsts.get(id)
      collectRefConsts(cObj.initExpr)
      usedConsts.push(cObj.rawDecl)
     }
    }
   }
   collectRefConsts([blk.body,...usedHelpers].join('\n'))
   const closureCode=[...usedConsts,...usedHelpers,rawFnCode].join('\n\n')
   const proof=buildProofCarryingForeignJsNode({
    origClosureCode:closureCode,
    fnName,
    category:'A',
    paramKinds:params.length?params.map(()=>'any'):['any'],
    isMultiArg:params.length>1,
    useChildProcessProbe:true
   })
   if(proof.admitted){
    executable=true
    executionMode='sandbox_foreign_js'
    // bundledHelpers: same-file helper functions packed into this part (counted as the part's inside, shown to the user)
    foreignJsSpec={code:proof.code,fnName,isMultiArg:params.length>1,closureSha256:proof.closureSha256,bundledHelpers:usedHelpers.length}
    proofCard=proof.card
   }else{
    compileError=proof.reason
   }
  }
  parts.push({
   name:fnName,
   kind:executable?'part':'reference',
   executable,
   executionMode,
   foreignJsSpec,
   proofCard,
   compileError:executable?null:compileError,
   params,
   source:executionMode==='native_nol'
    ?nolSrc
    :executionMode==='sandbox_foreign_js'
     ?`// [격리 외래 JS 부품: ${fnName}] (SHA-256: ${foreignJsSpec.closureSha256.slice(0,12)})\nreturn ${JSON.stringify({executionMode:'sandbox_foreign_js',fnName,originUrl,closureSha256:foreignJsSpec.closureSha256})}`
     :`// [원본 오픈소스 함수: ${fnName}] (직접 실행 불가: ${compileError})\nreturn ${JSON.stringify({originUrl,fnName,raw:rawFnCode.slice(0,2000)})}`,
   rawSnippet:rawFnCode,
   originUrl
  })
 }

 // 3. Also extract simple arrow functions: `export const name = (a, b) => expr`
 const arrowRx=/(?:^|\n)\s*(?:export\s+)?(?:const|let|var)\s+([a-zA-Z_][\w$]*)\s*=\s*\(([^)]*)\)\s*=>\s*([^\n{;]+)/g
 while((m=arrowRx.exec(text))!==null){
  const fnName=m[1]
  if(seenNames.has(fnName))continue
  seenNames.add(fnName)
  const params=m[2].split(',').map(s=>s.trim()).filter(Boolean)
  const exprBody=transpilePureJsToNol(`{ return ${m[3].trim()} }`)
  const nolSrc=wrapFunctionAsStarNode(fnName,params,exprBody)
  let executable=false,compileError=checkPureNolCompatibility(exprBody)
  if(!compileError){
   try{NOL.compile(nolSrc);executable=true}catch(e){compileError=e.message}
  }
  parts.push({
   name:fnName,
   kind:executable?'part':'reference',
   executable,
   compileError,
   params,
   source:executable?nolSrc:`// [원본 화살표 함수: ${fnName}]\nreturn ${JSON.stringify({originUrl,fnName,raw:m[0].trim()})}`,
   rawSnippet:m[0].trim(),
   originUrl
  })
 }

 // 3b. Multi-language open-source decomposition (Python .py / Rust .rs / C & C++ .c/.cpp/.h) into detachable stars!
 if(parts.length===0&&/\.py$/i.test(filename)){
  const pyLines=text.split(/\r?\n/)
  for(let i=0;i<pyLines.length;i++){
   const pm=/^def\s+([a-zA-Z_]\w*)\s*\(([^)]*)\)\s*:/.exec(pyLines[i])
   if(!pm)continue
   const fnName=pm[1]
   if(seenNames.has(fnName))continue
   seenNames.add(fnName)
   let j=i+1
   while(j<pyLines.length&&(pyLines[j].trim()===''||/^\s+/.test(pyLines[j])))j++
   const pyCode=pyLines.slice(i,j).join('\n').trim()
   parts.push({name:fnName,kind:'reference',executable:false,executionMode:'foreign_python',source:`// Python 오픈소스 별: ${fnName}(${pm[2].trim()})\nreturn ${JSON.stringify({lang:'python',fnName,originUrl,raw:pyCode.slice(0,2000)})}`,rawSnippet:pyCode,originUrl})
  }
 }
 if(parts.length===0&&/\.(?:rs|c|h|cpp|hpp|cc)$/i.test(filename)){
  const isRust=/\.rs$/i.test(filename)
  const langTag=isRust?'rust':(/\.c$/i.test(filename)?'c':'cpp')
  const rx=isRust
   ?/(?:^|\n)\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([a-zA-Z_]\w*)\s*(?:<[^>]*>)?\s*\(([^)]*)\)[^{;]*\{/g
   :/(?:^|\n)\s*(?:static\s+|inline\s+|extern\s+)?(?:const\s+)?[a-zA-Z_][\w:*&<>\s]{1,40}\s+([a-zA-Z_]\w*)\s*\(([^)]*)\)\s*\{/g
  let rm
  while((rm=rx.exec(text))!==null){
   const fnName=rm[1]
   if(seenNames.has(fnName)||['if','for','while','switch','catch'].includes(fnName))continue
   const openIdx=rm.index+rm[0].lastIndexOf('{')
   const blk=extractBalancedBlock(text,openIdx)
   if(!blk)continue
   seenNames.add(fnName)
   const rawCode=text.slice(rm.index,blk.endIdx).trim()
   parts.push({name:fnName,kind:'reference',executable:false,executionMode:`foreign_${langTag}`,source:`// ${langTag.toUpperCase()} 오픈소스 별: ${fnName}(${rm[2].trim()})\nreturn ${JSON.stringify({lang:langTag,fnName,originUrl,raw:rawCode.slice(0,2000)})}`,rawSnippet:rawCode,originUrl})
  }
 }

 // 4. Fallback: if whole file is valid NOL source with no named fn
 if(parts.length===0){
  let executable=false
  try{NOL.compile(text);executable=true}catch{}
  parts.push({
   name:filename.replace(/\.[^.]+$/,''),
   kind:executable?'part':'reference',
   executable,
   source:executable?text:`return ${JSON.stringify({originUrl,filename,preview:text.slice(0,2000)})}`,
   originUrl
  })
 }
 return parts
}

export async function ensureInternetNode(universe,{actor='user'}={}){
 const existing=[...universe.nodes.values()].find(n=>n.name==='인터넷 연결'||(n.tags||[]).includes('internet'))
 if(existing)return existing
 const spec=STANDARD_ATOMIC_STARS[0]
 return await universe.createNode({
  name:spec.name,
  kind:spec.kind,
  source:spec.source,
  tags:[...spec.tags],
  description:spec.description,
  card:{
   role:spec.description,
   contract:{inType:'any',outType:'object',invariants:['HTTPS 전용','사설망 차단']},
   permissions:{file:false,network:true,env:false,time:false,random:false},
   provenance:{originUrl:'builtin://nol-eater',commitOrVersion:'0.2.0',license:'internal'}
  },
  x:-420,
  y:-260,
  z:0
 },{actor})
}

export async function harvestOpenSourceIntoUniverse(universe,{url=null,rawSource=null,name=null,allowLocalhost=false,actor='user'}={}){
 const internetNode=await ensureInternetNode(universe,{actor})
 let fetched
 if(url&&!rawSource){
  fetched=await fetchOpenSource(url,{allowLocalhost})
 }else{
  const txt=String(rawSource||'')
  fetched={
   url:url||'inline://opensource',
   filename:name||'opensource.js',
   text:txt,
   bytes:Buffer.byteLength(txt,'utf8'),
   sha256:crypto.createHash('sha256').update(txt,'utf8').digest('hex'),
   license:'unknown'
  }
 }

 const pkgTitle=name||fetched.filename.replace(/\.[^.]+$/,'')
 const parts=decomposeOpenSourceToParts(fetched.text,{filename:fetched.filename,originUrl:fetched.url})

 // Create cluster node representing the downloaded open-source star-assembly
 const clusterCount=[...universe.nodes.values()].filter(n=>(n.tags||[]).includes('opensource-cluster')).length
 const cx=260+clusterCount*260
 const cy=-220
 const cluster=await universe.createNode({
  name:`[오픈소스] ${pkgTitle}`,
  kind:'group',
  source:`return ${JSON.stringify({originUrl:fetched.url,sha256:fetched.sha256,license:fetched.license,parts:parts.map(p=>p.name)})}`,
  tags:['opensource','opensource-cluster'],
  description:`인터넷 연결 별에서 수집됨 (${fetched.url}) · SHA-256 ${fetched.sha256.slice(0,12)} · 부품 ${parts.length}개`,
  x:cx,
  y:cy,
  z:0
 },{actor})

 // Link Internet Bridge -> Open-Source Cluster
 await universe.connectNodes(internetNode.id,cluster.id,'ref',{refMode:'live',actor})

 // Create individual 1-role star-nodes inside the cluster (detachable!)
 const createdParts=[]
 for(let i=0;i<parts.length;i++){
  const p=parts[i]
  const angle=(i/Math.max(1,parts.length))*Math.PI*2
  const child=await universe.createNode({
   name:p.name,
   kind:p.kind,
   source:p.source,
   parentId:cluster.id,
   // GEOMETRY-02: no blind '1node1role' tag — UniverseStore.createNode runs the role check and tags only passing nodes.
   tags:['opensource',p.executable?'executable':'reference',...(p.executionMode==='sandbox_foreign_js'?['foreign_js']:[]),`origin:${pkgTitle}`],
   description:`${pkgTitle}에서 분해된 1역할 별 (${p.executionMode==='sandbox_foreign_js'?'격리 외래 JS':p.executable?'순수 NOL':'참조'} · ${fetched.url})`,
   card:{
    role:`${pkgTitle}.${p.name} 함수 실행`,
    executionMode:p.executionMode||(p.executable?'native_nol':'reference'),
    ...(p.foreignJsSpec?{foreignJsSpec:p.foreignJsSpec}:{}),
    ...(p.proofCard?.proof?{proof:p.proofCard.proof}:{}),
    contract:{inType:'any',outType:'any',invariants:[]},
    permissions:{file:false,network:false,env:false,time:false,random:false},
    provenance:{originUrl:fetched.url,commitOrVersion:`sha256:${fetched.sha256.slice(0,16)}`,license:fetched.license}
   },
   x:Math.round(cx+Math.cos(angle)*110),
   y:Math.round(cy+Math.sin(angle)*110),
   z:0
  },{actor})
  await universe.connectNodes(cluster.id,child.id,'contain',{actor})
  createdParts.push({...p,id:child.id,address:child.address})
 }

 return {
  internetNode:universe.nodes.get(internetNode.id),
  cluster:universe.nodes.get(cluster.id),
  parts:createdParts,
  executableCount:createdParts.filter(p=>p.executable).length,
  originUrl:fetched.url,
  sha256:fetched.sha256,
  license:fetched.license
 }
}
