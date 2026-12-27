import vm from 'node:vm'

/**
 * Isolated Foreign JS Worker Process
 * Launched with: node --max-old-space-size=64 --disallow-code-generation-from-strings foreign_js_worker.mjs
 * with empty env ({}) and hard OS process timeout.
 * - Real OS process + V8 heap boundary (OOM or infinite loop kills ONLY this child process).
 * - V8 --disallow-code-generation-from-strings blocks eval/Function/constructor.constructor at engine level.
 * - vm context has codeGeneration:{strings:false,wasm:false}.
 * - GEOMETRY-01: Object.prototype / Error.prototype are NOT frozen (freezing them crashed the worker on input keys
 *   like `constructor`/`toString` and silently turned `e.name='MyErr'` into a TypeError). Instead every call is
 *   wrapped by a before/after snapshot of built-in prototypes and constructor statics; any change discards the
 *   result, reports `polluted:true` as an error, and restores the built-ins.
 */

// Capture host primitives BEFORE any foreign code runs (foreign code could overwrite e.g. Object.keys).
const H={
 ownKeys:Reflect.ownKeys,
 getDesc:Object.getOwnPropertyDescriptor,
 defProp:Object.defineProperty,
 delProp:Reflect.deleteProperty,
 getProto:Object.getPrototypeOf,
 setProto:Reflect.setPrototypeOf,
 isExt:Object.isExtensible,
 is:Object.is,
 stringify:JSON.stringify,
 isArray:Array.isArray,
}

