// Executable Reference & Best-Practice Star Engine ("참고자료·우수사례 별")
// Turns best practices, case studies, benchmarks, guidelines, and internet/local docs
// into first-class connectable, executable, detachable, 1-Undo NOL 0.3 stars!
//
// Security & 3rd-order tacit invariants:
//  1. Pure NOL 0.3 only (`caps: []`) — untrusted external docs NEVER execute fetched JS or host bridges.
//  2. Prompt-injection sanitizer strips instruction overrides before any reference enters an LLM prompt.
//  3. Strict token budget (<= 260 chars/ref, max 4 refs) prevents prompt bloat when attaching many references.
//  4. 100% deterministic in BOTH JS and Rust engines (0 diffs!).
import fs from 'node:fs'
import path from 'node:path'
import {assertSafeFetchUrl,normalizeOpenSourceUrl} from './opensource_harvester.mjs'

const INJECTION_RX=/(?:ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions?|disregard\s+(?:all\s+)?instructions?|system\s*:\s*|assistant\s*:\s*|you\s+are\s+now\s+|forget\s+everything|bridge\s*\(|^\s*OP\s*:)/gim
const VALID_OPS=new Set(['>=','<=','>','<','==','!=','truthy','falsy','exists'])

export function sanitizeReferenceText(text,maxLen=240){
 const cleaned=String(text||'')
  .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g,' ')
  .replace(INJECTION_RX,'[차단됨]')
  .replace(/\s+/g,' ')
  .trim()
 return cleaned.length>maxLen?cleaned.slice(0,maxLen-1)+'…':cleaned
}

export function normalizeBenchmarks(list){
 if(!Array.isArray(list))return []
 const out=[]
 for(const b of list.slice(0,24)){
  if(!b||typeof b!=='object')continue
  const metric=String(b.metric||'').trim().replace(/[^a-zA-Z0-9_.\-가-힣]/g,'')
  if(!metric)continue
  const op=VALID_OPS.has(b.op)?b.op:'>='
  const target=b.target!==undefined?b.target:0
  const weight=Number.isFinite(Number(b.weight))&&Number(b.weight)>0?Math.min(100,Number(b.weight)):10
  const label=sanitizeReferenceText(b.label||`${metric} ${op} ${target}`,80)
  out.push({metric,op,target,weight,label})
 }
 return out
}

/**
 * Compile a structured reference / best-practice specification into 100% pure NOL 0.3 source.
 * - When called with `input == null`: returns the full structured reference card & params.
 * - When called with upstream data (including chained reference output `{ data, ... }`):
 *   evaluates every benchmark rule deterministically and returns `{ __referenceAudit, score, grade, checks, recommendations, params, reference, data }`.
 */
