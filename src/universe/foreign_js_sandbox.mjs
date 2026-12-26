import {execFileSync} from 'node:child_process'
import vm from 'node:vm'
import crypto from 'node:crypto'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {findUndefinedIdentifiers,tokenizeJS} from './js_scope_analyzer.mjs'

const __dirname=path.dirname(fileURLToPath(import.meta.url))
export const FOREIGN_JS_WORKER_PATH=path.join(__dirname,'foreign_js_worker.mjs')

/**
 * Track 2: Proof-Carrying Isolated Foreign JS Node (A_foreign_js)
 * - REAL security boundary: runs in a separate OS child process with:
 *     * `--max-old-space-size=64` (hard 64MB V8 heap limit)
 *     * `--disallow-code-generation-from-strings` (blocks eval/Function/constructor.constructor at V8 engine level)
 *     * `env: {}` (zero inherited env vars / API keys / paths)
 *     * hard OS process kill timeout (`timeoutMs`)
 *     * `vm.createContext` with `codeGeneration:{strings:false,wasm:false}` and null-prototype sandbox
 * - Static purity proof + anti-cheat probe run first (Bucket A ONLY; B & C strictly rejected).
 */

const FORBIDDEN_SECURITY_IDS=new Set([
 'eval','Function','globalThis','global','window','self','process','require','import','module','exports',
 'fetch','XMLHttpRequest','WebSocket','child_process','setTimeout','setInterval','setImmediate',
 'Promise','async','await','Date','__proto__','setPrototypeOf','defineProperty','defineProperties',
 'constructor','Proxy','Reflect','Symbol','WeakMap','WeakSet','console','localStorage','sessionStorage',
 'document','navigator','this','with'
])

const FORBIDDEN_BRACKET_PROPS=new Set([
 '__proto__','constructor','prototype','defineProperty','defineProperties','setPrototypeOf',
 '__defineGetter__','__defineSetter__','__lookupGetter__','__lookupSetter__'
])

function serializeForSnap(v){
 if(v===undefined)return {__special:'undefined'}
 if(typeof v==='number'&&Object.is(v,-0))return {__special:'-0'}
 if(typeof v==='number'&&Number.isNaN(v))return {__special:'NaN'}
 if(v===Infinity)return {__special:'Infinity'}
 if(v===-Infinity)return {__special:'-Infinity'}
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(serializeForSnap)
 const o={}
 for(const k of Object.keys(v))o[k]=serializeForSnap(v[k])
 return o
}
function deepClone(v){
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(deepClone)
 const o={}
 for(const k of Object.keys(v))o[k]=deepClone(v[k])
 return o
}

function isJsonSafeReturn(v,depth=0){
 if(depth>16)return false
 if(v===null||v===undefined||typeof v==='boolean'||typeof v==='string'||typeof v==='number')return true
 if(typeof v==='function'||typeof v==='symbol')return false
 if(Array.isArray(v))return v.every(x=>isJsonSafeReturn(x,depth+1))
 if(typeof v==='object'){
  if(v instanceof RegExp||v instanceof Date||v instanceof Map||v instanceof Set)return false
  return Object.values(v).every(x=>isJsonSafeReturn(x,depth+1))
 }
 return false
}

function createHardenedVmContext(){
 const safeMath=Object.freeze({
  abs:Math.abs,ceil:Math.ceil,floor:Math.floor,round:Math.round,trunc:Math.trunc,
  max:Math.max,min:Math.min,pow:Math.pow,sqrt:Math.sqrt,sign:Math.sign,
  PI:Math.PI,E:Math.E,LN2:Math.LN2,LN10:Math.LN10
 })
 const sandbox=Object.create(null)
 sandbox.Math=safeMath
 sandbox.Number=Number;sandbox.String=String;sandbox.Array=Array;sandbox.Object=Object
 sandbox.JSON=JSON;sandbox.Boolean=Boolean;sandbox.RegExp=RegExp
 sandbox.isNaN=isNaN;sandbox.isFinite=isFinite;sandbox.parseInt=parseInt;sandbox.parseFloat=parseFloat
 sandbox.Error=Error;sandbox.TypeError=TypeError;sandbox.RangeError=RangeError
 return vm.createContext(sandbox,{codeGeneration:{strings:false,wasm:false}})
}

