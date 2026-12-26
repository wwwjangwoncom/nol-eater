import {NOL} from '../engine/runtime.mjs'
import {UniverseStore} from './universe.mjs'
import {checkPlan} from './unit_contract.mjs'
import {createHash} from 'node:crypto'
const fmt='nol-address-bundle/1'
const fail=msg=>{throw Object.assign(Error('NOL_BUNDLE: '+msg),{status:400})}
const digest=obj=>createHash('sha256').update(JSON.stringify(obj)).digest('hex')
function record(obj){
 if(!obj||typeof obj!=='object'||Array.isArray(obj))fail('record expected')
 return obj
}
export async function packGraphs(graphs){
 const packet={format:fmt,sources:{},graphs:structuredClone(graphs)}
 for(const p of Object.values(packet.graphs)){
  const keys=Object.keys(p.versionStore)
  for(const n of p.nodes){
   if(n.source!==p.versionStore[n.address])fail('unknown source')
   delete n.source
  }
  for(const k of keys){
   if(Object.hasOwn(packet.sources,k)&&packet.sources[k]!==p.versionStore[k])fail('source conflict')
   packet.sources[k]=p.versionStore[k]
  }
  p.versionStore=keys
 }
 await inspectBundle(packet)
 return packet
}
export async function inspectBundle(packet){
 if(packet?.format!==fmt)fail('format')
 const sources=record(packet.sources),graphs=record(packet.graphs)
 const keys=Object.keys(graphs)
 if(!keys.length||keys.length>256)fail('graph count')
 const uses=new Map(),ids=new Map(),items=[]
 for(const [key,src] of Object.entries(sources)){
  if(typeof src!=='string'||await NOL.address(src)!==key)fail('address mismatch')
 }
 let expanded=0
 for(const [file,p] of Object.entries(graphs)){
  if(!file.endsWith('.nolproj')||/[\\/:]/.test(file)||p?.format!=='nol-universe/0.3-geometry')fail('project format')
  if(!Array.isArray(p.nodes)||!Array.isArray(p.edges)||!Array.isArray(p.versionStore))fail('graph')
  const local=new Set(),edges=new Set(),versions=new Set(p.versionStore)
  for(const key of versions)if(!Object.hasOwn(sources,key))fail('missing version')
  for(const n of p.nodes){
   if(!n||typeof n.id!=='string'||!n.id||local.has(n.id)||!versions.has(n.address)||Object.hasOwn(n,'source'))fail('node or version')
   local.add(n.id)
   expanded+=sources[n.address].length
   if(expanded>32000000)fail('expanded size')
   if(!uses.has(n.address))uses.set(n.address,[])
   uses.get(n.address).push({file,id:n.id,name:n.name})
   if(!ids.has(n.id))ids.set(n.id,new Set())
   ids.get(n.id).add(n.address)
  }
  for(const e of p.edges){
   if(!e||!e.id||edges.has(e.id)||!local.has(e.from)||!local.has(e.to))fail('edge')
   edges.add(e.id)
  }
  items.push({file,name:p.name,nodes:local.size,edges:edges.size})
 }
 const shared=[...uses].map(([address,entries])=>({address,name:entries[0].name,count:entries.length,files:[...new Set(entries.map(x=>x.file))]})).filter(x=>x.count>1).sort((a,b)=>b.count-a.count)
 return {digest:digest(packet),items,shared,unique:uses.size,variants:[...ids.values()].filter(set=>set.size>1).length}
}
export async function stageGraph(packet,file,expected){
 const info=await inspectBundle(packet)
 if(info.digest!==expected||!Object.hasOwn(packet.graphs,file))fail('preview changed')
 const p=structuredClone(packet.graphs[file])
 p.versionStore=Object.fromEntries(p.versionStore.map(k=>[k,packet.sources[k]]))
 p.permissions={}
 const trial=new UniverseStore({graphMode:'geometry'})
 for(const n of p.nodes){
  if(n.foreignJsSpec||n.card?.foreignJsSpec||n.card?.executionMode==='sandbox_foreign_js')fail('foreign code')
  n.source=p.versionStore[n.address]
  n.analysis=await trial._analyzeSource(n.source,{storeVersion:false})
  if(n.analysis.parseError||n.analysis.address!==n.address)fail('invalid source')
  n.verified=false
  n.lastResult=null
  n.lastError=null
 }
 trial.loadJSON(p,{trustRoleConfirm:false})
 const programs=new Set(['main',...p.edges.filter(e=>e.kind==='pipe').map(e=>e.program||'main')])
 for(const program of programs){
  const pipes=trial._geometryPipeEdges(program)
  const connected=new Set(pipes.flatMap(e=>[e.from,e.to]))
  if(program==='main')for(const n of p.nodes)if(n.source.includes('@nol-in')&&!connected.has(n.id)) fail('missing unit input')
  checkPlan(trial.nodes,[...connected],pipes)
  const indegree=new Map([...connected].map(k=>[k,0])),next=new Map()
  for(const e of pipes){
   indegree.set(e.to,indegree.get(e.to)+1)
   if(!next.has(e.from))next.set(e.from,[])
   next.get(e.from).push(e.to)
  }
  const roots=[...connected].filter(k=>!indegree.get(k))
  for(const id of roots)for(const k of next.get(id)||[]){
   indegree.set(k,indegree.get(k)-1)
   if(!indegree.get(k))roots.push(k)
  }
  if(roots.length!==connected.size)fail('cycle')
 }
 return trial.toJSON()
}