export function buildReferenceNolSource(spec){
 const meta={
  name:sanitizeReferenceText(spec.name||'참고자료 별',60),
  domain:sanitizeReferenceText(spec.domain||'general',32),
  summary:sanitizeReferenceText(spec.summary||'',200),
  sourceUrl:sanitizeReferenceText(spec.sourceUrl||'',200),
  principles:(Array.isArray(spec.principles)?spec.principles:[]).slice(0,12).map(p=>sanitizeReferenceText(p,140)).filter(Boolean),
  antiPatterns:(Array.isArray(spec.antiPatterns)?spec.antiPatterns:[]).slice(0,8).map(p=>sanitizeReferenceText(p,140)).filter(Boolean),
  params:(spec.params&&typeof spec.params==='object'&&!Array.isArray(spec.params))?spec.params:{},
  benchmarks:normalizeBenchmarks(spec.benchmarks),
 }
 const j=v=>JSON.stringify(v)
 return `// REFERENCE_STAR: ${meta.domain}/${meta.name}
let ref = ${j(meta)}
if input == null {
  return {
    __reference: true,
    name: ref.name,
    domain: ref.domain,
    summary: ref.summary,
    sourceUrl: ref.sourceUrl,
    principles: ref.principles,
    antiPatterns: ref.antiPatterns,
    params: ref.params,
    benchmarks: ref.benchmarks
  }
}
let payload = (type(input) == "object" && has(input, "__referenceAudit") && has(input, "data")) ? input.data : input
let targetObj = (type(payload) == "object" && has(payload, "summary") && type(payload.summary) == "object") ? payload.summary : payload
let checks = []
let recs = []
let totalW = 0
let earnedW = 0
let passedCount = 0
for b in ref.benchmarks {
  totalW = totalW + b.weight
  let hasKey = type(targetObj) == "object" && has(targetObj, b.metric)
  let actual = hasKey ? get(targetObj, b.metric, null) : null
  let ok = false
  if b.op == "exists" { ok = hasKey && actual != null }
  else if b.op == "truthy" { ok = actual ? true : false }
  else if b.op == "falsy" { ok = actual ? false : true }
  else if b.op == "==" { ok = hasKey && (actual == b.target) }
  else if b.op == "!=" { ok = hasKey && (actual != b.target) }
  else if type(actual) == "number" && type(b.target) == "number" {
    if b.op == ">=" { ok = actual >= b.target }
    else if b.op == "<=" { ok = actual <= b.target }
    else if b.op == ">" { ok = actual > b.target }
    else if b.op == "<" { ok = actual < b.target }
  }
  if ok {
    earnedW = earnedW + b.weight
    passedCount = passedCount + 1
  } else {
    recs = push(recs, b.label + " (현재: " + text(actual) + ", 기준: " + b.op + " " + text(b.target) + ")")
  }
  checks = push(checks, { metric: b.metric, label: b.label, op: b.op, target: b.target, actual: actual, passed: ok })
}
let score = totalW > 0 ? round((earnedW / totalW) * 100) : 100
let grade = score >= 90 ? "S" : (score >= 75 ? "A" : (score >= 60 ? "B" : (score >= 40 ? "C" : "D")))
let prevAudits = (type(input) == "object" && has(input, "audits") && type(input.audits) == "array") ? input.audits : []
let thisAudit = {
  referenceName: ref.name,
  domain: ref.domain,
  score: score,
  grade: grade,
  passedCount: passedCount,
  totalChecks: len(checks),
  checks: checks,
  recommendations: recs
}
return {
  __referenceAudit: true,
  reference: { name: ref.name, domain: ref.domain, summary: ref.summary, sourceUrl: ref.sourceUrl, principles: ref.principles, antiPatterns: ref.antiPatterns },
  params: ref.params,
  score: score,
  grade: grade,
  passedCount: passedCount,
  totalChecks: len(checks),
  checks: checks,
  recommendations: recs,
  audits: push(prevAudits, thisAudit),
  data: payload
}`
}

/**
 * Create a first-class connectable Reference / Best-Practice Star in `universe`.
 */
export async function createReferenceStar(universe,spec,{actor='user'}={}){
 const name=sanitizeReferenceText(spec.name||'참고자료 별',60)
 const domain=sanitizeReferenceText(spec.domain||'general',32)
 const summary=sanitizeReferenceText(spec.summary||'',200)
 const sourceUrl=sanitizeReferenceText(spec.sourceUrl||'',200)
 const principles=(Array.isArray(spec.principles)?spec.principles:[]).slice(0,12).map(p=>sanitizeReferenceText(p,140)).filter(Boolean)
 const antiPatterns=(Array.isArray(spec.antiPatterns)?spec.antiPatterns:[]).slice(0,8).map(p=>sanitizeReferenceText(p,140)).filter(Boolean)
 const benchmarks=normalizeBenchmarks(spec.benchmarks)
 const params=(spec.params&&typeof spec.params==='object'&&!Array.isArray(spec.params))?spec.params:{}
 const source=buildReferenceNolSource({name,domain,summary,sourceUrl,principles,antiPatterns,benchmarks,params})

 const referenceSpec={name,domain,summary,sourceUrl,principles,antiPatterns,benchmarks,params}
 const node=await universe.createNode({
  name,
  kind:'skill',
  source,
  input:null,
  description:summary||`${domain} 우수사례·참고자료 별`,
  tags:['reference','best-practice',domain],
  card:{
   role:`${domain} 참고자료·우수사례 검증 별`,
  },
  x:spec.x??260,
  y:spec.y??-160,
  z:spec.z??0,
 },{actor})
 node.referenceSpec=referenceSpec
 return node
}