function probeInputsForParams(paramKinds){
 const sampleFor=k=>{
  if(k==='number')return [0,1,-1,5,10,2.5]
  if(k==='string')return ['','abc','hello world','foo-bar_baz','  trim  ']
  if(k==='num_array')return [[],[3,1,2],[3,1,2,1],[-5,0,5]]
  if(k==='object')return [{},{b:2,a:1},{x:'hi',y:0}]
  if(k==='boolean')return [true,false]
  return [0,1,'abc',[3,1,2],{b:2,a:1},true]
 }
 if(paramKinds.length<=1)return sampleFor(paramKinds[0]||'any')
 const cols=paramKinds.map(sampleFor)
 const n=Math.min(6,Math.max(...cols.map(c=>c.length)))
 const out=[]
 for(let i=0;i<n;i++)out.push(cols.map(c=>c[i%c.length]))
 // Cross-type multi-arg probes to catch in-place array/object mutation (e.g. `details.push(); details.sort()`!)
 if(paramKinds.length===2){
  out.push([[3,1,2],1],[['b','a'],3],[{b:2,a:1},'a'])
 }
 return out
}

/**
 * Execute a Foreign JS closure in a REAL separate OS child process with memory, CPU, env, and codegen caps!
 */
// GEOMETRY-03 bundle 4-1: `timeoutMs` is the CODE run limit (enforced inside the worker around the foreign calls).
// Starting a node process is not code run time; it gets its own allowance on the outer kill timer, which stays as a
// last safety net (e.g. a worker that hangs before running anything).
export const FOREIGN_JS_BOOT_ALLOWANCE_MS=5000
export function runForeignJsInChildProcess({code,fnName,inputs,serializedInputs=null,isMultiArg=false,timeoutMs=1500,maxHeapMB=64,bootAllowanceMs=FOREIGN_JS_BOOT_ALLOWANCE_MS}){
 const killMs=timeoutMs+bootAllowanceMs
 try{
  const stdout=execFileSync(
   process.execPath,
   [`--max-old-space-size=${maxHeapMB}`,'--disallow-code-generation-from-strings',FOREIGN_JS_WORKER_PATH],
   {
    input:JSON.stringify({code,fnName,inputs,serializedInputs,isMultiArg,timeoutMs:Math.min(200,timeoutMs),execBudgetMs:timeoutMs}),
    encoding:'utf8',
    timeout:killMs,
    env:{}, // ZERO inherited environment variables / secrets!
    windowsHide:true,
    maxBuffer:4*1024*1024
   }
  )
  return JSON.parse(stdout)
 }catch(e){
  const timedOut=e.code==='ETIMEDOUT'||e.signal==='SIGTERM'||e.signal==='SIGKILL'
  const oom=/heap out of memory|Allocation failed/i.test(String(e.stderr||e.message||''))
  return {
   ok:false,
   stage:timedOut?'timeout':oom?'oom':'process_error',
   error:timedOut?`격리 프로세스가 시작+실행 전체 한도(코드 ${timeoutMs}ms + 시작 ${bootAllowanceMs}ms) 안에 끝나지 않아 강제 종료`:oom?`메모리 제한(${maxHeapMB}MB) 초과로 격리 프로세스 강제 종료`:(e.message||String(e))
  }
 }
}

/**
 * Prove whether a Bucket A JS closure qualifies as a Proof-Carrying Isolated Foreign JS Node.
 * - `useChildProcessProbe`: set true for untrusted/runtime admission (default false during 634-fn batch where
 *   static proof + codeGeneration-disabled vm runs fast and isolated grader runs in separate process anyway).
 */
