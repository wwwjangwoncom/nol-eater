// Isolated read-only registry/graph LOD preview. Does NOT execute graph nodes.
// Compatible conceptual grid size (160) and visibility policy with Universe SpatialGrid.
import {sha256Hex} from './sha256_preview.mjs'
export const NODE='universe.registry_lod_sync.v1'
const CELL=160, MAX_LEVEL=18, MAX_NODES=100000, MAX_EDGES=200000, MAX_TILES=128,
 MAX_LEAF_CELLS=4096, MAX_LEAVES=1500, MAX_EDGE_VISITS=12000, MAX_SELECTED=16
const idRE=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/, hexRE=/^[0-9a-f]{64}$/
const isObject=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)
function req(v,msg='Invalid LOD input'){if(!v)throw Error(msg)}
function exact(x,keys){req(isObject(x)&&Object.keys(x).sort().join('|')===keys.split(' ').sort().join('|'))}
function id(x){req(typeof x==='string'&&idRE.test(x)&&!x.startsWith('lod.tile.'));return x}
function pin(x){req(typeof x==='string'&&hexRE.test(x));return x}
function int(x,lo=-1e7,hi=1e7){req(Number.isSafeInteger(x)&&x>=lo&&x<=hi);return x}
function txt(x,n=128){req(typeof x==='string'&&x.length<=n&&!/[\u0000-\u001f]/.test(x));return x}
function array(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function canonical(x){
 if(Array.isArray(x))return '['+x.map(canonical).join(',')+']'
 if(isObject(x))return '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+canonical(x[k])).join(',')+'}'
 return JSON.stringify(x)
}
export const sha=x=>sha256Hex(canonical(x))
const cellKey=(x,y,z)=>x+','+y+','+z
const cellCoords=(n,l)=>[Math.floor(n.x/(CELL*2**l)),Math.floor(n.y/(CELL*2**l)),Math.floor(n.z/(CELL*2**l))]
const tileId=(l,key)=>'lod.tile.'+l+'.'+key.replaceAll(',','.')
function node(n){
 exact(n,'id x y z source_sha256 pin_scope group function_name ports code_sha256 result_sha256')
 const ports=n.ports
 req(isObject(ports)&&Object.keys(ports).every(k=>k==='input'||k==='output'))
 const v={id:id(n.id),x:int(n.x),y:int(n.y),z:int(n.z),source_sha256:pin(n.source_sha256),
  pin_scope:txt(n.pin_scope,50),group:txt(n.group,64),function_name:txt(n.function_name,128),
  ports:Object.fromEntries(Object.entries(ports).sort().map(([k,v])=>[k,txt(v,128)])),
  code_sha256:n.code_sha256===null?null:pin(n.code_sha256),result_sha256:n.result_sha256===null?null:pin(n.result_sha256)}
 return v
}
function edge(e){
 exact(e,'id from to kind source_sha256')
 const v={id:id(e.id),from:id(e.from),to:id(e.to),kind:txt(e.kind,32),source_sha256:pin(e.source_sha256)}
 req(v.from!==v.to);return v
}
const sorted=(it)=>[...it].sort()
function bounds(b){
 exact(b,'minX maxX minY maxY minZ maxZ')
 const o={};for(const [k,v] of Object.entries(b))o[k]=int(v)
 req(o.minX<=o.maxX&&o.minY<=o.maxY&&o.minZ<=o.maxZ);return o
}
function box(b,l){
 const s=CELL*2**l
 const a=[Math.floor(b.minX/s),Math.floor(b.minY/s),Math.floor(b.minZ/s)]
 const z=[Math.floor(b.maxX/s),Math.floor(b.maxY/s),Math.floor(b.maxZ/s)]
 return {a,z,count:(z[0]-a[0]+1)*(z[1]-a[1]+1)*(z[2]-a[2]+1)}
}
function* cells(b,l){const {a,z}=box(b,l);for(let x=a[0];x<=z[0];x++)for(let y=a[1];y<=z[1];y++)for(let k=a[2];k<=z[2];k++)yield cellKey(x,y,k)}
function inside(n,b){return n.x>=b.minX&&n.x<=b.maxX&&n.y>=b.minY&&n.y<=b.maxY&&n.z>=b.minZ&&n.z<=b.maxZ}
function uniq(a){req(a.length===new Set(a).size,'Duplicate stable ID');return a}
function detail(n,show){return {id:n.id,kind:'leaf',executable:false,underlying_node_id:n.id,x:n.x,y:n.y,z:n.z,
 label:n.function_name,group:n.group,source_sha256:n.source_sha256,pin_scope:n.pin_scope,
 ...(show?{detail:{function_name:n.function_name,ports:n.ports,code_sha256:n.code_sha256,result_sha256:n.result_sha256}}:{})}}
