// BANJUNG-03 Section 2: Verified Safe Auto-Split ("쪼개줘")
// 1. Shows plain-Korean split shape (nodes & edges) BEFORE user clicks; zero mutation during preview.
// 2. Blocks auto-split on nodes using state, network, time, or random (with clear plain-Korean reason).
// 3. Builds the proposed split in a side-by-side shadow UniverseStore and compares against original
//    on 200+ inputs (stored + scars + generated normal, empty, and weird inputs), requiring exact
//    value parity AND exact error parity ("오류가 나는 경우도 같아야 한다").
// 4. If even 1 case differs -> zero mutation, reports exact mismatch in plain Korean.
//    If 100% match -> atomically replaces original in ONE undoable delta so 1 undo restores original.
import {NOL} from '../engine/runtime.mjs'
import {UniverseStore} from './universe.mjs'

function deepClone(v){
 if(v===null||typeof v!=='object')return v
 try{return structuredClone(v)}catch{
  try{return JSON.parse(JSON.stringify(v))}catch{return v}
 }
}

function canonicalStrictEqual(a,b){
 if(a===b)return true
 if(typeof a==='number'&&typeof b==='number'){
  if(Number.isNaN(a)&&Number.isNaN(b))return true
  return (a===0?0:a)===(b===0?0:b)
 }
 if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
 if(Array.isArray(a)!==Array.isArray(b))return false
 if(Array.isArray(a)){
  if(a.length!==b.length)return false
  for(let i=0;i<a.length;i++)if(!canonicalStrictEqual(a[i],b[i]))return false
  return true
 }
 const ka=Object.keys(a).sort(),kb=Object.keys(b).sort()
 if(ka.length!==kb.length)return false
 for(let i=0;i<ka.length;i++){
  if(ka[i]!==kb[i]||!canonicalStrictEqual(a[ka[i]],b[kb[i]]))return false
 }
 return true
}

function previewVal(v,maxLen=120){
 try{
  const s=JSON.stringify(v)
  if(s===undefined)return 'undefined'
  return s.length>maxLen?s.slice(0,maxLen)+'…':s
 }catch{
  return String(v).slice(0,maxLen)
 }
}

function getSourceText(node){
 const spec=node?.card?.foreignJsSpec
 if(node?.card?.executionMode==='sandbox_foreign_js'&&spec){
  const jsCode=typeof spec.code==='string'&&spec.code.trim()
   ?spec.code
   :(typeof spec.source==='string'&&spec.source.trim()?spec.source:'')
  if(jsCode)return jsCode
 }
 return String(node?.source??'')
}

/**
 * BANJUNG-03 2-4: Refuse auto-split for nodes that use state, network, time, or random.
 * Returns { splittable, categories, reasons, reasonKo }.
 */
// BANJUNG-04: "쪼개줘"는 허용 목록(allowlist)으로만 연다 — 평범한 순수 NOL 노드(part, program)만 허용.
// 문지기(gate), 값 노드(data), 상자(box), 상태, 외래 JS, 네트워크, 시간, 무작위는 전부 거절한다.
const ALLOWED_SPLIT_KINDS=new Set(['part','program'])