export function buildProofCarryingForeignJsNode({origClosureCode,fnName,category,paramKinds=['any'],isMultiArg=paramKinds.length>1,timeoutMs=200,useChildProcessProbe=false}){
 if(category!=='A'){
  return {admitted:false,reason:`Bucket ${category}는 격리 외래 JS 노드 대상에서 제외됩니다 (순수 A군 전용).`}
 }
 const code=String(origClosureCode||'').trim()
 if(!code)return {admitted:false,reason:'원본 JS 클로저 소스가 없습니다.'}

 let toks
 try{toks=tokenizeJS(code)}catch(e){return {admitted:false,reason:`정적 스코프 파싱 실패: ${e.message}`}}
 for(let ti=0;ti<toks.length;ti++){
  const tk=toks[ti]
  if((tk.type==='id'||tk.type==='kw')&&FORBIDDEN_SECURITY_IDS.has(tk.val)){
   return {admitted:false,reason:`정적 보안·순수성 검사 거부: 금지 식별자(${tk.val}) 포함`}
  }
  if(tk.type==='id'&&tk.val==='Math'&&toks[ti+1]?.val==='.'&&toks[ti+2]?.val==='random'){
   return {admitted:false,reason:'정적 보안·순수성 검사 거부: 금지 식별자(Math.random) 포함'}
  }
  if(tk.type==='id'&&tk.val==='Math'&&toks[ti+1]?.val==='['&&toks[ti+2]?.type==='str'&&toks[ti+2]?.val==='random'){
   return {admitted:false,reason:'정적 보안·순수성 검사 거부: 금지 식별자(Math["random"]) 포함'}
  }
  // Block bracket-string access to dangerous prototype/reflection properties (e.g. obj["__proto__"], fn["constructor"], Object["defineProperty"])
  if(tk.type==='str'&&toks[ti-1]?.val==='['&&FORBIDDEN_BRACKET_PROPS.has(tk.val)){
   return {admitted:false,reason:`정적 보안·순수성 검사 거부: 금지 대괄호 속성(["${tk.val}"]) 접근 차단`}
  }
  if(tk.type==='id'&&tk.val==='prototype'){
   const owner=toks[ti-1]?.val==='.'?toks[ti-2]?.val:null
   if(!['Object','Array','String','Number'].includes(owner)){
    return {admitted:false,reason:`정적 보안 검사 거부: 사용자 정의 프로토타입(${owner||'unknown'}.prototype) 접근 차단`}
   }
   // Block ANY write/delete/Object.assign mutation on built-in prototype!
   if(toks[ti+1]?.val==='['){
    return {admitted:false,reason:'정적 보안·순수성 검사 거부: 금지 식별자(prototype[) 포함'}
   }
   if(toks[ti+1]?.val==='.'&&toks[ti+3]?.val==='='){
    return {admitted:false,reason:`정적 보안·순수성 검사 거부: 프로토타입 쓰기(${owner}.prototype.${toks[ti+2]?.val}=) 차단`}
   }
   if(toks[ti-3]?.val==='delete'){
    return {admitted:false,reason:`정적 보안·순수성 검사 거부: 프로토타입 삭제(delete ${owner}.prototype) 차단`}
   }
   if((toks[ti-3]?.val==='('&&toks[ti-4]?.val==='assign'&&toks[ti-6]?.val==='Object')||
      (toks[ti-3]?.val===','&&toks.slice(Math.max(0,ti-10),ti).some(t=>t.val==='assign'))){
    return {admitted:false,reason:`정적 보안·순수성 검사 거부: 프로토타입 변이(Object.assign ${owner}.prototype) 차단`}
   }
  }
 }

 // REAL JS AST Parser + Lexical Scope Analysis (NO regex!): reject if ANY undefined identifier exists!
 const scopeCheck=findUndefinedIdentifiers(code)
 if(!scopeCheck.ok){
  if(scopeCheck.parseError){
   return {admitted:false,reason:`정적 스코프 파싱 실패: ${scopeCheck.parseError}`}
  }
  return {admitted:false,reason:`정적 미정의 식별자 탐지(${scopeCheck.undefinedIdentifiers.slice(0,8).join(', ')})`}
 }

 const probes=probeInputsForParams(paramKinds)
 let succeededCount=0,refErrCount=0

 if(useChildProcessProbe){
  const res=runForeignJsInChildProcess({code,fnName,inputs:probes,isMultiArg,timeoutMs:Math.max(500,timeoutMs)})
  if(!res.ok)return {admitted:false,reason:`격리 프로세스 실행 거부(${res.stage}): ${res.error}`}
  for(const r of res.results){
   if(r.polluted)return {admitted:false,reason:'내장 프로토타입/생성자 오염 감지 — 순수 외래 JS 노드 거부'}
   if(r.mutated)return {admitted:false,reason:'입력값 내부 변이(mutation) 감지 — 순수 외래 JS 노드 거부'}
   if(!r.jsonSafe)return {admitted:false,reason:'JSON 비호환 객체/함수 반환 — 순수 외래 JS 노드 거부'}
   if(!r.threw)succeededCount++
   else if(r.errorName==='ReferenceError'||r.errorName==='SyntaxError')refErrCount++
  }
 }else{
  const ctx=createHardenedVmContext()
  let targetFn=null
  try{
   targetFn=vm.runInContext(`(function(){\n"use strict";\n${code}\nreturn (typeof ${fnName} === 'function') ? ${fnName} : null;\n})()`,ctx,{timeout:timeoutMs})
  }catch(e){
   return {admitted:false,reason:`격리 샌드박스 컴파일 실패: ${e.message}`}
  }
  if(typeof targetFn!=='function'){
   return {admitted:false,reason:`대상 함수(${fnName})를 샌드박스에서 찾을 수 없습니다.`}
  }
  for(const p of probes){
   const cloned=deepClone(p)
   const snap=JSON.stringify(serializeForSnap(p))
   try{
    const res=isMultiArg?targetFn(...cloned):targetFn(cloned)
    if(JSON.stringify(serializeForSnap(cloned))!==snap)return {admitted:false,reason:'입력값 내부 변이(mutation) 감지 — 순수 외래 JS 노드 거부'}
    if(!isJsonSafeReturn(res))return {admitted:false,reason:'JSON 비호환 객체/함수 반환 — 순수 외래 JS 노드 거부'}
    succeededCount++
   }catch(e){
    const errName=e?.name||''
    if(errName==='ReferenceError'||errName==='SyntaxError')refErrCount++
   }
  }
 }

 if(refErrCount>0||succeededCount===0){
  return {admitted:false,reason:`미해결 외부 참조(ReferenceError=${refErrCount}) 또는 정상 실행 불가(성공=${succeededCount})`}
 }

 const closureSha256=crypto.createHash('sha256').update(code,'utf8').digest('hex')
 return {
  admitted:true,
  mode:'sandbox_foreign_js',
  fnName,
  closureSha256,
  code,
  card:{
   executionMode:'sandbox_foreign_js',
   permissions:{file:false,network:false,env:false,time:false,random:false},
   proof:{
    staticPurityVerified:true,
    staticScopeVerified:true,
    processIsolated:true,
    maxHeapMB:64,
    disallowCodegenFromStrings:true,
    emptyEnv:true,
    noGlobalWrite:true,
    noInputMutationProbed:true,
    probesPassed:succeededCount,
    timeoutMs,
    closureSha256
   }
  }
 }
}

