import vm from 'node:vm'
import {NOL,localHost,nolVM} from '../engine/runtime.mjs'

/**
 * Isolated Grader Worker (STEP 2)
 * - Runs in a separate process (stdin JSON -> stdout JSON), zero shared memory with harvester.
 * - Ground truth is ALWAYS obtained by executing the original JS function, never guessed.
 * - Compares: (1) return value, (2) error thrown parity, (3) input mutation parity.
 * - Uses deterministic seeded PRNG and >= 30 inputs (normal + boundary + adversarial).
 */

function makeRng(seed){
 let s=(seed>>>0)||1
 return ()=>{
  s=(s+0x6D2B79F5)>>>0
  let t=Math.imul(s^(s>>>15),1|s)
  t=(t+Math.imul(t^(t>>>7),61|t))^t
  return ((t^(t>>>14))>>>0)/4294967296
 }
}

function deepClone(v){
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(deepClone)
 const out={}
 for(const k of Object.keys(v))out[k]=deepClone(v[k])
 return out
}

function canonicalEqual(a,b){
 if(a===b)return true
 if(typeof a==='number'&&typeof b==='number'){
  if(Number.isNaN(a)&&Number.isNaN(b))return true
  const na=a===0?0:a,nb=b===0?0:b
  if(na===nb)return true
  if(Number.isFinite(na)&&Number.isFinite(nb)&&Math.abs(na-nb)<=1e-12)return true
  return false
 }
 if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
 if(Array.isArray(a)!==Array.isArray(b))return false
 if(Array.isArray(a)){
  if(a.length!==b.length)return false
  for(let i=0;i<a.length;i++)if(!canonicalEqual(a[i],b[i]))return false
  return true
 }
 const ka=Object.keys(a).sort(),kb=Object.keys(b).sort()
 if(ka.length!==kb.length)return false
 for(let i=0;i<ka.length;i++){
  if(ka[i]!==kb[i]||!canonicalEqual(a[ka[i]],b[kb[i]]))return false
 }
 return true
}

function genOneValue(kind,rng,idx){
 if(kind==='number'){
  const boundaries=[0,-0,1,-1,2,-2,0.5,-0.5,100,-100,1e6,-1e6,0.125,999999.99,-999999.99]
  if(idx<boundaries.length)return boundaries[idx]
  if(idx===boundaries.length)return null // weird value
  return Math.round((rng()-0.5)*2000*100)/100
 }
 if(kind==='string'){
  const boundaries=['',' ','a','A','0','hello world','  trim me  ','한글 테스트','UPPER_lower-123','a,b,c','foo/bar/baz','🎉emoji한글','line1\nline2']
  if(idx<boundaries.length)return boundaries[idx]
  if(idx===boundaries.length)return null
  const alphabet='abcXYZ012_- 한글'
  const len=1+Math.floor(rng()*16)
  let s=''
  for(let i=0;i<len;i++)s+=alphabet[Math.floor(rng()*alphabet.length)]
  return s
 }
 if(kind==='num_array'){
  const boundaries=[[],[0],[1],[-1],[1,2,3],[-5,0,5],[100,100,100],[0.1,0.2,0.3],[-1e5,1e5]]
  if(idx<boundaries.length)return deepClone(boundaries[idx])
  if(idx===boundaries.length)return null
  const len=1+Math.floor(rng()*10)
  return Array.from({length:len},()=>Math.round((rng()-0.5)*200*10)/10)
 }
 if(kind==='str_array'){
  const boundaries=[[],[''],['a'],['a','b','a'],['한글','영문','123'],['  x  ','y']]
  if(idx<boundaries.length)return deepClone(boundaries[idx])
  if(idx===boundaries.length)return null
  const len=1+Math.floor(rng()*6)
  return Array.from({length:len},(_,j)=>`item_${Math.floor(rng()*5)}_${j}`)
 }
 if(kind==='obj_array'){
  const boundaries=[
   [],
   [{id:'1',price:100,qty:2}],
   [{id:'1',price:-5,qty:1},{id:'2',price:10,qty:0}],
   [{id:'A',price:50,qty:1},{id:'A',price:99,qty:2}],
   [{id:1,name:'x',val:0},{id:2,name:'y',val:-1}]
  ]
  if(idx<boundaries.length)return deepClone(boundaries[idx])
  const len=1+Math.floor(rng()*6)
  return Array.from({length:len},()=>({
   id:'ID'+Math.floor(rng()*4),
   price:Math.round((rng()-0.2)*1000)/10,
   qty:Math.floor(rng()*5)-1
  }))
 }
 if(kind==='object'){
  const boundaries=[{},{a:1,b:2},{a:0,b:-1},{x:'hello',y:''},{KRW:10000,USD:10.5}]
  if(idx<boundaries.length)return deepClone(boundaries[idx])
  return {a:Math.round((rng()-0.5)*100),b:Math.round((rng()-0.5)*100),k:'v'+Math.floor(rng()*10)}
 }
 if(kind==='boolean'){
  return idx%2===0
 }
 // 'any' mixed
 const pool=[0,-1,1,42,3.14,'','abc','한글',[],[1,2,3],{a:1},true,false,null]
 if(idx<pool.length)return deepClone(pool[idx])
 return Math.round((rng()-0.5)*100)
}