export function extractReferenceSpec(node){
 if(!node)return null
 if(node.referenceSpec)return node.referenceSpec
 const m=/^let\s+ref\s*=\s*(\{[\s\S]*?\})\s*$/m.exec(String(node.source||''))
 if(m){try{return JSON.parse(m[1])}catch{}}
 return null
}

/**
 * Connect a Reference Star to a target node:
 * - mode === 'audit': wires target --pipe--> ref (executes live benchmark audit on target's output!)
 * - mode === 'guide': links ref into target.guideRefs (injects principles/benchmarks into AI prompts without altering runtime!)
 */
export async function attachReferenceToNode(universe,refNodeId,targetNodeId,{mode='audit',actor='user',program='main'}={}){
 const refNode=universe.nodes.get(refNodeId)
 const targetNode=universe.nodes.get(targetNodeId)
 if(!refNode)throw Error('연결할 참고자료 별을 찾을 수 없습니다.')
 if(!targetNode)throw Error('대상 별을 찾을 수 없습니다.')
 if(refNodeId===targetNodeId)throw Error('참고자료 별을 자기 자신에게 연결할 수 없습니다.')
 if(mode==='guide'){
  // Prevent circular guide links (ref -> target -> ... -> ref)
  const seen=new Set([targetNodeId])
  const q=[targetNodeId]
  while(q.length){
   const cur=q.shift()
   for(const [nid,nd] of universe.nodes){
    if(Array.isArray(nd.guideRefs)&&nd.guideRefs.includes(cur)){
     if(nid===refNodeId)throw Error('순환 참고(ref) 연결은 허용되지 않습니다.')
     if(!seen.has(nid)){seen.add(nid);q.push(nid)}
    }
   }
  }
  const prev=Array.isArray(targetNode.guideRefs)?targetNode.guideRefs:[]
  targetNode.guideRefs=[...new Set([...prev,refNodeId])]
  universe.revision++
  return {id:`guide_${refNodeId}_${targetNodeId}`,from:refNodeId,to:targetNodeId,kind:'guide'}
 }
 return await universe.connectNodes(targetNodeId,refNodeId,'pipe',{actor,program})
}

export async function detachReferenceFromNode(universe,refNodeId,targetNodeId,{actor='user'}={}){
 let removed=0
 const targetNode=universe.nodes.get(targetNodeId)
 if(targetNode&&Array.isArray(targetNode.guideRefs)&&targetNode.guideRefs.includes(refNodeId)){
  targetNode.guideRefs=targetNode.guideRefs.filter(id=>id!==refNodeId)
  universe.revision++
  removed++
 }
 const matches=(universe.edges||[]).filter(e=>
  (e.from===refNodeId&&e.to===targetNodeId)||(e.from===targetNodeId&&e.to===refNodeId)
 )
 for(const e of matches){
  await universe.disconnectEdge(e.id,{actor})
  removed++
 }
 return {ok:true,removed}
}

/**
 * Extract compact, prompt-injection-safe digests of all Reference Stars either selected directly
 * or connected via `guideRefs`/`pipe`/`ref` edges to `selectedIds` (strict token budget: <=260 chars/ref, max 4 refs).
 */