export class RegistryLodIndex{
 constructor(snapshot){
  exact(snapshot,'revision nodes edges');this.revision=int(snapshot.revision,0,Number.MAX_SAFE_INTEGER)
  this.nodes=new Map();this.edges=new Map();this.adj=new Map();this.leafCells=new Map()
  this.levels=Array.from({length:MAX_LEVEL+1},()=>new Map())
  const ns=array(snapshot.nodes,MAX_NODES).map(node),es=array(snapshot.edges,MAX_EDGES).map(edge)
  uniq(ns.map(n=>n.id));uniq(es.map(e=>e.id))
  const ids=new Set(ns.map(n=>n.id));req(es.every(e=>ids.has(e.from)&&ids.has(e.to)),'Dangling edge')
  for(const n of ns)this._putNode(n)
  for(const e of es)this._putEdge(e)
 }
 _inc(n,amount){
  for(let l=0;l<=MAX_LEVEL;l++){
   const k=cellKey(...cellCoords(n,l)),m=this.levels[l],next=(m.get(k)||0)+amount
   req(next>=0,'Invalid tile count')
   if(next)m.set(k,next);else m.delete(k)
  }
  const key=cellKey(...cellCoords(n,0))
  if(amount>0){if(!this.leafCells.has(key))this.leafCells.set(key,new Set());this.leafCells.get(key).add(n.id)}
  else{const s=this.leafCells.get(key);s.delete(n.id);if(!s.size)this.leafCells.delete(key)}
 }
 _putNode(n){const old=this.nodes.get(n.id);if(old)this._inc(old,-1);this.nodes.set(n.id,n);this._inc(n,1)}
 _removeNode(k){const n=this.nodes.get(k);this._inc(n,-1);this.nodes.delete(k);this.adj.delete(k)}
 _putEdge(e){if(this.edges.has(e.id))this._removeEdge(e.id);this.edges.set(e.id,e);for(const k of [e.from,e.to]){if(!this.adj.has(k))this.adj.set(k,new Set());this.adj.get(k).add(e.id)}}
 _removeEdge(k){const e=this.edges.get(k);for(const n of [e.from,e.to]){const a=this.adj.get(n);a.delete(k);if(!a.size)this.adj.delete(n)}this.edges.delete(k)}
 applyDelta(d){
  exact(d,'base_revision revision changed_nodes deleted_node_ids changed_edges deleted_edge_ids')
  req(d.base_revision===this.revision&&int(d.revision,1,Number.MAX_SAFE_INTEGER)===this.revision+1,'Stale revision; resync required')
  const ns=array(d.changed_nodes,1000).map(node),ds=uniq(array(d.deleted_node_ids,1000).map(id)),
   es=array(d.changed_edges,2000).map(edge),de=uniq(array(d.deleted_edge_ids,2000).map(id))
  uniq(ns.map(n=>n.id));uniq(es.map(e=>e.id))
  const deleted=new Set(ds),changed=new Set(ns.map(n=>n.id)),removedEdges=new Set(de),changedEdges=new Map(es.map(e=>[e.id,e]))
  req(ds.every(k=>this.nodes.has(k)&&!changed.has(k))&&de.every(k=>this.edges.has(k)&&!changedEdges.has(k)))
  const endpoint=k=>!deleted.has(k)&&(changed.has(k)||this.nodes.has(k))
  req(es.every(e=>endpoint(e.from)&&endpoint(e.to)),'Dangling changed edge')
  for(const k of ds)for(const e of this.adj.get(k)||[]){
   const replacement=changedEdges.get(e)
   req(removedEdges.has(e)||(replacement&&replacement.from!==k&&replacement.to!==k),'Incident edge not removed')
  }
  req(this.nodes.size-ds.length+ns.filter(n=>!this.nodes.has(n.id)).length<=MAX_NODES)
  req(this.edges.size-de.length+es.filter(e=>!this.edges.has(e.id)).length<=MAX_EDGES)
  // All validation precedes mutation; no caller hooks, external IO, or arbitrary code.
  for(const k of de)this._removeEdge(k)
  for(const e of es)if(this.edges.has(e.id))this._removeEdge(e.id)
  for(const k of ds)this._removeNode(k)
  for(const n of ns)this._putNode(n)
  for(const e of es)this._putEdge(e)
  this.revision=d.revision
  return {revision:this.revision,nodes_touched:ns.length+ds.length,edges_touched:es.length+de.length,full_rebuild:false}
 }
 query({bounds:b,zoom,selected_ids=[]}){
  b=bounds(b);req(typeof zoom==='number'&&Number.isFinite(zoom)&&zoom>=0.1&&zoom<=20)
  const selected=uniq(array(selected_ids,MAX_SELECTED).map(id)),items=[],edges=[]
  let cellsVisited=0,nodesVisited=0,edgesVisited=0,level=0,mode=zoom<.65?'constellations':zoom<1.55?'functions':'details',limited=false
  const leafBox=box(b,0)
  // Count-only prepass bounded by viewport cells; never enumerate dense leaves.
  if(mode!=='constellations'&&leafBox.count<=MAX_LEAF_CELLS){
   let possible=0
   for(const k of cells(b,0)){cellsVisited++;possible+=this.levels[0].get(k)||0}
   if(possible>MAX_LEAVES){mode='constellations';limited=true}
  }else if(mode!=='constellations'){mode='constellations';limited=true}
  if(mode==='constellations'){
   // Every intersected tile is returned, not an arbitrary sample. Count covers
   // entire intersected tile: boundary portions outside the exact viewport may count.
   level=1
   while(level<MAX_LEVEL&&box(b,level).count>MAX_TILES)level++
   req(box(b,level).count<=MAX_TILES,'Viewport exceeds bounded tile policy')
   const size=CELL*2**level
   for(const k of cells(b,level)){
    cellsVisited++;const count=this.levels[level].get(k)||0;if(!count)continue
    const [x,y,z]=k.split(',').map(Number)
    items.push({id:tileId(level,k),kind:'constellation',executable:false,count,level,
                x:Math.round((x+.5)*size),y:Math.round((y+.5)*size),z:Math.round((z+.5)*size),
                label:'Cluster ('+count+')',coverage:'whole_intersected_tile'})
   }
  }else{
   for(const k of cells(b,0)){
    cellsVisited++
    for(const nid of this.leafCells.get(k)||[]){nodesVisited++;const n=this.nodes.get(nid);if(inside(n,b))items.push(detail(n,mode==='details'||selected.includes(nid)))}
   }
  }
  // Selected leaf is fetched directly even when outside viewport. In aggregate
  // mode it is a separate inspector (not a duplicate counted leaf).
  const inspector=selected.filter(k=>this.nodes.has(k)).map(k=>detail(this.nodes.get(k),true))
  const visible=new Set(items.filter(x=>x.kind==='leaf').map(x=>x.id)),seen=new Set()
  let edgesTruncated=false
  outer:for(const k of sorted(visible))for(const eid of this.adj.get(k)||[]){
   if(edgesVisited>=MAX_EDGE_VISITS){edgesTruncated=true;break outer}
   edgesVisited++;if(seen.has(eid))continue;seen.add(eid)
   const e=this.edges.get(eid);if(visible.has(e.from)&&visible.has(e.to))edges.push(e)
  }
  items.sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);edges.sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0)
  const v={node:NODE,revision:this.revision,mode,tile_level:mode==='constellations'?level:null,
   total_nodes:this.nodes.size,total_edges:this.edges.size,items,edges,inspector,detail_limited:limited,
   edges_truncated:edgesTruncated,coverage:mode==='constellations'?'whole intersected tiles; selected inspector not counted twice':'exact bounded leaf viewport',
   metrics:{cells_visited:cellsVisited,nodes_visited:nodesVisited,edges_visited:edgesVisited,full_rebuild:false},extra_llm_calls:0}
  v.view_sha256=sha(v);return v
 }
}
// Local retained-view comparison, O(previous+next visible items), not full graph.
export function viewDelta(previous,next){
 req(previous?.node===NODE&&next?.node===NODE&&Number.isSafeInteger(previous.revision)&&next.revision>=previous.revision)
 function changes(a,b){
  const old=new Map(a.map(x=>[x.id,sha(x)])),newer=new Map(b.map(x=>[x.id,x]))
  return {upsert:b.filter(x=>old.get(x.id)!==sha(x)),remove:sorted([...old.keys()].filter(k=>!newer.has(k)))}
 }
 const d={base_revision:previous.revision,revision:next.revision,base_view_sha256:previous.view_sha256,view_sha256:next.view_sha256,
  items:changes(previous.items,next.items),edges:changes(previous.edges,next.edges),inspector:changes(previous.inspector,next.inspector)}
 d.delta_sha256=sha(d);return d
}
// Actual registry projection: map stable IDs and verified source metadata only.
// No source code, result values, private settings, or invented dependency edges.
export function registrySnapshot(registry){
 req(isObject(registry)&&Array.isArray(registry.nodes)&&registry.nodes.length<=1000)
 const rows=[...registry.nodes].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0)
 const groups=sorted(new Set(rows.map(r=>id(r.id).split('.')[0]))),seen=new Map()
 const nodes=rows.map(r=>{
  const k=id(r.id),g=k.split('.')[0],idx=seen.get(g)||0;seen.set(g,idx+1)
  const groupIndex=groups.indexOf(g)
  const ports={}
  for(const p of ['input','output'])if(typeof r.ports?.[p]==='string')ports[p]=txt(r.ports[p],128)
  const own=typeof r.source_sha256==='string'
  const source=own?pin(r.source_sha256):r.backend==='python-qa'?pin(registry.qa_source_sha256):null
  req(source!==null,'Registry entry missing source provenance')
  return {id:k,x:groupIndex*640+160+(idx%4)*36,y:160+Math.floor(idx/4)*36,z:0,source_sha256:source,
   pin_scope:own?'registry_entry_source':'qa_package_source',group:g,function_name:k,ports,
   code_sha256:null,result_sha256:null}
 })
 return {revision:1,nodes,edges:[]}
}
export function run(nodeId,input){
 req(nodeId===NODE);exact(input,'snapshot query')
 return new RegistryLodIndex(input.snapshot).query(input.query)
}
