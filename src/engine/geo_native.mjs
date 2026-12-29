// Warm Persistent Rust Geometry Engine Bridge (Stage 1: Rust Bottom)
// Serializes a UniverseStore geometry graph once, caches it inside the persistent `nol-geo-native.exe` process,
// and executes subsequent runs in microseconds over length-prefixed binary frames!
import fs from 'node:fs'
import crypto from 'node:crypto'
import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {NOL,wire} from './runtime.mjs'

const BIN_PATH=fileURLToPath(new URL(process.platform==='win32'?'./nol-geo-native.exe':'./nol-geo-native',import.meta.url))

// Public, independently authored native numeric profile. The JS engine
// remains the reference for every graph outside this deliberately closed set.
function numericGraphEligible(graph){
 if(!graph?.pure||!Array.isArray(graph.order)||!graph.order.length||graph.order.length>128||
    graph.answerIds?.length!==1||graph.answerIds[0]!==graph.order.at(-1))return false
 if(new Set(graph.order).size!==graph.order.length)return false
 let totalOps=0
 for(const [i,id] of graph.order.entries()){
  const n=graph.nodes[id]
  if(!n||n.gate||n.boxGraph||!n.mods||Object.keys(n.mods).length!==1)return false
  if(i===0?n.inputSpec?.mode!=='start':n.inputSpec?.mode!=='single'||n.inputSpec.from!==graph.order[i-1])return false
  const p=n.mods[n.rootId]
  if(!p||Object.keys(p.fn||{}).length||Object.keys(p.use||{}).length||p.then?.length||
    !Array.isArray(p.main)||!p.main.length||p.main.length>4096||(totalOps+=p.main.length)>16384)return false
  let depth=0
  for(const [j,inst] of p.main.entries()){
   if(!Array.isArray(inst))return false
   const [op,arg]=inst
   if(op==='LOAD'&&arg==='input')depth++
   else if(op==='CONST'&&typeof arg==='number'&&Number.isFinite(arg)&&!Object.is(arg,-0))depth++
   else if(op==='UNARY'&&arg==='-'&&depth>=1){}
   else if(op==='BIN'&&['+','-','*','/','%'].includes(arg)&&depth>=2)depth--
   else if(op==='RETURN'&&j===p.main.length-1&&depth===1){}
   else return false
  }
  if(p.main.at(-1)?.[0]!=='RETURN')return false
 }
 return true
}
const unsupported = r => typeof r?.error==='string'&&r.error.startsWith('unsupported:')

export class RustGeometryDaemon{
 constructor(){
  this.child=null
  this.buf=Buffer.alloc(0)
  this.pending=null
  this.queue=Promise.resolve()
  this.registeredGraphs=new Set()
  this._revCache=new WeakMap() // "epoch:rev:startId:prog:tb" -> { gid, pure }
  this._exitHooked=false
 }

 isAvailable(){
  if(this._available===undefined)this._available=fs.existsSync(BIN_PATH)
  return this._available
 }

 _ensureChild(){
  if(this.child&&!this.child.killed)return
  if(!this.isAvailable())throw Error('nol-geo-native 바이너리가 없습니다.')
  const child=this.child=spawn(BIN_PATH,[],{stdio:['pipe','pipe','inherit'],windowsHide:true})
  if(typeof this.child.unref==='function')this.child.unref()
  if(typeof this.child.stdin?.unref==='function')this.child.stdin.unref()
  if(typeof this.child.stdout?.unref==='function')this.child.stdout.unref()
  if(!this._exitHooked){
   this._exitHooked=true
   process.once('exit',()=>this.dispose())
  }
  this.buf=Buffer.alloc(0)
  this.registeredGraphs.clear()
  this.child.stdin.on('error',()=>{})
  this.child.stdout.on('data',chunk=>{
   this.buf=this.buf.length===0?chunk:Buffer.concat([this.buf,chunk])
   while(this.buf.length>=4){
    const len=this.buf.readUInt32LE(0)
    if(this.buf.length<4+len)break
    const payload=this.buf.slice(4,4+len).toString('utf8')
    this.buf=this.buf.slice(4+len)
    if(this.pending){
     const p=this.pending;this.pending=null
     if(typeof this.child?.stdout?.unref==='function')this.child.stdout.unref()
     try{p.resolve(JSON.parse(payload))}catch(e){p.reject(e)}
    }
   }
  })
  const onDead=()=>{
   if(this.child!==child)return
   this.child=null
   this.registeredGraphs.clear()
   this._revCache=new WeakMap()
   if(this.pending){const p=this.pending;this.pending=null;p.reject(Error('Rust geometry daemon exited'))}
  }
  this.child.on('exit',onDead)
  this.child.on('error',onDead)
 }