export function generateInputs({paramKinds=['any'],count=30,seed=20261224,extraInputs=[]}){
 const rng=makeRng(seed)
 const targetCount=Math.max(30,count)
 const cases=[]
 for(const ex of extraInputs)cases.push(deepClone(ex))
 let idx=0
 while(cases.length<targetCount){
  if(paramKinds.length<=1){
   cases.push(genOneValue(paramKinds[0]||'any',rng,idx++))
  }else{
   cases.push(paramKinds.map(k=>genOneValue(k,rng,idx)))
   idx++
  }
 }
 return cases
}

function runOriginalJS(origCode,fnName,args,isMultiArg){
 const sandbox={Math,Number,String,Array,Object,JSON,Boolean,isNaN,isFinite,parseInt,parseFloat,RegExp,Date,Map,Set,Error,TypeError,RangeError}
 const ctx=vm.createContext(sandbox)
 const wrapped=`${origCode}\nthis.__fn = (typeof ${fnName} === 'function') ? ${fnName} : null;`
 vm.runInContext(wrapped,ctx,{timeout:500})
 if(typeof ctx.__fn!=='function')throw Error(`원본 함수(${fnName})를 찾을 수 없습니다.`)
 const inputClone=deepClone(args)
 const beforeSnap=deepClone(args)
 try{
  const result=isMultiArg?ctx.__fn(...inputClone):ctx.__fn(inputClone)
  const mutated=!canonicalEqual(inputClone,beforeSnap)
  return {threw:false,error:null,result,mutated,afterInput:inputClone}
 }catch(e){
  const mutated=!canonicalEqual(inputClone,beforeSnap)
  return {threw:true,error:e?.message||String(e),result:undefined,mutated,afterInput:inputClone}
 }
}

async function runCandidate({candidateKind='nol',candidateSource,fnName,args,isMultiArg,library={}}){
 const inputClone=deepClone(args)
 const beforeSnap=deepClone(args)
 if(candidateKind==='js'){
  const sandbox={Math,Number,String,Array,Object,JSON,Boolean,isNaN,isFinite,parseInt,parseFloat,RegExp,Date,Map,Set,Error,TypeError,RangeError}
  const ctx=vm.createContext(sandbox)
  vm.runInContext(`${candidateSource}\nthis.__fn = (typeof ${fnName} === 'function') ? ${fnName} : null;`,ctx,{timeout:500})
  if(typeof ctx.__fn!=='function')throw Error(`후보 함수(${fnName})를 찾을 수 없습니다.`)
  try{
   const result=isMultiArg?ctx.__fn(...inputClone):ctx.__fn(inputClone)
   const mutated=!canonicalEqual(inputClone,beforeSnap)
   return {threw:false,error:null,result,mutated,afterInput:inputClone}
  }catch(e){
   const mutated=!canonicalEqual(inputClone,beforeSnap)
   return {threw:true,error:e?.message||String(e),result:undefined,mutated,afterInput:inputClone}
  }
 }
 // Default: NOL candidate executed in NOL VM
 try{
  const out=await NOL.execute({source:candidateSource,library,input:inputClone},localHost(nolVM))
  const mutated=!canonicalEqual(inputClone,beforeSnap)
  return {threw:false,error:null,result:out.result,mutated,afterInput:inputClone}
 }catch(e){
  const mutated=!canonicalEqual(inputClone,beforeSnap)
  return {threw:true,error:e?.message||String(e),result:undefined,mutated,afterInput:inputClone}
 }
}

async function gradeJob(job){
 const {
  origCode,
  fnName,
  candidateKind='nol',
  candidateSource,
  paramKinds=['any'],
  isMultiArg=paramKinds.length>1,
  count=30,
  seed=20261224,
  extraInputs=[],
  library={}
 }=job

 const inputs=generateInputs({paramKinds,count,seed,extraInputs})
 let passed=0,failed=0
 const failures=[]
 const breakdown={valueMismatch:0,errorMismatch:0,mutationMismatch:0}

 for(let i=0;i<inputs.length;i++){
  const inp=inputs[i]
  const orig=runOriginalJS(origCode,fnName,inp,isMultiArg)
  const cand=await runCandidate({candidateKind,candidateSource,fnName,args:inp,isMultiArg,library})

  let failReason=null
  if(orig.threw!==cand.threw){
   failReason=`error_mismatch (orig.threw=${orig.threw}, cand.threw=${cand.threw})`
   breakdown.errorMismatch++
  }else if(orig.mutated!==cand.mutated||(orig.mutated&&!canonicalEqual(orig.afterInput,cand.afterInput))){
   failReason=`mutation_mismatch (orig.mutated=${orig.mutated}, cand.mutated=${cand.mutated})`
   breakdown.mutationMismatch++
  }else if(!orig.threw&&!canonicalEqual(orig.result,cand.result)){
   failReason=`value_mismatch (expected=${JSON.stringify(orig.result)}, actual=${JSON.stringify(cand.result)})`
   breakdown.valueMismatch++
  }

  if(failReason){
   failed++
   if(failures.length<5){
    failures.push({caseIndex:i,input:inp,expected:orig.result,actual:cand.result,reason:failReason})
   }
  }else{
   passed++
  }
 }

 return {
  ok:failed===0,
  fnName,
  seed,
  inputCount:inputs.length,
  passed,
  failed,
  breakdown,
  failures
 }
}

// Entry point when invoked as standalone child process
const chunks=[]
for await (const ch of process.stdin)chunks.push(ch)
const raw=Buffer.concat(chunks).toString('utf8').trim()
if(raw){
 const job=JSON.parse(raw)
 const report=await gradeJob(job)
 process.stdout.write(JSON.stringify(report))
}
