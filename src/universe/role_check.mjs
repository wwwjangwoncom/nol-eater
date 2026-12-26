// BANJUNG-02 + BANJUNG-03:
// - BANJUNG-02 rule preserved intact: machines NEVER emit 'pass' or attach '1node1role'.
//   Machine verdicts are ONLY two:
//   * fail ("여러 역할"): clear evidence (empty role, 2+ sentences, clear chaining/2+ actions, 2+ state keys)
//   * needs_human ("사람 확인 필요"): everything else (with short plain-Korean suspicions if any)
// - '1node1role' is attached ONLY when a human explicitly confirms via confirmNodeRole (actor === 'user').
// - BANJUNG-03 builds on top: 3-way confirmation display:
//   * "사람이 확인함" (confirmState: 'human', tag: '1node1role', field: card.roleConfirm)
//   * "AI가 확인함"   (confirmState: 'ai',    tag: 'ai_1node1role', field: card.aiRoleConfirm)
//   * "아직 확인 안 함" (confirmState: 'none', no confirmation tag)
// - AI confirmation is NEVER stored or displayed as human confirmation (separate tag, field, label, confirmedByHuman=false).
// - Both confirmations are bound to (role sentence + node address) and auto-clear if either changes.
import {NOL} from '../engine/runtime.mjs'

export const ROLE_TAG='1node1role'
export const AI_ROLE_TAG='ai_1node1role'
export const CONFIRM_LABELS={human:'사람이 확인함',ai:'AI가 확인함',none:'아직 확인 안 함'}
export const ROLE_LABELS={
 fail:'여러 역할',
 needs_human:'사람 확인 필요',
 confirmed:'1노드 1역할 (사람 확인)',
 ai_confirmed:'AI가 확인함',
}
const VERDICT_TAGS={fail:'여러 역할',needs_human:'사람 확인 필요'}
const ALL_ROLE_TAGS=new Set([ROLE_TAG,AI_ROLE_TAG,...Object.values(VERDICT_TAGS)])

// Particles/nouns ending in 다 are excluded when counting Korean sentence predicates.
const NOT_VERB_DA=new Set(['보다','마다','다','더다','함께다'])
const CHAIN_WORD_RX=/(그리고|그런\s*다음|그\s*다음|그다음|동시에|또한|뿐\s*아니라|→|->|;|\band\b|\bthen\b)/i

// Clear Korean chaining markers (sequence words and connective verb endings).
// Used ONLY to detect clear multi-role evidence (fail) or note suspicions (needs_human) — never to auto-pass.
const TEMPORAL=new Set(['뒤','후','다음','이후','직후','다음에','뒤에','후에','이후에','전에','동안','동안에','채','채로','김에','뒤로','다음으로','그다음','그후','그뒤'])
const GLUED_TEMPORAL_OK=new Set(['기후','오후','최후','배후','전후','앞뒤','왕후','황후','제후','선후','향후'])
const HAE_NOUNS=new Set(['해','이해','피해','방해','손해','올해','새해','매해','동해','서해','남해','연해','침해','오해','훼해','지난해','첫해','분해'])
const GO_NOUNS=new Set(['재고','창고','광고','참고','보고','최고','사고','원고','잔고','금고','경고','신고','출고','입고','고고','공고','마감고','적재고','안전재고'])
const EO_NOUNS=new Set(['단어','언어','용어','국어','영어','한국어','외국어','상어','연어','문어','방어','고어','속어','은어','숭어','붕어','목어','중국어','일본어','독어','불어'])
const REO_NOUNS=new Set(['달러','컬러','셀러','롤러','콜라','볼러','칼라','홀라','탈라','쿨러','필러','딜러','킬러'])
const WO_NOUNS=new Set(['타워','파워','샤워'])
const NAE_NOUNS=new Set(['내','이내','안내','실내','시내','국내','기내','교내','관내','사내','차내','역내','원내'])

const KNOWN_PROVIDER_TAGS=new Map([
 ['gemini','Gemini'],
 ['google','Gemini'],
 ['claude','Claude'],
 ['anthropic','Claude'],
 ['gpt','GPT'],
 ['openai','GPT'],
 ['custom','Custom'],
 ['mock','Mock'],
])

function syl(ch){
 const c=ch?ch.charCodeAt(0)-0xAC00:-1
 if(c<0||c>11171)return null
 return {jung:Math.floor(c/28)%21,jong:c%28}
}
// vowels: 0 ㅏ 1 ㅐ 4 ㅓ 6 ㅕ 9 ㅘ 10 ㅙ 14 ㅝ
const A_EO_VOWELS=new Set([0,1,4,6,9,10,14])

