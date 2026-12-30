import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import {ReuseIndex} from './reuse_engine.mjs'
import {NOL,localHost,nolVM} from '../engine/runtime.mjs'
import {sharedRustGeometry} from '../engine/geo_native.mjs'
import {runForeignJsNode,runForeignJsNodeBatch} from './foreign_js_sandbox.mjs'
import {applyRoleCheck,checkNodeRole,isValidAiRoleConfirm,makeHumanRoleConfirm,withoutDerivedRoleCheck} from './role_check.mjs'

// GEOMETRY-01: opt-in graph mode where edges are the program and node sources are never rewritten.
export const GRAPH_MODE_LEGACY='legacy'
export const GRAPH_MODE_GEOMETRY='geometry'
export const GEOMETRY_FORMAT='nol-universe/0.3-geometry'
const LEGACY_FORMAT='nol-universe/0.2'
const CODE_EDGE_KINDS=new Set(['pipe','ref','data','use'])
// GEOMETRY-03: the value of a branch that a 문지기 (gate) did not let through. Never null, never stored.
export const GEOMETRY_SKIP=Symbol('geometry-skipped')
const DEFAULT_NOL_HOST=localHost(nolVM)
function compiledNolCached(source){
 const src=source||'return input'
 return NOL.compileCached?NOL.compileCached(src):NOL.compile(src)
}