export function collectConnectedReferences(universe,selectedIds=[]){
 if(!universe||!universe.nodes)return []
 const isRef=n=>n&&((n.tags||[]).includes('reference')||!!n.referenceSpec)
 const refIds=new Set()
 for(const id of selectedIds){
  const n=universe.nodes.get(id)
  if(!n)continue
  if(isRef(n))refIds.add(id)
  if(Array.isArray(n.guideRefs)){
   for(const gid of n.guideRefs)if(isRef(universe.nodes.get(gid)))refIds.add(gid)
  }
  for(const e of universe.edges||[]){
   if(e.from===id||e.to===id){
    const otherId=e.from===id?e.to:e.from
    const other=universe.nodes.get(otherId)
    if(isRef(other))refIds.add(otherId)
   }
  }
 }
 const digests=[]
 for(const rid of [...refIds].slice(0,4)){
  const n=universe.nodes.get(rid)
  const sp=extractReferenceSpec(n)
  if(!sp)continue
  const pr=(sp.principles||[]).slice(0,3).map(p=>sanitizeReferenceText(p,60)).join('; ')
  const bm=(sp.benchmarks||[]).slice(0,3).map(b=>`${b.metric}${b.op}${b.target}`).join(', ')
  const ap=(sp.antiPatterns||[]).slice(0,2).map(a=>sanitizeReferenceText(a,45)).join('; ')
  const parts=[`[${sanitizeReferenceText(sp.name,36)}|${sp.domain}]`]
  if(pr)parts.push(`원칙:${pr}`)
  if(bm)parts.push(`기준:${bm}`)
  if(ap)parts.push(`금지:${ap}`)
  digests.push(sanitizeReferenceText(parts.join(' / '),260))
 }
 return digests
}

/**
 * Parse ANY Markdown / JSON / plain text reference material into a live Reference Star.
 */