/** Classify one word before the predicate. Returns null, {kind:'fail',why}, or {kind:'unsure',why}. */
function classifyWord(raw){
 const comma=/,$/.test(raw)
 const w=raw.replace(/[()[\]{}"'“”‘’.,]/g,'')
 if(!w||!/[가-힣]$/.test(w))return null
 const last=w.at(-1),prev=w.length>1?w.at(-2):''
 const ps=syl(prev)
 if(TEMPORAL.has(w))return {kind:'fail',why:`"${w}" — 한 동작 뒤에 다른 동작이 이어짐`}
 if(/[가-힣](후|뒤)(에|로)?$/.test(w)&&!GLUED_TEMPORAL_OK.has(w.replace(/(에|로)$/,'')))return {kind:'fail',why:`"${w}" — 한 동작 뒤에 다른 동작이 이어짐`}
 if(comma&&/(기|하기|음|함)$/.test(w))return {kind:'fail',why:`"${w}," — 동작을 쉼표로 나열함`}
 if(/(하고|하며|하면서|하여|해서|하다가|하자마자|하고서)$/.test(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(last==='해'&&!HAE_NOUNS.has(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(/(이고|이며|이면서|거나)$/.test(w))return {kind:'unsure',why:`"${w}" — 두 가지 일을 잇는 말일 수 있음`}
 if(/(면서|며)$/.test(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(/(다가|자마자)$/.test(w)&&w.length>2)return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(/고(서)?$/.test(w)&&w.length>=2&&!GO_NOUNS.has(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(last==='서'&&ps&&ps.jong===0&&A_EO_VOWELS.has(ps.jung))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if((last==='아'||last==='어')&&ps&&ps.jong!==0&&!EO_NOUNS.has(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if((last==='러'||last==='라')&&ps&&ps.jong===8&&!REO_NOUNS.has(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(/[눠꿔줘둬춰뤄봐돼쳐켜펴져껴셔]$/.test(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(last==='워'&&!WO_NOUNS.has(w))return {kind:'fail',why:`"${w}" — 동작을 이어 붙이는 말`}
 if(/[려겨혀여뎌텨]$/.test(w)&&w.length>=2)return {kind:'unsure',why:`"${w}" — 동작을 이어 붙이는 말일 수 있음`}
 if(last==='내'&&!NAE_NOUNS.has(w))return {kind:'unsure',why:`"${w}" — 동작을 이어 붙이는 말일 수 있음`}
 if(comma)return {kind:'unsure',why:`"${w}," — 여러 일이나 결과를 나열한 것일 수 있음`}
 return null
}

function sentences(role){
 return role.split(/(?<=[.!?。])\s+|\n+/).map(s=>s.trim()).filter(Boolean)
}

function verbTokens(sentence){
 // "갈래마다", "그것보다": 마다/보다 are particles glued to a noun, not predicates
 return sentence.replace(/[.!?。]$/,'').split(/\s+/).filter(t=>/[가-힣]다$/.test(t)&&!NOT_VERB_DA.has(t)&&!/[가-힣](마다|보다)$/.test(t))
}

// Code-side signals (independent of the role sentence).
function codeSignals(node){
 const out={stateKeys:[],uses:0,fns:0,loops:0,compiled:true,bundledHelpers:0,foreign:false}
 const spec=node?.card?.foreignJsSpec
 if(node?.card?.executionMode==='sandbox_foreign_js'){
  out.foreign=true
  out.bundledHelpers=Number.isInteger(spec?.bundledHelpers)?spec.bundledHelpers:0
  return out
 }
 const src=typeof node?.source==='string'?node.source:''
 const keys=new Set()
 for(const m of src.matchAll(/\bput\s*\(\s*"([^"]*)"/g))keys.add(m[1])
 out.stateKeys=[...keys]
 try{
  const c=NOL.compile(src||'return input')
  out.uses=c.imports.size
  out.fns=c.fns.size
  // a loop is a backward jump in the compiled code (for-in, C-style for, while); test blocks are not counted
  const backJumps=code=>(code||[]).filter((ins,i)=>ins[0]==='JUMP'&&Number.isInteger(ins[1])&&ins[1]<=i).length
  out.loops=backJumps(c.main)+[...c.fns.values()].reduce((a,f)=>a+backJumps(f.code),0)
 }catch{out.compiled=false}
 return out
}

const DEFAULT_NEEDS_HUMAN_REASON='기계는 한 가지 일인지 증명하지 못함 — 사람이 확인 필요'

/** Normalize provider name to canonical family for creator-vs-verifier equality checks. */
export function normalizeAiProvider(raw){
 const s=String(raw??'').trim().toLowerCase()
 if(!s||s==='모름'||s==='unknown')return ''
 if(s==='google'||s==='gemini'||s.startsWith('gemini'))return 'gemini'
 if(s==='anthropic'||s==='claude'||s.startsWith('claude'))return 'claude'
 if(s==='openai'||s==='gpt'||s.startsWith('gpt')||s.startsWith('o1')||s.startsWith('o3')||s.startsWith('o4'))return 'gpt'
 return s
}

export function normalizeAiModel(raw){
 const s=String(raw??'').trim().toLowerCase()
 if(!s||s==='모름'||s==='unknown')return ''
 return s
}

/** Return the creator AI ({provider, model}) of a node if known, or null if unknown ("모름"). */
export function getNodeCreatorAi(node){
 const ca=node?.card?.provenance?.creatorAi
 if(ca&&typeof ca==='object'){
  const provider=String(ca.provider||'').trim()
  const model=String(ca.model||'').trim()
  if(provider||model)return {provider:provider||'',model:model||''}
 }else if(typeof ca==='string'&&ca.trim()&&ca.trim()!=='모름'&&ca.trim().toLowerCase()!=='unknown'){
  const parts=ca.trim().split('/')
  return {provider:parts[0].trim(),model:(parts[1]||'').trim()}
 }
 const tags=Array.isArray(node?.tags)?node.tags.map(t=>String(t).toLowerCase()):[]
 if(tags.includes('ai-generated')){
  for(const t of tags){
   if(KNOWN_PROVIDER_TAGS.has(t))return {provider:KNOWN_PROVIDER_TAGS.get(t),model:''}
  }
 }
 return null
}

/** Format a creator AI record for human display (returns '모름' when unknown). */
export function formatAiIdentity(ai){
 if(!ai)return '모름'
 if(typeof ai==='string')return ai.trim()||'모름'
 const p=String(ai.provider||'').trim()
 const m=String(ai.model||'').trim()
 if(!p&&!m)return '모름'
 return p&&m?`${p}/${m}`:(p||m)
}

/** True iff two AI identities refer to the same provider family or exact same model. */
export function isSameAiIdentity(a,b){
 if(!a||!b)return false
 const ap=normalizeAiProvider(a.provider||a.verifierProvider||a)
 const bp=normalizeAiProvider(b.provider||b.verifierProvider||b)
 if(ap&&bp&&ap===bp)return true
 const am=normalizeAiModel(a.model||a.verifierModel||'')
 const bm=normalizeAiModel(b.model||b.verifierModel||'')
 if(am&&bm&&am===bm)return true
 // Also infer provider from model name when provider string is missing
 const amFam=normalizeAiProvider(am)
 const bmFam=normalizeAiProvider(bm)
 if(amFam&&bp&&amFam===bp)return true
 if(bmFam&&ap&&bmFam===ap)return true
 if(amFam&&bmFam&&amFam===bmFam&&['gemini','claude','gpt'].includes(amFam))return true
 return false
}

/** Machine text check: returns ONLY 'fail' (clear multi-role evidence) or 'needs_human'. Never 'pass'. */
export function checkRoleText(roleRaw){
 const role=String(roleRaw??'').trim()
 if(!role)return {verdict:'fail',reasons:['역할이 비어 있음']}
 const ss=sentences(role)
 if(ss.length>1)return {verdict:'fail',reasons:[`문장이 ${ss.length}개 — 한 문장이어야 함`]}
 const s=ss[0].replace(/[.!?。]$/,'').trim()
 if(CHAIN_WORD_RX.test(s))return {verdict:'fail',reasons:['두 가지 일을 잇는 말(그리고/→/and 등)이 있음']}
 const verbs=verbTokens(s)
 if(verbs.length>1)return {verdict:'fail',reasons:[`동작(서술어)이 ${verbs.length}개: ${verbs.join(', ')}`]}
 const body=s.replace(/\s+바꿔\s*준다$/,'')
 const words=body===s?s.split(/\s+/).slice(0,-1):body.split(/\s+/)
 const marks=words.map(classifyWord).filter(Boolean)
 const fails=marks.filter(x=>x.kind==='fail')
 if(fails.length)return {verdict:'fail',reasons:[`두 가지 일: ${fails.map(x=>x.why).join(' / ')}`]}
 const reasons=marks.map(x=>x.why)
 if(/[()[\]{}]/.test(s))reasons.push('괄호 안 설명이 여러 일인지 확인 필요')
 if(/[·/+&|]/.test(s))reasons.push('구분 기호(· / + & |)가 있어 여러 결과일 수 있음')
 if(!reasons.length)reasons.push(DEFAULT_NEEDS_HUMAN_REASON)
 return {verdict:'needs_human',reasons}
}

/** Machine node check (text + code signals): returns ONLY 'fail' or 'needs_human'. Never 'pass'. */
export function checkNodeRole(node){
 const role=String(node?.card?.role??'').trim()
 const text=checkRoleText(role)
 let verdict=text.verdict
 const genericOnly=verdict==='needs_human'&&text.reasons.length===1&&text.reasons[0]===DEFAULT_NEEDS_HUMAN_REASON
 const reasons=genericOnly?[]:[...text.reasons]
 const sig=codeSignals(node)
 if(sig.stateKeys.length>1){
  verdict='fail'
  reasons.push(`코드가 상태 ${sig.stateKeys.length}개(${sig.stateKeys.join(', ')})를 씀 — 상태마다 노드를 나눠야 함`)
 }else if(sig.stateKeys.length===1&&verdict==='needs_human'&&!/상태|보관|저장/.test(role)){
  reasons.push(`코드가 상태(${sig.stateKeys[0]})를 쓰는데 역할에 상태 이야기가 없음`)
 }
 if(verdict==='needs_human'&&!sig.foreign){
  if(!sig.compiled)reasons.push('코드를 읽을 수 없음 — 한 가지 일인지 확인 필요')
  if(sig.uses>=1)reasons.push(`코드 안에서 다른 부품 ${sig.uses}개를 부름 — 선으로 나눌 단계일 수 있음`)
  if(sig.fns>=2)reasons.push(`코드 안에 함수 ${sig.fns}개 — 여러 단계일 수 있음`)
  if(sig.loops>=2)reasons.push(`코드 안에 반복 ${sig.loops}개 — 여러 단계일 수 있음`)
 }
 if(sig.foreign&&sig.bundledHelpers>0){
  reasons.push(`외래 JS 도우미 함수 ${sig.bundledHelpers}개가 함께 묶임 (부품 내부인지 확인)`)
 }
 if(verdict==='needs_human'&&!reasons.length){
  reasons.push(DEFAULT_NEEDS_HUMAN_REASON)
 }
 const res={verdict,label:ROLE_LABELS[verdict],reasons}
 if(sig.foreign)res.bundledHelpers=sig.bundledHelpers
 return res
}

/** True iff `node.card.roleConfirm` is a valid human confirmation bound to current role text and address. */
export function isValidHumanRoleConfirm(node,machineCheck=null){
 const rc=node?.card?.roleConfirm
 if(!rc||typeof rc!=='object'||rc.confirmed!==true||rc.by!=='user')return false
 const role=String(node?.card?.role??'').trim()
 const addr=typeof node?.address==='string'?node.address:''
 if(!role||!addr)return false
 if(rc.role!==role||rc.address!==addr)return false
 const mc=machineCheck||checkNodeRole(node)
 if(mc.verdict==='fail')return false
 return true
}

/** True iff `node.card.aiRoleConfirm` is a valid AI confirmation bound to current role text and address. */
export function isValidAiRoleConfirm(node,machineCheck=null){
 const ac=node?.card?.aiRoleConfirm
 if(!ac||typeof ac!=='object'||ac.confirmed!==true||ac.by!=='ai')return false
 const role=String(node?.card?.role??'').trim()
 const addr=typeof node?.address==='string'?node.address:''
 if(!role||!addr)return false
 if(ac.role!==role||ac.address!==addr)return false
 if(typeof ac.verifierProvider!=='string'||!ac.verifierProvider.trim())return false
 if(typeof ac.verifierModel!=='string'||!ac.verifierModel.trim())return false
 if(typeof ac.reason!=='string'||!ac.reason.trim())return false
 if(!Number.isFinite(ac.at))return false
 if(!Array.isArray(ac.jobs)||ac.jobs.length!==1)return false
 const j0=ac.jobs[0]
 if(!j0||typeof j0.name!=='string'||!j0.name.trim()||typeof j0.location!=='string'||!j0.location.trim())return false
 const creator=getNodeCreatorAi(node)
 if(creator&&isSameAiIdentity(creator,{provider:ac.verifierProvider,model:ac.verifierModel}))return false
 const mc=machineCheck||checkNodeRole(node)
 if(mc.verdict==='fail')return false
 return true
}

/** True iff `node.card.aiRoleReview` still matches the node's current role text and address. */
export function isBoundAiRoleReview(node){
 const rev=node?.card?.aiRoleReview
 if(!rev||typeof rev!=='object')return false
 const role=String(node?.card?.role??'').trim()
 const addr=typeof node?.address==='string'?node.address:''
 if(!addr)return false
 return rev.role===role&&rev.address===addr
}

/** Build a human confirmation record bound to the node's current role sentence and address. */
export function makeHumanRoleConfirm(node){
 const role=String(node?.card?.role??'').trim()
 const address=typeof node?.address==='string'?node.address:''
 if(!role||!address)throw Error('역할 문장과 노드 주소가 있어야 확인할 수 있습니다.')
 return {confirmed:true,by:'user',role,address,at:Date.now()}
}

/**
 * Copy of a node without the DERIVED role check (card.roleCheck and the verdict tags).
 * Valid human confirmation (card.roleConfirm) and valid AI confirmation (card.aiRoleConfirm)
 * are kept separately when saving your own project file so reopening preserves confirmations
 * whose role text and address still match (without re-calling AI).
 */
export function withoutDerivedRoleCheck(node){
 if(!node||typeof node!=='object')return node
 const out={...node}
 if(node.card&&typeof node.card==='object'){
  const {roleCheck,...card}=node.card
  if(!isValidHumanRoleConfirm(node))delete card.roleConfirm
  if(!isValidAiRoleConfirm(node))delete card.aiRoleConfirm
  if(!isBoundAiRoleReview(node))delete card.aiRoleReview
  out.card=card
 }
 if(Array.isArray(node.tags))out.tags=node.tags.filter(t=>!ALL_ROLE_TAGS.has(t))
 return out
}

/** Recompute the machine role check and sync tags (human '1node1role' and AI 'ai_1node1role' strictly separated). */
export function applyRoleCheck(node){
 if(!node)return node
 if(!node.card)node.card={}
 const mc=checkNodeRole(node)
 const humanConfirmed=isValidHumanRoleConfirm(node,mc)
 const aiConfirmed=isValidAiRoleConfirm(node,mc)
 if(!humanConfirmed&&'roleConfirm' in node.card)delete node.card.roleConfirm
 if(!aiConfirmed&&'aiRoleConfirm' in node.card)delete node.card.aiRoleConfirm
 if('aiRoleReview' in node.card&&!isBoundAiRoleReview(node))delete node.card.aiRoleReview

 const confirmState=humanConfirmed?'human':(aiConfirmed?'ai':'none')
 const confirmLabel=CONFIRM_LABELS[confirmState]
 const verdict=humanConfirmed?'confirmed':(aiConfirmed?'ai_confirmed':mc.verdict)
 const label=humanConfirmed?ROLE_LABELS.confirmed:(aiConfirmed?ROLE_LABELS.ai_confirmed:mc.label)
 const ac=aiConfirmed?node.card.aiRoleConfirm:null
 const rev=isBoundAiRoleReview(node)?node.card.aiRoleReview:null
 const creator=getNodeCreatorAi(node)

 node.card.roleCheck={
  ...mc,
  verdict,
  machineVerdict:mc.verdict,
  label,
  confirmState,
  confirmLabel,
  confirmedByHuman:humanConfirmed,
  confirmedByAI:aiConfirmed,
  creatorAi:formatAiIdentity(creator),
  aiVerifier:ac?{
   provider:ac.verifierProvider,
   model:ac.verifierModel,
   at:ac.at,
   reason:ac.reason,
   creatorAi:ac.creatorAi||'모름',
   creatorUnknown:!!ac.creatorUnknown,
   jobs:ac.jobs,
  }:null,
  aiReview:rev?{
   status:rev.status,
   provider:rev.verifierProvider||'',
   model:rev.verifierModel||'',
   at:rev.at||null,
   reason:rev.reason||'',
   jobs:Array.isArray(rev.jobs)?rev.jobs:[],
   hasSplitPlan:!!rev.splitPlan,
  }:null,
 }
 const tags=(Array.isArray(node.tags)?node.tags:[]).filter(t=>!ALL_ROLE_TAGS.has(t))
 if(humanConfirmed)tags.push(ROLE_TAG)
 if(aiConfirmed)tags.push(AI_ROLE_TAG)
 if(!humanConfirmed&&!aiConfirmed)tags.push(VERDICT_TAGS[mc.verdict])
 node.tags=tags
 return node
}