/**
 * Single source of truth for separating `올바른 거부` (intrinsic security/mutation/B·C)
 * from `아직 지원 못 함` (unsupported JS feature or missing dep on a pure Bucket A function).
 * Used identically by BOTH `step3_run_exam.mjs` and `test_step3_regression_5fns.mjs`.
 */
export function classifyRejection(category,reason){
 if(category==='B'||category==='C')return {verdict:'올바른 거부',mode:'rejected'}
 const r=String(reason||'')
 // Unsupported JS language/runtime features on pure Bucket A functions (e.g. `this` in SetCache, `Symbol`, missing AST identifiers)
 if(/정적 미정의 식별자|정적 스코프 파싱 실패|미해결 외부 참조|사용자 정의 프로토타입|금지 식별자\((?:this|Symbol|WeakMap|WeakSet|Map|Set)\)|비표준 구문|JSON 비호환/.test(r)){
  return {verdict:'아직 지원 못 함',mode:'unsupported'}
 }
 if(/금지 식별자|금지 대괄호 속성|프로토타입 쓰기|프로토타입 삭제|프로토타입 변이|오염|입력값 내부 변이|파일|네트워크|사설망/.test(r)){
  return {verdict:'올바른 거부',mode:'rejected'}
 }
 return {verdict:'아직 지원 못 함',mode:'unsupported'}
}

function inspectForeignJsResult(r){
 if(!r)return {ok:false,reason:'외래 JS 결과 누락'}
 if(r.polluted)return {ok:false,reason:'격리 외래 JS 실행 차단: 내장 프로토타입/생성자 오염 감지',polluted:true,errorName:r.errorName||'PrototypePollutionError'}
 if(r.mutated)return {ok:false,reason:'격리 외래 JS 실행 차단: 입력값 변이 감지',mutated:true,errorName:'MutationError'}
 if(!r.jsonSafe)return {ok:false,reason:'격리 외래 JS 실행 차단: JSON 비호환 값 반환',errorName:'NonJsonError'}
 if(r.threw)return {ok:false,reason:r.error||'외래 JS 실행 오류',errorName:r.errorName||'Error'}
 // GEOMETRY-01 tacit fix: `result` crossed the process boundary as JSON, where NaN/Infinity silently become null
 // and nested undefined becomes null / disappears. Refuse instead of passing a different value onward.
 // BANJUNG-01: prefer worker-side real JS type inspection (`nonJsonSpecial`) so literal {__special:"NaN"} objects pass.
 const bad=Object.prototype.hasOwnProperty.call(r,'nonJsonSpecial')?r.nonJsonSpecial:findNonJsonSpecial(r.serializedResult,false)
 if(bad)return {ok:false,reason:`격리 외래 JS 실행 차단: 결과에 JSON으로 옮길 수 없는 값(${bad})이 있어 다른 값으로 바뀌는 대신 오류로 처리합니다.`,errorName:'NonJsonSpecialError'}
 return {ok:true,value:r.result}
}