function canonicalEqual(a,b){
 if(a===b)return true
 if(typeof a==='number'&&typeof b==='number'){
  if(Number.isNaN(a)&&Number.isNaN(b))return true
  return (a===0?0:a)===(b===0?0:b)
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

/**
 * Incremental Bounded 3D Spatial Grid (P1 #5, H72, H74)
 * - Supports O(1) incremental upsert/remove by key (nodeId or index) without full rebuild.
 * - Prevents enormous empty-grid scans by choosing populated-cell vs box traversal adaptively.
 */
export class SpatialGrid{
 constructor(cellSize=160){
  this.cellSize=cellSize
  this.cells=new Map()     // "cx,cy,cz" -> {cx,cy,cz,items:Set<any>}
  this.itemCell=new Map()  // key -> "cx,cy,cz"
 }
 clear(){
  this.cells.clear()
  this.itemCell.clear()
 }
 _cellCoords(x,y,z){
  const s=this.cellSize
  return [Math.floor(x/s),Math.floor(y/s),Math.floor(z/s)]
 }
 upsert(key,x,y,z){
  const [cx,cy,cz]=this._cellCoords(x,y,z)
  const nextKey=`${cx},${cy},${cz}`
  const prevKey=this.itemCell.get(key)
  if(prevKey===nextKey)return false
  if(prevKey!==undefined){
   const oldB=this.cells.get(prevKey)
   if(oldB){
    oldB.items.delete(key)
    if(oldB.items.size===0)this.cells.delete(prevKey)
   }
  }
  let b=this.cells.get(nextKey)
  if(!b){b={cx,cy,cz,items:new Set()};this.cells.set(nextKey,b)}
  b.items.add(key)
  this.itemCell.set(key,nextKey)
  return true
 }
 insert(key,x,y,z){
  return this.upsert(key,x,y,z)
 }
 remove(key){
  const prevKey=this.itemCell.get(key)
  if(prevKey===undefined)return false
  const oldB=this.cells.get(prevKey)
  if(oldB){
   oldB.items.delete(key)
   if(oldB.items.size===0)this.cells.delete(prevKey)
  }
  this.itemCell.delete(key)
  return true
 }
 queryBox(minX,maxX,minY,maxY,minZ,maxZ,limit=2500){
  const s=this.cellSize,out=[]
  const x0=Math.floor(minX/s),x1=Math.floor(maxX/s)
  const y0=Math.floor(minY/s),y1=Math.floor(maxY/s)
  const z0=Math.floor(minZ/s),z1=Math.floor(maxZ/s)
  const boxCells=(x1-x0+1)*(y1-y0+1)*(z1-z0+1)

  // Bounded traversal: if the query box spans more cells than actually exist, iterate populated cells!
  if(boxCells>this.cells.size||boxCells>4096){
   let visited=0
   for(const b of this.cells.values()){
    visited++
    if(b.cx>=x0&&b.cx<=x1&&b.cy>=y0&&b.cy<=y1&&b.cz>=z0&&b.cz<=z1){
     for(const item of b.items){
      out.push(item)
      if(out.length>=limit)return {indices:out,keys:out,truncated:true,cellsVisited:visited}
     }
    }
   }
   return {indices:out,keys:out,truncated:false,cellsVisited:visited}
  }

  let visited=0
  for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++)for(let z=z0;z<=z1;z++){
   visited++
   const b=this.cells.get(`${x},${y},${z}`)
   if(b){
    for(const item of b.items){
     out.push(item)
     if(out.length>=limit)return {indices:out,keys:out,truncated:true,cellsVisited:visited}
    }
   }
  }
  return {indices:out,keys:out,truncated:false,cellsVisited:visited}
 }
}

/**
 * Single Authoritative Universe Store (P0 #1, #2 + P1 #5, #6)
 * - Permanent Node Identity (`id`) strictly separated from immutable Content/Version Hash (`address`).
 * - Live references (`refMode: 'live'`) vs Pinned versions (`refMode: 'pinned'`).
 * - Editing B in A->B atomically rewires live dependents, invalidates affected caches,
 *   and records a single atomic delta for clean Undo/Redo!
 * - Strict Lock Enforcement: non-user actors can NEVER mutate, unlock, connect, disconnect,
 *   or indirectly rewire a locked node.
 * - Dependency-driven invalidation + pure deterministic result caching (excludes side effects).
 */
import {workloadProfile} from './workload_profile.mjs'
import {checkConnection,checkPlan} from './unit_contract.mjs'
export class UniverseStore{
 constructor(options={}){
  this.name=options.name||'NOL-EATER 우주'
  this.filePath=options.filePath||null
  this.version='0.3'
  // 'legacy' (default): connectNodes writes `use`/`then` into the upstream source (old files & behaviour unchanged).
  // 'geometry' (opt-in): edges are the single source of truth; connect/disconnect never touch source/address.
  this.graphMode=options.graphMode===GRAPH_MODE_GEOMETRY?GRAPH_MODE_GEOMETRY:GRAPH_MODE_LEGACY
  this.nodes=new Map()          // permanent id -> Node
  this.edges=[]                 // {id, from, to, kind, refMode:'live'|'pinned', alias, targetAddress, label}
  this.versionStore={}          // immutable @sha256 -> source (supports pinned refs + history)
  this.selected=new Set()
  this.undoStack=[]
  this.redoStack=[]
  this.maxUndo=250
  this.state={}
  this.permissions={}
  this.patterns={};this.reuse=new ReuseIndex()
  this.resultCache=new Map()    // cacheKey -> {result, logs, steps, backend, ts}
  this.nodeCacheKeys=new Map()  // nodeId -> Set<cacheKey> (O(1) scoped invalidation!)
  this.dependents=new Map()     // targetNodeId -> Set<dependentNodeId> (all pipe/ref)
  this.liveDependents=new Map() // targetNodeId -> Set<dependentNodeId> (live pipe/ref only)
  this.sharedClones=new Map()   // originNodeId -> Set<cloneNodeId>
  this.outgoingEdges=new Map()  // fromNodeId -> Set<edge> (O(deg) edge adjacency index!)
  this.incomingEdges=new Map()  // toNodeId -> Set<edge>
  this.deltaLog=[]              // recent incremental deltas for GUI delta polling (P1 #5)
  // Incremental spatial index + minimap tile cache for 100K-1M node scale
  this.idList=[]
  this.coords=new Float32Array(0)
  this.grid=new SpatialGrid(160)
  this.minimapTileSize=256
  this.minimapTiles=new Map()   // "tx,ty" -> {tx,ty,count}
  this.nodeMinimapTile=new Map()// nodeId -> "tx,ty"
  this.dirtyIndex=false
  this.spatialIndexRebuilds=0
  this.incrementalIndexUpdates=0
  this.cacheInvalidations=0
  this.revision=0
  this.epoch=1
 }

 reset({name='새 우주',graphMode=GRAPH_MODE_GEOMETRY}={}){
  this.graphMode=graphMode===GRAPH_MODE_GEOMETRY?GRAPH_MODE_GEOMETRY:GRAPH_MODE_LEGACY
  this.name=name
  this.filePath=null
  this.nodes.clear()
  this.edges=[]
  this.versionStore={}
  this.selected.clear()
  this.undoStack=[]
  this.redoStack=[]
  this.state={}
  this.permissions={}
  this.patterns={};this.reuse=new ReuseIndex()
  this.resultCache.clear()
  this.nodeCacheKeys.clear()
  this.deltaLog=[]
  this.grid.clear()
  this.minimapTiles.clear()
  this.nodeMinimapTile.clear()
  this.dirtyIndex=false
  this.revision=0
  this.epoch=(this.epoch||1)+1
  this._rebuildDependentsIndex()
 }

 _newId(prefix='node'){
  return `${prefix}_${crypto.randomBytes(6).toString('hex')}`
 }

 _clone(v){return (v===null||v===undefined||typeof v!=='object')?v:JSON.parse(JSON.stringify(v))}

 _updateMinimapNode(id,node){
  const prev=this.nodeMinimapTile.get(id)
  if(!node){
   if(prev!==undefined){
    const tile=this.minimapTiles.get(prev)
    if(tile){tile.count--;if(tile.count<=0)this.minimapTiles.delete(prev)}
    this.nodeMinimapTile.delete(id)
   }
   return
  }
  const s=this.minimapTileSize
  const tx=Math.floor((Number(node.x)||0)/s),ty=Math.floor((Number(node.y)||0)/s)
  const next=`${tx},${ty}`
  if(prev===next)return
  if(prev!==undefined){
   const oldT=this.minimapTiles.get(prev)
   if(oldT){oldT.count--;if(oldT.count<=0)this.minimapTiles.delete(prev)}
  }
  let t=this.minimapTiles.get(next)
  if(!t){t={tx,ty,count:0};this.minimapTiles.set(next,t)}
  t.count++
  this.nodeMinimapTile.set(id,next)
 }

 _applyIncrementalSpatialDelta(changedNodesMap){
  if(!changedNodesMap)return
  if(this.dirtyIndex)return
  for(const [id,val] of Object.entries(changedNodesMap)){
   if(val===null){
    this.grid.remove(id)
    this._updateMinimapNode(id,null)
    this.incrementalIndexUpdates++
   }else{
    const n=this.nodes.get(id)||val
    if(n){
     this.grid.upsert(id,Number(n.x)||0,Number(n.y)||0,Number(n.z)||0)
     this._updateMinimapNode(id,n)
     this.incrementalIndexUpdates++
    }
   }
  }
 }

 _recordDelta(label,before,after,{recordUndo=true}={}){
  this.revision++
  const entry={rev:this.revision,label,before,after,ts:Date.now()}
  if(recordUndo){
   this.undoStack.push(entry)
   if(this.undoStack.length>this.maxUndo)this.undoStack.shift()
   this.redoStack.length=0
  }
  const edgesChanged=after.edges!==null&&after.edges!==undefined
  this.deltaLog.push({rev:this.revision,label,nodes:after.nodes||{},edgesChanged})
  if(this.deltaLog.length>200)this.deltaLog.shift()
  this._applyIncrementalSpatialDelta(after.nodes)
  if(edgesChanged){
   this._rebuildEdgeIndices()
  }
  if(after.nodes){
   // Incremental sharedClone update without scanning all nodes (runs even when edgesChanged!)
   for(const [id,val] of Object.entries(after.nodes)){
    const prev=before?.nodes?.[id]
    if(prev&&prev.shareMode==='shared'&&prev.originId){
     const s=this.sharedClones.get(prev.originId)
     if(s){s.delete(id);if(!s.size)this.sharedClones.delete(prev.originId)}
    }
    if(val&&val.shareMode==='shared'&&val.originId){
     let s=this.sharedClones.get(val.originId)
     if(!s){s=new Set();this.sharedClones.set(val.originId,s)}
     s.add(id)
    }
   }
  }
 }

 _rebuildEdgeIndices(){
  this.dependents.clear()
  this.liveDependents.clear()
  this.outgoingEdges.clear()
  this.incomingEdges.clear()
  for(const e of this.edges){
   let outS=this.outgoingEdges.get(e.from)
   if(!outS){outS=new Set();this.outgoingEdges.set(e.from,outS)}
   outS.add(e)
   let inS=this.incomingEdges.get(e.to)
   if(!inS){inS=new Set();this.incomingEdges.set(e.to,inS)}
   inS.add(e)
   if(e.kind==='pipe'||e.kind==='ref'){
    let set=this.dependents.get(e.to)
    if(!set){set=new Set();this.dependents.set(e.to,set)}
    set.add(e.from)
    if(e.refMode!=='pinned'){
     let lset=this.liveDependents.get(e.to)
     if(!lset){lset=new Set();this.liveDependents.set(e.to,lset)}
     lset.add(e.from)
    }
   }
  }
 }

 _rebuildDependentsIndex(){
  this._rebuildEdgeIndices()
  this.sharedClones.clear()
  for(const [id,n] of this.nodes){
   if(n.shareMode==='shared'&&n.originId){
    let s=this.sharedClones.get(n.originId)
    if(!s){s=new Set();this.sharedClones.set(n.originId,s)}
    s.add(id)
   }
  }
 }

 _collectLiveAffectedIds(seedIds){
  const affected=new Set()
  const queue=[]
  for(const id of seedIds){
   if(id&&!affected.has(id)){affected.add(id);queue.push(id)}
  }
  while(queue.length){
   const cur=queue.shift()
   const ldeps=this.liveDependents.get(cur)
   if(ldeps){
    for(const d of ldeps){
     if(!affected.has(d)){affected.add(d);queue.push(d)}
    }
   }
   const clones=this.sharedClones.get(cur)
   if(clones){
    for(const c of clones){
     if(!affected.has(c)){affected.add(c);queue.push(c)}
    }
   }
  }
  return affected
 }

 recordRuntimeUpdate(nodeId){
  const n=this.nodes.get(nodeId)
  if(!n)return
  this.revision++
  this.deltaLog.push({rev:this.revision,label:'실행 결과: '+n.name,nodes:{[nodeId]:n},edgesChanged:false})
  if(this.deltaLog.length>200)this.deltaLog.shift()
 }

 getDeltaSince(sinceRev,sinceEpoch=null){
  const rev=Number(sinceRev)||0
  if(sinceEpoch!==null&&sinceEpoch!==undefined&&sinceEpoch!==''&&Number(sinceEpoch)!==this.epoch){
   return {revision:this.revision,epoch:this.epoch,fullSyncRequired:true}
  }
  if(rev>this.revision){
   return {revision:this.revision,epoch:this.epoch,fullSyncRequired:true}
  }
  if(rev===this.revision)return {revision:this.revision,epoch:this.epoch,fullSyncRequired:false,changedNodes:[],deletedIds:[],edgesChanged:false}
  if(!this.deltaLog.length||rev<this.deltaLog[0].rev-1){
   return {revision:this.revision,epoch:this.epoch,fullSyncRequired:true}
  }
  const changed=new Map(),deleted=new Set()
  let edgesChanged=false
  for(const d of this.deltaLog){
   if(d.rev<=rev)continue
   if(d.edgesChanged)edgesChanged=true
   for(const [id,val] of Object.entries(d.nodes||{})){
    if(val===null){changed.delete(id);deleted.add(id)}
    else{deleted.delete(id);changed.set(id,this.nodes.get(id)||val)}
   }
  }
  return {
   revision:this.revision,
   epoch:this.epoch,
   fullSyncRequired:false,
   changedNodes:[...changed.values()],
   deletedIds:[...deleted],
   edges:edgesChanged?this.edges:undefined,
   edgesChanged
  }
 }

 /**
  * Get all transitive dependent node IDs affected when `nodeId` changes (P1 #6)
  */
 getAffectedDependents(nodeId){
  const affected=new Set([nodeId])
  const queue=[nodeId]
  while(queue.length){
   const cur=queue.shift()
   const deps=this.dependents.get(cur)
   if(!deps)continue
   for(const d of deps){
    if(!affected.has(d)){affected.add(d);queue.push(d)}
   }
  }
  return affected
 }

 setCachedResult(nodeId,cacheKey,resObj){
  if(!cacheKey)return
  // Clone on write to prevent caller-side mutation from poisoning the pure result cache!
  this.resultCache.set(cacheKey,this._clone(resObj))
  let set=this.nodeCacheKeys.get(nodeId)
  if(!set){set=new Set();this.nodeCacheKeys.set(nodeId,set)}
  set.add(cacheKey)
  if(this.resultCache.size>2000){
   const oldest=this.resultCache.keys().next().value
   this.resultCache.delete(oldest)
   const oldId=oldest.split('|')[0]
   const os=this.nodeCacheKeys.get(oldId)
   if(os){os.delete(oldest);if(!os.size)this.nodeCacheKeys.delete(oldId)}
  }
 }

 getCachedResult(cacheKey){
  const hit=cacheKey?this.resultCache.get(cacheKey):null
  return hit?this._clone(hit):null
 }

 invalidateSubgraph(nodeId){
  const affected=this.getAffectedDependents(nodeId)
  for(const id of affected){
   const n=this.nodes.get(id)
   if(n){n.lastResult=null;n.lastError=null}
   const keys=this.nodeCacheKeys.get(id)
   if(keys){
    for(const k of keys)this.resultCache.delete(k)
    this.nodeCacheKeys.delete(id)
    this.cacheInvalidations++
   }else{
    for(const k of this.resultCache.keys()){
     if(k.startsWith(id+'|')){this.resultCache.delete(k);this.cacheInvalidations++}
    }
   }
  }
  return affected
 }

 /**
  * Pure deterministic execution cache helpers (P1 #6)
  * Excludes any node (or dependency) with side effects: put, state, emit, bridge, wait.
  */
 isPureDeterministic(nodeId){
  const visited=new Set()
  const stack=[nodeId]
  while(stack.length){
   const id=stack.pop()
   if(visited.has(id))continue
   visited.add(id)
   const n=this.nodes.get(id)
   if(!n)return false
   if(n.analysis?.hasSideEffects)return false
   // GEOMETRY-01 tacit fix: a `use`d library with state()/put()/bridge() makes this node impure too.
   if(n.card?.executionMode!=='sandbox_foreign_js'&&!this._sourceClosureInfo(n.source).pure)return false
   const out=this.outgoingEdges.get(id)
   if(out){
    for(const e of out){
     if(e.kind==='pipe'||e.kind==='ref')stack.push(e.to)
    }
   }
  }
  return true
 }

 buildCacheKey(nodeId,input){
  const n=this.nodes.get(nodeId)
  if(!n)return null
  const out=this.outgoingEdges.get(nodeId)
  const depParts=[]
  if(out){
   for(const e of out){
    if(e.kind==='pipe'||e.kind==='ref'){
     depParts.push(`${e.to}:${e.refMode==='pinned'?e.targetAddress:(this.nodes.get(e.to)?.address||e.targetAddress)}`)
    }
   }
  }
  depParts.sort()
  const inHash=crypto.createHash('sha1').update(JSON.stringify(input??null)).digest('hex')
  return `${nodeId}|${n.address}|${depParts.join(',')}|${inHash}`
 }

 rebuildSpatialIndex(){
  const n=this.nodes.size
  this.idList=new Array(n)
  if(this.coords.length<n*3)this.coords=new Float32Array(Math.max(n*3,64*3))
  this.grid.clear()
  this.minimapTiles.clear()
  this.nodeMinimapTile.clear()
  let i=0
  for(const [id,node] of this.nodes){
   this.idList[i]=id
   const x=Number(node.x)||0,y=Number(node.y)||0,z=Number(node.z)||0
   this.coords[i*3]=x;this.coords[i*3+1]=y;this.coords[i*3+2]=z
   this.grid.upsert(id,x,y,z)
   this._updateMinimapNode(id,node)
   i++
  }
  this.dirtyIndex=false
  this.spatialIndexRebuilds++
 }

 /**
  * Scoped visible viewport query (H72, H74):
  * - Uses incremental 3D spatial grid (no full rebuild on single edits!).
  * - Never drops nearby nodes with uniform array stride (prioritizes by distance to viewport center when > maxCount).
  * - Uses edge adjacency index to collect ONLY visible edges (no all-edge scan!).
  */
 queryVisible(bounds){
  if(this.dirtyIndex||this.grid.itemCell.size!==this.nodes.size)this.rebuildSpatialIndex()
  const {minX=-1e6,maxX=1e6,minY=-1e6,maxY=1e6,minZ=-1e6,maxZ=1e6,maxCount=1500,selectedIds=[]}=bounds||{}
  const cx=(minX+maxX)/2,cy=(minY+maxY)/2,cz=(minZ+maxZ)/2
  const {keys,truncated,cellsVisited}=this.grid.queryBox(minX,maxX,minY,maxY,minZ,maxZ,Math.max(maxCount*4,4000))
  const candidates=[]
  let nodesVisited=0
  for(let k=0;k<keys.length;k++){
   nodesVisited++
   const id=keys[k]
   const node=this.nodes.get(id)
   if(!node)continue
   if(node.x<minX||node.x>maxX||node.y<minY||node.y>maxY||node.z<minZ||node.z>maxZ)continue
   candidates.push(node)
  }
  let res=candidates
  if(candidates.length>maxCount){
   candidates.sort((a,b)=>{
    const da=(a.x-cx)*(a.x-cx)+(a.y-cy)*(a.y-cy)+(a.z-cz)*(a.z-cz)
    const db=(b.x-cx)*(b.x-cx)+(b.y-cy)*(b.y-cy)+(b.z-cz)*(b.z-cz)
    return da-db
   })
   res=candidates.slice(0,maxCount)
  }
  const visSet=new Set(res.map(n=>n.id))
  for(const sid of selectedIds){
   if(!visSet.has(sid)&&this.nodes.has(sid)){
    res.push(this.nodes.get(sid))
    visSet.add(sid)
   }
  }
  // Scoped visible edges via adjacency index (O(|visible| * deg), NEVER O(|allEdges|))
  const edgeSet=new Set()
  let edgesVisited=0
  for(const id of visSet){
   const out=this.outgoingEdges.get(id)
   if(out){
    for(const e of out){
     edgesVisited++
     if(visSet.has(e.to))edgeSet.add(e)
    }
   }
  }
  return {
   total:this.nodes.size,
   matched:candidates.length,
   returned:res.length,
   truncated:truncated||candidates.length>maxCount,
   cellsVisited,
   nodesVisited,
   edgesVisited,
   indexMode:'incremental',
   nodes:res,
   edges:[...edgeSet]
  }
 }

 getMinimapSummary(){
  if(this.dirtyIndex||this.nodeMinimapTile.size!==this.nodes.size)this.rebuildSpatialIndex()
  const tiles=[]
  let minTx=Infinity,maxTx=-Infinity,minTy=Infinity,maxTy=-Infinity
  for(const t of this.minimapTiles.values()){
   tiles.push(t)
   if(t.tx<minTx)minTx=t.tx
   if(t.tx>maxTx)maxTx=t.tx
   if(t.ty<minTy)minTy=t.ty
   if(t.ty>maxTy)maxTy=t.ty
  }
  return {
   tileSize:this.minimapTileSize,
   totalNodes:this.nodes.size,
   tileCount:tiles.length,
   bounds:tiles.length?{minTx,maxTx,minTy,maxTy}:null,
   tiles
  }
 }

 /**
  * Scoped single-node read: returns node, direct incident edges, and neighbor summaries without loading the whole universe.
  */
 getNodeScoped(id){
  const node=this.nodes.get(id)
  if(!node)return null
  const edges=[]
  const neighborIds=new Set()
  const out=this.outgoingEdges.get(id)
  if(out)for(const e of out){edges.push(e);neighborIds.add(e.to)}
  const inc=this.incomingEdges.get(id)
  if(inc)for(const e of inc){edges.push(e);neighborIds.add(e.from)}
  const neighbors=[]
  for(const nid of neighborIds){
   if(nid===id)continue
   const nb=this.nodes.get(nid)
   if(nb)neighbors.push({id:nb.id,name:nb.name,kind:nb.kind,address:nb.address,versionNum:nb.versionNum,x:nb.x,y:nb.y,z:nb.z})
  }
  return {node,edges,neighbors,totalNodes:this.nodes.size,revision:this.revision}
 }

 async _analyzeSource(source,{storeVersion=false}={}){
  const src=source||''
  const address=await NOL.address(src)
  if(storeVersion)this.versionStore[address]=src
  let compiled=null,parseError=null
  try{compiled=compiledNolCached(src||'return input')}catch(e){parseError=e.message}
  // Detect side effects statically so unsafe caching is NEVER used (P1 #6)
  const hasSideEffects=/\b(put|state|emit|bridge|wait)\s*\(/.test(src)||(compiled?[...compiled.caps].length>0:false)
  return {
   address,
   parseError,
   hasSideEffects,
   fns:compiled?[...compiled.fns.keys()]:[],
   events:compiled?[...compiled.events.keys()]:[],
   imports:compiled?Object.fromEntries(compiled.imports):{},
   chain:compiled?[...compiled.chain]:[],
   caps:compiled?[...compiled.caps]:[],
   tests:compiled?compiled.tests.map(t=>t.name):[],
   opCount:compiled?compiled.main.length:0
  }
 }

 _stageStateMigrations(oldAddr,newAddr,beforeState,afterState){
  if(!oldAddr||!newAddr||oldAddr===newAddr)return
  for(const k of Object.keys(this.state)){
   // GEOMETRY-02: geometry state keys are "geo:<nodeId>::<address>/<name>" — migrate the address part too
   const gm=k.startsWith('geo:')?k.match(/^(geo:[^:]+::)(.*)$/):null
   const pre=gm?gm[1]:'',rest=gm?gm[2]:k
   if(rest===oldAddr||rest.startsWith(oldAddr+':')||rest.startsWith(oldAddr+'/')){
    const dst=pre+newAddr+rest.slice(oldAddr.length)
    if(!(dst in beforeState)){
     beforeState[dst]=Object.prototype.hasOwnProperty.call(this.state,dst)?this._clone(this.state[dst]):undefined
    }
    const val=this._clone(this.state[k])
    afterState[dst]=val
    this.state[dst]=val
   }
  }
 }

 _migrateStatePrefix(oldAddr,newAddr){
  if(!oldAddr||!newAddr||oldAddr===newAddr)return
  for(const k of Object.keys(this.state)){
   if(k===oldAddr||k.startsWith(oldAddr+':')||k.startsWith(oldAddr+'/')){
    this.state[newAddr+k.slice(oldAddr.length)]=this._clone(this.state[k])
   }
  }
 }

 _assertNotLockedForActor(node,actor,action='수정'){
  if(!node)return
  if(actor!=='user'&&node.locked){
   throw Error(`잠긴 노드(${node.name})는 ${actor}가 ${action}할 수 없습니다.`)
  }
 }

 async createNode(spec={}, {actor='user',recordUndo=true,tx=null}={}){
  if(tx)this.assertTransactionValid(tx)
  const id=spec.id||this._newId(spec.kind||'node')
  if(this.nodes.has(id))throw Error('이미 존재하는 노드 ID: '+id)
  if(spec.parentId){
   this._assertNotLockedForActor(this.nodes.get(spec.parentId),actor,'하위 노드 추가')
  }
  const source=typeof spec.source==='string'?spec.source:'return input'
  // Stage async analysis OUTSIDE the synchronous critical section
  const meta=await this._analyzeSource(source,{storeVersion:false})

  // === Synchronous Atomic Publish Critical Section (NO await!) ===
  if(tx)this.assertTransactionValid(tx)
  if(this.nodes.has(id))throw Object.assign(Error('이미 존재하는 노드 ID: '+id),{code:'CONFLICT'})
  if(spec.parentId){
   this._assertNotLockedForActor(this.nodes.get(spec.parentId),actor,'하위 노드 추가')
  }
  const angle=this.nodes.size*0.85,r=140+Math.sqrt(this.nodes.size)*48
  const card=this._normalizeCard(spec,meta,{allowRoleConfirm:false})
  const node={
   id,
   name:spec.name||'새 노드',
   kind:spec.kind||'program', // program | cluster | part | skill | plugin | data | api | task | bridge | file
   source,
   input:spec.input!==undefined?spec.input:null,
   ports:{inType:card.contract.inType,outType:card.contract.outType}, // C27 typed port compatibility
   card, // STEP 1: 부품 신분증 (계약·권한·의존성·출처·시험기록·흉터)
   address:meta.address,
   versionNum:1,
   parentId:spec.parentId||null,
   originId:spec.originId||null,
   shareMode:spec.shareMode||'independent',
   locked:actor==='user'?!!spec.locked:false,
   assignedProvider:spec.assignedProvider||null, // P1 #8 per-node model assignment
   assignedModel:spec.assignedModel||null,
   tags:Array.isArray(spec.tags)?[...spec.tags]:[],
   description:spec.description||'',
   originKind:spec.originKind||'nol',
   x:spec.x!==undefined?Number(spec.x):Math.round(Math.cos(angle)*r),
   y:spec.y!==undefined?Number(spec.y):Math.round(Math.sin(angle)*r*0.72),
   z:spec.z!==undefined?Number(spec.z):Math.round(Math.sin(angle*2.3)*r*0.35),
   analysis:meta,
   lastResult:null,
   lastError:null,
   verified:!!spec.verified,
   ...(spec.box?{box:this._clone(spec.box)}:{}), // GEOMETRY-02: box = {program, entry, exit, outerProgram}
   ...(spec.gate===true?{gate:true}:{}), // GEOMETRY-03: 문지기 (condition node)
   ...(spec.mapItems===true?{mapItems:true}:{}), // BANJUNG-01: batch-map an array across a foreign JS node in one process
   ...(Array.isArray(spec.outputOf)&&spec.outputOf.length?{outputOf:[...new Set(spec.outputOf.map(String))].sort()}:{}), // GEOMETRY-03: "답" marks
   createdAt:Date.now(),
   updatedAt:Date.now()
  }
  applyRoleCheck(node) // GEOMETRY-02: the 1node1role tag is earned by a check, never attached blindly
  const beforeEdges=this._clone(this.edges)
  this.versionStore[meta.address]=source
  this.nodes.set(id,node)
  let edgesChanged=false
  if(node.parentId&&this.nodes.has(node.parentId)){
   this.edges.push({id:this._newId('edge'),from:node.parentId,to:id,kind:'contain',refMode:'live',label:'포함'})
   edgesChanged=true
  }
  if(spec.extraEdge){
   this.edges.push(spec.extraEdge)
   edgesChanged=true
  }
  this._recordDelta('노드 생성: '+node.name,
   {nodes:{[id]:null},edges:edgesChanged?beforeEdges:null},
   {nodes:{[id]:this._clone(node)},edges:edgesChanged?this._clone(this.edges):null},
   {recordUndo}
  )
  if(tx)tx.committed=true
  return node
 }

 /**
  * Update node with:
  * - Staged async source analysis OUTSIDE the commit critical section (zero await during publish!)
  * - Immediate pre-publish validation of all affected optimistic versions (prevents concurrent lost updates!)
  * - Strict lock enforcement (P0 #2: AI can NEVER unlock or mutate locked nodes!)
  * - Atomic live-reference rewiring (P0 #1: editing B updates live A->B edges & A's source atomically!)
  * - Single atomic delta so Undo/Redo restores B, A, state migrations, and edges together!
  */
 async updateNode(id,patch,{actor='user',recordUndo=true,tx=null}={}){
  const maxAttempts=tx?1:4
  for(let attempt=0;attempt<maxAttempts;attempt++){
   if(tx)this.assertTransactionValid(tx)
   const node=this.nodes.get(id)
   if(!node)throw Object.assign(Error('노드를 찾을 수 없습니다: '+id),{code:tx?'CONFLICT':'NOT_FOUND'})

   // P0 #2: Strict lock enforcement — AI can NEVER unlock or modify a locked node!
   if(actor!=='user'){
    if(node.locked)throw Error(`잠긴 노드(${node.name})는 AI가 수정하거나 잠금 해제할 수 없습니다.`)
    if(patch.locked!==undefined)throw Error(`AI는 노드(${node.name})의 잠금 상태를 변경할 수 없습니다.`)
   }

   // Snapshot versions of target + all potentially affected live dependents/shared clones BEFORE async staging
   const affectedIds=this._collectLiveAffectedIds([id])
   const stageVersions=new Map()
   for(const aid of affectedIds){
    const an=this.nodes.get(aid)
    if(an)stageVersions.set(aid,an.versionNum||1)
   }
   const stageEdgeCount=this.edges.length

   // === Stage Phase (async, strictly NO mutations to `this.*`) ===
   const next=this._clone(node)
   let substantiveChanged=false
   for(const k of ['name','kind','input','parentId','tags','description','x','y','z','shareMode','ports','verified','assignedProvider','assignedModel']){
    if(patch[k]!==undefined){
     next[k]=this._clone(patch[k])
     substantiveChanged=true
    }
   }
   for(const k of ['lastResult','lastError']){
    if(patch[k]!==undefined)next[k]=this._clone(patch[k])
   }
   if(actor!=='user'&&patch.card&&Array.isArray(patch.card.scars)){
    const curScars=node.card?.scars||[]
    if(patch.card.scars.length<curScars.length){
     throw Error('AI는 기존 흉터 기록을 삭제하거나 약화할 수 없습니다.')
    }
   }
   if(actor==='user'&&patch.locked!==undefined){
    next.locked=!!patch.locked
    substantiveChanged=true
   }
   if(patch.role!==undefined){
    next.card={...(next.card||{}),role:String(patch.role??'').trim()}
    substantiveChanged=true
   }
   if(actor==='ai'&&patch.creatorAi&&typeof patch.creatorAi==='object'){
    next.card=next.card||{}
    next.card.provenance={...(next.card.provenance||{}),creatorAi:{provider:String(patch.creatorAi.provider||'').trim(),model:String(patch.creatorAi.model||'').trim()}}
   }

   const oldAddress=node.address
   let sourceChanged=false
   const stagedVersionStore={}
   const stagedStateOps=[]
   const stagedNodes=new Map()
   const propagated=[]

   if(patch.source!==undefined&&patch.source!==node.source){
    sourceChanged=true
    substantiveChanged=true
    next.source=patch.source
    next.analysis=await this._analyzeSource(next.source,{storeVersion:false})
    next.address=next.analysis.address
    // STEP 1: Enforce scars BEFORE committing any new version!
    next.card=this._normalizeCard(next,next.analysis,{allowRoleConfirm:false})
    if(next.card.scars.length>0){
     const scarRes=await this.verifyScars(next.source,next.card.scars)
     if(scarRes.failed>0){
      const first=scarRes.failures[0]
      throw Object.assign(Error(`흉터 시험 실패 (${scarRes.failed}/${next.card.scars.length}건) — 새 버전으로 교체할 수 없습니다: ${first.reason}`),{code:'SCAR_FAILED',failures:scarRes.failures})
     }
     next.card.testHistory.push({at:Date.now(),passed:scarRes.passed,total:next.card.scars.length,failed:0,note:'흉터 회귀 통과'})
    }
    stagedVersionStore[next.address]=next.source
    stagedStateOps.push([oldAddress,next.address])
    next.verified=patch.verified!==undefined?!!patch.verified:false
    next.lastResult=null
    next.lastError=null
   }
   if(substantiveChanged){
    next.versionNum=(node.versionNum||1)+1
   }
   applyRoleCheck(next)
   next.updatedAt=Date.now()
   stagedNodes.set(id,next)

   let stagedEdges=null
   let edgesMutated=false
   if(sourceChanged){
    // Pre-check lock on direct/transitive live dependents before staging
    for(const aid of affectedIds){
     if(aid===id)continue
     const depNode=this.nodes.get(aid)
     if(depNode&&actor!=='user'&&depNode.locked){
      throw Error(`잠긴 상위 노드(${depNode.name})가 이 노드를 라이브 참조 중이므로 AI가 변경할 수 없습니다.`)
     }
    }

    // Stage shared clone propagation
    const clones=this.sharedClones.get(id)
    if(clones){
     for(const otherId of clones){
      const other=this.nodes.get(otherId)
      if(other&&other.shareMode==='shared'&&other.originId===id&&!other.locked){
       const oc=this._clone(other)
       const ocOld=oc.address
       oc.source=next.source
       oc.address=next.address
       oc.analysis=this._clone(next.analysis)
       if(next.card?.provenance?.creatorAi){
        oc.card=oc.card||{}
        oc.card.provenance={...(oc.card.provenance||{}),creatorAi:this._clone(next.card.provenance.creatorAi)}
       }
       oc.versionNum=(oc.versionNum||1)+1
       oc.lastResult=null
       oc.updatedAt=Date.now()
       applyRoleCheck(oc)
       stagedStateOps.push([ocOld,oc.address])
       stagedNodes.set(otherId,oc)
       propagated.push(otherId)
      }
     }
    }

    // Stage live-reference rewiring on cloned edge list & cloned dependent nodes
    stagedEdges=this._clone(this.edges)
    const rewiredQueue=[{targetId:id,oldAddr:oldAddress,newAddr:next.address}]
    const visitedRewire=new Set([id])
    while(rewiredQueue.length){
     const {targetId,oldAddr,newAddr}=rewiredQueue.shift()
     if(oldAddr===newAddr)continue
     for(let i=0;i<stagedEdges.length;i++){
      const e=stagedEdges[i]
      // GEOMETRY-01: geometry pipe edges carry no address text, so neighbours' sources are never rewritten.
      if(this.graphMode===GRAPH_MODE_GEOMETRY&&e.kind==='pipe')continue
      if(e.to===targetId&&(e.kind==='pipe'||e.kind==='ref')&&e.refMode!=='pinned'){
       const liveDep=stagedNodes.get(e.from)||this.nodes.get(e.from)
       if(!liveDep)continue
       if(actor!=='user'&&liveDep.locked){
        throw Error(`잠긴 상위 노드(${liveDep.name})가 이 노드를 라이브 참조 중이므로 AI가 변경할 수 없습니다.`)
       }
       const dep=stagedNodes.has(e.from)?stagedNodes.get(e.from):this._clone(liveDep)
       const depOldAddr=dep.address
       const escaped=oldAddr.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')
       const updatedSrc=dep.source.replace(new RegExp(`"${escaped}"`,'g'),`"${newAddr}"`)
       e.targetAddress=newAddr
       edgesMutated=true
       if(updatedSrc!==dep.source){
        dep.source=updatedSrc
        dep.analysis=await this._analyzeSource(dep.source,{storeVersion:false})
        dep.address=dep.analysis.address
        stagedVersionStore[dep.address]=dep.source
        stagedStateOps.push([depOldAddr,dep.address])
        dep.versionNum=(dep.versionNum||1)+1
        dep.lastResult=null
        dep.lastError=null
        dep.updatedAt=Date.now()
        applyRoleCheck(dep)
        stagedNodes.set(dep.id,dep)
        if(!visitedRewire.has(dep.id)){
         visitedRewire.add(dep.id)
         rewiredQueue.push({targetId:dep.id,oldAddr:depOldAddr,newAddr:dep.address})
        }
       }
      }
     }
    }
   }

   // === Synchronous Atomic Publish Critical Section (ZERO await!) ===
   if(tx){
    this.assertTransactionValid(tx,stageVersions)
    if(edgesMutated&&this.edges.length!==stageEdgeCount){
     throw Object.assign(Error('충돌 감지: 동시 간선 변경으로 커밋을 중단합니다.'),{code:'CONFLICT'})
    }
   }else{
    // Direct non-tx update: detect concurrent drift during async staging and re-stage cleanly
    let drifted=false
    for(const [aid,ver] of stageVersions){
     const cur=this.nodes.get(aid)
     if(!cur||(cur.versionNum||1)!==ver){drifted=true;break}
    }
    if(edgesMutated&&this.edges.length!==stageEdgeCount)drifted=true
    if(drifted){
     if(attempt+1<maxAttempts)continue
     throw Object.assign(Error('충돌 감지: 동시 수정이 경합되어 재시도 한도를 초과했습니다.'),{code:'CONFLICT'})
    }
   }

   // Final synchronous lock re-check before publishing
   if(actor!=='user'){
    for(const nid of stagedNodes.keys()){
     const cur=this.nodes.get(nid)
     if(cur&&cur.locked)throw Error(`잠긴 노드(${cur.name})는 AI가 수정할 수 없습니다.`)
    }
   }

   const beforeNodes={}
   const afterNodes={}
   for(const [nid,sNode] of stagedNodes){
    beforeNodes[nid]=this._clone(this.nodes.get(nid))
    afterNodes[nid]=this._clone(sNode)
   }
   const beforeEdges=edgesMutated?this._clone(this.edges):null
   const beforeState={},afterState={}

   for(const [addr,src] of Object.entries(stagedVersionStore)){
    this.versionStore[addr]=src
   }
   for(const [oAddr,nAddr] of stagedStateOps){
    this._stageStateMigrations(oAddr,nAddr,beforeState,afterState)
   }
   for(const [nid,sNode] of stagedNodes){
    this.nodes.set(nid,sNode)
   }
   if(edgesMutated){
    this.edges=stagedEdges
   }

   this.invalidateSubgraph(id)
   const hasStateDiff=Object.keys(beforeState).length>0
   this._recordDelta('노드 수정: '+next.name,
    {nodes:beforeNodes,edges:beforeEdges,state:hasStateDiff?beforeState:null},
    {nodes:afterNodes,edges:edgesMutated?this._clone(this.edges):null,state:hasStateDiff?afterState:null},
    {recordUndo}
   )
   if(tx)tx.committed=true
   return {node:this.nodes.get(id),propagated,rewired:Object.keys(afterNodes).filter(k=>k!==id)}
  }
 }

 deleteNode(id,{actor='user',recordUndo=true,tx=null}={}){
  if(tx)this.assertTransactionValid(tx)
  const node=this.nodes.get(id)
  if(!node)throw Object.assign(Error('노드를 찾을 수 없습니다: '+id),{code:tx?'CONFLICT':'NOT_FOUND'})
  this._assertNotLockedForActor(node,actor,'삭제')
  // Also prevent AI from deleting a node that a locked node depends on
  if(actor!=='user'){
   for(const e of this.edges){
    if(e.to===id&&this.nodes.get(e.from)?.locked){
     throw Error(`잠긴 노드(${this.nodes.get(e.from).name})가 참조 중인 노드는 삭제할 수 없습니다.`)
    }
   }
  }
  if(this.graphMode!==GRAPH_MODE_GEOMETRY){
   // GEOMETRY-03 2-4: in the old way the connection is TEXT in the user's source ("then <address>", use). Deleting
   // the node left that text, and the old code kept running from the version store. Refuse and say who uses it.
   const users=this._legacyUsersOf(node)
   if(users.length)throw Object.assign(Error(`[${node.name}]을(를) ${users.map(n=>`[${n.name}]`).join(', ')}이(가) 쓰고 있어 지울 수 없습니다. 먼저 그 노드에서 연결을 끊으세요.`),{code:'IN_USE',users:users.map(n=>({id:n.id,name:n.name}))})
  }
  const beforeNode=this._clone(node)
  const beforeEdges=this._clone(this.edges)
  this.invalidateSubgraph(id)
  this.nodes.delete(id)
  this.selected.delete(id)
  this.edges=this.edges.filter(e=>e.from!==id&&e.to!==id)
  const childChangesBefore={},childChangesAfter={}
  for(const [cid,child] of this.nodes){
   if(child.parentId===id){
    childChangesBefore[cid]=this._clone(child)
    child.parentId=node.parentId
    child.versionNum=(child.versionNum||1)+1
    childChangesAfter[cid]=this._clone(child)
   }
  }
  this._recordDelta('노드 삭제: '+node.name,
   {nodes:{[id]:beforeNode,...childChangesBefore},edges:beforeEdges},
   {nodes:{[id]:null,...childChangesAfter},edges:this._clone(this.edges)},
   {recordUndo}
  )
  if(tx)tx.committed=true
  return {deleted:id}
 }

 /**
  * Old-way (legacy) nodes that use `node` LIVE: a live code edge into it, or its address written in their source.
  * A PINNED reference is a frozen revision kept in the version store on purpose (acceptance #38): it keeps working
  * after the node is deleted, so it does not block deletion.
  */
 _legacyUsersOf(node){
  const out=new Map()
  for(const e of this.edges){
   if(e.to!==node.id||e.from===node.id||!CODE_EDGE_KINDS.has(e.kind)||!this.nodes.has(e.from))continue
   if(e.refMode!=='pinned')out.set(e.from,this.nodes.get(e.from))
  }
  // Only LINES say "live". The source text of a live and a pinned link is identical (`use b "@<content hash>"`) and
  // the hash also matches any node with the same code, so text alone cannot tell who uses THIS node.
  return [...out.values()]
 }

 moveNode(id,x,y,z,{actor='user',recordUndo=true,tx=null}={}){
  if(tx)this.assertTransactionValid(tx)
  const node=this.nodes.get(id)
  if(!node)throw Object.assign(Error('노드를 찾을 수 없습니다: '+id),{code:tx?'CONFLICT':'NOT_FOUND'})
  this._assertNotLockedForActor(node,actor,'이동')
  const before=this._clone(node)
  node.x=Number(x);node.y=Number(y);if(z!==undefined)node.z=Number(z)
  node.versionNum=(node.versionNum||1)+1
  node.updatedAt=Date.now()
  this._recordDelta('노드 이동: '+node.name,{nodes:{[id]:before},edges:null},{nodes:{[id]:this._clone(node)},edges:null},{recordUndo})
  if(tx)tx.committed=true
  return node
 }

 /**
  * Connect two nodes with real NOL execution semantics + Live/Pinned reference mode (P0 #1)
  */
 async connectNodes(fromId,toId,kind='pipe',{alias=null,refMode='live',actor='user',recordUndo=true,tx=null,program='main',port=null,optional=false}={}){
  if(tx)this.assertTransactionValid(tx)
  const from=this.nodes.get(fromId),to=this.nodes.get(toId)
  if(!from||!to)throw Object.assign(Error('연결할 노드를 찾을 수 없습니다.'),{code:tx?'CONFLICT':'NOT_FOUND'})
  if(fromId===toId)throw Error('노드는 자기 자신과 연결할 수 없습니다.')
  if(this.graphMode===GRAPH_MODE_GEOMETRY&&CODE_EDGE_KINDS.has(kind)){
   return this._connectGeometry(from,to,kind,{program,port,optional,actor,recordUndo,tx})
  }
  if(this.graphMode===GRAPH_MODE_GEOMETRY&&(kind==='control'||kind==='event')){
   // GEOMETRY-03 3-5: an event line has no effect on a geometry run either — record and show it that way
   return this._connectGeometryControl(from,to,{actor,recordUndo,tx,kind})
  }
  if(this._wouldCreateCycle(fromId,toId,kind)){
   throw Error(`순환 연결 거부: [${from.name}] → [${to.name}] 연결은 무한 순환(Cycle)을 만듭니다.`)
  }
  this._assertNotLockedForActor(from,actor,'연결 변경')
  if(kind==='contain')this._assertNotLockedForActor(to,actor,'포함 관계 변경')

  // C27 + STEP 1: Port/Contract compatibility check for data/pipe edges (reject with zero partial edit!)
  if(kind==='pipe'||kind==='data'){
   const outT=from.card?.contract?.outType||from.ports?.outType||'any'
   const inT=to.card?.contract?.inType||to.ports?.inType||'any'
   if(outT!=='any'&&inT!=='any'&&outT!==inT){
    throw Error(`연결 거부(호환되지 않는 포트): [${from.name}]은(는) ${outT} 형식을 내보내지만, [${to.name}]은(는) ${inT} 형식만 받을 수 있습니다.`)
   }
  }

  // C25: Non-code structural edges: contain, event, control (synchronous)
  if(kind==='event'||kind==='control'){
   const beforeFrom=this._clone(from),beforeEdges=this._clone(this.edges)
   from.versionNum=(from.versionNum||1)+1
   from.updatedAt=Date.now()
   const edge={id:this._newId('edge'),from:fromId,to:toId,kind,refMode:'live',label:kind==='event'?'⚡ 이벤트':'◇ 제어'}
   this.edges.push(edge)
   this._recordDelta(`${kind} 연결`,{nodes:{[fromId]:beforeFrom},edges:beforeEdges},{nodes:{[fromId]:this._clone(from)},edges:this._clone(this.edges)},{recordUndo})
   if(tx)tx.committed=true
   return {edge,from,to}
  }

  if(kind==='contain'){
   let cur=from.parentId
   while(cur){
    if(cur===toId)throw Error('포함 관계 순환은 허용되지 않습니다.')
    cur=this.nodes.get(cur)?.parentId||null
   }
   const beforeTo=this._clone(to),beforeEdges=this._clone(this.edges)
   to.parentId=fromId
   to.versionNum=(to.versionNum||1)+1
   to.updatedAt=Date.now()
   const edge={id:this._newId('edge'),from:fromId,to:toId,kind:'contain',refMode:'live',label:'포함'}
   this.edges.push(edge)
   this._recordDelta('노드 포함: '+to.name,{nodes:{[toId]:beforeTo},edges:beforeEdges},{nodes:{[toId]:this._clone(to)},edges:this._clone(this.edges)},{recordUndo})
   if(tx)tx.committed=true
   return {edge,from,to}
  }

  // Stage async source analysis OUTSIDE the synchronous critical section
  const stageVersions=new Map([[fromId,from.versionNum||1],[toId,to.versionNum||1]])
  let safeAlias=alias||to.name.replace(/[^a-zA-Z0-9_]/g,'').toLowerCase()||'part'
  if(!/^[a-zA-Z_]/.test(safeAlias))safeAlias='p_'+safeAlias
  let idx=1,cand=safeAlias
  while(new RegExp(`\\b${cand}\\b`).test(from.source)){cand=safeAlias+(idx++)}
  const decl=`use ${cand} "${to.address}"\n`
  let newSource=decl+(from.source.trim()||'return input')
  if(kind==='pipe')newSource+=`\nthen ${cand}\n`
  const newAnalysis=await this._analyzeSource(newSource,{storeVersion:false})

  // === Synchronous Atomic Publish Critical Section (ZERO await!) ===
  if(tx)this.assertTransactionValid(tx,stageVersions)
  const liveFrom=this.nodes.get(fromId),liveTo=this.nodes.get(toId)
  if(!liveFrom||!liveTo)throw Object.assign(Error('연결할 노드가 동시 삭제되었습니다.'),{code:'CONFLICT'})
  if(!tx&&((liveFrom.versionNum||1)!==stageVersions.get(fromId)||(liveTo.versionNum||1)!==stageVersions.get(toId))){
   return this.connectNodes(fromId,toId,kind,{alias,refMode,actor,recordUndo,tx:null})
  }
  this._assertNotLockedForActor(liveFrom,actor,'연결 변경')

  const beforeFrom=this._clone(liveFrom),beforeEdges=this._clone(this.edges)
  const beforeState={},afterState={}
  const oldFromAddr=liveFrom.address
  this.versionStore[newAnalysis.address]=newSource
  liveFrom.source=newSource
  liveFrom.analysis=newAnalysis
  liveFrom.address=newAnalysis.address
  this._stageStateMigrations(oldFromAddr,liveFrom.address,beforeState,afterState)
  liveFrom.versionNum=(liveFrom.versionNum||1)+1
  liveFrom.verified=false
  liveFrom.lastResult=null
  liveFrom.updatedAt=Date.now()
  applyRoleCheck(liveFrom)
  const edge={
   id:this._newId('edge'),
   from:fromId,
   to:toId,
   kind,
   refMode:refMode==='pinned'?'pinned':'live',
   label:(refMode==='pinned'?'📌 ':'')+(kind==='pipe'?`→ ${cand}`:`use ${cand}`),
   alias:cand,
   targetAddress:liveTo.address
  }
  this.edges.push(edge)
  this.invalidateSubgraph(fromId)
  const hasStateDiff=Object.keys(beforeState).length>0
  this._recordDelta('노드 연결: '+liveFrom.name+' → '+liveTo.name,
   {nodes:{[fromId]:beforeFrom},edges:beforeEdges,state:hasStateDiff?beforeState:null},
   {nodes:{[fromId]:this._clone(liveFrom)},edges:this._clone(this.edges),state:hasStateDiff?afterState:null},
   {recordUndo}
  )
  const connectUndoEntry=recordUndo?this.undoStack[this.undoStack.length-1]:null
  await this._propagateLiveUpstream(fromId,oldFromAddr,liveFrom.address,actor,connectUndoEntry)
  if(tx)tx.committed=true
  return {edge,from:this.nodes.get(fromId),to:liveTo}
 }

 async _propagateLiveUpstream(startId,oldAddr,newAddr,actor='user',undoEntry=null){
  if(!oldAddr||!newAddr||oldAddr===newAddr)return []
  const queue=[{targetId:startId,oldAddr,newAddr}]
  const visited=new Set([startId])
  const rewired=[]
  while(queue.length){
   const {targetId,oldAddr:oAddr,newAddr:nAddr}=queue.shift()
   const liveEdges=this.edges.filter(e=>e.to===targetId&&e.refMode==='live'&&e.kind!=='contain')
   for(const e of liveEdges){
    const dep=this.nodes.get(e.from)
    if(!dep||visited.has(dep.id))continue
    if(actor!=='user'&&dep.locked)continue
    const depOldAddr=dep.address
    const nextSrc=dep.source.replaceAll(oAddr,nAddr)
    if(nextSrc===dep.source)continue
    const nextAn=await this._analyzeSource(nextSrc,{storeVersion:true})
    // GEOMETRY-01 tacit fix: record upstream rewiring in the SAME undo entry so undo/redo restore the whole program.
    if(undoEntry&&!Object.prototype.hasOwnProperty.call(undoEntry.before.nodes,dep.id))undoEntry.before.nodes[dep.id]=this._clone(dep)
    dep.source=nextSrc
    dep.analysis=nextAn
    dep.address=nextAn.address
    dep.versionNum=(dep.versionNum||1)+1
    dep.lastResult=null
    dep.updatedAt=Date.now()
    e.targetAddress=nAddr
    if(undoEntry)undoEntry.after.nodes[dep.id]=this._clone(dep)
    this.invalidateSubgraph(dep.id)
    visited.add(dep.id)
    rewired.push(dep.id)
    queue.push({targetId:dep.id,oldAddr:depOldAddr,newAddr:dep.address})
   }
  }
  if(undoEntry&&rewired.length&&undoEntry.after.edges)undoEntry.after.edges=this._clone(this.edges)
  return rewired
 }

 setEdgeRefMode(edgeId,refMode,{actor='user'}={}){
  const e=this.edges.find(x=>x.id===edgeId)
  if(!e)throw Error('연결을 찾을 수 없습니다.')
  const from=this.nodes.get(e.from)
  this._assertNotLockedForActor(from,actor,'참조 모드 변경')
  const beforeEdges=this._clone(this.edges)
  const beforeNodes={},afterNodes={}
  if(from){
   beforeNodes[from.id]=this._clone(from)
   from.versionNum=(from.versionNum||1)+1
   from.updatedAt=Date.now()
   afterNodes[from.id]=this._clone(from)
  }
  e.refMode=refMode==='pinned'?'pinned':'live'
  e.label=(e.refMode==='pinned'?'📌 ':'')+(e.kind==='pipe'?`→ ${e.alias}`:`use ${e.alias}`)
  this._recordDelta('참조 모드 변경',{nodes:beforeNodes,edges:beforeEdges},{nodes:afterNodes,edges:this._clone(this.edges)})
  return e
 }

 async disconnectEdge(edgeId,{actor='user',recordUndo=true,tx=null}={}){
  if(tx)this.assertTransactionValid(tx)
  const idx=this.edges.findIndex(e=>e.id===edgeId)
  if(idx<0)throw Object.assign(Error('연결을 찾을 수 없습니다.'),{code:tx?'CONFLICT':'NOT_FOUND'})
  const edge=this.edges[idx]
  const from=this.nodes.get(edge.from)
  this._assertNotLockedForActor(from,actor,'연결 해제')
  if(edge.kind==='contain'){
   const to=this.nodes.get(edge.to)
   if(to)this._assertNotLockedForActor(to,actor,'포함 해제')
  }

  // Stage async source analysis outside critical section
  const stageVersions=new Map()
  if(from)stageVersions.set(from.id,from.versionNum||1)
  let stagedSrc=null,stagedAnalysis=null
  // GEOMETRY-01: in geometry mode the edge IS the connection; removing it never edits any source.
  if(this.graphMode!==GRAPH_MODE_GEOMETRY&&edge.kind!=='contain'&&from&&edge.alias){
   const lines=from.source.split('\n').filter(l=>!l.trim().startsWith(`use ${edge.alias} `)&&l.trim()!==`then ${edge.alias}`)
   stagedSrc=lines.join('\n').trim()||'return input'
   stagedAnalysis=await this._analyzeSource(stagedSrc,{storeVersion:false})
  }

  // === Synchronous Atomic Publish Critical Section (ZERO await!) ===
  if(tx)this.assertTransactionValid(tx,stageVersions)
  const liveIdx=this.edges.findIndex(e=>e.id===edgeId)
  if(liveIdx<0)throw Object.assign(Error('연결이 이미 해제되었습니다.'),{code:'CONFLICT'})
  const liveEdge=this.edges[liveIdx]
  const liveFrom=this.nodes.get(liveEdge.from)
  this._assertNotLockedForActor(liveFrom,actor,'연결 해제')

  const beforeEdges=this._clone(this.edges)
  const beforeNodes={},afterNodes={}
  // BANJUNG-01: in geometry mode removing a pipe edge invalidates upstream cached results & lastResult
  if(this.graphMode===GRAPH_MODE_GEOMETRY&&liveEdge.kind==='pipe'){
   this.invalidateSubgraph(liveEdge.to)
   this.invalidateSubgraph(liveEdge.from)
  }
  this.edges.splice(liveIdx,1)
  let oldFromAddrDis=null
  if(liveEdge.kind==='contain'){
   const to=this.nodes.get(liveEdge.to)
   if(to){
    this._assertNotLockedForActor(to,actor,'포함 해제')
    beforeNodes[to.id]=this._clone(to);to.parentId=null;to.versionNum=(to.versionNum||1)+1;afterNodes[to.id]=this._clone(to)
   }
  }else if(liveFrom&&liveEdge.alias&&stagedAnalysis){
   oldFromAddrDis=liveFrom.address
   beforeNodes[liveFrom.id]=this._clone(liveFrom)
   this.versionStore[stagedAnalysis.address]=stagedSrc
   liveFrom.source=stagedSrc
   liveFrom.analysis=stagedAnalysis
   liveFrom.address=stagedAnalysis.address
   liveFrom.versionNum=(liveFrom.versionNum||1)+1
   liveFrom.verified=false
   liveFrom.lastResult=null
   applyRoleCheck(liveFrom)
   afterNodes[liveFrom.id]=this._clone(liveFrom)
   this.invalidateSubgraph(liveFrom.id)
  }
  this._recordDelta('연결 해제',{nodes:beforeNodes,edges:beforeEdges},{nodes:afterNodes,edges:this._clone(this.edges)},{recordUndo})
  const disconnectUndoEntry=recordUndo?this.undoStack[this.undoStack.length-1]:null
  if(liveFrom&&oldFromAddrDis)await this._propagateLiveUpstream(liveFrom.id,oldFromAddrDis,liveFrom.address,actor,disconnectUndoEntry)
  if(tx)tx.committed=true
  return {removed:edgeId}
 }

 /**
  * Splice-attach a star-node (including a single part plucked from an open-source cluster!)
  * before or after a target node in a live pipeline.
  */
 /**
  * GEOMETRY-03 bundle 2-2 (verify03 참고): 탈착/끼우기 made several undo entries (one per edge), so one 실행 취소
  * left a third program that was neither before nor after. Everything recorded inside `fn` becomes ONE entry.
  */
 async _asOneUndo(label,fn){
  const start=this.undoStack.length
  try{return await fn()}
  finally{
   const added=this.undoStack.splice(start)
   if(added.length===1)this.undoStack.push(added[0])
   else if(added.length>1){
    const before={nodes:{},edges:null,state:null},after={nodes:{},edges:null,state:null}
    for(const d of added){
     for(const [id,v] of Object.entries(d.before?.nodes||{}))if(!(id in before.nodes))before.nodes[id]=v
     for(const [id,v] of Object.entries(d.after?.nodes||{}))after.nodes[id]=v
     if(d.before?.edges!=null&&before.edges===null)before.edges=d.before.edges
     if(d.after?.edges!=null)after.edges=d.after.edges
     for(const [k,v] of Object.entries(d.before?.state||{})){before.state=before.state||{};if(!(k in before.state))before.state[k]=v}
     for(const [k,v] of Object.entries(d.after?.state||{})){after.state=after.state||{};after.state[k]=v}
    }
    this.undoStack.push({rev:this.revision,label,before,after,ts:Date.now()})
   }
  }
 }

 async attachBranch(partId,targetId,opts={}){
  return this._asOneUndo(`끼우기(${opts.position==='before'?'앞':'뒤'})`,()=>this._attachBranch(partId,targetId,opts))
 }

 async detachBranch(nodeId,opts={}){
  return this._asOneUndo('탈착',()=>this._detachBranch(nodeId,opts))
 }

 async _attachBranch(partId,targetId,{position='after',actor='user',program='main'}={}){
  const part=this.nodes.get(partId),target=this.nodes.get(targetId)
  if(!part||!target)throw Error('부착할 별 노드 또는 대상 노드를 찾을 수 없습니다.')
  if(partId===targetId)throw Error('자기 자신에게 부착할 수 없습니다.')
  this._assertNotLockedForActor(part,actor,'가지 부착')
  this._assertNotLockedForActor(target,actor,'가지 부착')

  // If part is inside a cluster (e.g. downloaded open-source cluster), pluck ONLY this useful star out!
  if(part.parentId){
   const containEdge=this.edges.find(e=>e.kind==='contain'&&e.from===part.parentId&&e.to===partId)
   if(containEdge)await this.disconnectEdge(containEdge.id,{actor})
   const freshPart=this.nodes.get(partId)
   if(freshPart){
    freshPart.parentId=null
    freshPart.x=Math.round((target.x||0)+(position==='before'?-140:140))
    freshPart.y=Math.round((target.y||0)+20)
    if(this.grid?.update)this.grid.update(freshPart)
   }
  }

  if(this.graphMode===GRAPH_MODE_GEOMETRY){
   // GEOMETRY-02: keep the program and the input names of the edges that are re-made.
   const prog=typeof program==='string'&&program?program:'main'
   const pe=()=>this._geometryPipeEdges(prog)
   if(position==='before'){
    const incoming=pe().filter(e=>e.to===targetId)
    if(incoming.length>1)throw Error(`[${target.name}]은(는) 선 ${incoming.length}개를 합치는 노드라 앞에 끼울 자리가 하나가 아닙니다.`)
    for(const e of incoming){
     await this.disconnectEdge(e.id,{actor})
     await this.connectNodes(e.from,partId,'pipe',{program:prog,actor})
    }
    // GEOMETRY-03 bundle 6: re-made lines keep their "없어도 됨" mark (끼우기 used to drop it)
    await this.connectNodes(partId,targetId,'pipe',{program:prog,port:incoming[0]?this._geometryPortOf(incoming[0]):null,optional:incoming[0]?.optional===true,actor})
   }else{
    const outgoing=pe().filter(e=>e.from===targetId)
    for(const e of outgoing)await this.disconnectEdge(e.id,{actor})
    await this.connectNodes(targetId,partId,'pipe',{program:prog,actor})
    for(const e of outgoing)await this.connectNodes(partId,e.to,'pipe',{program:prog,port:this._geometryPortOf(e),optional:e.optional===true,actor})
   }
   return {attached:true,part:this.nodes.get(partId),target:this.nodes.get(targetId),position,program:prog}
  }
  if(position==='before'){
   const incoming=this.edges.filter(e=>e.to===targetId&&e.kind==='pipe')
   for(const e of incoming){
    await this.disconnectEdge(e.id,{actor})
    await this.connectNodes(e.from,partId,'pipe',{refMode:e.refMode||'live',actor})
   }
   await this.connectNodes(partId,targetId,'pipe',{refMode:'live',actor})
  }else{
   const outgoing=this.edges.filter(e=>e.from===targetId&&e.kind==='pipe')
   for(const e of outgoing){
    await this.disconnectEdge(e.id,{actor})
   }
   await this.connectNodes(targetId,partId,'pipe',{refMode:'live',actor})
   for(const e of outgoing){
    await this.connectNodes(partId,e.to,'pipe',{refMode:e.refMode||'live',actor})
   }
  }
  return {attached:true,part:this.nodes.get(partId),target:this.nodes.get(targetId),position}
 }

 /**
  * Cleanly detach a star-node from a pipeline (or cluster) and automatically re-bridge upstream -> downstream!
  */
 async _detachBranch(nodeId,{actor='user'}={}){
  const node=this.nodes.get(nodeId)
  if(!node)throw Error('탈착할 별 노드를 찾을 수 없습니다.')
  this._assertNotLockedForActor(node,actor,'가지 탈착')

  const containEdges=this.edges.filter(e=>e.kind==='contain'&&e.to===nodeId)
  for(const e of containEdges)await this.disconnectEdge(e.id,{actor})

  if(this.graphMode===GRAPH_MODE_GEOMETRY){
   // GEOMETRY-02: per program; re-bridge only when the node had exactly one unnamed input (otherwise ambiguous).
   const progs=[...new Set(this.edges.filter(e=>e.kind==='pipe'&&(e.from===nodeId||e.to===nodeId)).map(e=>this._geometryProgramOf(e)))]
   let rebridged=0
   for(const prog of progs){
    const incoming=this._geometryPipeEdges(prog).filter(e=>e.to===nodeId)
    const outgoing=this._geometryPipeEdges(prog).filter(e=>e.from===nodeId)
    for(const e of [...incoming,...outgoing])await this.disconnectEdge(e.id,{actor})
    if(incoming.length===1&&this._geometryPortOf(incoming[0])===null){
     for(const out of outgoing){
      if(incoming[0].from===out.to)continue
      await this.connectNodes(incoming[0].from,out.to,'pipe',{program:prog,port:this._geometryPortOf(out),optional:out.optional===true,actor})
      rebridged++
     }
    }
   }
   const freshG=this.nodes.get(nodeId)
   return {detached:true,node:freshG,rebridged}
  }

  const incoming=this.edges.filter(e=>e.to===nodeId&&e.kind==='pipe')
  const outgoing=this.edges.filter(e=>e.from===nodeId&&e.kind==='pipe')
  for(const e of [...incoming,...outgoing]){
   if(this.edges.some(x=>x.id===e.id))await this.disconnectEdge(e.id,{actor})
  }
  // Automatically re-bridge upstream -> downstream so removing a middle plugin never breaks the app!
  for(const inc of incoming){
   for(const out of outgoing){
    if(inc.from!==out.to){
     await this.connectNodes(inc.from,out.to,'pipe',{refMode:inc.refMode||'live',actor})
    }
   }
  }
  const fresh=this.nodes.get(nodeId)
  if(fresh)fresh.parentId=null
  return {detached:true,node:fresh,rebridged:incoming.length*outgoing.length}
 }

 async copyOrTransplant(sourceId,{mode='independent',targetParentId=null,offset={x:90,y:60,z:0},name=null,actor='user',recordUndo=true,tx=null}={}){
  if(tx)this.assertTransactionValid(tx)
  const orig=this.nodes.get(sourceId)
  if(!orig)throw Object.assign(Error('복사할 노드를 찾을 수 없습니다: '+sourceId),{code:tx?'CONFLICT':'NOT_FOUND'})
  const newId=this._newId(orig.kind||'node')
  const extraEdge=mode==='shared'
   ?{id:this._newId('edge'),from:newId,to:orig.id,kind:'ref',refMode:'live',label:'공유 원본'}
   :null
  const cloneCard={}
  if(orig.card?.role)cloneCard.role=orig.card.role
  if(orig.card?.provenance&&typeof orig.card.provenance==='object'){
   cloneCard.provenance=this._clone(orig.card.provenance)
  }
  const clone=await this.createNode({
   id:newId,
   name:name||(orig.name+(mode==='shared'?' (공유)':' (복사)')),
   kind:orig.kind,
   source:orig.source,
   input:this._clone(orig.input),
   ports:this._clone(orig.ports),
   ...(Object.keys(cloneCard).length?{card:cloneCard}:{}),
   parentId:targetParentId!==undefined?targetParentId:orig.parentId,
   originId:orig.id,
   shareMode:mode,
   tags:[...orig.tags],
   description:orig.description,
   x:orig.x+(offset.x||90),
   y:orig.y+(offset.y||60),
   z:orig.z+(offset.z||0),
   extraEdge
  },{actor,recordUndo,tx})
  return clone
 }

 /**
  * BANJUNG-02: The ONLY channel that creates or clears a human "1 node = 1 role" confirmation.
  * - Strictly rejects non-user actors (AI, harvester, dream, importer, copy, etc.).
  * - Refuses nodes whose machine verdict is 'fail' ("여러 역할"); they must be fixed first.
  * - Binds confirmation to BOTH the current role text and the node's content address.
  * - Recorded as a normal undoable delta.
  */
 confirmNodeRole(nodeId,confirmed=true,{actor='user',recordUndo=true,tx=null}={}){
  if(actor!=='user'){
   throw Object.assign(Error('사람(user)만 "한 가지 일 맞아요" 확인을 만들거나 취소할 수 있습니다.'),{status:403,code:'FORBIDDEN_ACTOR'})
  }
  if(tx)this.assertTransactionValid(tx)
  const node=this.nodes.get(nodeId)
  if(!node)throw Object.assign(Error('노드를 찾을 수 없습니다: '+nodeId),{status:404,code:tx?'CONFLICT':'NOT_FOUND'})
  const want=confirmed===true
  const mc=checkNodeRole(node)
  if(want&&mc.verdict==='fail'){
   throw Object.assign(Error(`"여러 역할"로 판정된 노드는 확인할 수 없습니다. 먼저 역할 문장이나 코드를 고치세요: ${mc.reasons.join(' / ')}`),{status:400,code:'ROLE_MULTIPLE'})
  }
  const before=this._clone(node)
  if(!node.card)node.card={}
  if(want){
   node.card.roleConfirm=makeHumanRoleConfirm(node)
  }else{
   delete node.card.roleConfirm
  }
  applyRoleCheck(node)
  node.versionNum=(node.versionNum||1)+1
  node.updatedAt=Date.now()
  this._recordDelta(
   (want?'1노드 1역할 확인: ':'1노드 1역할 확인 취소: ')+node.name,
   {nodes:{[node.id]:before},edges:null},
   {nodes:{[node.id]:this._clone(node)},edges:null},
   {recordUndo}
  )
  if(tx)tx.committed=true
  return {node,confirmed:node.card.roleCheck.confirmedByHuman,roleCheck:node.card.roleCheck}
 }

 /**
  * BANJUNG-03: Dedicated channel for recording an AI role verification result.
  * - NEVER touches human confirmation (card.roleConfirm) or the human '1node1role' tag.
  * - Stores AI confirmation separately in card.aiRoleConfirm (tag 'ai_1node1role') ONLY when valid.
  * - Stores non-confirmed reviews (multi-role jobs, splitPlan, reason) in card.aiRoleReview.
  * - Recorded as a normal undoable delta.
  */
 applyAiRoleVerification(nodeId,payload,{actor='user',recordUndo=true,tx=null}={}){
  if(actor!=='user'){
   throw Object.assign(Error('사용자가 "AI한테 확인시키기"를 눌렀을 때만 AI 확인을 기록할 수 있습니다.'),{status:403,code:'FORBIDDEN_ACTOR'})
  }
  if(tx)this.assertTransactionValid(tx)
  const node=this.nodes.get(nodeId)
  if(!node)throw Object.assign(Error('노드를 찾을 수 없습니다: '+nodeId),{status:404,code:tx?'CONFLICT':'NOT_FOUND'})
  if(!payload||typeof payload!=='object')throw Object.assign(Error('AI 확인 결과가 비어 있습니다.'),{status:400,code:'INVALID_PAYLOAD'})

  const before=this._clone(node)
  if(!node.card)node.card={}
  const role=String(node.card.role??'').trim()
  const addr=node.address

  if(payload.confirmed===true){
   const candidate={
    confirmed:true,
    by:'ai',
    verifierProvider:String(payload.verifierProvider||'').trim(),
    verifierModel:String(payload.verifierModel||'').trim(),
    creatorAi:String(payload.creatorAi||'모름').trim()||'모름',
    creatorUnknown:!!payload.creatorUnknown,
    role,
    address:addr,
    at:Number.isFinite(payload.at)?payload.at:Date.now(),
    reason:String(payload.reason||'').trim(),
    ...(typeof payload.rawReason==='string'?{rawReason:payload.rawReason.trim()}:{}),
    jobs:Array.isArray(payload.jobs)?this._clone(payload.jobs):[],
    ...(payload.reusedFromCache?{reusedFromCache:true}:{}),
   }
   const probe={...node,card:{...node.card,aiRoleConfirm:candidate}}
   if(!isValidAiRoleConfirm(probe)){
    delete node.card.aiRoleConfirm
    node.card.aiRoleReview={
     status:'invalid_confirm',
     verifierProvider:candidate.verifierProvider,
     verifierModel:candidate.verifierModel,
     creatorAi:candidate.creatorAi,
     creatorUnknown:candidate.creatorUnknown,
     role,
     address:addr,
     at:Date.now(),
     reason:'AI 확인 요건(같은 AI 금지·기계 여러 역할 금지·형식 검증)을 만족하지 못해 인정하지 않았습니다.',
     jobs:[],
     splitPlan:null,
    }
   }else{
    node.card.aiRoleConfirm=candidate
    delete node.card.aiRoleReview
   }
  }else{
   delete node.card.aiRoleConfirm
   node.card.aiRoleReview={
    status:String(payload.status||'unconfirmed'),
    verifierProvider:String(payload.verifierProvider||'').trim(),
    verifierModel:String(payload.verifierModel||'').trim(),
    creatorAi:String(payload.creatorAi||'모름').trim()||'모름',
    creatorUnknown:!!payload.creatorUnknown,
    role,
    address:addr,
    at:Number.isFinite(payload.at)?payload.at:Date.now(),
    reason:String(payload.reason||'').trim(),
    jobs:Array.isArray(payload.jobs)?this._clone(payload.jobs):[],
    splitPlan:payload.splitPlan?this._clone(payload.splitPlan):null,
   }
  }

  applyRoleCheck(node)
  node.versionNum=(node.versionNum||1)+1
  node.updatedAt=Date.now()
  this._recordDelta(
   (node.card.roleCheck.confirmedByAI?'AI 역할 확인: ':'AI 역할 검토: ')+node.name,
   {nodes:{[node.id]:before},edges:null},
   {nodes:{[node.id]:this._clone(node)},edges:null},
   {recordUndo}
  )
  if(tx)tx.committed=true
  return {node,confirmedByAI:node.card.roleCheck.confirmedByAI,roleCheck:node.card.roleCheck}
 }

 async groupNodes(ids,name='노드 덩어리',{actor='user'}={}){
  const valid=ids.filter(id=>this.nodes.has(id))
  if(!valid.length)throw Error('묶을 노드를 선택하세요.')
  let cx=0,cy=0,cz=0
  for(const id of valid){const n=this.nodes.get(id);cx+=n.x;cy+=n.y;cz+=n.z}
  cx/=valid.length;cy/=valid.length;cz/=valid.length
  const cluster=await this.createNode({name,kind:'cluster',source:'return input',x:cx,y:cy,z:cz},{actor})
  for(const id of valid){
   await this.connectNodes(cluster.id,id,'contain',{actor})
  }
  return cluster
 }

 async ungroupNode(clusterId,{actor='user'}={}){
  const cluster=this.nodes.get(clusterId)
  if(!cluster||cluster.kind!=='cluster')throw Error('해제할 덩어리 노드를 찾을 수 없습니다.')
  this._assertNotLockedForActor(cluster,actor,'덩어리 해제')
  const beforeNodes={[clusterId]:this._clone(cluster)},afterNodes={[clusterId]:null}
  const beforeEdges=this._clone(this.edges)
  for(const [cid,child] of this.nodes){
   if(child.parentId===clusterId){
    this._assertNotLockedForActor(child,actor,'덩어리 해제')
    beforeNodes[cid]=this._clone(child)
    child.parentId=cluster.parentId
    afterNodes[cid]=this._clone(child)
   }
  }
  this.nodes.delete(clusterId)
  this.edges=this.edges.filter(e=>e.from!==clusterId&&e.to!==clusterId)
  this._recordDelta('덩어리 해제: '+cluster.name,{nodes:beforeNodes,edges:beforeEdges},{nodes:afterNodes,edges:this._clone(this.edges)})
  return {ungrouped:clusterId}
 }

 /**
  * Exact Transitive Closure Library (Audit #2, E41/E42)
  * Resolves ONLY immutable @address dependencies reachable from `source`.
  * Rejects missing or tampered dependencies. NEVER leaks unrelated private nodes or old versions!
  */
 async resolveTransitiveLibrary(source){
  const allKnown=this.buildLibraryMap()
  const exact={}
  const visited=new Set()
  const walk=async(src,depth)=>{
   if(depth>32)throw Error('의존성 깊이 한도 초과')
   const prog=NOL.compile(src)
   for(const [alias,ref] of prog.imports){
    if(visited.has(ref))continue
    const depSrc=allKnown[ref]
    if(typeof depSrc!=='string'){
     throw Error(`누락된 의존 부품: ${alias} (${ref})`)
    }
    const actualHash=await NOL.address(depSrc)
    if(actualHash!==ref){
     throw Error(`의존 부품 무결성 불일치: ${alias} (기대=${ref}, 실제=${actualHash})`)
    }
    visited.add(ref)
    exact[ref]=depSrc
    await walk(depSrc,depth+1)
   }
  }
  await walk(source,0)
  return exact
 }

 /**
  * Full immutable library map (@address -> source) for in-memory VM execution only.
  * NEVER pass this to external exports (use resolveTransitiveLibrary instead!).
  */
 buildLibraryMap(){
  const lib={...this.versionStore}
  for(const node of this.nodes.values()){
   if(node.address&&typeof node.source==='string'){
    lib[node.address]=node.source
   }
  }
  return lib
 }

 searchNodes(query=''){
  const q=String(query).toLowerCase().trim()
  if(!q)return [...this.nodes.values()]
  const tokens=q.split(/\s+/).filter(Boolean)
  const scoreMap=new Map()
  for(const node of this.nodes.values()){
   const idn=this.reuse?this.reuse.identityOf(this,node):null
   const mem=this.reuse?this.reuse.searchTextsOf(node.id):[]
   const hay=[
    node.name,node.id,node.address,node.kind,node.description,node.card?.role||'',
    idn?.cat||'',idn?.key||'',idn?.does||'',...mem,
    ...(node.tags||[]),
    ...(node.analysis?.fns||[]),
    ...(node.analysis?.caps||[])
   ].join(' ').toLowerCase()
   let score=0
   for(const t of tokens){
    if(node.name.toLowerCase().includes(t))score+=5
    else if(node.address?.toLowerCase().startsWith(t))score+=6
    else if(idn&&(idn.key===t||idn.cat===t))score+=5
    else if(hay.includes(t))score+=2
    else if(node.source.toLowerCase().includes(t))score+=1
   }
   if(score>0)scoreMap.set(node.id,score)
  }
  return [...scoreMap.entries()]
   .sort((a,b)=>b[1]-a[1])
   .map(([id])=>this.nodes.get(id))
   .filter(Boolean)
 }

 /**
  * Isolated Per-Node Optimistic Concurrency Transaction (Audit #1, D31-D35, H71)
  * - Never copies the full universe (O(|readIds|) memory & time!).
  * - Records expected versionNum per read/target node before inference.
  * - Atomic commit verifies no target node changed concurrently (prevents lost updates & human overwrite!).
  * - Failed concurrent task B NEVER rolls back committed task A!
  */
 beginTransaction(readIds=[]){
  const affected=this._collectLiveAffectedIds(readIds)
  const expectedVersions=new Map()
  for(const id of affected){
   const n=this.nodes.get(id)
   if(n)expectedVersions.set(id,n.versionNum||1)
  }
  return {
   txId:this._newId('tx'),
   startedAt:Date.now(),
   expectedVersions,
   // GEOMETRY-03 2-5: in the new way a person re-wiring does not change any node version, so the AI job could
   // not see it. The lines touching the nodes the job read are remembered too (same rule as a node edit).
   expectedEdgeSig:this._edgeSigFor(expectedVersions.keys()),
   cancelled:false,
   rolledBack:false,
   committed:false
  }
 }

 cancelTransaction(tx){
  if(!tx)return {ok:false}
  tx.cancelled=true
  tx.rolledBack=true
  return {ok:true,txId:tx.txId}
 }

 rollbackTransaction(tx){
  return this.cancelTransaction(tx)
 }

 assertTransactionValid(tx,extraExpected=null){
  if(!tx)return
  if(tx.cancelled){
   throw Object.assign(Error(`트랜잭션(${tx.txId})이 취소 또는 롤백되었습니다.`),{code:'CANCELLED'})
  }
  if(tx.committed){
   throw Object.assign(Error(`충돌 감지: 트랜잭션(${tx.txId})은 이미 커밋되었습니다.`),{code:'CONFLICT'})
  }
  const checkMap=map=>{
   if(!map)return
   for(const [id,ver] of map){
    const cur=this.nodes.get(id)
    if(!cur)throw Object.assign(Error(`충돌 감지: 노드(${id})가 동시 작업 중 삭제되었습니다.`),{code:'CONFLICT'})
    if((cur.versionNum||1)!==ver){
     throw Object.assign(Error(`충돌 감지: 노드(${cur.name})가 추론 중 변경되었습니다 (v${ver} → v${cur.versionNum}). 최신 작업을 보호하기 위해 커밋을 중단합니다.`),{code:'CONFLICT'})
    }
   }
  }
  checkMap(tx.expectedVersions)
  checkMap(extraExpected)
  if(typeof tx.expectedEdgeSig==='string'&&this._edgeSigFor(tx.expectedVersions.keys())!==tx.expectedEdgeSig){
   throw Object.assign(Error(`충돌 감지: AI 작업(${tx.txId}) 중에 사람이 선(연결)을 바꿨습니다. 최신 작업을 보호하기 위해 커밋을 중단합니다.`),{code:'CONFLICT'})
  }
 }

 /** Signature of every edge touching `ids` (kind, ends, program, input name, optional, pinned/live). */
 _edgeSigFor(ids){
  const S=new Set(ids)
  return this.edges.filter(e=>S.has(e.from)||S.has(e.to))
   .map(e=>`${e.id}|${e.kind}|${e.from}>${e.to}|${e.program||''}|${e.port||''}|${e.optional?1:0}|${e.refMode||''}`).sort().join('\n')
 }

 /**
  * Commit a validated write-set atomically after staging async work outside the critical section
  * and validating all affected optimistic versions immediately before synchronous publish.
  * `writeOp`: { type: 'create'|'update'|'wire'|'disconnect'|'clone'|'delete'|'move', ... }
  */
 async commitTransaction(tx,writeOp,{actor='ai'}={}){
  this.assertTransactionValid(tx)
  if(writeOp.type==='update'){
   const res=await this.updateNode(writeOp.nodeId,writeOp.patch,{actor,tx})
   return {node:this.nodes.get(writeOp.nodeId),...res}
  }
  if(writeOp.type==='create'){
   const spec=writeOp.verified?{...writeOp.spec,verified:true}:writeOp.spec
   const created=await this.createNode(spec,{actor,tx})
   return {node:this.nodes.get(created.id)}
  }
  if(writeOp.type==='wire'){
   const res=await this.connectNodes(writeOp.fromId,writeOp.toId,writeOp.kind||'pipe',{refMode:writeOp.refMode||'live',alias:writeOp.alias||null,actor,tx})
   return {node:this.nodes.get(writeOp.fromId),edge:res.edge}
  }
  if(writeOp.type==='disconnect'){
   return await this.disconnectEdge(writeOp.edgeId,{actor,tx})
  }
  if(writeOp.type==='clone'){
   const cloned=await this.copyOrTransplant(writeOp.sourceId,{mode:writeOp.mode||'independent',name:writeOp.name||null,actor,tx})
   return {node:this.nodes.get(cloned.id)}
  }
  if(writeOp.type==='delete'){
   return this.deleteNode(writeOp.nodeId,{actor,tx})
  }
  if(writeOp.type==='move'){
   const moved=this.moveNode(writeOp.nodeId,writeOp.x,writeOp.y,writeOp.z,{actor,tx})
   return {node:moved}
  }
  throw Error('알 수 없는 트랜잭션 연산: '+writeOp?.type)
 }

 undo(){
  const delta=this.undoStack.pop()
  if(!delta)return {ok:false,message:'되돌릴 작업이 없습니다.'}
  this._applyDeltaSide(delta.before)
  this.redoStack.push(delta)
  const edgesChanged=delta.before?.edges!==null&&delta.before?.edges!==undefined
  if(edgesChanged)this._rebuildEdgeIndices()
  for(const id of Object.keys(delta.before?.nodes||{}))this.invalidateSubgraph(id)
  if(edgesChanged&&this.graphMode===GRAPH_MODE_GEOMETRY){
   for(const e of [...(delta.before?.edges||[]),...(delta.after?.edges||[])]){
    if(e&&e.kind==='pipe'){this.invalidateSubgraph(e.from);this.invalidateSubgraph(e.to)}
   }
  }
  this._applyIncrementalSpatialDelta(delta.before?.nodes)
  this.revision++
  this.deltaLog.push({rev:this.revision,label:'실행 취소: '+delta.label,nodes:delta.before?.nodes||{},edgesChanged})
  if(this.deltaLog.length>200)this.deltaLog.shift()
  if(edgesChanged)this._rebuildDependentsIndex()
  return {ok:true,label:delta.label}
 }

 redo(){
  const delta=this.redoStack.pop()
  if(!delta)return {ok:false,message:'다시 실행할 작업이 없습니다.'}
  this._applyDeltaSide(delta.after)
  this.undoStack.push(delta)
  const edgesChanged=delta.after?.edges!==null&&delta.after?.edges!==undefined
  if(edgesChanged)this._rebuildEdgeIndices()
  for(const id of Object.keys(delta.after?.nodes||{}))this.invalidateSubgraph(id)
  if(edgesChanged&&this.graphMode===GRAPH_MODE_GEOMETRY){
   for(const e of [...(delta.before?.edges||[]),...(delta.after?.edges||[])]){
    if(e&&e.kind==='pipe'){this.invalidateSubgraph(e.from);this.invalidateSubgraph(e.to)}
   }
  }
  this._applyIncrementalSpatialDelta(delta.after?.nodes)
  this.revision++
  this.deltaLog.push({rev:this.revision,label:'다시 실행: '+delta.label,nodes:delta.after?.nodes||{},edgesChanged})
  if(this.deltaLog.length>200)this.deltaLog.shift()
  if(edgesChanged)this._rebuildDependentsIndex()
  return {ok:true,label:delta.label}
 }

 _applyDeltaSide(side){
  if(!side)return
  if(side.nodes){
   for(const [id,val] of Object.entries(side.nodes)){
    if(val===null)this.nodes.delete(id)
    else{
     const cloned=this._clone(val)
     if(cloned.address&&cloned.source)this.versionStore[cloned.address]=cloned.source
     this.nodes.set(id,cloned)
    }
   }
  }
  if(side.edges!==null&&side.edges!==undefined){
   this.edges=this._clone(side.edges)
  }
  if(side.state){
   for(const [k,val] of Object.entries(side.state)){
    if(val===undefined)delete this.state[k]
    else this.state[k]=this._clone(val)
   }
  }
 }

 toJSON(){
  return {
   // Geometry files use a distinct format so older NOL-EATER builds REJECT them instead of silently
   // running the nodes without their connections (old builds only read 'nol-universe/0.2').
   format:this.graphMode===GRAPH_MODE_GEOMETRY?GEOMETRY_FORMAT:LEGACY_FORMAT,
   graphMode:this.graphMode,
   name:this.name,
   version:this.version,
   revision:this.revision,
   nodes:[...this.nodes.values()],
   edges:this.edges,
   versionStore:this.versionStore,
   state:this.state,
   permissions:this.permissions,
   patterns:this.patterns,
  reuse:this.reuse.toJSON(),
   savedAt:new Date().toISOString()
  }
 }

 loadJSON(data,{trustRoleConfirm=true}={}){
  if(!data||(data.format!==LEGACY_FORMAT&&data.format!==GEOMETRY_FORMAT))throw Error('지원하지 않는 우주 파일 형식입니다.')
  if(data.format===LEGACY_FORMAT&&data.graphMode===GRAPH_MODE_GEOMETRY)throw Error('우주 파일 형식과 그래프 모드가 맞지 않습니다 (0.2 형식 + geometry).')
  if(data.format===GEOMETRY_FORMAT){
   // GEOMETRY-03 2-2 (verify03 참고): an input name written straight into the file (e.g. "__proto__") skipped the
   // connect-time check and that input silently disappeared. Same check on open (before anything is replaced).
   for(const e of Array.isArray(data.edges)?data.edges:[]){
    if(!e||e.kind!=='pipe'||e.port===undefined||e.port===null)continue
    let ok
    try{ok=this._normalizeGeometryPort(e.port)===e.port}catch(err){throw Error(`우주 파일의 선(${e.id})에 쓸 수 없는 입력 이름이 있습니다: ${err.message}`)}
    if(!ok)throw Error(`우주 파일의 선(${e.id})의 입력 이름 "${e.port}"에 앞뒤 공백이 있습니다.`)
   }
  }
  this.graphMode=data.format===GEOMETRY_FORMAT?GRAPH_MODE_GEOMETRY:GRAPH_MODE_LEGACY
  this.name=data.name||'NOL-EATER 우주'
  this.nodes.clear()
  this.versionStore=data.versionStore||{}
  for(const n of data.nodes||[]){
   n.card=this._normalizeCard(n,n.analysis,{allowRoleConfirm:trustRoleConfirm===true})
   n.ports={inType:n.card.contract.inType,outType:n.card.contract.outType}
   applyRoleCheck(n) // old files still open; stale pass/tags are dropped, only matching role+address human confirm survives
   this.nodes.set(n.id,n)
   if(n.address&&n.source)this.versionStore[n.address]=n.source
  }
  this.edges=Array.isArray(data.edges)?data.edges:[]
  this.state=data.state||{}
  this.permissions=data.permissions||{}
  this.patterns=data.patterns||{};this.reuse=new ReuseIndex();this.reuse.load(data.reuse)
  this.resultCache.clear()
  this.nodeCacheKeys.clear()
  this.undoStack=[]
  this.redoStack=[]
  this.deltaLog=[]
  this.selected.clear()
  this.revision=data.revision||0
  this.epoch=(this.epoch||1)+1
  this.dirtyIndex=true
  this._rebuildDependentsIndex()
 }

 saveToFile(targetPath){
  const fp=targetPath||this.filePath
  if(!fp)throw Error('저장 경로가 지정되지 않았습니다.')
  const dir=path.dirname(fp)
  fs.mkdirSync(dir,{recursive:true})
  const tmp=fp+'.tmp'
  const bak=fp+'.bak'
  const data=this.toJSON()
  // The role check is derived (recomputed by applyRoleCheck on load) — never persist it to disk.
  data.nodes=data.nodes.map(withoutDerivedRoleCheck)
  const payload=JSON.stringify(data,null,2)
  fs.writeFileSync(tmp,payload,'utf8')
  if(fs.existsSync(fp))fs.copyFileSync(fp,bak)
  fs.renameSync(tmp,fp)
  this.filePath=fp
  return {filePath:fp,bytes:Buffer.byteLength(payload,'utf8'),nodes:this.nodes.size}
 }

 loadFromFile(targetPath){
  let raw
  try{
   raw=fs.readFileSync(targetPath,'utf8')
   this.loadJSON(JSON.parse(raw))
  }catch(e){
   const bak=targetPath+'.bak'
   if(fs.existsSync(bak)){
    raw=fs.readFileSync(bak,'utf8')
    this.loadJSON(JSON.parse(raw))
    this.filePath=targetPath
    return {recoveredFromBackup:true,nodes:this.nodes.size}
   }
   throw e
  }
  this.filePath=targetPath
  return {recoveredFromBackup:false,nodes:this.nodes.size}
 }

 // === STEP 1: 부품 신분증 (ID Card) & 흉터 (Scars) ===
 _normalizeCard(spec={},analysis=null,{allowRoleConfirm=false}={}){
  const c=spec.card||{}
  const contract={
   inType:c.contract?.inType??spec.ports?.inType??'any',
   outType:c.contract?.outType??spec.ports?.outType??'any',
   invariants:Array.isArray(c.contract?.invariants)?[...c.contract.invariants]:[]
  }
  const perms=c.permissions||{}
  const importsObj=analysis?.imports||{}
  const dependencies=Array.isArray(importsObj)
   ?importsObj
   :Object.entries(importsObj).map(([alias,address])=>({alias,address}))
  const rcIn=allowRoleConfirm?c.roleConfirm:null
  const roleConfirm=(rcIn&&typeof rcIn==='object'&&rcIn.confirmed===true&&rcIn.by==='user'&&typeof rcIn.role==='string'&&typeof rcIn.address==='string')
   ?{confirmed:true,by:'user',role:rcIn.role.trim(),address:rcIn.address,...(Number.isFinite(rcIn.at)?{at:rcIn.at}:{})}
   :null
  const acIn=allowRoleConfirm?c.aiRoleConfirm:null
  const aiRoleConfirm=(acIn&&typeof acIn==='object'&&acIn.confirmed===true&&acIn.by==='ai'&&typeof acIn.role==='string'&&typeof acIn.address==='string'&&typeof acIn.verifierProvider==='string'&&typeof acIn.verifierModel==='string')
   ?{
     confirmed:true,
     by:'ai',
     verifierProvider:acIn.verifierProvider.trim(),
     verifierModel:acIn.verifierModel.trim(),
     creatorAi:typeof acIn.creatorAi==='string'&&acIn.creatorAi.trim()?acIn.creatorAi.trim():'모름',
     creatorUnknown:!!acIn.creatorUnknown,
     role:acIn.role.trim(),
     address:acIn.address,
     at:Number.isFinite(acIn.at)?acIn.at:0,
     reason:typeof acIn.reason==='string'?acIn.reason.trim():'',
     ...(typeof acIn.rawReason==='string'?{rawReason:acIn.rawReason.trim()}:{}),
     jobs:Array.isArray(acIn.jobs)?this._clone(acIn.jobs):[],
     ...(acIn.reusedFromCache?{reusedFromCache:true}:{}),
    }
   :null
  const revIn=allowRoleConfirm?c.aiRoleReview:null
  const aiRoleReview=(revIn&&typeof revIn==='object'&&typeof revIn.address==='string')?this._clone(revIn):null
  const creatorAiRaw=c.provenance?.creatorAi
  let creatorAi=null
  if(creatorAiRaw&&typeof creatorAiRaw==='object'){
   const cp=String(creatorAiRaw.provider||'').trim(),cm=String(creatorAiRaw.model||'').trim()
   if(cp||cm)creatorAi={provider:cp,model:cm}
  }else if(typeof creatorAiRaw==='string'&&creatorAiRaw.trim()&&creatorAiRaw.trim()!=='모름'){
   const parts=creatorAiRaw.trim().split('/')
   creatorAi={provider:parts[0].trim(),model:(parts[1]||'').trim()}
  }
  return {
   role:String(c.role??spec.role??spec.description??'').trim(),
   contract,
   permissions:{
    file:!!perms.file,
    network:!!perms.network,
    env:!!perms.env,
    time:!!perms.time,
    random:!!perms.random
   },
   dependencies,
   provenance:{
    originUrl:c.provenance?.originUrl??null,
    commitOrVersion:c.provenance?.commitOrVersion??null,
    license:c.provenance?.license??null,
    ...(creatorAi?{creatorAi}:{})
   },
   testHistory:Array.isArray(c.testHistory)?[...c.testHistory]:[],
   scars:Array.isArray(c.scars)?[...c.scars]:[],
   ...(c.executionMode?{executionMode:c.executionMode}:{}),
   ...(c.foreignJsSpec?{foreignJsSpec:this._clone(c.foreignJsSpec)}:{}),
   ...(c.proof?{proof:this._clone(c.proof)}:{}),
   ...(roleConfirm?{roleConfirm}:{}),
   ...(aiRoleConfirm?{aiRoleConfirm}:{}),
   ...(aiRoleReview?{aiRoleReview}:{}),
   ...(allowRoleConfirm&&c.roleCheck?{roleCheck:this._clone(c.roleCheck)}:{})
  }
 }

 addScar(nodeId,{input,expected,note=''}={}){
  const node=this.nodes.get(nodeId)
  if(!node)throw Error('흉터를 기록할 노드를 찾을 수 없습니다: '+nodeId)
  node.card=this._normalizeCard(node,node.analysis,{allowRoleConfirm:true})
  const scar={
   id:'scar_'+Date.now()+'_'+node.card.scars.length,
   input:this._clone(input),
   expected:this._clone(expected),
   note:String(note||''),
   createdAt:Date.now()
  }
  const dup=node.card.scars.some(s=>canonicalEqual(s.input,scar.input)&&canonicalEqual(s.expected,scar.expected))
  if(!dup)node.card.scars.push(scar)
  return scar
 }

 async verifyScars(source,scars){
  const library=this.buildLibraryMap()
  let passed=0,failed=0
  const failures=[]
  for(const s of scars||[]){
   try{
    const out=(await NOL.execute({source,library,input:this._clone(s.input)},localHost(nolVM))).result
    if(canonicalEqual(out,s.expected)){
     passed++
    }else{
     failed++
     failures.push({scarId:s.id,input:s.input,expected:s.expected,actual:out,reason:`기대값(${JSON.stringify(s.expected)}) ≠ 실제값(${JSON.stringify(out)})`})
    }
   }catch(e){
    failed++
    failures.push({scarId:s.id,input:s.input,expected:s.expected,actual:null,reason:`실행 오류: ${e.message}`})
   }
  }
  return {passed,failed,failures}
 }

 shareScars(fromId,toId){
  const from=this.nodes.get(fromId),to=this.nodes.get(toId)
  if(!from||!to)throw Error('흉터를 공유할 노드를 찾을 수 없습니다.')
  from.card=this._normalizeCard(from,from.analysis,{allowRoleConfirm:true})
  to.card=this._normalizeCard(to,to.analysis,{allowRoleConfirm:true})
  if(!from.card.role||from.card.role!==to.card.role){
   throw Error(`흉터 공유 거부: 역할이 다릅니다 ("${from.card.role}" ≠ "${to.card.role}")`)
  }
  if(!canonicalEqual(from.card.contract,to.card.contract)){
   throw Error('흉터 공유 거부: 입출력 계약(형식·조건)이 일치하지 않습니다.')
  }
  let copied=0
  for(const s of from.card.scars){
   const dup=to.card.scars.some(x=>canonicalEqual(x.input,s.input)&&canonicalEqual(x.expected,s.expected))
   if(!dup){to.card.scars.push({...this._clone(s),sharedFrom:from.id});copied++}
  }
  return {shared:copied,total:to.card.scars.length}
 }

 _wouldCreateCycle(fromId,toId,kind='pipe'){
  if(kind==='event'||kind==='ref')return false
  const visited=new Set([toId])
  const queue=[toId]
  while(queue.length){
   const cur=queue.shift()
   if(cur===fromId)return true
   for(const e of this.edges){
    if(e.from===cur&&e.kind!=='event'&&e.kind!=='ref'&&!visited.has(e.to)){
     visited.add(e.to)
     queue.push(e.to)
    }
   }
  }
  return false
 }

 getEffectivePermissions(nodeId){
  const eff={file:false,network:false,env:false,time:false,random:false}
  const visited=new Set()
  const queue=[nodeId]
  while(queue.length){
   const cur=queue.shift()
   if(visited.has(cur))continue
   visited.add(cur)
   const n=this.nodes.get(cur)
   if(!n)continue
   const p=n.card?.permissions||{}
   for(const k of Object.keys(eff))if(p[k])eff[k]=true
   for(const e of this.edges){
    if(e.from===cur&&(e.kind==='pipe'||e.kind==='use'||e.kind==='data')&&!visited.has(e.to)){
     queue.push(e.to)
    }
   }
  }
  return eff
 }

 // ===================== GEOMETRY-01: edges are the program =====================

 /**
  * Switch graph mode. Only allowed while no code edges (pipe/ref/data/use) exist, because legacy code edges
  * live inside node sources (`use`/`then`) and would silently mean something different in the other mode.
  */
 setGraphMode(mode){
  const next=mode===GRAPH_MODE_GEOMETRY?GRAPH_MODE_GEOMETRY:mode===GRAPH_MODE_LEGACY?GRAPH_MODE_LEGACY:null
  if(!next)throw Error('알 수 없는 그래프 모드: '+mode)
  if(next===this.graphMode)return this.graphMode
  if(this.edges.some(e=>CODE_EDGE_KINDS.has(e.kind))){
   throw Error('코드 연결선(pipe/ref)이 있는 우주는 그래프 모드를 바꿀 수 없습니다. 새 우주에서 모드를 고르세요.')
  }
  this.graphMode=next
  this.resultCache.clear()
  this.nodeCacheKeys.clear()
  return this.graphMode
 }

 /**
  * GEOMETRY-01 tacit fix: walk the `use` closure of a source (sync, via versionStore).
  * Returns {pure, chainIn:[{alias,address}], ok}. Unknown/missing/uncompilable parts => ok=false (treated impure).
  */
 _sourceClosureInfo(source,{library=null}={}){
  const src0=source||'return input'
  let prog0
  try{prog0=compiledNolCached(src0)}catch{return {pure:false,ok:false,chainIn:[]}}
  if(prog0.imports.size===0){
   return {pure:prog0.pure&&prog0.caps.size===0,ok:true,chainIn:[]}
  }
  const lookup=ref=>library?library[ref]:this.versionStore[ref]
  const seen=new Set()
  let pure=prog0.pure&&prog0.caps.size===0,ok=true
  const chainIn=[]
  const walk=(src,label,depth)=>{
   if(depth>32){ok=false;return}
   let prog
   try{prog=compiledNolCached(src||'return input')}catch{ok=false;return}
   if(!prog.pure||prog.caps.size>0)pure=false
   if(depth>0&&prog.chain.length)chainIn.push({part:label,then:prog.chain[0]})
   for(const [alias,ref] of prog.imports){
    if(seen.has(ref))continue
    seen.add(ref)
    const child=lookup(ref)
    if(typeof child!=='string'){ok=false;continue}
    walk(child,alias,depth+1)
   }
  }
  for(const [alias,ref] of prog0.imports){
   if(seen.has(ref))continue
   seen.add(ref)
   const child=lookup(ref)
   if(typeof child!=='string'){ok=false;continue}
   walk(child,alias,1)
  }
  return {pure:pure&&ok,ok,chainIn}
 }

 _geometryProgramOf(e){return typeof e.program==='string'&&e.program?e.program:'main'}
 // GEOMETRY-02: a merge input name lives on the edge (`port`). null = the whole value (single input).
 _geometryPortOf(e){return typeof e.port==='string'&&e.port?e.port:null}

 _wouldCreateGeometryCycle(fromId,toId,program){
  const visited=new Set([toId]),queue=[toId]
  while(queue.length){
   const cur=queue.shift()
   if(cur===fromId)return true
   for(const e of this.edges){
    if(e.from===cur&&e.kind==='pipe'&&this._geometryProgramOf(e)===program&&!visited.has(e.to)){visited.add(e.to);queue.push(e.to)}
   }
  }
  return false
 }

 _assertGeometryPortTypes(from,to,port=null,program="main"){
  checkConnection(from,to,port,this,program)
  const outT=from.card?.contract?.outType||from.ports?.outType||'any'
  const inT=to.card?.contract?.inType||to.ports?.inType||'any'
  if(outT!=='any'&&inT!=='any'&&outT!==inT){
   throw Error(`연결 거부(호환되지 않는 포트): [${from.name}]은(는) ${outT} 형식을 내보내지만, [${to.name}]은(는) ${inT} 형식만 받을 수 있습니다.`)
  }
 }

 _normalizeGeometryPort(port){
  if(port===null||port===undefined||port==='')return null
  const p=String(port).trim()
  if(!p)return null
  if(!/^[A-Za-z_가-힣][A-Za-z0-9_가-힣]*$/.test(p))throw Error(`입력 이름은 글자·숫자·_ 로만 씁니다 (받은 값: "${p}").`)
  // GEOMETRY-02 tacit fix (T4): these names are object internals — a value sent under them silently disappeared.
  if(p.startsWith('__')||p==='constructor'||p==='prototype')throw Error(`입력 이름 "${p}"은(는) 쓸 수 없습니다 (__로 시작하는 이름, constructor, prototype은 예약됨).`)
  return p
 }

 // Validate that adding/renaming an incoming edge keeps the target's inputs well formed.
 _assertGeometryIncomingOk(to,program,port,ignoreEdgeId=null){
  const ins=this.edges.filter(e=>e.kind==='pipe'&&e.to===to.id&&this._geometryProgramOf(e)===program&&e.id!==ignoreEdgeId)
  if(!ins.length)return
  if(port===null||ins.some(e=>this._geometryPortOf(e)===null)){
   throw Error(`합치기는 선마다 입력 이름이 필요합니다: [${to.name}]에 이미 들어오는 선이 있습니다 (프로그램 ${program}). 모든 선에 입력 이름(port)을 붙이세요.`)
  }
  if(ins.some(e=>this._geometryPortOf(e)===port))throw Error(`입력 이름 중복: [${to.name}]의 입력 "${port}"에는 이미 선이 있습니다 (프로그램 ${program}).`)
 }

 async _connectGeometry(from,to,kind,{program='main',port=null,optional=false,actor='user',recordUndo=true,tx=null}={}){
  // BANJUNG-04: 새 방식 우주에서 오픈소스 가져오기(인터넷 연결 브리지 → 오픈소스 묶음 group)의 출처 ref 선은
  // 실행과 무관한 출처 표시로만 남긴다(source/address 불변, 선이 진짜 프로그램 규칙 유지).
  // 일반 코드 노드 사이의 ref/data/use는 여전히 거부한다.
  if(kind==='ref'&&(to.kind==='group'||to.kind==='cluster')){
   this._assertNotLockedForActor(from,actor,'연결 변경')
   if(tx)this.assertTransactionValid(tx)
   const beforeEdges=this._clone(this.edges)
   const edge={id:this._newId('edge'),from:from.id,to:to.id,kind:'ref',refMode:'live',affectsExecution:false,label:'출처 (실행과 무관)'}
   this.edges.push(edge)
   this._recordDelta('출처 연결 (실행과 무관): '+from.name+' → '+to.name,{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)},{recordUndo})
   if(tx)tx.committed=true
   return {edge,from,to}
  }
  if(kind!=='pipe'){
   throw Error(`geometry 모드는 아직 pipe 연결만 지원합니다 (요청: ${kind}). 기존 방식(legacy) 우주를 쓰거나 노드 안에서 use로 부르세요.`)
  }
  const prog=typeof program==='string'&&program.trim()?program.trim():'main'
  const p=this._normalizeGeometryPort(port)
  this._assertNotLockedForActor(from,actor,'연결 변경')
  if(this.edges.some(e=>e.kind==='pipe'&&e.from===from.id&&e.to===to.id&&this._geometryProgramOf(e)===prog&&this._geometryPortOf(e)===p)){
   throw Error(`이미 같은 선이 있습니다: [${from.name}] → [${to.name}]${p?` (입력 ${p})`:''} (프로그램 ${prog}).`)
  }
  this._assertGeometryIncomingOk(to,prog,p)
  if(this._wouldCreateGeometryCycle(from.id,to.id,prog)){
   throw Error(`순환 연결 거부: [${from.name}] → [${to.name}] 연결은 프로그램(${prog}) 안에서 순환을 만듭니다.`)
  }
  this._assertGeometryPortTypes(from,to,p,prog)
  if(tx)this.assertTransactionValid(tx)
  const beforeEdges=this._clone(this.edges)
  const edge={id:this._newId('edge'),from:from.id,to:to.id,kind:'pipe',refMode:'live',program:prog,label:this._geometryEdgeLabel(prog,p)}
  if(p)edge.port=p
  if(optional===true){
   if(!p)throw Error('"없어도 됨"은 이름 있는 합치기 입력에만 붙일 수 있습니다.')
   edge.optional=true
  }
  this.edges.push(edge)
  this._recordDelta('선 연결: '+from.name+' → '+to.name,{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)},{recordUndo})
  this.invalidateSubgraph(to.id)
  if(tx)tx.committed=true
  return {edge,from,to}
 }

 _geometryEdgeLabel(prog,port){
  return (port?`→ ${port}`:'→')+(prog==='main'?'':` (${prog})`)
 }

 /** GEOMETRY-02: control edges carry NO meaning for execution (no version bump, ignored by the executor). */
 _connectGeometryControl(from,to,{actor='user',recordUndo=true,tx=null,kind='control'}={}){
  this._assertNotLockedForActor(from,actor,'연결 변경')
  if(tx)this.assertTransactionValid(tx)
  const beforeEdges=this._clone(this.edges)
  const word=kind==='event'?'이벤트':'제어'
  const edge={id:this._newId('edge'),from:from.id,to:to.id,kind,refMode:'live',affectsExecution:false,label:`◇ ${word} (실행과 무관)`}
  this.edges.push(edge)
  this._recordDelta(`${word} 선 (실행과 무관): `+from.name+' → '+to.name,{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)},{recordUndo})
  if(tx)tx.committed=true
  return {edge,from,to}
 }

 /** Rename (or clear) the input name of a geometry pipe edge. */
 setGeometryEdgePort(edgeId,port,{actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('입력 이름은 geometry 모드에서만 씁니다.')
  const e=this.edges.find(x=>x.id===edgeId)
  if(!e||e.kind!=='pipe')throw Error('입력 이름을 바꿀 pipe 선을 찾을 수 없습니다.')
  const from=this.nodes.get(e.from),to=this.nodes.get(e.to)
  this._assertNotLockedForActor(from,actor,'연결 변경')
  const p=this._normalizeGeometryPort(port)
  const prog=this._geometryProgramOf(e)
  if(to)this._assertGeometryIncomingOk(to,prog,p,e.id)
  const beforeEdges=this._clone(this.edges)
  if(p)e.port=p;else delete e.port
  e.label=this._geometryEdgeLabel(prog,p)
  this.invalidateSubgraph(e.to)
  this._recordDelta('입력 이름 변경',{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)})
  return e
 }

 /**
  * GEOMETRY-02: resolve the dataflow graph of `program` that runs when `startId` is fed the input.
  * - everything downstream of start runs; nodes that feed a merge from outside that set run too
  *   (their input is their own stored `input`, e.g. a constant data node)
  * - branches (one output -> many nodes) are allowed
  * - merges need an input name on every incoming edge; the value is {name: value} (independent of arrival order)
  * - cycles, dangling edges, unnamed/duplicate merge inputs are explicit errors
  */
 resolveGeometryGraph(startId,{program='main',tieBreak='asc'}={}){
  const start=this.nodes.get(startId)
  if(!start)throw Object.assign(Error('실행할 노드를 찾을 수 없습니다: '+startId),{code:'NOT_FOUND'})
  const inMap=new Map(),outMap=new Map()
  for(const e of this.edges){
   if(e.kind!=='pipe'||this._geometryProgramOf(e)!==program)continue
   if(!inMap.has(e.to))inMap.set(e.to,[]);inMap.get(e.to).push(e)
   if(!outMap.has(e.from))outMap.set(e.from,[]);outMap.get(e.from).push(e)
  }
  const pipesIn=id=>inMap.get(id)||[]
  const pipesOut=id=>outMap.get(id)||[]
  const nameOf=id=>this.nodes.get(id)?.name||id
  const down=new Set([startId]),q=[startId]
  for(let head=0;head<q.length;head++){
   const id=q[head]
   for(const e of pipesOut(id)){
    if(!this.nodes.has(e.to))throw Error(`끊어진 선: 프로그램(${program})의 선이 없는 노드(${e.to})를 가리킵니다.`)
    if(e.to===startId)throw Error(`순환 미지원: 프로그램(${program})에서 [${start.name}]로 되돌아오는 선이 있습니다.`)
    if(!down.has(e.to)){down.add(e.to);q.push(e.to)}
   }
  }
  const need=new Set(down),q2=[...down].filter(id=>id!==startId)
  for(let head=0;head<q2.length;head++){
   const id=q2[head]
   for(const e of pipesIn(id)){
    if(!this.nodes.has(e.from))throw Error(`끊어진 선: 프로그램(${program})의 선이 없는 노드(${e.from})에서 나옵니다.`)
    if(!need.has(e.from)){need.add(e.from);q2.push(e.from)}
   }
  }
  // A node upstream of start that is ALSO needed by another branch would run with its stored input while start
  // gets the caller's input — two different "first inputs" for one program. Refuse instead of guessing.
  const upOfStart=new Set(),q3=[startId]
  for(let head=0;head<q3.length;head++){
   const id=q3[head]
   for(const e of pipesIn(id)){if(!upOfStart.has(e.from)&&e.from!==startId){upOfStart.add(e.from);q3.push(e.from)}}
  }
  for(const id of need){
   if(id!==startId&&upOfStart.has(id))throw Error(`[${start.name}]보다 앞에 있는 [${nameOf(id)}]의 출력이 이 프로그램(${program})의 다른 갈래에도 쓰입니다. 맨 앞 노드에서 실행하세요.`)
  }
  const inputsOf=new Map()
  for(const id of need){
   if(id===startId){inputsOf.set(id,{mode:'start'});continue}
   const ins=pipesIn(id)
   if(!ins.length){
    // GEOMETRY-02 tacit fix (T2): only a value node (kind data) may start a side input with its stored value.
    // Any other node without an incoming edge is a forgotten wire — it used to compute silently on its sample input.
    const n=this.nodes.get(id)
    if(n.kind!=='data')throw Error(`[${n.name}]에 들어오는 선이 없습니다 (프로그램 ${program}). 선을 이어 주세요. 값만 내는 노드라면 종류를 data로 만드세요.`)
    inputsOf.set(id,{mode:'source'});continue
   }
   const unnamed=ins.filter(e=>this._geometryPortOf(e)===null)
   if(ins.length===1&&unnamed.length===1){inputsOf.set(id,{mode:'single',edge:ins[0]});continue}
   if(unnamed.length)throw Error(`합치기 미지원: [${nameOf(id)}]로 들어오는 선 ${ins.length}개 중 ${unnamed.length}개에 입력 이름이 없습니다 (프로그램 ${program}). 합치기는 선마다 입력 이름이 필요합니다.`)
   const ports=ins.map(e=>this._geometryPortOf(e))
   const seenPorts=new Set(),dup=ports.find(p=>seenPorts.has(p)||!seenPorts.add(p))
   if(dup)throw Error(`입력 이름 중복: [${nameOf(id)}]의 입력 "${dup}"에 선이 여러 개입니다 (프로그램 ${program}).`)
   inputsOf.set(id,{mode:'merge',edges:[...ins].sort((a,b)=>this._geometryPortOf(a)<this._geometryPortOf(b)?-1:1)})
  }
  // Deterministic topological order (Kahn). tieBreak only changes the order of independent nodes.
  const indeg=new Map()
  for(const id of need)indeg.set(id,id===startId?0:pipesIn(id).filter(e=>need.has(e.from)).length)
  const cmp=tieBreak==='desc'?(a,b)=>(a<b?1:a>b?-1:0):(a,b)=>(a<b?-1:a>b?1:0)
  const ready=[]
  const readyPush=id=>{
   let i=ready.length;ready.push(id)
   while(i>0){const p=(i-1)>>1;if(cmp(ready[p],id)<=0)break;ready[i]=ready[p];i=p}
   ready[i]=id
  }
  const readyPop=()=>{
   const first=ready[0],last=ready.pop()
   if(ready.length){let i=0
    while(true){let c=i*2+1;if(c>=ready.length)break
     if(c+1<ready.length&&cmp(ready[c+1],ready[c])<0)c++
     if(cmp(last,ready[c])<=0)break
     ready[i]=ready[c];i=c
    }ready[i]=last
   }
   return first
  }
  for(const id of need)if(indeg.get(id)===0)readyPush(id)
  const order=[]
  while(ready.length){
   const id=readyPop()
   order.push(id)
   for(const e of pipesOut(id)){
    if(!need.has(e.to)||e.to===startId)continue
    indeg.set(e.to,indeg.get(e.to)-1)
    if(indeg.get(e.to)===0)readyPush(e.to)
   }
  }
  if(order.length!==need.size){
   const done=new Set(order),stuck=[...need].find(id=>!done.has(id))
   throw Error(`순환 미지원: 프로그램(${program})에서 [${nameOf(stuck)}]이(가) 순환 안에 있습니다.`)
  }
  const sinks=[...down].filter(id=>!pipesOut(id).length).sort()
  const graphEdges=[]
  for(const id of need){
   for(const e of pipesOut(id)){
    if(need.has(e.to)&&e.to!==startId)graphEdges.push(e)
   }
  }
  const edgeIds=graphEdges.map(e=>e.id)
  return {startId,program,need,order,sinks,inputsOf,edgeIds,graphEdges,chain:order}
 }

 _geometryNodeIdentity(node){
  const spec=node.card?.foreignJsSpec
  return `${node.id}:${node.address}:${node.card?.executionMode||'native'}:${spec?.closureSha256||''}`
 }

 _geometryBoxGraph(node){
  const b=node.box
  if(!b||!b.program||!b.entry||!b.exit)throw Error(`[${node.name}] 상자 정보(입구·출구)가 없습니다.`)
  // GEOMETRY-03 3-5: after deleting a node inside a box the old messages were "노드를 찾을 수 없습니다: node_…" or
  // "출구가 하나가 아닙니다 (끝 노드 1개)". Say what actually happened.
  if(!this.nodes.has(b.entry))throw Error(`상자 [${node.name}]의 입구 노드가 지워졌습니다. 상자를 풀거나, 상자 안에 새 입구 노드를 만들어 이어 주세요.`)
  if(!this.nodes.has(b.exit))throw Error(`상자 [${node.name}]의 출구 노드가 지워졌습니다. 상자를 풀거나, 상자 안에 새 출구 노드를 만들어 이어 주세요.`)
  const g=this.resolveGeometryGraph(b.entry,{program:b.program})
  if(!g.need.has(b.exit))throw Error(`상자 [${node.name}] 안에서 입구 [${this.nodes.get(b.entry).name}]부터 출구 [${this.nodes.get(b.exit).name}]까지 선이 끊겼습니다 (상자 안 노드를 지웠다면 그 자리를 다시 이어 주세요).`)
  return g
 }

 // Everything that decides the answer: node identities, edge structure (incl. input names), stored inputs of
 // source nodes, and the inside of every box (recursively).
 _geometryGraphDescriptor(g,depth=0){
  if(depth>16)throw Error('상자 깊이 한도(16) 초과')
  const parts=[]
  for(const id of [...g.need].sort()){
   const n=this.nodes.get(id)
   let d=this._geometryNodeIdentity(n)
   if(n.gate===true)d+=':gate'
   if(n.mapItems===true||n.card?.foreignJsSpec?.mapItems===true)d+=':mapItems'
   if(this._isGeometryOutput(n,g.program))d+=':out'
   if(g.inputsOf.get(id)?.mode==='source')d+=`:in=${JSON.stringify(n.input??null)}`
   if(n.kind==='box'){
    let inner='invalid'
    try{inner=this._geometryGraphDescriptor(this._geometryBoxGraph(n),depth+1)}catch{}
    d+=`{${n.box?.entry}>${n.box?.exit}|${inner}}`
   }
   parts.push(d)
  }
  const gEdges=g.graphEdges||this.edges.filter(e=>g.edgeIds.includes(e.id))
  const edges=gEdges.map(e=>`${e.from}>${e.to}:${this._geometryPortOf(e)||''}${e.optional===true?'?':''}`).sort()
  return parts.join(',')+'|'+edges.join(',')
 }

 _geometryGraphPure(g,depth=0){
  if(depth>16)return false
  for(const id of g.need){
   const n=this.nodes.get(id)
   if(n.kind==='box'){
    try{if(!this._geometryGraphPure(this._geometryBoxGraph(n),depth+1))return false}catch{return false}
    continue
   }
   if(n.card?.executionMode==='sandbox_foreign_js')continue
   if(n.analysis?.hasSideEffects||!this._sourceClosureInfo(n.source).pure)return false
  }
  return true
 }

 buildGeometryCacheKey(startId,g,program,input){
  const raw=program+'\n'+this._geometryGraphDescriptor(g)+'\n'+JSON.stringify(input??null)
  const suffix=raw.length<=2048?raw:crypto.createHash('sha256').update(raw).digest('hex')
  return `${startId}|geo|${suffix}`
 }

 _geometryStateNs(nodeId){return `geo:${nodeId}::`}

 _geometryGraphHasImports(g,depth=0){
  if(depth>16)return true
  for(const id of g.need){
   const n=this.nodes.get(id)
   if(n.kind==='box'){
    try{if(this._geometryGraphHasImports(this._geometryBoxGraph(n),depth+1))return true}catch{return true}
    continue
   }
   if(n.card?.executionMode==='sandbox_foreign_js'||n.card?.executionMode==='reference'||n.kind==='reference')continue
   try{if(compiledNolCached(n.source).imports.size>0)return true}catch{return true}
  }
  return false
 }

 async _execGeometryNode(node,input,ctx,boxStack){
  if(node.kind==='box')return this._execGeometryBox(node,input,ctx,boxStack)
  const mode=node.card?.executionMode
  if(mode==='sandbox_foreign_js'){
   const spec=node.card?.foreignJsSpec
   if(!spec)throw Error(`[${node.name}] 외래 JS 노드에 실행 명세(foreignJsSpec)가 없습니다.`)
   if(node.mapItems===true||spec.mapItems===true){
    return {result:runForeignJsNodeBatch(spec,input,{isMultiArg:!!spec.isMultiArg,timeoutMs:spec.timeoutMs||600,maxHeapMB:spec.maxHeapMB||64}),backend:'sandbox-foreign-js-batch',logs:[]}
   }
   return {result:runForeignJsNode(spec,input,{isMultiArg:!!spec.isMultiArg,timeoutMs:spec.timeoutMs||600,maxHeapMB:spec.maxHeapMB||64}),backend:'sandbox-foreign-js',logs:[]}
  }
  if(mode==='reference'||node.kind==='reference'){
   throw Error(`[${node.name}]은(는) 실행할 수 없는 참조 노드입니다 (원본 코드를 보여주기만 함).`)
  }
  const src=node.source||'return input'
  const prog=compiledNolCached(src)
  if(prog.chain.length){
   throw Error(`[${node.name}] 소스 안에 'then ${prog.chain[0]}' 글자 연결이 있습니다. geometry 모드에서는 연결을 선(edge)으로만 합니다.`)
  }
  if(prog.imports.size>0){
   const closure=this._sourceClosureInfo(src,{library:ctx.library})
   if(closure.chainIn.length){
    const c=closure.chainIn[0]
    throw Error(`[${node.name}]이(가) 부르는 부품(${c.part}) 안에 'then ${c.then}' 글자 연결이 숨어 있습니다. geometry 모드에서는 연결을 선(edge)으로만 합니다.`)
   }
  }
  // Fast path for pure nodes: no state view filtering or writeback needed.
  if(prog.pure&&prog.imports.size===0){
   const out=await NOL.execute({source:src,library:ctx.library,input,state:{},grant:ctx.grant},ctx.host)
   return {result:out.result,backend:'js',logs:out.logs||[]}
  }
  // GEOMETRY-02 tacit fix (T5): NOL keys state by source address, so two nodes with the same code (e.g. two copies
  // of a split state node in two apps) shared one state. In geometry mode each node sees only its own namespace.
  const ns=this._geometryStateNs(node.id)
  const view={}
  for(const [k,v] of Object.entries(ctx.state||{}))if(k.startsWith(ns))view[k.slice(ns.length)]=v
  const out=await NOL.execute({source:src,library:ctx.library,input,state:view,grant:ctx.grant},ctx.host)
  if(out.state&&Object.keys(out.state).length>0){
   const next={}
   for(const [k,v] of Object.entries(ctx.state||{}))if(!k.startsWith(ns))next[k]=v
   for(const [k,v] of Object.entries(out.state))next[ns+k]=v
   ctx.state=next
  }else if(out.state){
   const next={}
   for(const [k,v] of Object.entries(ctx.state||{}))if(!k.startsWith(ns))next[k]=v
   ctx.state=next
  }
  return {result:out.result,backend:'js',logs:out.logs||[]}
 }

 /** A box holds only nodes and edges (no code). Running it runs its inner program from entry to exit. */
 async _execGeometryBox(node,input,ctx,boxStack){
  if(String(node.source??'').trim())throw Error(`[${node.name}] 상자 안에 코드가 있습니다. 상자는 노드와 선만 담습니다.`)
  if(boxStack.includes(node.id))throw Error(`[${node.name}] 상자가 자기 자신을 담고 있습니다 (순환).`)
  if(boxStack.length>=16)throw Error('상자 깊이 한도(16) 초과')
  const g=this._geometryBoxGraph(node)
  if(g.sinks.length!==1||g.sinks[0]!==node.box.exit)throw Error(`[${node.name}] 상자의 출구가 하나가 아닙니다 (끝 노드 ${g.sinks.length}개).`)
  // GEOMETRY-03 bundle 6: the box answer is its exit. An "답" mark on another inner node would be ignored silently.
  const strayMark=[...g.need].find(id=>id!==node.box.exit&&this._isGeometryOutput(this.nodes.get(id),g.program))
  if(strayMark)throw Error(`[${node.name}] 상자 안의 [${this.nodes.get(strayMark).name}]에 "답" 표시가 있지만 상자의 답은 출구 [${this.nodes.get(node.box.exit)?.name}]입니다. 표시를 지우거나 그 노드를 출구로 만드세요.`)
  const outputs=await this._runGeometryGraph(g,input,ctx,[...boxStack,node.id])
  return {result:outputs[node.box.exit],backend:'box',logs:[]}
 }

 /** GEOMETRY-03: "답" (output) marks are per program: node.outputOf = ['main', ...]. */
 _isGeometryOutput(node,program){return Array.isArray(node?.outputOf)&&node.outputOf.includes(program)}

 async _runGeometryGraph(g,startInput,ctx,boxStack=[]){
  const outputs={}
  for(const id of g.order){
   const node=this.nodes.get(id)
   const spec=g.inputsOf.get(id)
   // GEOMETRY-03 문지기 rule (one rule, see docs/GEOMETRY_GATE.md):
   //  - a SKIPPED value is not null: it means "this branch did not run".
   //  - a node whose input is skipped is skipped too (it never runs),
   //  - except a merge input whose edge is marked "없어도 됨" (optional): that input name is LEFT OUT of the merge
   //    object (reading it is the normal "필드 없음" error) and the step lists it in skippedPorts.
   //  - a merge whose inputs are ALL skipped is skipped.
   let inp,skipWhy=null,skippedPorts=[]
   if(spec.mode==='start')inp=startInput
   else if(spec.mode==='source')inp=this._clone(node.input??null)
   else if(spec.mode==='single'){
    if(outputs[spec.edge.from]===GEOMETRY_SKIP)skipWhy=`앞 노드 [${this.nodes.get(spec.edge.from)?.name}]이(가) 건너뛰어짐`
    else inp=this._clone(outputs[spec.edge.from])
   }else{
    inp={}
    for(const e of spec.edges){
     const port=this._geometryPortOf(e)
     if(outputs[e.from]===GEOMETRY_SKIP){
      if(e.optional===true){skippedPorts.push(port);continue}
      skipWhy=`입력 "${port}"의 앞 노드 [${this.nodes.get(e.from)?.name}]이(가) 건너뛰어짐 (이 선에는 "없어도 됨" 표시가 없음)`
      break
     }
     inp[port]=this._clone(outputs[e.from])
    }
    if(!skipWhy&&skippedPorts.length===spec.edges.length)skipWhy='들어오는 입력이 모두 건너뛰어짐'
   }
   const step={seq:ctx.steps.length+1,nodeId:node.id,nodeName:node.name,address:node.address,input:skipWhy?null:inp,inBox:boxStack.length?boxStack[boxStack.length-1]:null}
   if(skippedPorts.length&&!skipWhy)step.skippedPorts=skippedPorts
   ctx.steps.push(step)
   if(skipWhy){
    Object.assign(step,{skipped:true,skipReason:skipWhy,output:null,ok:true,error:null,elapsedMs:0})
    outputs[id]=GEOMETRY_SKIP
    continue
   }
   const ts=performance.now()
   try{
    const out=await this._execGeometryNode(node,inp,ctx,boxStack)
    ctx.logs.push(...(out.logs||[]))
    let value=out.result
    if(value===GEOMETRY_SKIP){
     // a box whose exit was skipped by a gate inside it
     Object.assign(step,{skipped:true,skipReason:'상자 안에서 출구가 건너뛰어짐',output:null,backend:out.backend,ok:true,error:null,elapsedMs:Math.round((performance.now()-ts)*1000)/1000})
     outputs[id]=GEOMETRY_SKIP
     continue
    }
    if(node.gate===true){
     // 문지기: the code is the condition. true => its INPUT goes on unchanged; false => everything after it is skipped.
     if(typeof value!=='boolean')throw Error(`문지기의 조건은 true 또는 false여야 합니다 (받은 값: ${JSON.stringify(value)}).`)
     step.gateOpen=value
     value=value?this._clone(inp):GEOMETRY_SKIP
    }
    Object.assign(step,{output:value===GEOMETRY_SKIP?null:value,backend:out.backend,elapsedMs:Math.round((performance.now()-ts)*1000)/1000,ok:true,error:null})
    outputs[id]=value
   }catch(e){
    Object.assign(step,{output:null,elapsedMs:Math.round((performance.now()-ts)*1000)/1000,ok:false,error:e.message})
    if(e.geometryNodeId)throw e
    throw Object.assign(Error(`[${node.name}] 실행 실패: ${e.message}`),{geometryNodeId:node.id,geometryNodeName:node.name,missingCaps:e.missingCaps})
   }
  }
  return outputs
 }

 /**
  * Execute a geometry program from `startId`. Node sources run as-is (no `then` text is read or written).
  * result = the value of the single end node, or {endNodeName: value} when the program ends in several nodes.
  */
 async runGeometry(startId,{input,program='main',grant=[],host=null,useCache=true,persistState=true,tieBreak='asc',useRust='auto'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('runGeometry는 geometry 모드 우주에서만 쓸 수 있습니다.')
  const start0=this.nodes.get(startId)
  // GEOMETRY-02 tacit fix (T1): after 묶기 the old start node lives inside a box. Running it in the outer program
  // ran it ALONE (no edges left there) and silently returned a different answer. Point to the box instead.
  if(start0&&!this.edges.some(e=>e.kind==='pipe'&&this._geometryProgramOf(e)===program&&(e.from===startId||e.to===startId))){
   const holder=[...this.nodes.values()].find(b=>b.kind==='box'&&b.box&&b.box.program!==program&&(b.box.entry===startId||this.edges.some(e=>e.kind==='pipe'&&this._geometryProgramOf(e)===b.box.program&&(e.from===startId||e.to===startId))))
   if(holder)throw Error(`[${start0.name}]은(는) 상자 [${holder.name}] 안에 있습니다 (프로그램 ${program}에는 선이 없음). 상자 [${holder.name}]을(를) 실행하세요.`)
  }
  // Framed exact structural identity: a port/kind/optional edit or equal suffix IDs must invalidate.
  const edgeIdentity=crypto.createHash('sha256').update(JSON.stringify(this.edges.map(e=>[
   e.id,e.from,e.to,e.kind,this._geometryProgramOf(e),this._geometryPortOf(e),e.optional===true
  ]))).digest('hex')
  if(!this._geoPlanCache)this._geoPlanCache=new Map()
  const planKey=JSON.stringify([this.epoch||1,this.revision||0,edgeIdentity,startId,program,tieBreak])
  let cachedPlan=this._geoPlanCache.get(planKey)
  let g,pure,initialAnswer,hasGate,graphSig
  if(cachedPlan){
   // Source mutation without publishing a new address is not a supported update path.
   for(const [id,source,address] of cachedPlan.nodePins){
    const n=this.nodes.get(id)
    if(!n||n.source!==source||n.address!==address)throw Object.assign(Error('Geometry node changed without a published revision; use updateNode'),{code:'CONFLICT'})
   }
   ({g,pure,initialAnswer,hasGate,graphSig}=cachedPlan)
  }else{
   g=this.resolveGeometryGraph(startId,{program,tieBreak})
   checkPlan(this.nodes,g.order,g.graphEdges)
   pure=this._geometryGraphPure(g)
   initialAnswer=this._geometryAnswerIds(g) // shape errors (several ends, duplicate names) before anything runs
   hasGate=g.order.some(id=>this.nodes.get(id)?.gate===true)
   const nodePins=g.order.map(id=>[id,this.nodes.get(id)?.source,this.nodes.get(id)?.address])
   graphSig=crypto.createHash('sha256').update(JSON.stringify([edgeIdentity,g.order,nodePins])).digest('hex')
   if(this._geoPlanCache.size>128)this._geoPlanCache.clear()
   this._geoPlanCache.set(planKey,{g,pure,initialAnswer,hasGate,graphSig,nodePins})
  }
  const start=this.nodes.get(startId)
  const effectiveInput=input!==undefined?input:(start.input??null)
  const cacheKey=(useCache&&pure&&!host)?this.buildGeometryCacheKey(startId,g,program,effectiveInput):null
  if(cacheKey){
   const hit=this.getCachedResult(cacheKey)
   if(hit)return {...hit,cached:true,elapsedMs:0}
  }
  // GEOMETRY-03 bundle 2-1: runs that touch the same state node wait in line (they used to copy the whole state
  // and overwrite it at the end, so concurrent updates were lost: expected 11, got 2). Different state nodes do
  // not wait for each other. A failed run still releases its place in line (finally).
  const lockIds=pure?[]:this._geometryStateNodeIds(g)
  const lock=lockIds.length?this._acquireGeometryStateLocks(lockIds):null
  try{
   if(lock&&lock.waited){
    await lock.ready
    // the graph may have changed (undo, rewire) while this run waited: run what is there NOW, but only if it
    // still touches no state node outside the ones this run is lined up for.
    g=this.resolveGeometryGraph(startId,{program,tieBreak})
    const now=this._geometryStateNodeIds(g)
    const extra=now.filter(id=>!lockIds.includes(id))
    if(extra.length)throw Object.assign(Error(`줄을 기다리는 동안 프로그램(${program})이 바뀌어 상태 노드 [${extra.map(id=>this.nodes.get(id)?.name).join(', ')}]이(가) 새로 들어왔습니다. 다시 실행하세요.`),{code:'CONFLICT'})
    this._geometryAnswerIds(g)
   }
   const t0=performance.now()
   // Measured-time adaptive Rust dispatch (NOT node-count heuristic!):
   // - Run 1 measures JS time; if <1.2ms, lock to JS permanently (0 IPC overhead for small/table graphs).
   // - If JS >=1.2ms, Run 2 probes Rust steady-state execMs; lock to Rust ONLY if rustMs < jsMs * 0.85!
   const rustAllowed=!host&&useRust!==false&&process.env.NOL_SAFE_MODE!=='1'&&sharedRustGeometry.isAvailable()&&(useRust===true||!hasGate)
   if(!this._geoBackendProfile)this._geoBackendProfile=new Map()
   const profKey=`${workloadProfile(effectiveInput)}:${this.epoch||1}:${this.revision||0}:${startId}:${program}:${tieBreak}:${graphSig}`
   const prof=useRust==='auto'&&rustAllowed?this._geoBackendProfile.get(profKey):null
   const wantRust=rustAllowed&&(useRust===true||(useRust==='auto'&&prof&&(prof.choice==='rust'||prof.choice==='probe_rust')))
   if(wantRust){
    const rr=await sharedRustGeometry.runGeometry(this,startId,{input:effectiveInput,program,useCache:false,persistState:persistState&&!pure,tieBreak,includeTrace:hasGate,graphSig})
    if(rr!==null){
     if(useRust==='auto'&&prof&&prof.choice==='probe_rust'){
      const rustMs=rr.execMs??(performance.now()-t0)
      const nextChoice=rustMs<prof.jsMs*0.85?'rust':'js'
      this._geoBackendProfile.set(profKey,{choice:nextChoice,jsMs:prof.jsMs,rustMs})
     }
     const answer=lock&&lock.waited?this._geometryAnswerIds(g):initialAnswer
     const shownOutputs=rr.outputs??(answer.single?{[answer.ids[0]]:rr.result}:(rr.result&&typeof rr.result==='object'?{...rr.result}:{}))
     const res={result:rr.result,outputs:shownOutputs,skipped:[],answerNodes:answer.ids,sinks:g.sinks,steps:rr.steps||[],chain:g.order,edgeIds:g.edgeIds,program,backend:'rust-geometry',logs:rr.logs||[],elapsedMs:Math.round((performance.now()-t0)*100)/100,cached:false}
     if(cacheKey)this.setCachedResult(startId,cacheKey,res)
     return res
    }
    if(useRust==='auto'&&prof&&prof.choice==='probe_rust'){
     this._geoBackendProfile.set(profKey,{choice:'js',jsMs:prof.jsMs,rustMs:Infinity})
    }
   }
   const needsLib=this._geometryGraphHasImports(g)
   const ctx={library:needsLib?this.buildLibraryMap():{},grant,host:host||DEFAULT_NOL_HOST,state:pure?{}:(this._clone(this.state)||{}),steps:[],logs:[]}
   let outputs
   try{
    outputs=await this._runGeometryGraph(g,effectiveInput,ctx)
   }catch(e){
    throw Object.assign(Error(e.message),{nodeId:e.geometryNodeId||null,nodeName:e.geometryNodeName||null,steps:ctx.steps,missingCaps:e.missingCaps})
   }
   const answer=this._geometryAnswerIds(g)
   const skippedAnswer=answer.ids.find(id=>outputs[id]===GEOMETRY_SKIP)
   if(skippedAnswer)throw Object.assign(Error(`답 노드 [${this.nodes.get(skippedAnswer).name}]이(가) 문지기 때문에 실행되지 않았습니다 (건너뜀). 건너뛴 값은 답이 될 수 없습니다.`),{nodeId:skippedAnswer,nodeName:this.nodes.get(skippedAnswer).name,steps:ctx.steps,code:'SKIPPED_ANSWER'})
   let result
   if(answer.single)result=outputs[answer.ids[0]]
   else{
    result={}
    for(const id of [...answer.ids].sort((a,b)=>{const x=this.nodes.get(a).name,y=this.nodes.get(b).name;return x<y?-1:x>y?1:0}))result[this.nodes.get(id).name]=outputs[id]
   }
   if(persistState&&!pure){
    // write back ONLY the namespaces of the state nodes this run holds (never the whole state object)
    const next={...this.state}
    for(const id of lockIds){
     const ns=this._geometryStateNs(id)
     for(const k of Object.keys(next))if(k.startsWith(ns))delete next[k]
     for(const [k,v] of Object.entries(ctx.state||{}))if(k.startsWith(ns))next[k]=v
    }
    this.state=next
   }
   const shownOutputs={}
   for(const [k,v] of Object.entries(outputs))if(v!==GEOMETRY_SKIP)shownOutputs[k]=v
   const skipped=Object.keys(outputs).filter(k=>outputs[k]===GEOMETRY_SKIP)
   const elapsedMsRaw=performance.now()-t0
   if(useRust==='auto'&&rustAllowed&&!prof){
    if(this._geoBackendProfile.size>256)this._geoBackendProfile.clear()
    this._geoBackendProfile.set(profKey,{choice:elapsedMsRaw>=1.2?'probe_rust':'js',jsMs:elapsedMsRaw})
   }
   const res={result,outputs:shownOutputs,skipped,answerNodes:answer.ids,sinks:g.sinks,steps:ctx.steps,chain:g.order,edgeIds:g.edgeIds,program,backend:'geometry',logs:ctx.logs,elapsedMs:Math.round(elapsedMsRaw*100)/100,cached:false}
   if(cacheKey)this.setCachedResult(startId,cacheKey,res)
   return res
  }finally{
   if(lock)lock.release()
  }
 }

 /**
  * GEOMETRY-03 bundle 2-3: which node(s) are the answer.
  * - nodes marked "답" for this program => only those (one => its value, several => {name: value})
  * - no mark, one end node => that end node (as before)
  * - no mark, several end nodes => explicit error (attaching a "look" node used to change the answer's shape)
  */
 _geometryAnswerIds(g){
  const marked=[...g.need].filter(id=>this._isGeometryOutput(this.nodes.get(id),g.program)).sort()
  const ids=marked.length?marked:g.sinks
  if(!marked.length&&g.sinks.length>1){
   throw Object.assign(Error(`끝 노드가 ${g.sinks.length}개입니다 (${g.sinks.map(id=>this.nodes.get(id).name).join(', ')}). 어느 것이 답인지 "답으로 표시"를 눌러 고르세요 (프로그램 ${g.program}).`),{code:'ANSWER_UNCLEAR'})
  }
  if(ids.length>1){
   const names=ids.map(id=>this.nodes.get(id).name)
   if(new Set(names).size!==names.length)throw Error(`답 노드 이름이 겹칩니다 (${names.join(', ')}). 결과를 이름으로 구분할 수 있게 이름을 다르게 하세요.`)
  }
  return {ids,single:ids.length===1,marked:marked.length>0}
 }

 /** Ids of nodes that read/write state in g (boxes included). */
 _geometryStateNodeIds(g,depth=0,acc=new Set()){
  if(depth>16)return [...acc]
  for(const id of g.need){
   const n=this.nodes.get(id)
   if(n.kind==='box'){try{this._geometryStateNodeIds(this._geometryBoxGraph(n),depth+1,acc)}catch{};continue}
   if(n.card?.executionMode==='sandbox_foreign_js')continue
   if(n.analysis?.hasSideEffects||!this._sourceClosureInfo(n.source).pure)acc.add(id)
  }
  return [...acc].sort()
 }

 /** Line up behind earlier runs on the same state nodes. Taking the place is synchronous, so no deadlock. */
 _acquireGeometryStateLocks(ids){
  if(!this._geoStateQueues)this._geoStateQueues=new Map()
  const q=this._geoStateQueues
  let release
  const mine=new Promise(r=>{release=r})
  const prev=[...new Set(ids.map(id=>q.get(id)).filter(Boolean))]
  for(const id of ids)q.set(id,mine)
  return {
   waited:prev.length>0,
   ready:Promise.all(prev),
   release:()=>{release();for(const id of ids)if(q.get(id)===mine)q.delete(id)}
  }
 }

 /**
  * GEOMETRY-03 3-4: where does a run from `nodeId` start? kind 'start' = nothing flows into it in `program`;
  * 'middle' = it has incoming lines, and `roots` are the first nodes upstream (where "처음부터 실행" starts).
  */
 geometryStartInfo(nodeId,{program='main'}={}){
  const ins=id=>this.edges.filter(e=>e.kind==='pipe'&&this._geometryProgramOf(e)===program&&e.to===id)
  if(!ins(nodeId).length)return {kind:'start',roots:[nodeId]}
  const seen=new Set([nodeId]),q=[nodeId],roots=new Set()
  while(q.length){
   const id=q.shift()
   const up=ins(id)
   if(!up.length&&id!==nodeId){
    // a value node feeding a merge is a side input, not the beginning of the program
    if(this.nodes.get(id)?.kind!=='data')roots.add(id)
    continue
   }
   for(const e of up)if(!seen.has(e.from)){seen.add(e.from);q.push(e.from)}
  }
  return {kind:'middle',roots:[...roots].sort()}
 }

 /** GEOMETRY-03: mark/unmark a node as a 문지기 (gate). */
 setGeometryGate(nodeId,on,{actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('문지기는 새 방식(geometry)에서만 씁니다.')
  const n=this.nodes.get(nodeId)
  if(!n)throw Object.assign(Error('노드를 찾을 수 없습니다: '+nodeId),{code:'NOT_FOUND'})
  this._assertNotLockedForActor(n,actor,'문지기 바꾸기')
  if(n.kind==='box'||n.kind==='data')throw Error(`[${n.name}]은(는) ${n.kind==='box'?'상자':'값 노드'}라서 문지기가 될 수 없습니다. 조건 코드가 있는 노드를 고르세요.`)
  return this._setGeometryNodeFlag(n,'gate',on?true:null,on?'문지기로 만들기':'문지기 풀기')
 }

 /** GEOMETRY-03: mark/unmark a node as the answer ("답") of a program. */
 setGeometryOutput(nodeId,on,{program='main',actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('답 표시는 새 방식(geometry)에서만 씁니다.')
  const n=this.nodes.get(nodeId)
  if(!n)throw Object.assign(Error('노드를 찾을 수 없습니다: '+nodeId),{code:'NOT_FOUND'})
  this._assertNotLockedForActor(n,actor,'답 표시')
  const prog=typeof program==='string'&&program?program:'main'
  const cur=new Set(Array.isArray(n.outputOf)?n.outputOf:[])
  if(on)cur.add(prog);else cur.delete(prog)
  return this._setGeometryNodeFlag(n,'outputOf',cur.size?[...cur].sort():null,on?'답으로 표시':'답 표시 지우기')
 }

 _setGeometryNodeFlag(n,key,value,label){
  const before=this._clone(n)
  const next=this._clone(n)
  if(value===null)delete next[key];else next[key]=value
  next.updatedAt=Date.now()
  this.nodes.set(n.id,next)
  this.invalidateSubgraph(n.id)
  this._recordDelta(`${label}: ${n.name}`,{nodes:{[n.id]:before}},{nodes:{[n.id]:this._clone(next)}})
  return next
 }

 /** GEOMETRY-03: mark a merge input edge "없어도 됨" (optional): a skipped branch leaves that input name out. */
 setGeometryEdgeOptional(edgeId,on,{actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('"없어도 됨" 표시는 새 방식(geometry)에서만 씁니다.')
  const e=this.edges.find(x=>x.id===edgeId)
  if(!e||e.kind!=='pipe')throw Error('표시할 pipe 선을 찾을 수 없습니다.')
  this._assertNotLockedForActor(this.nodes.get(e.from),actor,'연결 변경')
  if(on&&!this._geometryPortOf(e))throw Error('"없어도 됨"은 이름 있는 합치기 입력에만 붙일 수 있습니다. 먼저 입력 이름을 붙이세요.')
  const beforeEdges=this._clone(this.edges)
  if(on)e.optional=true;else delete e.optional
  this.invalidateSubgraph(e.to)
  this._recordDelta(on?'"없어도 됨" 표시':'"없어도 됨" 표시 지우기',{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)})
  return e
 }

 // ---------------- GEOMETRY-02: boxes (묶기/풀기) and node replacement (바꾸기) ----------------

 _geometryPipeEdges(program){return this.edges.filter(e=>e.kind==='pipe'&&this._geometryProgramOf(e)===program)}

 /**
  * Put nodes into a box: a node with NO code that holds the nodes and their edges.
  * Requires one entry (all outside inputs go to it, it has no inside input) and one exit (the only inside end).
  */
 async boxGeometry(ids,{name='상자',program='main',role='',actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('상자 묶기는 geometry 모드에서만 됩니다.')
  const S=new Set((ids||[]).filter(id=>this.nodes.has(id)))
  if(!S.size)throw Error('묶을 노드를 선택하세요.')
  for(const id of S)this._assertNotLockedForActor(this.nodes.get(id),actor,'상자로 묶기')
  const pe=this._geometryPipeEdges(program)
  const internal=pe.filter(e=>S.has(e.from)&&S.has(e.to))
  const incoming=pe.filter(e=>!S.has(e.from)&&S.has(e.to))
  const outgoing=pe.filter(e=>S.has(e.from)&&!S.has(e.to))
  const nm=id=>this.nodes.get(id).name
  const inTargets=[...new Set(incoming.map(e=>e.to))]
  if(inTargets.length>1)throw Error(`상자 입구가 여러 개입니다: 바깥 선이 ${inTargets.map(nm).join(', ')}로 들어옵니다. 입구는 하나여야 합니다.`)
  let entry=inTargets[0]
  const noInternalIn=[...S].filter(id=>!internal.some(e=>e.to===id))
  if(!entry){
   if(noInternalIn.length!==1)throw Error(`상자 입구를 정할 수 없습니다: 안에서 받는 선이 없는 노드가 ${noInternalIn.length}개입니다.`)
   entry=noInternalIn[0]
  }
  if(internal.some(e=>e.to===entry))throw Error(`입구 [${nm(entry)}]가 상자 안에서도 선을 받습니다. 입구는 바깥 입력만 받아야 합니다.`)
  const outSources=[...new Set(outgoing.map(e=>e.from))]
  if(outSources.length>1)throw Error(`상자 출구가 여러 개입니다: ${outSources.map(nm).join(', ')}에서 바깥으로 선이 나갑니다.`)
  const innerSinks=[...S].filter(id=>!internal.some(e=>e.from===id))
  const exit=outSources[0]||innerSinks[0]
  if(innerSinks.length!==1||innerSinks[0]!==exit)throw Error(`상자 출구가 하나가 아닙니다: 안에서 끝나는 노드가 ${innerSinks.map(nm).join(', ')}입니다.`)
  for(const id of S){
   if(id!==entry&&noInternalIn.includes(id)&&!internal.some(e=>e.from===id))throw Error(`[${nm(id)}]이(가) 상자 안의 다른 노드와 이어져 있지 않습니다.`)
  }
  // GEOMETRY-03 bundle 6: an "답" mark for this program on a node going into the box. On the exit it moves to the
  // box (the box answers with the exit's value). On any other inside node it cannot stay an answer: refuse.
  const markedInside=[...S].filter(id=>this._isGeometryOutput(this.nodes.get(id),program))
  const strayMark=markedInside.find(id=>id!==exit)
  if(strayMark)throw Error(`[${nm(strayMark)}]에 "답" 표시가 있어 상자에 넣을 수 없습니다 (상자의 답은 출구 [${nm(exit)}]뿐입니다). 표시를 먼저 지우세요.`)
  const moveMark=markedInside.includes(exit)
  let cx=0,cy=0,cz=0
  for(const id of S){const n=this.nodes.get(id);cx+=n.x||0;cy+=n.y||0;cz+=n.z||0}
  const boxId=this._newId('box')
  const boxProgram=`box:${boxId}`
  const beforeEdges=this._clone(this.edges)
  const beforeNodes={[boxId]:null}
  for(const id of S)beforeNodes[id]=this._clone(this.nodes.get(id))
  const box=await this.createNode({id:boxId,name,kind:'box',source:'',card:{role,executionMode:'box'},box:{program:boxProgram,entry,exit,outerProgram:program},...(moveMark?{outputOf:[program]}:{}),x:Math.round(cx/S.size),y:Math.round(cy/S.size),z:Math.round(cz/S.size)},{actor,recordUndo:false})
  for(const e of internal){e.program=boxProgram;e.label=this._geometryEdgeLabel(boxProgram,this._geometryPortOf(e))}
  for(const e of incoming)e.to=boxId
  for(const e of outgoing)e.from=boxId
  const afterNodes={[boxId]:this._clone(box)}
  for(const id of S){
   const n=this.nodes.get(id);n.parentId=boxId
   if(moveMark&&id===exit){n.outputOf=n.outputOf.filter(p=>p!==program);if(!n.outputOf.length)delete n.outputOf}
   afterNodes[id]=this._clone(n)
  }
  this._recordDelta('상자로 묶기: '+name,{nodes:beforeNodes,edges:beforeEdges},{nodes:afterNodes,edges:this._clone(this.edges)})
  return {box:this.nodes.get(boxId),entry,exit,inside:[...S]}
 }

 /** Undo a box: its inside edges return to the outer program, outside edges go back to entry/exit. */
 unboxGeometry(boxId,{actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('상자 풀기는 geometry 모드에서만 됩니다.')
  const box=this.nodes.get(boxId)
  if(!box||box.kind!=='box'||!box.box)throw Error('풀 상자를 찾을 수 없습니다.')
  this._assertNotLockedForActor(box,actor,'상자 풀기')
  if(String(box.source??'').trim())throw Error(`[${box.name}] 상자 안에 코드가 있어 풀 수 없습니다.`)
  const {program:boxProgram,entry,exit,outerProgram='main'}=box.box
  const touching=this.edges.filter(e=>e.kind==='pipe'&&(e.from===boxId||e.to===boxId))
  const other=touching.find(e=>this._geometryProgramOf(e)!==outerProgram)
  if(other)throw Error(`[${box.name}] 상자가 다른 프로그램(${this._geometryProgramOf(other)})에서도 쓰여 풀 수 없습니다.`)
  const inner=this.edges.filter(e=>e.kind==='pipe'&&this._geometryProgramOf(e)===boxProgram)
  if(inner.some(e=>e.to===entry))throw Error(`입구 [${this.nodes.get(entry)?.name}]가 상자 안에서 선을 받아 풀면 뜻이 바뀝니다.`)
  const beforeEdges=this._clone(this.edges)
  const beforeNodes={[boxId]:this._clone(box)},afterNodes={[boxId]:null}
  for(const e of inner){e.program=outerProgram;e.label=this._geometryEdgeLabel(outerProgram,this._geometryPortOf(e))}
  for(const e of touching){if(e.to===boxId)e.to=entry;if(e.from===boxId)e.from=exit}
  for(const [cid,child] of this.nodes){
   if(child.parentId===boxId){
    beforeNodes[cid]=this._clone(child);child.parentId=box.parentId||null
    // GEOMETRY-03 bundle 6: the box's "답" marks go back to its exit
    if(cid===exit&&Array.isArray(box.outputOf)&&box.outputOf.length)child.outputOf=[...new Set([...(child.outputOf||[]),...box.outputOf])].sort()
    afterNodes[cid]=this._clone(child)
   }
  }
  this.nodes.delete(boxId)
  this.selected.delete(boxId)
  this._recordDelta('상자 풀기: '+box.name,{nodes:beforeNodes,edges:beforeEdges},{nodes:afterNodes,edges:this._clone(this.edges)})
  return {unboxed:boxId,entry,exit}
 }

 /** 바꾸기: move every edge of `program` from the old node to the new node (input names kept). */
 replaceGeometryNode(oldId,newId,{program='main',actor='user'}={}){
  if(this.graphMode!==GRAPH_MODE_GEOMETRY)throw Error('노드 바꾸기는 geometry 모드에서만 됩니다.')
  const oldN=this.nodes.get(oldId),newN=this.nodes.get(newId)
  if(!oldN||!newN)throw Error('바꿀 노드를 찾을 수 없습니다.')
  if(oldId===newId)throw Error('같은 노드로는 바꿀 수 없습니다.')
  this._assertNotLockedForActor(oldN,actor,'바꾸기')
  this._assertNotLockedForActor(newN,actor,'바꾸기')
  const pe=this._geometryPipeEdges(program)
  const moving=pe.filter(e=>e.from===oldId||e.to===oldId)
  if(!moving.length)throw Error(`[${oldN.name}]은(는) 프로그램(${program})에 이어져 있지 않습니다.`)
  if(pe.some(e=>e.from===newId||e.to===newId))throw Error(`[${newN.name}]은(는) 이미 프로그램(${program})에 이어져 있습니다. 먼저 떼어 내세요.`)
  for(const e of moving){
   const f=e.from===oldId?newN:this.nodes.get(e.from),t=e.to===oldId?newN:this.nodes.get(e.to)
   if(f&&t)this._assertGeometryPortTypes(f,t,e.port,program)
  }
  const beforeEdges=this._clone(this.edges)
  for(const e of moving){if(e.from===oldId)e.from=newId;if(e.to===oldId)e.to=newId}
  this._recordDelta(`노드 바꾸기: ${oldN.name} → ${newN.name}`,{nodes:{},edges:beforeEdges},{nodes:{},edges:this._clone(this.edges)})
  this.invalidateSubgraph(oldId)
  this.invalidateSubgraph(newId)
  for(const e of moving)this.invalidateSubgraph(e.to)
  return {replaced:oldId,by:newId,edges:moving.map(e=>e.id)}
 }

 /**
  * BANJUNG-03 2-3: Atomically replace `nodeId` with the verified split nodes & edges in ONE undoable delta.
  * - Preserves upstream/downstream pipe edges (with port/optional/program) and `outputOf` mark.
  * - New split nodes start unconfirmed (no 1node1role or ai_1node1role tags).
  * - Calling `undo()` ONCE restores the original node and original edges completely.
  */
 async applySplitPlan(nodeId,plan,{program='main',actor='user'}={}){
  if(actor!=='user')throw Object.assign(Error('사용자가 직접 요청할 때만 노드를 쪼갤 수 있습니다.'),{status:403,code:'FORBIDDEN_ACTOR'})
  const orig=this.nodes.get(nodeId)
  if(!orig)throw Object.assign(Error('쪼갤 노드를 찾을 수 없습니다: '+nodeId),{status:404})
  this._assertNotLockedForActor(orig,actor,'쪼개기')

  // Auto-split wires split nodes with geometry pipe edges, which legacy mode does not execute.
  if(this.graphMode!==GRAPH_MODE_GEOMETRY){
   throw Object.assign(Error('옛 방식(legacy) 우주에서는 선으로 쪼갠 노드들이 실행되지 않아 자동 쪼개기를 지원하지 않습니다. 새 방식(geometry) 우주에서 사용해 주세요.'),{status:400,code:'LEGACY_MODE_UNSUPPORTED'})
  }
  if(orig.kind==='box'){
   throw Object.assign(Error('상자(box) 노드는 이미 내부 노드들로 나뉘어 있어 자동 쪼개기 대상이 아닙니다. 상자를 먼저 풀어 주세요.'),{status:400,code:'BOX_UNSUPPORTED'})
  }
  const origKind=orig.kind||'program'
  if(origKind!=='part'&&origKind!=='program'){
   throw Object.assign(Error(`평범한 노드(part, program)만 쪼갤 수 있습니다 (현재 종류: ${origKind}).`),{status:400,code:'NOT_AUTO_SPLITTABLE'})
  }
  if(orig.gate===true){
   throw Object.assign(Error('문지기(gate) 노드는 자동으로 쪼갤 수 없습니다.'),{status:400,code:'NOT_AUTO_SPLITTABLE'})
  }
  if(orig.card?.executionMode==='sandbox_foreign_js'||orig.card?.foreignJsSpec){
   throw Object.assign(Error('외래 JS 노드는 자동으로 쪼갤 수 없습니다.'),{status:400,code:'NOT_AUTO_SPLITTABLE'})
  }

  // Defense-in-depth topology validation so direct callers cannot corrupt a real universe
  if(!plan||!Array.isArray(plan.nodes)||plan.nodes.length<2||!Array.isArray(plan.edges)||!plan.edges.length){
   throw Object.assign(Error('유효하지 않은 쪼개기 계획입니다 (최소 2개 노드와 1개 선 필요).'),{status:400,code:'INVALID_SPLIT_PLAN'})
  }
  const pKeys=new Set(),pByKey=new Map()
  for(const n of plan.nodes){
   const k=String(n?.key||'').trim()
   if(!k||pKeys.has(k))throw Object.assign(Error(`쪼갤 노드 키(${k||'(빈값)'})가 비어 있거나 중복되었습니다.`),{status:400,code:'INVALID_SPLIT_PLAN'})
   pKeys.add(k);pByKey.set(k,n)
  }
  const pEntry=String(plan.entry||'').trim(),pExit=String(plan.exit||'').trim()
  if(!pKeys.has(pEntry)||!pKeys.has(pExit)||pEntry===pExit){
   throw Object.assign(Error('쪼갤 계획의 시작(entry)과 끝(exit) 노드가 올바르지 않습니다.'),{status:400,code:'INVALID_SPLIT_PLAN'})
  }
  const pIn=new Map([...pKeys].map(k=>[k,[]])),pOut=new Map([...pKeys].map(k=>[k,[]]))
  for(const e of plan.edges){
   const fr=String(e?.from||'').trim(),to=String(e?.to||'').trim()
   if(!pKeys.has(fr)||!pKeys.has(to)||fr===to)throw Object.assign(Error(`쪼갤 선(${fr} → ${to})이 올바르지 않습니다.`),{status:400,code:'INVALID_SPLIT_PLAN'})
   pOut.get(fr).push(to);pIn.get(to).push(fr)
  }
  if(pIn.get(pEntry).length>0||pOut.get(pExit).length>0){
   throw Object.assign(Error('쪼갤 계획의 시작(entry)에는 들어오는 선이, 끝(exit)에는 나가는 선이 없어야 합니다.'),{status:400,code:'INVALID_SPLIT_PLAN'})
  }
  const pExtraSinks=[...pKeys].filter(k=>k!==pExit&&pOut.get(k).length===0)
  if(pExtraSinks.length>0){
   throw Object.assign(Error(`쪼갤 계획의 끝 노드는 출구 하나뿐이어야 합니다 (여분 끝 노드: ${pExtraSinks.map(k=>pByKey.get(k)?.name||k).join(', ')}).`),{status:400,code:'INVALID_SPLIT_PLAN'})
  }
  const pFromEntry=new Set([pEntry]),pfq=[pEntry]
  while(pfq.length){const c=pfq.shift();for(const nx of pOut.get(c))if(!pFromEntry.has(nx)){pFromEntry.add(nx);pfq.push(nx)}}
  if(!pFromEntry.has(pExit)||[...pKeys].some(k=>!pFromEntry.has(k)&&pByKey.get(k)?.kind!=='data')){
   throw Object.assign(Error('쪼갤 계획에 시작(entry)에서 닿지 않는 노드가 있습니다.'),{status:400,code:'INVALID_SPLIT_PLAN'})
  }
  const pToExit=new Set([pExit]),pbq=[pExit]
  while(pbq.length){const c=pbq.shift();for(const pr of pIn.get(c))if(!pToExit.has(pr)){pToExit.add(pr);pbq.push(pr)}}
  if(pToExit.size!==pKeys.size){
   throw Object.assign(Error('쪼갤 계획에 출구(exit)로 이어지지 않는 노드가 있습니다.'),{status:400,code:'INVALID_SPLIT_PLAN'})
  }

  // Stage async source analysis for every split node BEFORE mutating anything
  const stagedMeta=[]
  for(let i=0;i<plan.nodes.length;i++){
   const spec=plan.nodes[i]
   const meta=await this._analyzeSource(spec.source,{storeVersion:false})
   stagedMeta.push({spec,meta})
  }

  // === Synchronous Atomic Publish (single undo delta!) ===
  if(!this.nodes.has(nodeId))throw Object.assign(Error('쪼개기 대상 노드가 이미 삭제되었습니다.'),{code:'CONFLICT'})
  const beforeEdges=this._clone(this.edges)
  const beforeNodes={[nodeId]:this._clone(orig)}
  const afterNodes={[nodeId]:null}
  const idByKey=new Map()
  const createdNodeIds=[]

  const baseX=Number(orig.x)||0,baseY=Number(orig.y)||0,baseZ=Number(orig.z)||0
  const count=stagedMeta.length
  const planCreatorAi=plan.creatorAi&&typeof plan.creatorAi==='object'?this._clone(plan.creatorAi):null
  for(let i=0;i<count;i++){
   const {spec,meta}=stagedMeta[i]
   const nid=this._newId(spec.kind||'part')
   idByKey.set(spec.key,nid)
   createdNodeIds.push(nid)
   beforeNodes[nid]=null

   const cardSpec={role:spec.role,...(planCreatorAi?{provenance:{creatorAi:planCreatorAi}}:{})}
   const card=this._normalizeCard({name:spec.name,source:spec.source,card:cardSpec},meta,{allowRoleConfirm:false})
   const isEntry=spec.key===plan.entry
   const isExit=spec.key===plan.exit
   const offsetX=Math.round((i-(count-1)/2)*150)
   const nodeObj={
    id:nid,
    name:spec.name,
    kind:spec.kind||'part',
    source:spec.source,
    input:spec.input!==undefined?this._clone(spec.input):(isEntry?this._clone(orig.input):null),
    ports:{inType:card.contract.inType,outType:card.contract.outType},
    card,
    address:meta.address,
    versionNum:1,
    parentId:orig.parentId||null,
    originId:orig.id,
    shareMode:'independent',
    locked:false,
    assignedProvider:null,
    assignedModel:null,
    tags:['split-from'],
    description:`[${orig.name}]에서 검증 후 쪼갠 노드`,
    originKind:'nol',
    x:baseX+offsetX,
    y:baseY,
    z:baseZ,
    analysis:meta,
    lastResult:null,
    lastError:null,
    verified:false,
    ...(isExit&&Array.isArray(orig.outputOf)&&orig.outputOf.length?{outputOf:[...orig.outputOf]}:{}),
    createdAt:Date.now(),
    updatedAt:Date.now(),
   }
   applyRoleCheck(nodeObj)
   this.versionStore[meta.address]=spec.source
   this.nodes.set(nid,nodeObj)
   afterNodes[nid]=this._clone(nodeObj)
  }

  const entryNodeId=idByKey.get(plan.entry)
  const exitNodeId=idByKey.get(plan.exit)

  // Collect ALL programs that reference `orig` so multi-program shared nodes stay wired in every program
  const targetPrograms=new Set()
  for(const e of this.edges){
   if(e.kind==='pipe'&&(e.from===nodeId||e.to===nodeId)){
    targetPrograms.add(e.program||'main')
   }
  }
  if(Array.isArray(orig.outputOf)){
   for(const p of orig.outputOf)if(p)targetPrograms.add(String(p))
  }
  // Update any enclosing box whose entry/exit pointed to `orig`
  const affectedBoxes=[]
  for(const b of this.nodes.values()){
   if(b.kind==='box'&&b.box&&(b.box.entry===nodeId||b.box.exit===nodeId)){
    beforeNodes[b.id]=this._clone(b)
    if(b.box.entry===nodeId)b.box.entry=entryNodeId
    if(b.box.exit===nodeId)b.box.exit=exitNodeId
    if(b.box.program)targetPrograms.add(b.box.program)
    b.versionNum=(b.versionNum||1)+1
    b.updatedAt=Date.now()
    afterNodes[b.id]=this._clone(b)
    affectedBoxes.push(b.id)
   }
  }
  if(targetPrograms.size===0)targetPrograms.add(program||'main')

  // Rewire existing edges touching orig
  const nextEdges=[]
  for(const e of this.edges){
   if(e.kind==='contain'&&(e.from===nodeId||e.to===nodeId))continue
   const copy=this._clone(e)
   if(copy.to===nodeId)copy.to=entryNodeId
   if(copy.from===nodeId)copy.from=exitNodeId
   nextEdges.push(copy)
  }

  // Restore contain edges for split nodes if `orig` had a parent container/box
  if(orig.parentId&&this.nodes.has(orig.parentId)){
   for(const nid of createdNodeIds){
    nextEdges.push({id:this._newId('edge'),from:orig.parentId,to:nid,kind:'contain',refMode:'live',label:'포함'})
   }
  }

  // Add internal split edges for EVERY program that uses `orig`
  const createdEdges=[]
  for(const targetProg of targetPrograms){
   for(const e of plan.edges){
    const fromId=idByKey.get(e.from),toId=idByKey.get(e.to)
    const edgeObj={
     id:this._newId('edge'),
     from:fromId,
     to:toId,
     kind:'pipe',
     program:targetProg,
     ...(e.port?{port:e.port}:{}),
     ...(e.optional===true?{optional:true}:{}),
     label:this._geometryEdgeLabel(targetProg,e.port||null),
    }
    nextEdges.push(edgeObj)
    createdEdges.push(edgeObj)
   }
  }

  this.edges=nextEdges
  this.nodes.delete(nodeId)
  this.selected.delete(nodeId)
  this._rebuildEdgeIndices()
  this._rebuildDependentsIndex()
  this.invalidateSubgraph(nodeId)
  for(const nid of createdNodeIds)this.invalidateSubgraph(nid)
  for(const bid of affectedBoxes)this.invalidateSubgraph(bid)

  this._recordDelta(
   `노드 쪼개기: ${orig.name} → ${plan.nodes.length}개`,
   {nodes:beforeNodes,edges:beforeEdges},
   {nodes:afterNodes,edges:this._clone(this.edges)},
   {recordUndo:true}
  )
  return {createdNodeIds,entryNodeId,exitNodeId,createdEdges,programs:[...targetPrograms]}
 }

 /**
  * Step-by-step pipeline debugger: executes each star-node along live pipe edges
  * and pinpoints the exact star, input, output, elapsedMs, or error!
  */
 async tracePipeline(entryId,input){
  if(this.graphMode===GRAPH_MODE_GEOMETRY){
   try{
    const r=await this.runGeometry(entryId,{input,useCache:false})
    return {ok:true,result:r.result,failedNodeId:null,failedNodeName:null,error:null,steps:r.steps}
   }catch(e){
    return {ok:false,result:null,failedNodeId:e.nodeId||null,failedNodeName:e.nodeName||null,error:e.message,steps:e.steps||[]}
   }
  }
  const chain=[]
  const seen=new Set()
  let curId=entryId
  while(curId&&!seen.has(curId)){
   seen.add(curId)
   if(!this.nodes.has(curId))break
   chain.push(curId)
   const nextEdge=this.edges.find(e=>e.from===curId&&e.kind==='pipe')
   curId=nextEdge?nextEdge.to:null
  }
  const library=this.buildLibraryMap()
  const steps=[]
  let curVal=input
  for(let i=0;i<chain.length;i++){
   const id=chain[i]
   const node=this.nodes.get(id)
   const singleSrc=node.source.split('\n').filter(l=>!/^\s*then\s+/.test(l)).join('\n')
   const t0=performance.now()
   try{
    const out=(await NOL.execute({source:singleSrc,library,input:curVal},localHost(nolVM))).result
    const elapsedMs=Math.round((performance.now()-t0)*1000)/1000
    steps.push({seq:i+1,nodeId:id,nodeName:node.name,address:node.address,input:curVal,output:out,elapsedMs,ok:true,error:null})
    curVal=out
   }catch(e){
    const elapsedMs=Math.round((performance.now()-t0)*1000)/1000
    steps.push({seq:i+1,nodeId:id,nodeName:node.name,address:node.address,input:curVal,output:null,elapsedMs,ok:false,error:e.message})
    return {ok:false,result:null,failedNodeId:id,failedNodeName:node.name,error:e.message,steps}
   }
  }
  return {ok:true,result:curVal,failedNodeId:null,failedNodeName:null,error:null,steps}
 }
}
