import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {sha256Hex} from '../universe/preview/sha256_preview.mjs'
for(const x of ['', 'abc', '한글 🙂', 'x'.repeat(100000)])assert.equal(sha256Hex(x),createHash('sha256').update(x).digest('hex'))
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import {performance} from 'node:perf_hooks'
import {RegistryLodIndex,registrySnapshot,viewDelta,sha,run,NODE} from '../universe/preview/registry_lod_sync.mjs'
const P='a'.repeat(64)
function fixture(n){
 const nodes=Array.from({length:n},(_,i)=>({id:'n.'+i,x:(i%100-50)*48,y:(Math.floor(i/100)%100-50)*48,z:Math.floor(i/10000)*48,
  source_sha256:P,pin_scope:'synthetic',group:'synthetic',function_name:'Function '+i,ports:{input:'text',output:'text'},code_sha256:P,result_sha256:null}))
 const edges=Array.from({length:n-1},(_,i)=>({id:'e.'+i,from:'n.'+i,to:'n.'+(i+1),kind:'pipe',source_sha256:P}))
 return {revision:1,nodes,edges}
}
const all={minX:-2500,maxX:2500,minY:-2500,maxY:2500,minZ:-100,maxZ:1000}
function detailBox(n,offset=0){
 const y=n===1000?-2200:0,z=n===100000?216:0
 return {minX:-128+offset,maxX:128+offset,minY:y-128,maxY:y+128,minZ:z-128,maxZ:z+128}
}
function percentile(a,p){return [...a].sort((a,b)=>a-b)[Math.ceil(a.length*p)-1]}
function measured(fn,count=30){
 const times=[];let r
 for(let i=0;i<count;i++){const t=performance.now();r=fn(i);times.push(performance.now()-t)}
 return {last:r,p50:percentile(times,.5),p95:percentile(times,.95),max:Math.max(...times)}
}
const results=[]
for(const size of [1000,10000,100000]){
 const data=fixture(size),before=process.memoryUsage().heapUsed,start=performance.now(),idx=new RegistryLodIndex(data)
 const build_ms=performance.now()-start,heap_delta=process.memoryUsage().heapUsed-before
 const coarse=measured(()=>idx.query({bounds:all,zoom:.2}))
 assert.equal(coarse.last.items.reduce((s,x)=>s+x.count,0),size)
 assert(coarse.last.items.length<=128&&coarse.last.metrics.nodes_visited===0)
 assert(coarse.last.items.every(x=>x.executable===false&&x.kind==='constellation'))
 const details=measured(i=>idx.query({bounds:detailBox(size,i%2?16:0),zoom:1.8,selected_ids:['n.0']}))
 assert(details.last.items.length>0&&details.last.items.length<=1500&&!details.last.detail_limited)
 assert.equal(details.last.inspector[0].underlying_node_id,'n.0')
 assert(details.last.items.every(x=>x.detail&&x.underlying_node_id===x.id&&x.source_sha256===P))
 const visible=new Set(details.last.items.map(n=>n.id))
 assert(details.last.edges.every(e=>visible.has(e.from)&&visible.has(e.to)))
 const from=idx.query({bounds:detailBox(size),zoom:1.8})
 const to=idx.query({bounds:detailBox(size,16),zoom:1.8})
 const d=measured(()=>viewDelta(from,to))
 assert(d.last.items.upsert.length<=to.items.length&&d.last.items.remove.length<=from.items.length)
 const same=viewDelta(to,to);assert.equal(same.items.upsert.length+same.items.remove.length+same.edges.upsert.length+same.edges.remove.length,0)
 const changed={...data.nodes[0],function_name:'Changed',x:0,y:size===1000?-2200:0,z:size===100000?216:0}
 const d0=idx.query({bounds:detailBox(size),zoom:1.8,selected_ids:['n.0']})
 const t=performance.now();const applied=idx.applyDelta({base_revision:1,revision:2,changed_nodes:[changed],deleted_node_ids:[],changed_edges:[],deleted_edge_ids:[]})
 const edit_ms=performance.now()-t
 const d1=idx.query({bounds:detailBox(size),zoom:1.8,selected_ids:['n.0']})
 assert.equal(d1.inspector[0].detail.function_name,'Changed');assert.equal(applied.nodes_touched,1)
 assert.equal(idx.query({bounds:all,zoom:.2}).items.reduce((s,x)=>s+x.count,0),size)
 const delta=viewDelta(d0,d1);assert(delta.inspector.upsert.length===1)
 assert.equal(delta.items.upsert.filter(x=>x.id==='n.0').length,1)
 const dense=idx.query({bounds:all,zoom:1.8});assert(dense.detail_limited)
 if(size===1000){
  const fresh=new RegistryLodIndex({...data,revision:2,nodes:[changed,...data.nodes.slice(1)]})
  assert.deepEqual(d1,fresh.query({bounds:detailBox(size),zoom:1.8,selected_ids:['n.0']}))
 }
 const beforeBad=idx.query({bounds:all,zoom:.2}).view_sha256
 assert.throws(()=>idx.applyDelta({base_revision:1,revision:2,changed_nodes:[],deleted_node_ids:[],changed_edges:[],deleted_edge_ids:[]}))
 assert.throws(()=>idx.applyDelta({base_revision:2,revision:3,changed_nodes:[],deleted_node_ids:['n.1'],changed_edges:[],deleted_edge_ids:[]}))
 assert.equal(idx.query({bounds:all,zoom:.2}).view_sha256,beforeBad)
 idx.applyDelta({base_revision:2,revision:3,changed_nodes:[],deleted_node_ids:['n.1'],changed_edges:[],deleted_edge_ids:['e.0','e.1']})
 assert.equal(idx.query({bounds:all,zoom:.2}).items.reduce((s,x)=>s+x.count,0),size-1)
 results.push({size,build_ms,heap_delta_bytes:heap_delta,coarse_p50_ms:coarse.p50,coarse_p95_ms:coarse.p95,
  coarse_items:coarse.last.items.length,coarse_nodes_visited:coarse.last.metrics.nodes_visited,
  detail_p50_ms:details.p50,detail_p95_ms:details.p95,detail_items:details.last.items.length,detail_metrics:details.last.metrics,
  delta_p95_ms:d.p95,one_edit_ms:edit_ms,detail_view_sha:details.last.view_sha256,
  all_exact_coverage:true,dense_explicit_fallback:true,incremental:true})
}
const registry=JSON.parse(execFileSync('python',['-I','-B','-X','utf8','nol_start.py','list','--all'],{encoding:'utf8'}))
const r=registrySnapshot(registry)
assert.equal(r.nodes.length,registry.nodes.length);assert.equal(r.edges.length,0)
assert.deepEqual(r,registrySnapshot(registry))
const idx=new RegistryLodIndex(r)
const bound={minX:-100,maxX:100000,minY:-100,maxY:100000,minZ:-100,maxZ:100}
const v=idx.query({bounds:bound,zoom:.2})
assert.equal(v.items.reduce((s,x)=>s+x.count,0),r.nodes.length)
const actual=idx.query({bounds:{minX:0,maxX:1200,minY:0,maxY:800,minZ:-100,maxZ:100},zoom:1.8,selected_ids:[r.nodes[0].id]})
assert.equal(actual.inspector[0].id,r.nodes[0].id)
assert(actual.inspector[0].detail.result_sha256===null)
assert.deepEqual(run(NODE,{snapshot:r,query:{bounds:bound,zoom:.2}}),v)
const plugin=JSON.parse(readFileSync(new URL('../universe/preview/registry_preview_fixture.json',import.meta.url),'utf8')).plugin
const pluginView=new RegistryLodIndex(plugin.snapshot).query({bounds:{minX:0,maxX:800,minY:0,maxY:400,minZ:-80,maxZ:80},zoom:1.8})
assert.equal(pluginView.items.length,2);assert.equal(pluginView.edges.length,1)
assert.equal(pluginView.edges[0].source_sha256,plugin.receipt.manifest_sha256)
assert.equal(pluginView.edges[0].from,plugin.receipt.receipts[0].node_id);assert.equal(pluginView.edges[0].to,plugin.receipt.receipts[1].node_id)
assert.equal(plugin.receipt.receipts[0].output_sha256,plugin.receipt.receipts[1].input_sha256)
console.log(JSON.stringify({status:'PASS',actual_plugin_fixture:{nodes:pluginView.items.length,edges:pluginView.edges.length,source_manifest_sha256:plugin.receipt.manifest_sha256,view_sha256:pluginView.view_sha256},runtime_llm_calls:0,graph_index_only_not_canvas_or_fps:true,results,
 actual_registry:{count:r.nodes.length,source_metadata_sha256:sha(r),coarse_items:v.items.length,coarse_sha:v.view_sha256,
 detail_count:actual.items.length,selected:actual.inspector[0],execution_edges:0}},null,2))