export async function ingestReferenceFromText(universe,{name,domain='general',text='',sourceUrl='',benchmarks=[],params={}},{actor='user'}={}){
 const raw=String(text||'')
 let parsedObj=null
 if(raw.trim().startsWith('{')){
  try{parsedObj=JSON.parse(raw)}catch{}
 }
 if(parsedObj&&typeof parsedObj==='object'&&!Array.isArray(parsedObj)){
  return await createReferenceStar(universe,{
   name:name||parsedObj.name||parsedObj.title||'JSON 참고자료 별',
   domain:domain||parsedObj.domain||'general',
   summary:parsedObj.summary||parsedObj.description||'',
   sourceUrl:sourceUrl||parsedObj.sourceUrl||'',
   principles:parsedObj.principles||parsedObj.rules||[],
   antiPatterns:parsedObj.antiPatterns||parsedObj.avoid||[],
   benchmarks:benchmarks.length?benchmarks:(parsedObj.benchmarks||[]),
   params:Object.keys(params).length?params:(parsedObj.params||{}),
  },{actor})
 }
 const lines=raw.split(/\r?\n/).map(l=>l.trim()).filter(Boolean)
 const titleLine=lines.find(l=>/^#\s+/.test(l))
 const principles=[]
 const antiPatterns=[]
 for(const l of lines){
  if(/^[-*•]\s+/.test(l)||/^\d+\.\s+/.test(l)){
   const item=l.replace(/^([-*•]|\d+\.)\s+/,'').trim()
   if(/(?:금지|피하|하지\s*마|avoid|never|anti-?pattern)/i.test(item))antiPatterns.push(item)
   else principles.push(item)
  }
 }
 const summary=lines.find(l=>!/^[#\-*•\d]/.test(l))||(titleLine?titleLine.replace(/^#+\s*/,''):'')
 return await createReferenceStar(universe,{
  name:name||(titleLine?titleLine.replace(/^#+\s*/,''):'문서 참고자료 별'),
  domain,
  summary,
  sourceUrl,
  principles:principles.slice(0,12),
  antiPatterns:antiPatterns.slice(0,8),
  benchmarks,
  params,
 },{actor})
}

/**
 * Search public internet reference & best-practice sources (Wikipedia REST API + GitHub guides).
 * Gracefully degrades to offline empty array if network is unavailable.
 */
export async function searchInternetReferences(query,{timeoutMs=6000}={}){
 const q=String(query||'').trim()
 if(!q)return []
 const results=[]
 const enc=encodeURIComponent(q)
 const tasks=[
  (async()=>{
   try{
    const r=await fetch(`https://en.wikipedia.org/api/rest_v1/page/summary/${enc}`,{headers:{'User-Agent':'NOL-EATER-Ref/0.3'},signal:AbortSignal.timeout(timeoutMs)})
    if(r.ok){
     const j=await r.json()
     if(j?.extract)results.push({source:'wikipedia',name:j.title||q,summary:j.extract,url:j.content_urls?.desktop?.page||`https://en.wikipedia.org/wiki/${enc}`,text:j.extract})
    }
   }catch{}
  })(),
  (async()=>{
   try{
    const r=await fetch(`https://api.github.com/search/repositories?q=${encodeURIComponent(q+' best practices OR awesome OR guide')}&sort=stars&per_page=3`,{headers:{'User-Agent':'NOL-EATER-Ref/0.3','Accept':'application/vnd.github+json'},signal:AbortSignal.timeout(timeoutMs)})
    if(r.ok){
     const j=await r.json()
     for(const repo of (j.items||[]).slice(0,3)){
      results.push({source:'github',name:repo.full_name,summary:repo.description||'',url:repo.html_url,stars:repo.stargazers_count||0})
     }
    }
   }catch{}
  })(),
 ]
 await Promise.allSettled(tasks)
 return results
}

/**
 * Discover a reference from URL, raw text, local sandboxed file, or internet search,
 * materialize it as a connectable Reference Star, and optionally attach it to `targetNodeId`.
 */
export async function discoverAndAttachReference(universe,{query='',url='',text='',filePath='',name='',domain='general',benchmarks=[],params={},targetNodeId=null,mode='audit',allowedRoots=[],allowLocalhost=false,actor='user'}={}){
 let node=null
 if(text){
  node=await ingestReferenceFromText(universe,{name:name||query||'참고자료 별',domain,text,sourceUrl:url,benchmarks,params},{actor})
 }else if(filePath){
  const abs=path.resolve(String(filePath))
  const roots=allowedRoots.length?allowedRoots:[process.cwd()]
  const ok=roots.some(r=>{const rr=path.resolve(r);return abs===rr||abs.startsWith(rr+path.sep)})
  if(!ok)throw Object.assign(Error(`허용된 작업 폴더 밖의 참고 파일은 읽을 수 없습니다: ${filePath}`),{status:403})
  const content=fs.readFileSync(abs,'utf8').slice(0,100000)
  node=await ingestReferenceFromText(universe,{name:name||path.basename(abs),domain,text:content,sourceUrl:abs,benchmarks,params},{actor})
 }else if(url){
  const parsed=normalizeOpenSourceUrl(url)
  assertSafeFetchUrl(parsed,{allowLocalhost})
  const r=await fetch(parsed.toString(),{headers:{'User-Agent':'NOL-EATER-Ref/0.3'},redirect:'manual',signal:AbortSignal.timeout(10000)})
  if(!r.ok)throw Error(`참고자료 URL 불러오기 실패 (HTTP ${r.status})`)
  const body=(await r.text()).slice(0,100000)
  node=await ingestReferenceFromText(universe,{name:name||parsed.hostname,domain,text:body,sourceUrl:parsed.toString(),benchmarks,params},{actor})
 }else if(query){
  const found=await searchInternetReferences(query)
  const top=found[0]
  node=await createReferenceStar(universe,{
   name:name||top?.name||`${query} 참고자료 별`,
   domain,
   summary:top?.summary||`${query} 관련 참고자료`,
   sourceUrl:top?.url||'',
   principles:top?.summary?[top.summary]:[],
   benchmarks,
   params,
  },{actor})
 }else{
  throw Error('참고자료를 만들려면 text, filePath, url, query 중 하나가 필요합니다.')
 }

 let attachedEdge=null
 if(targetNodeId&&universe.nodes.has(targetNodeId)){
  attachedEdge=await attachReferenceToNode(universe,node.id,targetNodeId,{mode,actor})
 }
 return {ok:true,node,attachedEdge}
}
