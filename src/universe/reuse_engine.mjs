// BANJUNG-04 (0번 원칙): 말뜻은 연결된 AI가 판단하고, 놀이터는 구조·계산·실행·저장·확인만 한다.
// 자연어 어림(2-gram/IDF/조사·어미/반대말/부정어/고치기 추측)은 일절 두지 않는다.
import crypto from 'node:crypto'
import {NOL} from '../engine/runtime.mjs'

const NUM_RE=/-?\d+(?:\.\d+)?/g
const stripCommas=s=>String(s??'').replace(/(\d),(?=\d{3}(?!\d))/g,'$1')
// 명확한 예시 구분자만 인식: "예산/예약/예금/예외/예측" 같은 일반 한국어 단어의 "예" 음절을 절대 오인하지 않는다.
const EX_INTRO_RE=/(?:^|[\s([,，])(?:예\s*[:：]|예시\s*[:：]|예시\s+(?=[^\n]*(?:=>|->|→))|예를\s*들어(?:\s*[:：]|\s+)|e\.g\.?\s*[:：]?)\s*(.+)$/is
export function stripExampleTail(s){
 const text=String(s??'')
 const m=EX_INTRO_RE.exec(text)
 if(!m)return text.trim()
 return text.slice(0,m.index).replace(/[\s([,，]+$/,'').trim()
}
export const exactKey=s=>String(s??'').trim().replace(/\s+/g,' ')
export const numTemplateKey=s=>stripCommas(exactKey(stripExampleTail(s))).replace(NUM_RE,'#')
export const numsOf=s=>[...stripCommas(stripExampleTail(s)).matchAll(NUM_RE)].map(m=>Number(m[0]))
export const normTag=(s,max=32)=>String(s??'').trim().toLowerCase().replace(/[^a-z0-9_-]/g,'').slice(0,max)

function tryJson(t){try{return JSON.parse(String(t).trim())}catch{return undefined}}

// ---- AI가 코드 맨 위에 적은 신분증 주석 파싱 (0토큰) ----
export function parseHeader(src){
 src=String(src||'')
 const name=/^\s*\/\/\s*NAME\s*:\s*(.+)$/mi.exec(src)?.[1]?.trim()||''
 const cat=normTag(/^\s*\/\/\s*CAT\s*:\s*(.+)$/mi.exec(src)?.[1],24)
 const key=normTag(/^\s*\/\/\s*KEY\s*:\s*(.+)$/mi.exec(src)?.[1],36)
 const does=/^\s*\/\/\s*DOES\s*:\s*(.+)$/mi.exec(src)?.[1]?.trim()||''
 const constLine=/^\s*\/\/\s*CONST\s*:\s*(.+)$/mi.exec(src)?.[1]||''
 const markedConsts=[...new Set([...stripCommas(constLine).matchAll(NUM_RE)].map(m=>Number(m[0])))]
 const examples=[...src.matchAll(/^\s*\/\/\s*EX\s*:\s*(.+?)\s*=>\s*(.+)$/gmi)]
  .map(m=>({in:tryJson(m[1]),out:tryJson(m[2])}))
  .filter(e=>e.in!==undefined&&e.out!==undefined).slice(0,3)
 const im=/^\s*\/\/\s*INPUT\s*:\s*(.+)$/mi.exec(src)
 return {name,cat,key,does,markedConsts,examples,input:im?tryJson(im[1]):undefined}
}

// ---- 코드 속 상수(주석·test 블록 제외) ----
export function scanLiterals(src){
 src=String(src||'')
 const nums=[],strs=[],n=src.length
 let i=0
 const readStr=(q,from)=>{let j=from+1,v='';while(j<n&&src[j]!==q){if(src[j]==='\\'&&j+1<n){v+=src[j+1];j+=2;continue}v+=src[j];j++}return {value:v,end:Math.min(n,j+1)}}
 while(i<n){
  const c=src[i]
  if(c==='/'&&src[i+1]==='/'){while(i<n&&src[i]!=='\n')i++;continue}
  if(c==='/'&&src[i+1]==='*'){const e=src.indexOf('*/',i+2);i=e<0?n:e+2;continue}
  if(c==='"'||c==="'"||c==='`'){const r=readStr(c,i);strs.push({value:r.value,start:i,end:r.end});i=r.end;continue}
  if(/\d/.test(c)){
   const m=/^\d+(?:\.\d+)?/.exec(src.slice(i))
   nums.push({value:Number(m[0]),start:i,end:i+m[0].length});i+=m[0].length;continue
  }
  if(/[\p{L}_]/u.test(c)){
   let j=i;while(j<n&&/[\p{L}\p{N}_]/u.test(src[j]))j++
   if(src.slice(i,j)==='test'){
    const m=/^test\s+("[^"]*"|'[^']*')\s*\{/.exec(src.slice(j-4))
    if(m){
     let k=j-4+m[0].length,depth=1
     while(k<n&&depth>0){
      const ch=src[k]
      if(ch==='"'||ch==="'"||ch==='`'){k=readStr(ch,k).end;continue}
      if(ch==='{')depth++
      else if(ch==='}')depth--
      k++
     }
     i=k;continue
    }
   }
   i=j;continue
  }
  i++
 }
 return {nums,strs}
}
export function replaceNumberLiteral(src,start,end,value){
 const text=value<0?`(${value})`:String(value)
 return src.slice(0,start)+text+src.slice(end)
}

// ---- 계산으로 확인되는 모양·값·예시 ----
export function shapeOf(v){
 if(v===null||v===undefined)return '없음'
 if(typeof v==='number')return '수'
 if(typeof v==='string')return '글'
 if(typeof v==='boolean')return '참거짓'
 if(Array.isArray(v))return v.length?`목록(${shapeOf(v[0])})`:'목록'
 if(typeof v==='object')return '{'+Object.keys(v).slice(0,4).join(',')+'}'
 return '값'
}
export function sameValue(a,b){
 if(typeof a==='number'&&typeof b==='number')return Math.abs(a-b)<1e-9
 if(Array.isArray(a)&&Array.isArray(b))return a.length===b.length&&a.every((x,i)=>sameValue(x,b[i]))
 if(a&&b&&typeof a==='object'&&typeof b==='object'){
  const ka=Object.keys(a).sort(),kb=Object.keys(b).sort()
  return ka.length===kb.length&&ka.every((k,i)=>k===kb[i]&&sameValue(a[k],b[k]))
 }
 return a===b
}
function short(v,max=14){
 let s;try{s=typeof v==='string'?v:JSON.stringify(v)}catch{s=String(v)}
 s=String(s??'')
 return s.length>max?s.slice(0,max-1)+'…':s
}
function parseVal(s){
 s=String(s).trim()
 if(!s)return undefined
 try{return JSON.parse(s)}catch{}
 const m=/^["'“‘](.*)["'”’]$/.exec(s)
 if(m)return m[1]
 if(/^-?\d+(?:\.\d+)?$/.test(s))return Number(s)
 if(/^(true|참)$/i.test(s))return true
 if(/^(false|거짓)$/i.test(s))return false
 return s
}
function splitTop(s,seps){
 const out=[];let depth=0,q=null,cur=''
 for(const ch of s){
  if(q){cur+=ch;if(ch===q)q=null;continue}
  if(ch==='"'||ch==="'"){q=ch;cur+=ch;continue}
  if('[{('.includes(ch))depth++
  if(']})'.includes(ch))depth--
  if(depth===0&&seps.includes(ch)){out.push(cur);cur='';continue}
  cur+=ch
 }
 out.push(cur)
 return out.map(x=>x.trim()).filter(Boolean)
}
export function parseRequestExamples(request){
 const m=EX_INTRO_RE.exec(String(request||''))
 if(!m)return []
 // 괄호 "(예: 90 => \"통과\")"의 닫는 괄호만 안전하게 정리
 let tail=m[1].trim()
 const cleanOuterParen=t=>{
  let s=t.trim()
  while(s.endsWith(')')||s.endsWith(']')){
   const open=s.endsWith(')')?'(':'[',close=s.slice(-1)
   let depth=0,q=null
   for(const ch of s){
    if(q){if(ch===q)q=null;continue}
    if(ch==='"'||ch==="'"){q=ch;continue}
    if(ch===open)depth++;else if(ch===close)depth--
   }
   if(depth<0)s=s.slice(0,-1).trim();else break
  }
  return s
 }
 tail=cleanOuterParen(tail)
 const primarySegs=splitTop(tail,[';','\n','/'])
 const segs=[]
 for(const pseg of primarySegs){
  const commaParts=splitTop(pseg,[','])
  if(commaParts.length>1&&commaParts.every(c=>/(?:=>|->|→)/.test(c)))segs.push(...commaParts)
  else segs.push(pseg)
 }
 const out=[]
 for(const seg of segs){
  const mm=/^(.+?)\s*(?:→|->|=>|=)\s*(.+)$/s.exec(cleanOuterParen(seg))
  if(!mm)continue
  const a=parseVal(mm[1]),b=parseVal(cleanOuterParen(mm[2]).replace(/(?:이다|입니다|야|이야|가\s*나와야.*|이\s*나와야.*)$/,'').replace(/[.\s]+$/,''))
  if(a!==undefined&&b!==undefined)out.push({in:a,out:b})
 }
 return out.slice(0,4)
}

export function parseWitnesses(text){
 const segs=splitTop(String(text||''),[';','\n'])
 if(segs.length<2)return null
 const out=[]
 for(const seg of segs){
  const mm=/^(.+?)\s*(?:=>|->|→)\s*(.+)$/s.exec(seg)
  if(!mm)return null
  const a=parseVal(mm[1]),b=parseVal(mm[2])
  if(a===undefined||b===undefined)return null
  out.push({in:a,out:b})
 }
 return out.slice(0,6)
}

// 코드(주석·문자열·test 블록 제외)에서 input과의 직접 숫자 비교 경계값만 뽑는다 (자연어 어림 없음)
function stripCodeNoise(src){
 src=String(src||'')
 let out='',i=0,n=src.length
 const skipStr=(q,from)=>{let j=from+1;while(j<n&&src[j]!==q){if(src[j]==='\\'&&j+1<n){j+=2;continue}j++}return Math.min(n,j+1)}
 while(i<n){
  const c=src[i]
  if(c==='/'&&src[i+1]==='/'){while(i<n&&src[i]!=='\n')i++;out+=' ';continue}
  if(c==='/'&&src[i+1]==='*'){const e=src.indexOf('*/',i+2);i=e<0?n:e+2;out+=' ';continue}
  if(c==='"'||c==="'"||c==='`'){i=skipStr(c,i);out+='""';continue}
  if(/[\p{L}_]/u.test(c)){
   let j=i;while(j<n&&/[\p{L}\p{N}_]/u.test(src[j]))j++
   if(src.slice(i,j)==='test'){
    const m=/^test\s+("[^"]*"|'[^']*')\s*\{/.exec(src.slice(i))
    if(m){
     let k=i+m[0].length,depth=1
     while(k<n&&depth>0){
      const ch=src[k]
      if(ch==='"'||ch==="'"||ch==='`'){k=skipStr(ch,k);continue}
      if(ch==='{')depth++
      else if(ch==='}')depth--
      k++
     }
     i=k;out+=' ';continue
    }
   }
   out+=src.slice(i,j);i=j;continue
  }
  out+=c;i++
 }
 return out
}

const CMP_OPS=new Set(['>=','<=','>','<','==','!='])

// 실제 NOL AST를 순회해 모든 비교 경계 상수(함수 매개변수·지역 변수·필드·input 구분 없이)를 추출한다.
function evalAstConstNum(expr,env){
 if(!expr||typeof expr!=='object')return null
 if(expr.type==='Group')return evalAstConstNum(expr.expr,env)
 if(expr.type==='Literal'&&typeof expr.value==='number'&&Number.isFinite(expr.value))return expr.value
 if(expr.type==='Unary'&&expr.op==='-'){const v=evalAstConstNum(expr.arg,env);return v===null?null:-v}
 if(expr.type==='Ident'&&env.has(expr.name))return env.get(expr.name)
 return null
}
function collectAstBoundariesFromSource(src,out){
 let ast
 try{ast=NOL.parse(String(src||''))}catch{return false}
 const walkExpr=(ex,env)=>{
  if(!ex||typeof ex!=='object')return
  if(ex.type==='Binary'&&CMP_OPS.has(ex.op)){
   const lv=evalAstConstNum(ex.left,env),rv=evalAstConstNum(ex.right,env)
   if(lv===null&&rv!==null)out.add(rv)
   else if(rv===null&&lv!==null)out.add(lv)
  }
  for(const k of Object.keys(ex)){
   if(k==='span')continue
   const v=ex[k]
   if(Array.isArray(v))for(const it of v)walkExpr(it,env)
   else if(v&&typeof v==='object')walkExpr(v,env)
  }
 }
 const walkStmts=(stmts,parentEnv)=>{
  const env=new Map(parentEnv)
  for(const st of stmts||[]){
   if(!st||typeof st!=='object')continue
   if(st.type==='Let'||st.type==='Const'||st.type==='Assign'){
    if(st.value)walkExpr(st.value,env)
    const n=st.name&&evalAstConstNum(st.value,env)
    if(st.name){if(n!==null)env.set(st.name,n);else env.delete(st.name)}
    continue
   }
   if(st.type==='Block'){walkStmts(st.body,env);continue}
   if(st.type==='If'){
    walkExpr(st.cond||st.test,env)
    const thenB=st.thenBlock||st.then||st.consequent
    const elseB=st.elseBlock||st.else
    if(thenB)walkStmts(thenB.body||(Array.isArray(thenB)?thenB:[thenB]),env)
    if(elseB)walkStmts(elseB.body||(Array.isArray(elseB)?elseB:[elseB]),env)
    continue
   }
   if(st.type==='While'){walkExpr(st.cond||st.test,env);walkStmts(st.body?.body||[],env);continue}
   if(st.type==='For'){walkExpr(st.iter||st.iterable||st.list,env);walkStmts(st.body?.body||[],env);continue}
   if(st.type==='Try'){
    const tryB=st.tryBlock||st.body||st.try
    const catchB=st.catchBlock||st.catch||st.handler
    if(tryB)walkStmts(tryB.body||(Array.isArray(tryB)?tryB:[tryB]),env)
    if(catchB)walkStmts(catchB.body||(Array.isArray(catchB)?catchB:[catchB]),env)
    continue
   }
   walkExpr(st,env)
  }
 }
 const topEnv=new Map()
 walkStmts(ast.main,topEnv)
 for(const fn of ast.fns||[])walkStmts(fn.body?.body||[],topEnv)
 return true
}

export function comparisonBoundaries(universe,node){
 const out=new Set()
 for(const n of programNodes(universe,node)){
  if(!collectAstBoundariesFromSource(n.source,out)){
   // 외래 JS 등 NOL 파서 밖 코드용 일반 토큰 폴백 (특정 변수 이름에 묶이지 않음)
   const code=stripCodeNoise(n.source)
   for(const m of code.matchAll(/(?:[\p{L}_\])]\s*)(?:>=|<=|>|<|==|!=)\s*(-?\d+(?:\.\d+)?)\b/gu))out.add(Number(m[1]))
   for(const m of code.matchAll(/\b(-?\d+(?:\.\d+)?)\s*(?:>=|<=|>|<|==|!=)\s*[\p{L}_(]/gu))out.add(Number(m[1]))
  }
 }
 return [...out]
}

function hasNumericVal(v,target,depth=0){
 if(depth>4)return false
 if(typeof v==='number')return Math.abs(v-target)<1e-9
 if(Array.isArray(v))return v.some(x=>hasNumericVal(x,target,depth+1))
 if(v&&typeof v==='object')return Object.values(v).some(x=>hasNumericVal(x,target,depth+1))
 return false
}

export function numbersCompatibleWithCode(reqNums,codeConsts,withInput,codeTexts=[]){
 if(!reqNums.length)return true
 let skippedWith=false
 const joined=codeTexts.join('\n')
 const matchesConst=(v)=>{
  if(!codeConsts.length)return false
  if(v<0){
   const absV=Math.abs(v)
   const negRe=new RegExp(`-\\s*${String(absV).replace('.','\\.')}(?!\\d)`)
   if(!negRe.test(joined))return false
   return codeConsts.some(c=>Math.abs(c-absV)<1e-9)
  }
  return codeConsts.some(c=>
   Math.abs(c-v)<1e-9||
   Math.abs(c-v/100)<1e-9||
   Math.abs(c-(1+v/100))<1e-9||
   Math.abs(c-(1-v/100))<1e-9
  )
 }
 for(const v of reqNums){
  if(!skippedWith&&typeof withInput==='number'&&Math.abs(v-withInput)<1e-9){skippedWith=true;continue}
  if(!matchesConst(v))return false
 }
 return true
}

export function verifyWitnessesQuality({universe,node,idn,request,witnesses,requestExamples=[],withInput=undefined}){
 if(!Array.isArray(witnesses)||witnesses.length<2)return {ok:false,reason:'실행 증거 2개 이상 필요'}
 if(witnesses.every(w=>sameValue(w.in,witnesses[0].in)))return {ok:false,reason:'서로 다른 입력 증거 필요'}
 const pNodes=programNodes(universe,node)
 const strippedCodes=pNodes.map(n=>stripCodeNoise(n.source))
 const reqNums=numsOf(request)
 if(!numbersCompatibleWithCode(reqNums,idn.consts||[],withInput,strippedCodes)){
  return {ok:false,reason:'요청 숫자와 후보 코드 상수 불일치'}
 }
 const usesInput=strippedCodes.some(c=>/\binput\b/.test(c))
 if(usesInput&&witnesses.every(w=>sameValue(w.out,witnesses[0].out))){
  return {ok:false,reason:'증거 출력이 모두 같아 동작을 구별할 수 없음'}
 }
 if(witnesses.every(w=>Array.isArray(w.in)&&w.in.length>=2)){
  const hasDistinctElems=witnesses.some(w=>{
   const uniq=new Set(w.in.map(x=>{try{return JSON.stringify(x)}catch{return String(x)}}))
   return uniq.size>=2
  })
  if(!hasDistinctElems)return {ok:false,reason:'배열 증거가 모두 같은 원소로만 구성됨'}
 }
 if(requestExamples.length&&witnesses.every(w=>requestExamples.some(e=>sameValue(e.in,w.in)))){
  return {ok:false,reason:'요청 예시만 반복해 추가 검증이 없음'}
 }
 const bounds=comparisonBoundaries(universe,node)
 if(bounds.length){
  for(const b of bounds){
   if(reqNums.some(v=>Math.abs(v-b)<1e-9)&&!witnesses.some(w=>hasNumericVal(w.in,b))){
    return {ok:false,reason:`비교 경계값(${b}) 증거 누락`}
   }
  }
 }
 return {ok:true}
}

// ---- 프로그램 서명 (코드·선·문지기·답표시·값노드·상자 내부·외래JS가 바뀌면 달라진다) ----
export function programSig(universe,node){
 const ids=new Set([node.id]),q=[node.id]
 while(q.length){
  const id=q.shift(),cur=universe.nodes.get(id)
  if(cur?.kind==='box'&&cur.box){
   for(const bid of (cur.box.nodeIds||[cur.box.entry,cur.box.exit]).filter(Boolean)){
    if(universe.nodes.has(bid)&&!ids.has(bid)){ids.add(bid);q.push(bid)}
   }
  }
  for(const e of universe.edges||[]){
   if(e.from===id&&(e.kind==='pipe'||e.kind==='control'||e.kind==='event')&&universe.nodes.has(e.to)&&!ids.has(e.to)){ids.add(e.to);q.push(e.to)}
   if(e.to===id&&e.kind==='pipe'&&universe.nodes.get(e.from)?.kind==='data'&&!ids.has(e.from)){ids.add(e.from);q.push(e.from)}
  }
 }
 const parts=[...ids].sort().map(id=>{
  const n=universe.nodes.get(id)
  if(!n)return id
  const dataVal=n.kind==='data'?JSON.stringify(n.input??null):''
  const fjs=n.card?.foreignJsSpec?.closureSha256||''
  const outs=Array.isArray(n.outputOf)?n.outputOf.join(','):''
  return `${id}:${n.address||''}:${n.kind||''}:${n.gate?1:0}:${outs}:${dataVal}:${fjs}`
 })
 const edges=(universe.edges||[]).filter(e=>ids.has(e.from)&&ids.has(e.to)&&e.kind!=='ref').map(e=>`${e.from}>${e.to}:${e.kind}:${e.program||''}:${e.port||''}:${e.optional?1:0}`).sort()
 return crypto.createHash('sha1').update(parts.join('|')+'#'+edges.join('|')).digest('hex').slice(0,16)
}
export function programNodes(universe,node){
 const seen=new Set([node.id]),q=[node.id],out=[node]
 while(q.length){const id=q.shift();for(const e of universe.edges||[])if(e.from===id&&e.kind==='pipe'&&!seen.has(e.to)&&universe.nodes.has(e.to)){seen.add(e.to);q.push(e.to);out.push(universe.nodes.get(e.to))}}
 return out
}
function programLits(universe,node){
 const nums=[],strs=[]
 for(const n of programNodes(universe,node)){const l=scanLiterals(n.source);nums.push(...l.nums);strs.push(...l.strs)}
 return {nums,strs}
}
export function programSize(universe,node){return programNodes(universe,node).length}
export function isStandalone(universe,node){
 return !(universe.edges||[]).some(e=>(e.from===node.id||e.to===node.id)&&e.kind!=='ref'&&e.kind!=='contain')
}
function linearPipeChain(universe,start){
 const chain=[start],seen=new Set([start.id])
 let cur=start
 while(true){
  if(cur.kind!=='program'&&cur.kind!=='part')return null
  if(cur.gate||cur.card?.foreignJsSpec)return null
  const inEdges=(universe.edges||[]).filter(e=>e.to===cur.id&&e.kind!=='ref'&&e.kind!=='contain')
  const outEdges=(universe.edges||[]).filter(e=>e.from===cur.id&&e.kind!=='ref'&&e.kind!=='contain')
  if(cur===start?inEdges.length!==0:(inEdges.length!==1||inEdges[0].kind!=='pipe'))return null
  if(outEdges.length===0)return chain
  if(outEdges.length!==1||outEdges[0].kind!=='pipe')return null
  const next=universe.nodes.get(outEdges[0].to)
  if(!next||seen.has(next.id))return null
  seen.add(next.id);chain.push(next);cur=next
 }
}

// ---- 저장소: 신분증(AI가 적은 cat/key/does/const + 계산 정보) + 정확 기억 + AI 표시 상수 기억 ----
const MAX_MEMORY=3000
const SKIP_KINDS=new Set(['group','bridge','cluster','box','state','reference','data'])
export class ReuseIndex{
 constructor(){this.ids={};this.memory={};this.constMemory={};this.rejected={}}
 reset(){this.ids={};this.memory={};this.constMemory={};this.rejected={}}
 toJSON(){return {ids:this.ids,memory:this.memory,constMemory:this.constMemory,rejected:this.rejected}}
 load(data){
  this.reset()
  if(!data||typeof data!=='object')return
  if(data.ids&&typeof data.ids==='object')this.ids=data.ids
  if(data.memory&&typeof data.memory==='object')this.memory=data.memory
  if(data.constMemory&&typeof data.constMemory==='object')this.constMemory=data.constMemory
  if(data.rejected&&typeof data.rejected==='object')this.rejected=data.rejected
 }

 identityOf(universe,node){
  const sig=programSig(universe,node)
  const cur=this.ids[node.id]
  if(cur&&cur.sig===sig)return cur
  const hdr=parseHeader(node.source)
  const lits=programLits(universe,node)
  const examples=[]
  if(node.input!==undefined&&node.input!==null&&node.lastResult&&node.lastResult.result!==undefined){
   examples.push({in:node.input,out:node.lastResult.result})
  }
  const idn={
   sig,name:hdr.name||node.name||'',cat:hdr.cat,key:hdr.key,
   does:String(hdr.does||node.card?.role||node.name||'').replace(/\s+/g,' ').slice(0,60),
   consts:[...new Set(lits.nums.map(x=>x.value))].slice(0,6),
   markedConsts:hdr.markedConsts,
   inShape:shapeOf(node.input),outShape:node.lastResult?shapeOf(node.lastResult.result):'?',
   size:programSize(universe,node),examples
  }
  this.ids[node.id]=idn
  return idn
 }

 recordIdentity(universe,node,{name=null,cat=null,key=null,does=null,markedConsts=null,examples=[],input=undefined,result=undefined}={}){
  const sig=programSig(universe,node)
  const hdr=parseHeader(node.source)
  const lits=programLits(universe,node)
  const exs=[]
  for(const e of examples)if(e&&e.in!==undefined&&e.out!==undefined)exs.push({in:e.in,out:e.out})
  const inp=input!==undefined?input:node.input
  if(inp!==undefined&&inp!==null&&result!==undefined&&!exs.some(e=>sameValue(e.in,inp)))exs.push({in:inp,out:result})
  const idn={
   sig,
   name:String(name||hdr.name||node.name||'').trim().slice(0,32),
   cat:normTag(cat??hdr.cat,24),
   key:normTag(key??hdr.key,36),
   does:String(does||hdr.does||node.card?.role||node.name||'').replace(/\s+/g,' ').slice(0,60),
   consts:[...new Set(lits.nums.map(x=>x.value))].slice(0,6),
   markedConsts:Array.isArray(markedConsts)?markedConsts:hdr.markedConsts,
   inShape:shapeOf(inp),
   outShape:result!==undefined?shapeOf(result):shapeOf(node.lastResult?.result),
   size:programSize(universe,node),
   examples:exs.slice(0,3)
  }
  this.ids[node.id]=idn
  return idn
 }

 _prune(store){
  const keys=Object.keys(store)
  let total=0;for(const k of keys)total+=store[k].length
  if(total<=MAX_MEMORY)return
  const all=[]
  for(const k of keys)for(const e of store[k])all.push({k,e})
  all.sort((a,b)=>(a.e.at||0)-(b.e.at||0))
  for(const {k,e} of all.slice(0,total-MAX_MEMORY)){
   store[k]=store[k].filter(x=>x!==e)
   if(!store[k].length)delete store[k]
  }
 }

 // 정확히 같은 문장은 항상 기억한다. 숫자만 다른 템플릿 기억은 AI가 // CONST:로 표시한 상수일 때만 만든다.
 learn(universe,request,node,{input,markedConsts=null,allowConstTemplate=true,derivedFrom=null}={}){
  const ek=exactKey(request)
  if(!ek)return null
  const sig=programSig(universe,node)
  const entry={nodeId:node.id,sig,input:input===undefined?null:input,text:ek.slice(0,100),derivedFrom:derivedFrom||node.originId||null,at:Date.now(),hits:0}
  const list=(this.memory[ek]=this.memory[ek]||[])
  const idx=list.findIndex(e=>e.nodeId===node.id)
  if(idx>=0)list[idx]={...list[idx],...entry,hits:list[idx].hits||0}
  else list.push(entry)
  if(list.length>4)list.splice(0,list.length-4)
  delete this.rejected[ek+'|'+node.id]
  this._prune(this.memory)

  const idn=this.identityOf(universe,node)
  const marks=Array.isArray(markedConsts)?markedConsts:(idn.markedConsts||[])
  if(allowConstTemplate&&marks.length&&isStandalone(universe,node)){
   const nums=numsOf(request)
   const lits=scanLiterals(node.source).nums
   const hasConstLit=v=>{
    if(lits.filter(l=>Math.abs(l.value-v)<1e-9).length===1)return true
    if(v>0&&v<100){
     for(const rf of [+(1-v/100).toFixed(6),+(1+v/100).toFixed(6),+(v/100).toFixed(6)]){
      if(lits.filter(l=>Math.abs(l.value-rf)<1e-6).length===1)return true
     }
    }
    return false
   }
   const marksMatches=v=>{
    if(marks.some(m=>Math.abs(m-v)<1e-9))return true
    if(v>0&&v<100){
     for(const rf of [+(1-v/100).toFixed(6),+(1+v/100).toFixed(6),+(v/100).toFixed(6)]){
      if(marks.some(m=>Math.abs(m-rf)<1e-6))return true
     }
    }
    return false
   }
   const roles=nums.map(v=>(marksMatches(v)&&hasConstLit(v))?'const':'fixed')
   if(roles.includes('const')){
    const tk=numTemplateKey(request)
    const cEntry={nodeId:node.id,sig,nums,roles,markedConsts:[...marks],input:input===undefined?null:input,text:ek.slice(0,100),at:Date.now(),hits:0}
    const cList=(this.constMemory[tk]=this.constMemory[tk]||[])
    const ci=cList.findIndex(e=>e.nodeId===node.id&&e.nums.length===nums.length&&e.nums.every((v,i)=>v===nums[i]))
    if(ci>=0)cList[ci]={...cList[ci],...cEntry,hits:cList[ci].hits||0}
    else cList.push(cEntry)
    if(cList.length>6)cList.splice(0,cList.length-6)
    this._prune(this.constMemory)
   }
  }
  return entry
 }

 forget(request,nodeId=null,universe=null){
  const ek=exactKey(request),tk=numTemplateKey(request)
  const now=Date.now()
  const rejectIds=new Set()
  if(nodeId){
   rejectIds.add(nodeId)
   // 복사본을 거부하면 원본 조상까지 이 요청에서 함께 차단한다 (constMemory 재발동 방지)
   for(const e of this.memory[ek]||[])if(e.nodeId===nodeId&&e.derivedFrom)rejectIds.add(e.derivedFrom)
   let cur=universe?.nodes?.get(nodeId),hops=0
   while(cur&&cur.originId&&hops++<20){
    rejectIds.add(cur.originId)
    cur=universe?.nodes?.get(cur.originId)
   }
  }
  let removed=0
  const dropExact=(store,k)=>{
   const list=store[k]||[]
   const keep=list.filter(e=>nodeId?!rejectIds.has(e.nodeId):false)
   removed+=list.length-keep.length
   if(keep.length)store[k]=keep;else delete store[k]
   return list
  }
  const prevExact=dropExact(this.memory,ek)
  const prevConst=this.constMemory[tk]||[]
  if(!nodeId){
   removed+=prevConst.length
   delete this.constMemory[tk]
   for(const e of [...prevExact,...prevConst])this.rejected[ek+'|'+e.nodeId]=now
  }else{
   // 사용자가 직접 해당 원본 노드 자체를 거부한 경우에만 constMemory에서 해당 원본 항목도 제거
   const keepConst=prevConst.filter(e=>e.nodeId!==nodeId)
   removed+=prevConst.length-keepConst.length
   if(keepConst.length)this.constMemory[tk]=keepConst;else delete this.constMemory[tk]
   for(const id of rejectIds)this.rejected[ek+'|'+id]=now
  }
  // 거부한 정확 요청에 대해서는 constMemory 0토큰 자동 치환을 다시 발동하지 않는다
  if(ek)this.rejected[ek+'|*const']=now
  return removed
 }

 isRejected(request,nodeId){return !!this.rejected[exactKey(request)+'|'+nodeId]}

 _validList(universe,store,k,request){
  const list=store[k]
  if(!list)return []
  const valid=[]
  for(const e of list){
   const n=universe.nodes.get(e.nodeId)
   if(n&&programSig(universe,n)===e.sig)valid.push(e)
  }
  if(valid.length!==list.length){if(valid.length)store[k]=valid;else delete store[k]}
  return valid.filter(e=>!this.isRejected(request,e.nodeId))
 }

 lookupExact(universe,request){return this._validList(universe,this.memory,exactKey(request),request)}
 lookupConstTemplate(universe,request){
  if(this.rejected[exactKey(request)+'|*const'])return []
  return this._validList(universe,this.constMemory,numTemplateKey(request),request)
 }

 // AI가 // CONST:로 표시한 상수 자리만 0토큰 치환을 허락한다. 표시가 없으면 {ok:false}.
 planConstChange(universe,entry,newNums){
  const node=universe.nodes.get(entry.nodeId)
  if(!node||!isStandalone(universe,node))return {ok:false,reason:'단독 노드가 아님'}
  if(!Array.isArray(entry.nums)||newNums.length!==entry.nums.length)return {ok:false,reason:'숫자 개수 다름'}
  const changed=[]
  for(let i=0;i<newNums.length;i++)if(newNums[i]!==entry.nums[i])changed.push(i)
  if(!changed.length)return {ok:true,input:entry.input,constChanges:[],changed:[]}
  const lits=scanLiterals(node.source).nums
  const constChanges=[]
  for(const i of changed){
   if(entry.roles?.[i]!=='const')return {ok:false,reason:'AI가 표시한 상수가 아님'}
   const oldV=entry.nums[i],newV=newNums[i]
   let occ=lits.filter(l=>Math.abs(l.value-oldV)<1e-9)
   let fromLit=oldV,toLit=newV
   // Percent/ratio tacit fix: "10% 할인" stored as 0.9 -> "25% 할인" patches 0.9 -> 0.75 at 0 tokens!
   if(occ.length!==1&&oldV>0&&oldV<100&&newV>0&&newV<100){
    const ratioForms=[
     [+(1-oldV/100).toFixed(6),+(1-newV/100).toFixed(6)],
     [+(1+oldV/100).toFixed(6),+(1+newV/100).toFixed(6)],
     [+(oldV/100).toFixed(6),+(newV/100).toFixed(6)],
    ]
    for(const [rf,rt] of ratioForms){
     const m=lits.filter(l=>Math.abs(l.value-rf)<1e-6)
     if(m.length===1){occ=m;fromLit=m[0].value;toLit=rt;break}
    }
   }
   if(occ.length!==1)return {ok:false,reason:'코드 속 상수 자리가 유일하지 않음'}
   constChanges.push({start:occ[0].start,end:occ[0].end,from:fromLit,to:toLit})
  }
  return {ok:true,input:entry.input,constChanges,changed}
 }

 // AI가 "~번호 원값>새값"으로 답했을 때의 순수 계산 검증 (단독 노드·직선 파이프 통합).
 planExplicitPatch(universe,node,pairs){
  if(!node||!Array.isArray(pairs)||!pairs.length)return {ok:false,reason:'치환 쌍 없음'}
  const chain=isStandalone(universe,node)?[node]:linearPipeChain(universe,node)
  if(!chain)return {ok:false,reason:'복잡한 그래프는 상수 치환 불가'}
  const byNode=chain.map(()=>[]),used=new Set()
  for(const {from,to} of pairs){
   if(!Number.isFinite(from)||!Number.isFinite(to)||from===to)return {ok:false,reason:'잘못된 숫자 쌍'}
   const hits=[]
   for(let ni=0;ni<chain.length;ni++){
    for(const l of scanLiterals(chain[ni].source).nums)if(l.value===from)hits.push({ni,start:l.start,end:l.end})
   }
   if(hits.length!==1)return {ok:false,reason:`상수 ${from} 자리가 유일하지 않음`}
   const k=hits[0].ni+':'+hits[0].start
   if(used.has(k))return {ok:false,reason:'중복 치환'}
   used.add(k)
   byNode[hits[0].ni].push({start:hits[0].start,end:hits[0].end,from,to})
  }
  return {ok:true,chain,byNode}
 }

 applyConstChanges(source,changes){
  let s=source
  for(const c of [...changes].sort((a,b)=>b.start-a.start))s=replaceNumberLiteral(s,c.start,c.end,c.to)
  return s
 }

 // ---- 구조 색인 (자연어 어림·후보 자르기 없음) ----
 activePrograms(universe,{exclude=[],request=null,partsOnly=false}={}){
  const out=[]
  for(const node of universe.nodes.values()){
   if(SKIP_KINDS.has(node.kind))continue
   if((node.tags||[]).includes('example'))continue
   if(exclude.includes(node.id))continue
   if(request&&this.isRejected(request,node.id))continue
   const idn=this.identityOf(universe,node)
   if(partsOnly&&idn.size>1)continue
   out.push({node,idn})
  }
  return out
 }

 categories(programs){
  const set=new Set()
  for(const p of programs)if(p.idn.cat)set.add(p.idn.cat)
  return [...set].sort()
 }

 lookupByIndex(programs,{cat='',cats=[],key=''}={}){
  const catSet=new Set([cat,...(Array.isArray(cats)?cats:[])].map(x=>normTag(x,24)).filter(Boolean))
  const k=normTag(key,36)
  const keyMatches=[],otherInCat=[],uncategorized=[]
  const seen=new Set()
  for(const p of programs){
   if(k&&p.idn.key&&p.idn.key===k){keyMatches.push(p);seen.add(p.node.id)}
  }
  for(const p of programs){
   if(seen.has(p.node.id))continue
   if(catSet.size&&p.idn.cat&&catSet.has(p.idn.cat)){otherInCat.push(p);seen.add(p.node.id)}
   else if(!p.idn.cat)uncategorized.push(p)
  }
  return {keyMatches,catMatches:[...keyMatches,...otherInCat],otherInCat,uncategorized}
 }

 searchTextsOf(nodeId){
  const out=[]
  for(const list of Object.values(this.memory)){
   for(const e of list)if(e.nodeId===nodeId&&e.text)out.push(e.text)
  }
  return out
 }

 card(i,node,idn,{compact=false}={}){
  const nm=short(idn.name||node.name,compact?12:14),ds=short(idn.does,compact?16:22)
  const parts=[`${i})${nm}`]
  if(ds&&ds!==nm)parts.push(ds)
  const textSoFar=parts.join(' ')
  const extraConsts=(idn.consts||[]).filter(c=>!textSoFar.includes(String(c))).slice(0,3)
  if(extraConsts.length)parts.push('수'+extraConsts.join(','))
  if(!compact){
   const ex=idn.examples?.[0]
   if(ex){
    const inMax=(ex.in&&typeof ex.in==='object'&&!Array.isArray(ex.in))?16:9
    parts.push(`${short(ex.in,inMax)}→${short(ex.out,8)}`)
   }else parts.push(`${idn.inShape}→${idn.outShape}`)
  }
  if(idn.size>1)parts.push(`${idn.size}단`)
  return parts.join('|')
 }
}