 _request(obj){
  const run=()=>new Promise((resolve,reject)=>{
   try{
    this._ensureChild()
    const payload=wire(obj)
    const frame=Buffer.allocUnsafe(4+payload.length)
    frame.writeUInt32LE(payload.length,0)
    frame.set(payload,4)
    this.pending={resolve,reject}
    if(typeof this.child?.stdout?.ref==='function')this.child.stdout.ref()
    this.child.stdin.write(frame)
   }catch(e){reject(e)}
  })
  const next=this.queue.then(run,run)
  this.queue=next.catch(()=>{})
  return next
 }

 dispose(){
  if(this.child){const child=this.child;this.child=null;try{child.kill()}catch{}}
  if(this.pending){const p=this.pending;this.pending=null;p.reject(Error('Rust geometry daemon disposed'))}
  this.registeredGraphs.clear()
  this._revCache=new WeakMap()
 }

 /**
  * Compile a UniverseStore geometry graph into the portable Rust wire format.
  * Returns null if any node uses unsupported host bridges/foreign JS (triggers seamless JS fallback!).
  */
 async buildPortableGraph(universe,startId,{program='main',tieBreak='asc'}={}){
  const buildSub=async(sId,prog)=>{
   const g=universe.resolveGeometryGraph(sId,{program:prog})
   const nodesObj={}
   const sigParts=[prog,g.order.join(',')]
   let allPure=true

   for(const id of g.order){
    const node=universe.nodes.get(id)
    if(!node)return null
    if(node.kind==='reference'||node.card?.executionMode==='reference'||node.card?.executionMode==='sandbox_foreign_js'||node.card?.foreignJsSpec||node.foreignJsSpec)return null // Foreign JS sandboxed nodes run in JS worker
    const spec=g.inputsOf.get(id)
    const inputSpec=spec.mode==='start'
     ?{mode:'start'}
     :spec.mode==='source'
      ?{mode:'source'}
      :spec.mode==='single'
       ?{mode:'single',from:spec.edge.from}
       :{mode:'merge',edges:spec.edges.map(e=>({from:e.from,port:universe._geometryPortOf(e),optional:e.optional===true}))}

    let boxGraph=null,boxExit=''
    let mods=null,rootId='',statePrefix=''
    if(node.box){
     const inner=await buildSub(node.box.entry,node.box.program)
     if(!inner)return null
     boxGraph=inner
     boxExit=node.box.exit
     if(!inner.pure)allPure=false
     sigParts.push(`${id}:box:${inner.sig}`)
    }else{
     const src=node.source||'return input'
     if(NOL.compileCached(src).imports.size)return null // This public numeric profile deliberately has no imports.
     const resolved=await NOL.resolve(src,{})
     if(node.address&&node.address!==resolved.root)throw Object.assign(Error('Geometry source/address mismatch; use updateNode'),{code:'CONFLICT'})
     if(resolved.caps.length>0)return null // Host bridges (net.fetch, media.*, wait, table, mail) stay in JS host
     const mMap={}
     for(const [mid,p] of resolved.programs){
      if(!p.pure)allPure=false
      if(p.events.size>0)return null
      for(const op of p.main){
       if(op[0]==='CALL'&&['wait','parallel','emit','table','mail','bridge','parse','log','exp','sin','cos'].includes(op[1]))return null
      }
      for(const [,fn] of p.fns){
       for(const op of fn.code){
        if(op[0]==='CALL'&&['wait','parallel','emit','table','mail','bridge','parse','log','exp','sin','cos'].includes(op[1]))return null
       }
      }
      mMap[mid]={
       main:p.main,
       fn:Object.fromEntries([...p.fns].map(([k,v])=>[k,[v.args,v.code]])),
       use:Object.fromEntries(p.imports),
       then:p.chain,
      }
     }
     mods=mMap
     rootId=resolved.root
     statePrefix=`geo:${node.id}::${node.address||resolved.root}`
     sigParts.push(`${id}:${node.address||resolved.root}:${node.gate?1:0}:${JSON.stringify(inputSpec)}`)
    }

    nodesObj[id]={
     name:node.name,
     gate:node.gate===true,
     storedInput:node.input??null,
     inputSpec,
     ...(boxGraph?{boxGraph,boxExit}:{mods,rootId,statePrefix}),
    }
   }

   // Compute answer node IDs (matching UniverseStore._geometryAnswerNodes)
   const marked=g.order.filter(id=>universe._isGeometryOutput(universe.nodes.get(id),prog))
   const endNodes=Array.isArray(g.endIds)?g.endIds:(Array.isArray(g.ends)?g.ends:g.order.filter(id=>!(universe.edges||[]).some(e=>e.from===id&&g.order.includes(e.to))))
   const answerIds=marked.length?marked:endNodes
   const sig=`${sigParts.join('|')}|ans:${answerIds.join(',')}|tb:${tieBreak}`
   return {sig,pure:allPure,order:g.order,nodes:nodesObj,answerIds}
  }

  return await buildSub(startId,program)
 }