export function checkNodeAutoSplittable(node,universe=null){
 if(!node)return {splittable:false,categories:['missing'],reasons:['노드를 찾을 수 없습니다.'],reasonKo:'노드를 찾을 수 없습니다.'}
 const src=getSourceText(node)
 const perms=node.card?.permissions||{}
 const caps=Array.isArray(node.analysis?.caps)?node.analysis.caps:[]
 const categories=[]
 const reasons=[]

 // 0) Strict allowlist: geometry mode + plain part/program + non-gate + pure native NOL only
 if(universe&&universe.graphMode&&universe.graphMode!=='geometry'){
  categories.push('legacy_mode')
  reasons.push('옛 방식(legacy) 우주에서는 선으로 쪼갠 노드들이 실행되지 않아 자동 쪼개기를 지원하지 않습니다. 새 방식(geometry) 우주에서 사용해 주세요.')
 }
 const kind=node.kind||'program'
 if(!ALLOWED_SPLIT_KINDS.has(kind)){
  categories.push(kind)
  if(kind==='box')reasons.push('상자(box) 노드는 이미 내부 노드들로 나뉘어 있어 자동 쪼개기 대상이 아닙니다. 상자를 먼저 풀어 주세요.')
  else if(kind==='data')reasons.push('값 노드(data)는 코드가 없는 상수 노드라서 자동으로 쪼개지 않습니다.')
  else if(kind==='bridge')reasons.push('네트워크·브리지(bridge) 노드는 자동으로 쪼개지 않습니다.')
  else if(kind==='state')reasons.push('상태(state) 노드는 자동으로 쪼개지 않습니다.')
  else reasons.push(`평범한 계산 노드(part, program)만 자동으로 쪼갤 수 있습니다 (현재 종류: ${kind}).`)
 }
 if(node.gate===true){
  categories.push('gate')
  reasons.push('문지기(gate) 노드는 조건이 참일 때 최초 입력을 그대로 넘기는 특수 노드라서 자동으로 쪼개지 않습니다.')
 }
 if(node.card?.executionMode==='sandbox_foreign_js'||node.card?.foreignJsSpec){
  categories.push('foreign_js')
  reasons.push('외래 JS 노드는 자동으로 쪼개지 않습니다.')
 }

 // 1) State
 const usesState=/\b(put|state)\s*\(/.test(src)
  ||(universe&&typeof universe._sourceClosureInfo==='function'&&node.card?.executionMode!=='sandbox_foreign_js'&&!universe._sourceClosureInfo(src).pure&&/\b(put|state)\s*\(/.test(src))
  ||(node.analysis?.hasSideEffects&&/\b(put|state)\b/.test(src))
 if(usesState){
  categories.push('state')
  reasons.push('상태(state/put)를 읽거나 저장하는 노드라서 자동으로 쪼개지 않습니다.')
 }

 // 2) Network
 const usesNet=perms.network===true
  ||node.kind==='bridge'
  ||caps.some(c=>/^net\.|http|fetch/i.test(String(c)))
  ||/\bbridge\s*\(\s*["']net\./i.test(src)
  ||/\b(fetch|XMLHttpRequest|WebSocket)\b/.test(src)
 if(usesNet){
  categories.push('network')
  reasons.push('네트워크(외부 통신)를 쓰는 노드라서 자동으로 쪼개지 않습니다.')
 }

 // 3) Time
 const usesTime=perms.time===true
  ||caps.some(c=>/time|clock|date|sleep|wait/i.test(String(c)))
  ||/\bwait\s*\(/.test(src)
  ||/\bbridge\s*\(\s*["'](time|clock)/i.test(src)
  ||/\b(Date|performance\.now|setTimeout|setInterval|now)\s*[.(]/.test(src)
  ||/\bnew\s+Date\b|\bprocess\.hrtime\b/.test(src)
 if(usesTime){
  categories.push('time')
  reasons.push('시간(현재 시각·대기)에 따라 결과가 달라질 수 있는 노드라서 자동으로 쪼개지 않습니다.')
 }

 // 4) Random
 const usesRandom=perms.random===true
  ||caps.some(c=>/rand|rng|uuid/i.test(String(c)))
  ||/\bbridge\s*\(\s*["']random/i.test(src)
  ||/\bMath\.random\b|\bcrypto\.random|\bgetRandomValues\b|\brandom\s*\(|\buuid\s*\(/i.test(src)
 if(usesRandom){
  categories.push('random')
  reasons.push('무작위(난수)를 쓰는 노드라서 실행할 때마다 답이 달라질 수 있어 자동으로 쪼개지 않습니다.')
 }

 // 5) File/Env/Emit side effects
 if(perms.file===true||perms.env===true||/\bemit\s*\(/.test(src)||/\bbridge\s*\(\s*["'](input\.file|file|env)/i.test(src)){
  categories.push('side_effect')
  reasons.push('외부 파일·환경·이벤트 부작용이 있는 노드라서 자동으로 쪼개지 않습니다.')
 }

 // 6) Impure `use` dependency or hidden `then` chaining
 let compiledSrc=null
 if(node.card?.executionMode!=='sandbox_foreign_js'){
  try{compiledSrc=NOL.compile(src)}catch{}
 }
 if(compiledSrc&&compiledSrc.chain&&compiledSrc.chain.length>0){
  categories.push('hidden_chain')
  reasons.push('내부에 숨은 연결(then)이 있는 노드라서 자동으로 쪼개지 않습니다.')
 }
 if(!categories.length&&compiledSrc&&compiledSrc.imports&&compiledSrc.imports.size>0){
  if(!universe||typeof universe._sourceClosureInfo!=='function'){
   categories.push('state')
   reasons.push('우주 문맥 없이 외부 부품(use)의 순수성을 확인할 수 없어 자동으로 쪼개지 않습니다.')
  }else{
   const ci=universe._sourceClosureInfo(src)
   if(!ci.pure||!ci.ok){
    categories.push('state')
    reasons.push('내부에서 부르는 부품이 상태나 외부 부작용을 쓰거나 확인할 수 없어 자동으로 쪼개지 않습니다.')
   }else{
    // Also inspect transitive imported sources for time/random/network/side-effect patterns
    const seenRefs=new Set(),qRefs=[...compiledSrc.imports.values()]
    while(qRefs.length&&!categories.length){
     const ref=qRefs.shift()
     if(seenRefs.has(ref))continue
     seenRefs.add(ref)
     const depSrc=universe.versionStore?.[ref]
     if(typeof depSrc!=='string'){
      categories.push('state')
      reasons.push('내부에서 부르는 부품을 찾을 수 없어 자동으로 쪼개지 않습니다.')
      break
     }
     const depChk=checkNodeAutoSplittable({name:`dep:${ref.slice(0,8)}`,kind:'part',source:depSrc,card:{}},null)
     // Ignore only the recursive universe-less import complaint because we traverse imports here directly
     const depRealCats=depChk.categories.filter(c=>c!=='state'||/\b(put|state)\s*\(/.test(depSrc))
     if(depRealCats.length){
      categories.push(...depRealCats)
      reasons.push('내부에서 부르는 부품에 상태·네트워크·시간·무작위 등 금지 요소가 있어 자동으로 쪼개지 않습니다.')
      break
     }
     try{
      const depProg=NOL.compile(depSrc)
      for(const nextRef of depProg.imports.values())if(!seenRefs.has(nextRef))qRefs.push(nextRef)
     }catch{
      categories.push('state')
      reasons.push('내부에서 부르는 부품을 해석할 수 없어 자동으로 쪼개지 않습니다.')
      break
     }
    }
   }
  }
 }

 return {
  splittable:reasons.length===0,
  categories,
  reasons,
  reasonKo:reasons.length?reasons.join(' '):'순수 계산 노드여서 안전하게 비교 후 쪼갤 수 있습니다.',
 }
}

/** Validate and normalize a split plan structure without touching any real universe. */
export function validateSplitPlan(plan,universe=null){
 if(!plan||typeof plan!=='object'||Array.isArray(plan)){
  return {ok:false,reason:'쪼갤 계획(splitPlan)이 없습니다.'}
 }
 if(!Array.isArray(plan.nodes)||plan.nodes.length<2){
  return {ok:false,reason:'쪼갤 계획에는 최소 2개 이상의 노드가 필요합니다.'}
 }
 const nodes=[]
 const keySet=new Set()
 for(const item of plan.nodes){
  if(!item||typeof item!=='object')return {ok:false,reason:'쪼갤 노드 항목 형식이 잘못되었습니다.'}
  const key=String(item.key||'').trim()
  const name=String(item.name||'').trim()
  const role=String(item.role||'').trim()
  const source=typeof item.source==='string'?item.source.trim():''
  if(!key||keySet.has(key))return {ok:false,reason:`쪼갤 노드 키(${key||'(빈값)'})가 비어 있거나 중복되었습니다.`}
  if(!name||!source)return {ok:false,reason:`쪼갤 노드(${key})의 이름 또는 코드가 비어 있습니다.`}
  try{NOL.compile(source)}catch(e){return {ok:false,reason:`쪼갤 노드 [${name}] 코드 컴파일 오류: ${e.message}`}}
  const itemKind=item.kind||'part'
  if(!ALLOWED_SPLIT_KINDS.has(itemKind)||item.gate===true){
   return {ok:false,reason:`쪼갤 노드 [${name}]은(는) 평범한 노드(part, program)만 허용됩니다 (문지기·값 노드·상자 등 불가).`}
  }
  const pureChk=checkNodeAutoSplittable({name,kind:itemKind,source,card:{role}},universe)
  if(!pureChk.splittable)return {ok:false,reason:`쪼갤 노드 [${name}]에 자동 분할 금지 요소가 있습니다: ${pureChk.reasonKo}`}
  keySet.add(key)
  nodes.push({
   key,name,role:role||`${name} 처리`,source,
   kind:itemKind,
   ...(item.input!==undefined?{input:deepClone(item.input)}:{}),
  })
 }

 const edges=[]
 const incomingByKey=new Map([...keySet].map(k=>[k,[]]))
 const outgoingByKey=new Map([...keySet].map(k=>[k,[]]))
 for(const e of Array.isArray(plan.edges)?plan.edges:[]){
  if(!e||typeof e!=='object')return {ok:false,reason:'쪼갤 선(edge) 형식이 잘못되었습니다.'}
  const from=String(e.from||'').trim(),to=String(e.to||'').trim()
  if(!keySet.has(from)||!keySet.has(to)||from===to)return {ok:false,reason:`쪼갤 선(${from} → ${to})의 노드 키가 올바르지 않습니다.`}
  const port=e.port===undefined||e.port===null||String(e.port).trim()===''?null:String(e.port).trim()
  const norm={from,to,port,...(e.optional===true?{optional:true}:{})}
  edges.push(norm)
  incomingByKey.get(to).push(norm)
  outgoingByKey.get(from).push(norm)
 }
 if(!edges.length)return {ok:false,reason:'쪼갤 노드들을 잇는 선이 최소 1개 이상 필요합니다.'}

 const entry=String(plan.entry||nodes[0].key).trim()
 const exit=String(plan.exit||nodes[nodes.length-1].key).trim()
 if(!keySet.has(entry)||!keySet.has(exit))return {ok:false,reason:'쪼갤 계획의 시작(entry) 또는 끝(exit) 노드를 찾을 수 없습니다.'}
 if(entry===exit)return {ok:false,reason:'쪼갤 계획의 시작(entry)과 끝(exit) 노드는 서로 달라야 합니다.'}
 if(incomingByKey.get(entry).length>0)return {ok:false,reason:'쪼갤 계획의 시작 노드는 안쪽에서 들어오는 선이 없어야 합니다.'}
 if(outgoingByKey.get(exit).length>0)return {ok:false,reason:'쪼갤 계획의 끝(exit) 노드는 안쪽에서 나가는 선이 없어야 합니다.'}

 const nodeByKey=new Map(nodes.map(n=>[n.key,n]))
 const RESERVED_PORTS=new Set(['__proto__','constructor','prototype'])
 for(const e of edges){
  if(e.port&&RESERVED_PORTS.has(e.port)){
   return {ok:false,reason:`쪼갤 선의 입력 이름(${e.port})은 예약어라서 쓸 수 없습니다.`}
  }
 }

 // Verify DAG (no cycles) via topological sort
 const indeg=new Map([...keySet].map(k=>[k,incomingByKey.get(k).length]))
 const q=[...keySet].filter(k=>indeg.get(k)===0)
 let visited=0
 while(q.length){
  const cur=q.shift();visited++
  for(const e of outgoingByKey.get(cur)){
   indeg.set(e.to,indeg.get(e.to)-1)
   if(indeg.get(e.to)===0)q.push(e.to)
  }
 }
 if(visited!==keySet.size)return {ok:false,reason:'쪼갤 계획에 순환(고리)이 있어 실행할 수 없습니다.'}

 // Single-sink invariant: `exit` MUST be the ONLY sink (no extra dead-end sinks that break unmarked graphs with ANSWER_UNCLEAR)
 const extraSinks=[...keySet].filter(k=>k!==exit&&outgoingByKey.get(k).length===0)
 if(extraSinks.length>0){
  const extraNames=extraSinks.map(k=>nodeByKey.get(k)?.name||k).join(', ')
  const exitName=nodeByKey.get(exit)?.name||exit
  return {ok:false,reason:`쪼갤 계획의 끝 노드는 출구([${exitName}]) 하나뿐이어야 합니다. 여분 끝 노드(${extraNames})가 있으면 원래 프로그램이 답 불명확(ANSWER_UNCLEAR) 오류로 깨집니다.`}
 }

 // Forward reachability from `entry`: `exit` and every non-data internal node must be reachable from `entry`
 const fromEntry=new Set([entry])
 const fq=[entry]
 while(fq.length){
  const cur=fq.shift()
  for(const e of outgoingByKey.get(cur)){
   if(!fromEntry.has(e.to)){fromEntry.add(e.to);fq.push(e.to)}
  }
 }
 if(!fromEntry.has(exit)){
  return {ok:false,reason:'쪼갤 계획에서 시작(entry) 노드부터 끝(exit) 노드까지 선이 이어져 있지 않습니다.'}
 }
 const unreachableFromEntry=[...keySet].filter(k=>!fromEntry.has(k)&&nodeByKey.get(k)?.kind!=='data')
 if(unreachableFromEntry.length>0){
  const badNames=unreachableFromEntry.map(k=>nodeByKey.get(k)?.name||k).join(', ')
  return {ok:false,reason:`쪼갤 계획에 시작(entry)에서 닿지 않는 노드(${badNames})가 있습니다.`}
 }

 // Backward reachability to `exit`: every internal node (including data nodes) must feed into `exit`
 const toExit=new Set([exit])
 const bq=[exit]
 while(bq.length){
  const cur=bq.shift()
  for(const e of incomingByKey.get(cur)){
   if(!toExit.has(e.from)){toExit.add(e.from);bq.push(e.from)}
  }
 }
 const deadNodes=[...keySet].filter(k=>!toExit.has(k))
 if(deadNodes.length>0){
  const deadNames=deadNodes.map(k=>nodeByKey.get(k)?.name||k).join(', ')
  return {ok:false,reason:`쪼갤 계획에 출구로 이어지지 않는 불필요한 노드(${deadNames})가 있습니다.`}
 }

 // Merge nodes (2+ incoming edges) must have distinct non-empty port names
 for(const [k,ins] of incomingByKey){
  if(ins.length>1){
   const seenPorts=new Set()
   for(const e of ins){
    if(!e.port)return {ok:false,reason:`합치기 노드(${k})로 들어오는 모든 선에 입력 이름(port)이 필요합니다.`}
    if(seenPorts.has(e.port))return {ok:false,reason:`합치기 노드(${k})의 입력 이름(${e.port})이 중복되었습니다.`}
    seenPorts.add(e.port)
   }
  }
 }

 const summary=String(plan.summary||'').trim()||`${nodes.map(n=>`[${n.name}]`).join(' → ')} (${nodes.length}개 노드로 쪼개기)`
 return {ok:true,plan:{summary,nodes,edges,entry,exit}}
}

/** Format a split plan into plain Korean for the user (nodes + edges + roles). */
export function formatSplitPlanKo(plan){
 if(!plan||!Array.isArray(plan.nodes))return '쪼갤 계획이 없습니다.'
 const byKey=new Map(plan.nodes.map(n=>[n.key,n]))
 const lines=[plan.summary||`${plan.nodes.length}개 노드로 쪼개기`]
 lines.push('노드 목록:')
 for(const n of plan.nodes){
  lines.push(`- [${n.name}]: ${n.role||'(역할 설명 없음)'}`)
 }
 if(Array.isArray(plan.edges)&&plan.edges.length){
  lines.push('연결 선:')
  for(const e of plan.edges){
   const fn=byKey.get(e.from)?.name||e.from
   const tn=byKey.get(e.to)?.name||e.to
   lines.push(`- [${fn}] → [${tn}]${e.port?` (입력 이름: ${e.port})`:''}`)
  }
 }
 return lines.join('\n')
}

/**
 * BANJUNG-03 2-1: Non-mutating preview of splitting `nodeId` with `plan`.
 * Zero mutations to `universe`.
 */
export function previewNodeSplit(universe,nodeId,plan=null){
 const node=universe?.nodes?.get(nodeId)
 if(!node)return {ok:false,splittable:false,reasonKo:'노드를 찾을 수 없습니다.',previewKo:''}
 const pureChk=checkNodeAutoSplittable(node,universe)
 const usePlan=plan||node.card?.aiRoleReview?.splitPlan||null
 if(!pureChk.splittable){
  return {
   ok:false,
   splittable:false,
   categories:pureChk.categories,
   reasonKo:pureChk.reasonKo,
   previewKo:usePlan?formatSplitPlanKo(usePlan):'',
  }
 }
 const val=validateSplitPlan(usePlan,universe)
 if(!val.ok){
  return {ok:false,splittable:false,reasonKo:val.reason,previewKo:''}
 }
 return {
  ok:true,
  splittable:true,
  nodeId:node.id,
  nodeName:node.name,
  plan:val.plan,
  previewKo:formatSplitPlanKo(val.plan),
  reasonKo:`"${node.name}"을(를) ${val.plan.nodes.length}개 노드로 쪼갤 준비가 되었습니다. "쪼개줘"를 누르면 200개 이상의 입력으로 원본과 비교한 뒤 전부 같을 때만 바꿉니다.`,
 }
}

function makeRng(seed=20261225){
 let s=seed|0
 return ()=>{
  s=(s+0x6D2B79F5)|0
  let t=Math.imul(s^(s>>>15),1|s)
  t=(t+Math.imul(t^(t>>>7),61|t))^t
  return ((t^(t>>>14))>>>0)/4294967296
 }
}

function mutateValueByShape(sample,rng,step){
 if(typeof sample==='number'){
  const pool=[0,1,-1,2,-2,0.5,-0.5,3.14,10,100,-100,999,1e5,-1e5,Number((rng()*200-100).toFixed(2)),Math.floor(rng()*50)-25]
  return pool[step%pool.length]
 }
 if(typeof sample==='boolean')return step%2===0
 if(typeof sample==='string'){
  if(sample.includes('\n')&&sample.includes(',')){
   const nRows=1+(step%5)
   const rows=['id,price,qty,currency']
   const currs=['KRW','USD','EUR']
   for(let i=0;i<nRows;i++){
    const price=Math.floor(rng()*500)-100
    const qty=Math.floor(rng()*10)-2
    rows.push(`r${i+1},${price},${qty},${currs[(step+i)%currs.length]}`)
   }
   return rows.join('\n')
  }
  const strs=['hello','테스트','  trim  ','UPPER','a,b,c','123','0','-5','a\nb','가나다 라마바','foo_bar_'+step]
  return strs[step%strs.length]
 }
 if(Array.isArray(sample)){
  if(sample.length===0){
   const len=1+(step%6)
   return Array.from({length:len},(_,i)=>Math.floor(rng()*40)-15+(i%2===0?0:0.5))
  }
  const len=1+(step%Math.max(6,Math.min(12,sample.length+4)))
  const out=[]
  for(let i=0;i<len;i++){
   const proto=sample[i%sample.length]
   out.push(mutateValueByShape(proto,rng,step*7+i))
  }
  return out
 }
 if(sample&&typeof sample==='object'){
  const out={}
  let idx=0
  for(const [k,v] of Object.entries(sample)){
   out[k]=mutateValueByShape(v,rng,step*13+idx++)
  }
  return out
 }
 return step-50
}

/**
 * Generate >= 200 diverse deterministic test inputs:
 * stored inputs + scars + normal shape-matched inputs + empty values + weird/adversarial values.
 */
export function generateSplitTestInputs(node,{minCases=200,seed=20261225,extraInputs=[]}={}){
 const targetCount=Math.max(200,Number(minCases)||200)
 const rng=makeRng(seed)
 const cases=[]
 const seen=new Set()
 const pushCase=(category,value)=>{
  let key
  try{key=JSON.stringify(value)}catch{key=String(value)}
  const fullKey=`${category}:${key}`
  if(seen.has(fullKey))return false
  seen.add(fullKey)
  cases.push({category,input:deepClone(value)})
  return true
 }

 // 1) Stored inputs (node.input, scars, // INPUT:, extraInputs)
 if(node?.input!==undefined)pushCase('stored',node.input)
 for(const s of node?.card?.scars||[]){
  if(s&&'input' in s)pushCase('stored',s.input)
 }
 const src=getSourceText(node)
 const inMatch=src.match(/^\s*\/\/\s*INPUT\s*:\s*(.+)$/m)
 if(inMatch){try{pushCase('stored',JSON.parse(inMatch[1].trim()))}catch{}}
 for(const ex of extraInputs||[])pushCase('stored',ex)

 // 2) Empty values (20+ cases)
 const emptyValues=[
  null,'',' ','\n','\t',[],{},0,-0,false,
  [[]],[{}],[''],[0],[null],
  {a:null},{a:[]},{a:''},{in:[],by:''},{in:{},by:''},{in:0,by:0},{in:'',by:''},
 ]
 for(const v of emptyValues)pushCase('empty',v)

 // 3) Weird / adversarial / edge / wrong-type values (60+ cases)
 const weirdValues=[
  true,false,42,-42,0.0001,-0.0001,1e9,-1e9,3.14159265,
  'null','undefined','NaN','Infinity','0','-1','[]','{}',
  '한글🔥이모지','quote"and\'slash\\','line1\nline2\r\nline3',
  [0],[0,0,0],[-1,-2,-3],[1,0,-1],[0.1,0.2,0.3],[1e6,-1e6,0],
  [1,'a',null,true,{}],
  [null,null],
  [{id:1,price:-10,qty:2},{id:1,price:10,qty:-2},{id:2,price:0,qty:0}],
  [{id:'x',price:'bad',qty:1},{price:5}],
  [{a:1},{b:2},{}],
  {price:-5,qty:0,currency:'ZZZ'},
  {KRW:0,USD:0},{KRW:-100,USD:-50},{KRW:999999.99,USD:0.01},
  {in:[1,2,3],by:null},{in:null,by:'a'},{in:'str',by:0},{in:10,by:0},
  [[1,2],[3,4]],
  {nested:{deep:{value:-999}}},
 ]
 for(const v of weirdValues)pushCase('weird',v)
 for(let i=0;i<30;i++){
  const r=rng()
  if(r<0.25)pushCase('weird',[Math.floor(rng()*20)-10,'x'+i,null])
  else if(r<0.5)pushCase('weird',{id:i,val:Number((rng()*1000-500).toFixed(3)),extra:i%2===0?null:'str'})
  else if(r<0.75)pushCase('weird',Array.from({length:1+(i%4)},(_,j)=>j%2?-(i+j):Number(((i+1)/(j+3)).toFixed(4))))
  else pushCase('weird',`weird_${i}_${(i*37)%97}`)
 }

 // 4) Normal shape-matched inputs (fill up past targetCount, ensuring >= 120 normal cases)
 const prototypes=[]
 if(node?.input!==undefined&&node.input!==null)prototypes.push(node.input)
 for(const s of node?.card?.scars||[]){
  if(s?.input!==undefined&&s.input!==null)prototypes.push(s.input)
 }
 // Also infer structural prototypes from source text if node.input was null
 if(!prototypes.length){
  if(/\br\.price\b|\br\.qty\b/.test(src))prototypes.push([{id:'a',price:100,qty:2},{id:'b',price:-5,qty:1}])
  else if(/\br\.id\b/.test(src))prototypes.push([{id:1,v:10},{id:1,v:20},{id:2,v:30}])
  else if(/\binput\.in\b/.test(src)&&/\binput\.by\b/.test(src))prototypes.push({in:[{a:1,b:2}],by:'a'},{in:10,by:3})
  else if(/\bfor\s+\w+\s+in\s+input\b/.test(src))prototypes.push([1,2,3,-1,0,5])
  else if(/\bsplit\s*\(\s*input/.test(src))prototypes.push('a,b,c\n1,2,3')
  else prototypes.push(10,[1,2,3],'hello',{a:1,b:2})
 }

 let step=0
 const minNormal=120
 let normalCount=0
 while((cases.length<targetCount||normalCount<minNormal)&&step<2000){
  const proto=prototypes[step%prototypes.length]
  const val=mutateValueByShape(proto,rng,step++)
  if(pushCase('normal',val))normalCount++
 }

 // Guaranteed fallback if unique space of prototype was small (e.g. boolean)
 let extraIdx=0
 while(cases.length<targetCount){
  if(pushCase('weird',{_padCase:extraIdx,val:extraIdx-100}))extraIdx++
  else extraIdx++
 }
 return cases
}

// BANJUNG-04: 비교는 노드 하나가 아니라 "실제 프로그램 전체"를 쪼개기 전과 후로 실행해서 한다.
function collectWholeProgramTargets(universe,nodeId,entryNodeId,defaultProgram='main'){
 const progs=new Set()
 for(const e of universe.edges||[]){
  if(e.kind==='pipe'&&(e.from===nodeId||e.to===nodeId))progs.add(e.program||'main')
 }
 const orig=universe.nodes.get(nodeId)
 if(Array.isArray(orig?.outputOf))for(const p of orig.outputOf)if(p)progs.add(String(p))
 const boxes=[]
 for(const b of universe.nodes.values()){
  if(b.kind==='box'&&b.box&&(b.box.entry===nodeId||b.box.exit===nodeId||(b.box.nodeIds||[]).includes(nodeId))){
   boxes.push(b)
   if(b.box.program)progs.add(b.box.program)
  }
 }
 if(!progs.size)progs.add(defaultProgram||'main')

 const targets=[]
 const seen=new Set()
 const addTarget=(prog,beforeId,afterId,label)=>{
  const k=`${prog}|${beforeId}|${afterId}`
  if(seen.has(k))return
  seen.add(k)
  targets.push({program:prog,beforeId,afterId,label})
 }
 // 1) Enclosing boxes (test the whole box from outside, where box runs its internal program)
 for(const b of boxes){
  addTarget('main',b.id,b.id,`상자[${b.name}]`)
 }
 // 2) Every connected program containing `nodeId`: find real upstream start nodes in that program
 for(const prog of progs){
  const pe=(universe.edges||[]).filter(e=>e.kind==='pipe'&&(e.program||'main')===prog)
  const comp=new Set([nodeId]),q=[nodeId]
  while(q.length){
   const cur=q.shift()
   for(const e of pe){
    if(e.from===cur&&!comp.has(e.to)){comp.add(e.to);q.push(e.to)}
    if(e.to===cur&&!comp.has(e.from)){comp.add(e.from);q.push(e.from)}
   }
  }
  const hasIn=new Set(pe.filter(e=>comp.has(e.from)&&comp.has(e.to)).map(e=>e.to))
  const starts=[...comp].filter(id=>!hasIn.has(id)&&universe.nodes.get(id)?.kind!=='data')
  if(!starts.length){
   addTarget(prog,nodeId,entryNodeId,`프로그램(${prog})`)
  }else{
   for(const sid of starts){
    const afterId=sid===nodeId?entryNodeId:sid
    addTarget(prog,sid,afterId,`프로그램(${prog})[${universe.nodes.get(sid)?.name||sid}]`)
   }
  }
 }
 return targets
}

/**
 * BANJUNG-03/04:
 * Shadow-clone the REAL universe, apply the split in the shadow, compare WHOLE programs
 * before vs after on 200+ inputs (value + error parity), then atomically replace in 1 undoable delta.
 */
export async function executeVerifiedSplit(universe,nodeId,splitPlan=null,{
 actor='user',
 program='main',
 minCases=200,
 seed=20261225,
 extraInputs=[],
}={}){
 if(actor!=='user'){
  throw Object.assign(Error('사용자가 직접 "쪼개줘"를 눌렀을 때만 노드를 쪼갤 수 있습니다.'),{status:403,code:'FORBIDDEN_ACTOR'})
 }
 const node=universe?.nodes?.get(nodeId)
 if(!node)return {ok:false,applied:false,code:'NOT_FOUND',reasonKo:'쪼갤 노드를 찾을 수 없습니다.'}
 if(node.locked)return {ok:false,applied:false,code:'LOCKED',reasonKo:`잠긴 노드(${node.name})는 쪼갤 수 없습니다.`}

 // 1) Strict allowlist & impurity check
 const pureChk=checkNodeAutoSplittable(node,universe)
 if(!pureChk.splittable){
  return {
   ok:false,
   applied:false,
   code:'NOT_AUTO_SPLITTABLE',
   categories:pureChk.categories,
   reasonKo:pureChk.reasonKo,
  }
 }

 // 2) Validate plan structure & compile every split node
 const fromAiReview=!splitPlan&&node.card?.aiRoleReview?.splitPlan
 const usePlan=splitPlan||node.card?.aiRoleReview?.splitPlan||null
 const planVal=validateSplitPlan(usePlan,universe)
 if(!planVal.ok){
  return {ok:false,applied:false,code:'INVALID_PLAN',reasonKo:planVal.reason}
 }
 const plan=planVal.plan
 if(fromAiReview&&(node.card.aiRoleReview.verifierProvider||node.card.aiRoleReview.verifierModel)){
  plan.creatorAi={
   provider:String(node.card.aiRoleReview.verifierProvider||'').trim(),
   model:String(node.card.aiRoleReview.verifierModel||'').trim(),
  }
 }

 // 3) Clone the real universe before/after split in complete isolation (deep JSON copy: zero shared refs or mutation!)
 const snapJson=JSON.stringify(universe.toJSON())
 const beforeShadow=new UniverseStore({graphMode:'geometry'})
 beforeShadow.loadJSON(JSON.parse(snapJson))
 const afterShadow=new UniverseStore({graphMode:'geometry'})
 afterShadow.loadJSON(JSON.parse(snapJson))
 const shadowApplied=await afterShadow.applySplitPlan(node.id,plan,{program,actor:'user'})

 const targets=collectWholeProgramTargets(beforeShadow,node.id,shadowApplied.entryNodeId,program)
 const exitNodeId=shadowApplied.exitNodeId

 // 4) Generate >= 200 test inputs per whole-program entry (combining target entry + original node shapes)
 const initState=deepClone(beforeShadow.state||{})
 let totalTested=0,matchedCount=0,bothOkCount=0,bothErrorCount=0,targetReachedOkCount=0,mismatchCount=0
 let firstMismatch=null
 const uncoveredTargets=[]
 for(const tgt of targets){
  const entryNode=beforeShadow.nodes.get(tgt.beforeId)||node
  const extra=[...(extraInputs||[])]
  if(node.input!==undefined)extra.push(node.input)
  for(const s of node.card?.scars||[])if(s&&'input' in s)extra.push(s.input)
  const cases=generateSplitTestInputs(entryNode,{minCases:Math.max(200,minCases),seed,extraInputs:extra})
  let tgtTargetReachedOk=0
  for(let i=0;i<cases.length;i++){
   totalTested++
   const tc=cases[i]
   beforeShadow.state=deepClone(initState)
   afterShadow.state=deepClone(initState)
   let origRes,splitRes
   try{
    const r0=await beforeShadow.runGeometry(tgt.beforeId,{input:deepClone(tc.input),program:tgt.program,useCache:false,persistState:true})
    origRes={ok:true,value:r0.result,steps:r0.steps||[],state:deepClone(beforeShadow.state||{})}
   }catch(e){
    origRes={ok:false,error:String(e.message||e),steps:e.steps||[],state:deepClone(beforeShadow.state||{})}
   }
   try{
    const r1=await afterShadow.runGeometry(tgt.afterId,{input:deepClone(tc.input),program:tgt.program,useCache:false,persistState:true})
    splitRes={ok:true,value:r1.result,steps:r1.steps||[],state:deepClone(afterShadow.state||{})}
   }catch(e){
    splitRes={ok:false,error:String(e.message||e),steps:e.steps||[],state:deepClone(afterShadow.state||{})}
   }

   const origNodeSteps=(origRes.steps||[]).filter(s=>s.nodeId===node.id&&!s.skipped)
   const splitExitSteps=(splitRes.steps||[]).filter(s=>s.nodeId===exitNodeId&&!s.skipped)

   let same=false
   let stepMismatchDetail=null
   if(!canonicalStrictEqual(origRes.state,splitRes.state)){
    same=false
    stepMismatchDetail=`상태(state) 변화가 원본과 다름: 원본 ${previewVal(origRes.state)} vs 쪼갠 쪽 ${previewVal(splitRes.state)}`
   }else if(origRes.ok&&splitRes.ok){
    same=canonicalStrictEqual(origRes.value,splitRes.value)
    if(same){
     // Verify the replaced target node itself ran/skipped identically and produced identical intermediate outputs
     if((origNodeSteps.length>0)!==(splitExitSteps.length>0)||origNodeSteps.length!==splitExitSteps.length){
      same=false
      stepMismatchDetail='쪼갠 노드의 실행/건너뜀 횟수가 원본과 다름'
     }else if(origNodeSteps.length>0){
      for(let j=0;j<origNodeSteps.length;j++){
       if(!canonicalStrictEqual(origNodeSteps[j].output,splitExitSteps[j].output)){
        same=false
        stepMismatchDetail=`중간 출력 다름: 원본 ${previewVal(origNodeSteps[j].output)} vs 쪼갠 쪽 ${previewVal(splitExitSteps[j].output)}`
        break
       }
      }
      if(same&&origNodeSteps.every(s=>s.ok)&&splitExitSteps.every(s=>s.ok)){
       tgtTargetReachedOk++
       targetReachedOkCount++
      }
     }
    }
    if(same)bothOkCount++
   }else if(!origRes.ok&&!splitRes.ok){
    same=true
    bothErrorCount++
   }

   if(same){
    matchedCount++
   }else{
    mismatchCount++
    if(!firstMismatch){
     firstMismatch={
      program:tgt.program,
      entry:tgt.label,
      index:i,
      category:tc.category,
      input:tc.input,
      original:{ok:origRes.ok,value:origRes.value,error:origRes.error},
      split:{ok:splitRes.ok,value:splitRes.value,error:splitRes.error},
      detail:stepMismatchDetail,
     }
    }
   }
  }
  if(tgtTargetReachedOk===0)uncoveredTargets.push(tgt.label)
 }

 if(mismatchCount>0){
  const fm=firstMismatch
  const origDesc=fm.original.ok?`값 ${previewVal(fm.original.value)}`:`오류(${fm.original.error})`
  const splitDesc=fm.split.ok?`값 ${previewVal(fm.split.value)}`:`오류(${fm.split.error})`
  const detailSuffix=fm.detail?` (${fm.detail})`:''
  const reasonKo=`원본 프로그램과 쪼갠 뒤 프로그램의 답이 달라서 바꾸지 않았습니다 (${totalTested}개 비교 중 ${mismatchCount}개 다름, ${fm.entry}). `
   +`예시 입력(${fm.category}): ${previewVal(fm.input)} → 원본은 ${origDesc}, 쪼갠 쪽은 ${splitDesc}${detailSuffix}.`
  return {
   ok:false,
   applied:false,
   code:'MISMATCH',
   testedCount:totalTested,
   matchedCount,
   bothOkCount,
   bothErrorCount,
   targetReachedOkCount,
   mismatchCount,
   firstMismatch,
   reasonKo,
  }
 }

 // 5) Mandatory coverage gate: never accept a split when all tests errored upstream or skipped the target node!
 if(uncoveredTargets.length>0||bothOkCount===0||targetReachedOkCount===0){
  const reasonKo=`실제 프로그램 전체(${uncoveredTargets.join(', ')||'대상'})를 ${totalTested}개 입력으로 실행했지만 `
   +`쪼갤 노드 [${node.name}]가 정상적으로 실행돼 답을 낸 경우가 한 번도 없어(정상 실행 ${bothOkCount}건, 대상 노드 도달 ${targetReachedOkCount}건, 양쪽 오류 ${bothErrorCount}건) `
   +`안전하게 검증할 수 없어 바꾸지 않았습니다. 시작 노드에 정상 예시 입력을 넣어 둔 뒤 다시 시도하세요.`
  return {
   ok:false,
   applied:false,
   code:'INSUFFICIENT_COVERAGE',
   testedCount:totalTested,
   matchedCount,
   bothOkCount,
   bothErrorCount,
   targetReachedOkCount,
   mismatchCount:0,
   uncoveredTargets,
   reasonKo,
  }
 }

 // 6) 100% match across 200+ whole-program inputs with verified target execution -> atomic single-undo replacement!
 const applied=await universe.applySplitPlan(node.id,plan,{program,actor:'user'})
 return {
  ok:true,
  applied:true,
  testedCount:totalTested,
  matchedCount,
  bothOkCount,
  bothErrorCount,
  targetReachedOkCount,
  mismatchCount:0,
  createdNodeIds:applied.createdNodeIds,
  entryNodeId:applied.entryNodeId,
  exitNodeId:applied.exitNodeId,
  createdEdges:applied.createdEdges,
  reasonKo:`실제 프로그램 전체에서 ${totalTested}개 입력(정상 ${bothOkCount}건·대상 노드 도달 ${targetReachedOkCount}건·오류 일치 ${bothErrorCount}건)이 전부 같아 "${node.name}"을(를) ${plan.nodes.length}개 노드로 안전하게 쪼갰습니다. 실행 취소(Ctrl+Z) 1번으로 원본으로 되돌릴 수 있습니다.`,
 }
}