/**
 * Execute a verified Proof-Carrying Foreign JS Node in a REAL separate OS child process!
 */
export function runForeignJsNode(nodeSpec,input,{isMultiArg=false,timeoutMs=600,maxHeapMB=64}={}){
 const out=runForeignJsInChildProcess({
  code:nodeSpec.code,
  fnName:nodeSpec.fnName,
  inputs:[input],
  isMultiArg,
  timeoutMs,
  maxHeapMB
 })
 if(!out.ok)throw Error(`격리 외래 JS 실행 차단(${out.stage}): ${out.error}`)
 const chk=inspectForeignJsResult(out.results[0])
 if(!chk.ok)throw Error(chk.reason)
 return chk.value
}

/**
 * BANJUNG-01: Batch-execute a Foreign JS Node over an array of items in ONE isolated OS child process.
 * Preserves full isolation (--max-old-space-size, --disallow-code-generation-from-strings, empty env,
 * per-item mutation & prototype pollution checks, code timeout) and pinpoints which item(s) failed.
 */
export function runForeignJsNodeBatch(nodeSpec,items,{isMultiArg=false,timeoutMs=600,maxHeapMB=64,collectResults=false}={}){
 if(!Array.isArray(items))throw Error('격리 외래 JS 목록 묶음 실행은 배열 입력이 필요합니다.')
 if(items.length===0){
  return collectResults?{ok:true,results:[],failures:[],bootMs:0,execMs:0}:[]
 }
 const out=runForeignJsInChildProcess({
  code:nodeSpec.code,
  fnName:nodeSpec.fnName,
  inputs:items,
  isMultiArg,
  timeoutMs,
  maxHeapMB
 })
 if(!out.ok){
  const idx=Number.isInteger(out.failedIndex)?out.failedIndex:null
  const where=idx!==null?`[항목 ${idx+1}번째(인덱스 ${idx})] `:''
  throw Object.assign(Error(`격리 외래 JS 묶음 실행 차단(${out.stage}): ${where}${out.error}`),{
   stage:out.stage,
   failedIndex:idx,
   failures:idx!==null?[{index:idx,itemNumber:idx+1,reason:out.error,stage:out.stage}]:[]
  })
 }
 const values=new Array(items.length)
 const failures=[]
 for(let i=0;i<items.length;i++){
  const chk=inspectForeignJsResult(out.results[i])
  if(chk.ok){
   values[i]=chk.value
  }else{
   values[i]=undefined
   failures.push({
    index:i,
    itemNumber:i+1,
    reason:chk.reason,
    errorName:chk.errorName||'Error',
    polluted:!!chk.polluted,
    mutated:!!chk.mutated
   })
  }
 }
 if(collectResults){
  return {ok:failures.length===0,results:values,failures,bootMs:out.bootMs,execMs:out.execMs}
 }
 if(failures.length>0){
  const first=failures[0]
  const more=failures.length>1?` (외 ${failures.length-1}건 실패)`:''
  throw Object.assign(Error(`격리 외래 JS 묶음 실행 실패 — 항목 ${first.itemNumber}번째(인덱스 ${first.index}): ${first.reason}${more}`),{
   failedIndex:first.index,
   failures,
   partialResults:values
  })
 }
 return values
}

// -0 is allowed (NOL normalizes -0 to 0 everywhere). Top-level undefined is allowed (it stays undefined).
function findNonJsonSpecial(v,nested){
 if(v&&typeof v==='object'&&!Array.isArray(v)&&typeof v.__special==='string'){
  if(v.__special==='NaN'||v.__special==='Infinity'||v.__special==='-Infinity'||v.__special==='non_json')return v.__special
  if(v.__special==='undefined'&&nested)return 'undefined(배열/객체 안)'
  return null
 }
 if(v===null||typeof v!=='object')return null
 for(const x of Array.isArray(v)?v:Object.values(v)){const b=findNonJsonSpecial(x,true);if(b)return b}
 return null
}