 async runGeometry(universe,startId,{input,program='main',useCache=true,persistState=true,tieBreak='asc',includeTrace=true,graphSig=''}={}){
  const startNode=universe.nodes.get(startId)
  const startInput=input!==undefined?input:(startNode?.input??null)
  if(typeof startInput!=='number'||!Number.isFinite(startInput)||Object.is(startInput,-0))return null
  // Identical ids and revisions can represent different branches in one process.
  let cache=this._revCache.get(universe)
  if(!cache){cache=new Map();this._revCache.set(universe,cache)}
  const revKey=`${universe.epoch||1}:${universe.revision||0}:${startId}:${program}:${tieBreak}:${graphSig}`
  let entry=cache.get(revKey)
  if(entry===null)return null // Known unsupported graph for this revision
  if(!entry){
   const graph=await this.buildPortableGraph(universe,startId,{program,tieBreak})
   if(!graph||!numericGraphEligible(graph)){
    if(cache.size>256)cache.clear()
    cache.set(revKey,null)
    return null
   }
   const gid=crypto.createHash('sha256').update(wire(graph)).digest('hex')
   if(!this.registeredGraphs.has(gid)){
    const reg=await this._request({op:'register',graphId:gid,graph})
    if(unsupported(reg))return null
    if(reg.error)throw Error(reg.error)
    this.registeredGraphs.add(gid)
   }
   entry={gid,pure:graph.pure,order:graph.order.slice()}
   if(cache.size>256)cache.clear()
   cache.set(revKey,entry)
  }

  const statePayload={}
  const tRun0=performance.now()
  const res=await this._request({
   op:'run_cached',
   graphId:entry.gid,
   input:startInput,
   state:statePayload,
   useCache:!!useCache,
   includeTrace:!!includeTrace,
  })
  const execMs=performance.now()-tRun0
  if(unsupported(res))return null
  if(res.error)throw Error(res.error)
  if(typeof res.result!=='number'||!Number.isFinite(res.result)||!Array.isArray(res.values)||res.values.length!==entry.order.length||res.values.some(x=>typeof x!=='number'||!Number.isFinite(x))||res.values.at(-1)!==res.result)throw Error('Invalid native numeric result')
  if(persistState&&!entry.pure&&res.state&&typeof res.state==='object'){
   Object.assign(universe.state,res.state)
  }
  return {
   result:res.result,
   outputs:Object.fromEntries(entry.order.map((id,i)=>[id,res.values[i]])),
   logs:res.logs||[],
   steps:res.steps||[],
   backend:'rust-geometry',
   cached:!!res.cached,
   execMs,
  }
 }
}

export const sharedRustGeometry=new RustGeometryDaemon()