function deepClone(v){
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(deepClone)
 const o={}
 for(const k of Object.keys(v)){
  if(k==='__proto__')Object.defineProperty(o,k,{value:deepClone(v[k]),enumerable:true,writable:true,configurable:true})
  else o[k]=deepClone(v[k])
 }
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

function createHardenedContext(){
 const safeMath=Object.freeze({
  abs:Math.abs,ceil:Math.ceil,floor:Math.floor,round:Math.round,trunc:Math.trunc,
  max:Math.max,min:Math.min,pow:Math.pow,sqrt:Math.sqrt,sign:Math.sign,
  PI:Math.PI,E:Math.E,LN2:Math.LN2,LN10:Math.LN10
 })
 const sandbox=Object.create(null)
 sandbox.Math=safeMath
 sandbox.Number=Number
 sandbox.String=String
 sandbox.Array=Array
 sandbox.Object=Object
 sandbox.JSON=JSON
 sandbox.Boolean=Boolean
 sandbox.RegExp=RegExp
 sandbox.isNaN=isNaN
 sandbox.isFinite=isFinite
 sandbox.parseInt=parseInt
 sandbox.parseFloat=parseFloat
 sandbox.Error=Error
 sandbox.TypeError=TypeError
 sandbox.RangeError=RangeError
 const ctx=vm.createContext(sandbox,{
  codeGeneration:{strings:false,wasm:false}
 })
 // Defense-in-depth (OWASP Prototype Pollution / CVE-2023-32314 pattern): freeze built-in prototypes that are
 // safe to freeze. Object.prototype and Error.prototype are intentionally left unfrozen (see header) and are
 // guarded by the before/after pollution snapshot instead.
 vm.runInContext(`(function(){
  "use strict";
  [Array.prototype, String.prototype, Number.prototype, RegExp.prototype, Boolean.prototype].forEach(function(p){
   try { Object.freeze(p); } catch (e) {}
  });
 })()`,ctx,{timeout:50})
 return ctx
}

// Objects whose shape must be identical before and after every foreign call.
function pollutionTargets(ctx){
 const hostTargets=[
  Object.prototype,Error.prototype,TypeError.prototype,RangeError.prototype,Function.prototype,
  Array.prototype,String.prototype,Number.prototype,RegExp.prototype,Boolean.prototype,
  Object,Array,String,Number,Boolean,RegExp,JSON,Error,TypeError,RangeError,
 ]
 // Context intrinsics (used by literals `{}`, `[]`, `""`, runtime TypeErrors, functions declared in the context).
 const ctxTargets=vm.runInContext(`(function(){
  var r=[];
  try{r.push(Object.getPrototypeOf({}),Object.getPrototypeOf([]),Object.getPrototypeOf(function(){}),Object.getPrototypeOf(/x/));}catch(e){}
  try{null.x}catch(e){r.push(Object.getPrototypeOf(e),Object.getPrototypeOf(Object.getPrototypeOf(e)))}
  return r;
 })()`,ctx,{timeout:50})
 const seen=new Set(),out=[]
 for(const t of [...hostTargets,...ctxTargets]){if(t&&!seen.has(t)){seen.add(t);out.push(t)}}
 return out
}
function snapshotBuiltins(targets){
 return targets.map(t=>{
  const props=new Map()
  for(const k of H.ownKeys(t))props.set(k,H.getDesc(t,k))
  return {t,proto:H.getProto(t),ext:H.isExt(t),props}
 })
}
function sameDesc(a,b){
 return a.enumerable===b.enumerable&&a.configurable===b.configurable&&a.writable===b.writable&&
  H.is(a.value,b.value)&&H.is(a.get,b.get)&&H.is(a.set,b.set)
}
function findPollution(snap){
 for(const s of snap){
  if(H.getProto(s.t)!==s.proto||H.isExt(s.t)!==s.ext)return true
  const keys=H.ownKeys(s.t)
  if(keys.length!==s.props.size)return true
  for(const k of keys){
   const before=s.props.get(k)
   if(!before)return true
   if(!sameDesc(before,H.getDesc(s.t,k)))return true
  }
 }
 return false
}
// Returns true if every built-in was restored to its snapshot.
function restoreBuiltins(snap){
 try{
  for(const s of snap){
   if(H.getProto(s.t)!==s.proto)H.setProto(s.t,s.proto)
   for(const k of H.ownKeys(s.t))if(!s.props.has(k))H.delProp(s.t,k)
   for(const [k,d] of s.props){const cur=H.getDesc(s.t,k);if(!cur||!sameDesc(d,cur))H.defProp(s.t,k,d)}
  }
 }catch{return false}
 return !findPollution(snap)
}

const chunks=[]
for await (const ch of process.stdin)chunks.push(ch)
const raw=Buffer.concat(chunks).toString('utf8').trim()
if(!raw)process.exit(0)

const job=JSON.parse(raw)
function deserializeVal(v){
 if(v&&typeof v==='object'&&!Array.isArray(v)&&typeof v.__special==='string'){
  if(v.__special==='undefined')return undefined
  if(v.__special==='-0')return -0
  if(v.__special==='NaN')return NaN
  if(v.__special==='Infinity')return Infinity
  if(v.__special==='-Infinity')return -Infinity
 }
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(deserializeVal)
 const o={}
 for(const k of Object.keys(v))o[k]=deserializeVal(v[k])
 return o
}
const {code,fnName,inputs=[],serializedInputs=null,isMultiArg=false,timeoutMs=150,execBudgetMs=null}=job
// GEOMETRY-03 bundle 4-1: process start-up and code run time are measured apart. The parent's kill timer used to
// include node's start-up, so a slow start (busy machine) failed admission although the code itself was fast.
// Now the CODE time limit (execBudgetMs, unchanged value) is enforced here, around the foreign calls only.
const bootMs=Math.round(performance.now())
let execMs=0,budgetHit=false
const effectiveInputs=Array.isArray(serializedInputs)?serializedInputs.map(deserializeVal):inputs

const ctx=createHardenedContext()
const builtinSnap=snapshotBuiltins(pollutionTargets(ctx))
const POLLUTION_MSG='격리 외래 JS 실행 차단: 내장 프로토타입/생성자 오염 감지 — 결과 폐기'
let targetFn=null
try{
 targetFn=vm.runInContext(
  `(function(){\n"use strict";\n${code}\nreturn (typeof ${fnName} === 'function') ? ${fnName} : null;\n})()`,
  ctx,
  {timeout:timeoutMs}
 )
}catch(e){
 process.stdout.write(JSON.stringify({ok:false,stage:'compile',error:e?.message||String(e)}))
 process.exit(0)
}

if(findPollution(builtinSnap)){
 // Top-level closure code polluted built-ins while being compiled: nothing from this job can be trusted.
 restoreBuiltins(builtinSnap)
 process.stdout.write(H.stringify({ok:false,stage:'pollution',polluted:true,error:POLLUTION_MSG}))
 process.exit(0)
}

if(typeof targetFn!=='function'){
 process.stdout.write(JSON.stringify({ok:false,stage:'lookup',error:`Function ${fnName} not found`}))
 process.exit(0)
}

function serializeVal(v){
 if(v===undefined)return {__special:'undefined'}
 if(typeof v==='number'&&Object.is(v,-0))return {__special:'-0'}
 if(typeof v==='number'&&Number.isNaN(v))return {__special:'NaN'}
 if(v===Infinity)return {__special:'Infinity'}
 if(v===-Infinity)return {__special:'-Infinity'}
 if(typeof v==='function'||typeof v==='symbol')return {__special:'non_json'}
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(serializeVal)
 const o={}
 for(const k of Object.keys(v))o[k]=serializeVal(v[k])
 return o
}

// Inspect the REAL JS return value before JSON serialization so literal user objects like {__special:"NaN"}
// are never mistaken for NaN/Infinity/nested undefined markers.
function findActualNonJsonSpecial(v,nested,depth=0){
 if(depth>32)return null
 if(typeof v==='number'){
  if(Number.isNaN(v))return 'NaN'
  if(v===Infinity)return 'Infinity'
  if(v===-Infinity)return '-Infinity'
  return null
 }
 if(v===undefined)return nested?'undefined(배열/객체 안)':null
 if(typeof v==='function'||typeof v==='symbol')return 'non_json'
 if(v===null||typeof v!=='object')return null
 if(H.isArray(v)){
  for(let i=0;i<v.length;i++){const b=findActualNonJsonSpecial(v[i],true,depth+1);if(b)return b}
  return null
 }
 for(const k of Object.keys(v)){const b=findActualNonJsonSpecial(v[k],true,depth+1);if(b)return b}
 return null
}

// Calls run through ONE vm.Script invocation with the code budget as timeout so 1,000+ batched inputs
// do not pay per-item V8 watchdog setup overhead while STILL enforcing:
//  - the exact same code execution timeout (V8 TerminateExecution interrupts any infinite loop immediately),
//  - per-item input mutation check, per-item before/after prototype pollution check, and per-item serialization,
//  - exact `failedIndex` reporting when a timeout or item error happens.
const CALL_KEY='__nolForeignCall_'+Math.random().toString(36).slice(2)
const batchScript=new vm.Script(`(function(){
 "use strict";
 var c=globalThis[${JSON.stringify(CALL_KEY)}];
 delete globalThis[${JSON.stringify(CALL_KEY)}];
 var n=c.n,f=c.f,m=c.m,before=c.before,after=c.after,STOP=c.STOP;
 for(var i=0;i<n;i++){
  var a=before(i);
  if(a===STOP)continue;
  var threw=false,res=null,err=null;
  try{res=m?f(...a):f(a);}catch(e){threw=true;err=e;}
  after(i,threw,res,err);
 }
})()`)

// Each entry is serialized immediately (before the next foreign call) so later pollution cannot alter earlier output.
const results=[]
const pollutedEntry=extra=>H.stringify({threw:true,error:POLLUTION_MSG+(extra||''),errorName:'PrototypePollutionError',polluted:true,mutated:false,afterInput:null,jsonSafe:true})
let aborted=false
let curIdx=-1
let curCallStart=0
let curIsPrimIn=true
let curCloned=null
let curSnap=null
const STOP_SYM=Symbol('stop')

function beforeItem(i){
 curIdx=i
 if(aborted){results.push(pollutedEntry(' (복구 실패로 미실행)'));return STOP_SYM}
 const inp=effectiveInputs[i]
 curIsPrimIn=(inp===null||typeof inp!=='object')
 if(curIsPrimIn){
  curCloned=inp
  curSnap=null
 }else{
  curCloned=deepClone(inp)
  curSnap=H.stringify(serializeVal(inp))
 }
 curCallStart=performance.now()
 return curCloned
}

function afterItem(i,threw,res,err){
 execMs+=performance.now()-curCallStart
 if(findPollution(builtinSnap)){
  // Discard whatever the call produced; restore built-ins; if restore fails, refuse to run anything else.
  if(!restoreBuiltins(builtinSnap))aborted=true
  results.push(pollutedEntry())
  return
 }
 let entry
 try{
  const mutated=curIsPrimIn?false:(H.stringify(serializeVal(curCloned))!==curSnap)
  if(!threw){
   const jsonSafe=isJsonSafeReturn(res)
   const nonJsonSpecial=findActualNonJsonSpecial(res,false)
   entry=H.stringify({threw:false,error:null,result:jsonSafe?res:null,serializedResult:serializeVal(res),nonJsonSpecial,mutated,afterInput:mutated?serializeVal(curCloned):null,jsonSafe,isUndefined:res===undefined})
  }else{
   entry=H.stringify({
    threw:true,
    error:String(err?.message||err),
    errorName:String(err?.name||'Error'),
    mutated,
    afterInput:mutated?serializeVal(curCloned):null,
    jsonSafe:true
   })
  }
 }catch(e){
  entry=H.stringify({threw:true,error:'외래 JS 결과 직렬화 실패',errorName:'Error',mutated:false,afterInput:null,jsonSafe:true})
 }
 // Getters on returned/input objects can run foreign code during serialization: check again only when non-primitive.
 const needPostCheck=!curIsPrimIn||(res!==null&&typeof res==='object')||(threw&&err!==null&&typeof err==='object')
 if(needPostCheck&&findPollution(builtinSnap)){
  if(!restoreBuiltins(builtinSnap))aborted=true
  entry=pollutedEntry()
 }
 results.push(entry)
}

if(effectiveInputs.length>0){
 if(Number.isFinite(execBudgetMs)){
  const budget=Math.max(1,Math.floor(execBudgetMs))
  const ctrl=Object.create(null)
  ctrl.n=effectiveInputs.length;ctrl.f=targetFn;ctrl.m=isMultiArg;ctrl.before=beforeItem;ctrl.after=afterItem;ctrl.STOP=STOP_SYM
  Object.defineProperty(ctx,CALL_KEY,{value:ctrl,configurable:true,enumerable:false,writable:false})
  const tRun=performance.now()
  try{
   batchScript.runInContext(ctx,{timeout:budget})
  }catch(e){
   execMs+=Math.max(0,performance.now()-curCallStart)
   if(e&&e.code==='ERR_SCRIPT_EXECUTION_TIMEOUT'){
    const idxLabel=curIdx>=0?`항목 ${curIdx+1}번째(인덱스 ${curIdx}) 실행 중 `:''
    process.stdout.write(H.stringify({ok:false,stage:'timeout',failedIndex:curIdx>=0?curIdx:null,error:`${idxLabel}코드 실행 시간 제한(${execBudgetMs}ms) 초과로 중단 (프로세스 시작 ${bootMs}ms는 제외)`,bootMs,execMs:Math.round(execMs)}))
    process.exit(0)
   }
   process.stdout.write(H.stringify({ok:false,stage:'runtime',failedIndex:curIdx>=0?curIdx:null,error:String(e?.message||e),bootMs,execMs:Math.round(execMs)}))
   process.exit(0)
  }finally{
   try{delete ctx[CALL_KEY]}catch{}
  }
  void tRun
 }else{
  for(let i=0;i<effectiveInputs.length;i++){
   const a=beforeItem(i)
   if(a===STOP_SYM)continue
   let res=null,threw=false,err=null
   try{res=isMultiArg?targetFn(...a):targetFn(a)}catch(e){threw=true;err=e}
   afterItem(i,threw,res,err)
  }
 }
}
process.stdout.write('{"ok":true,"bootMs":'+bootMs+',"execMs":'+Math.round(execMs)+',"results":['+results.join(',')+']}')
