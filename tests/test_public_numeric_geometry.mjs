// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import crypto from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {UniverseStore} from '../src/universe/universe.mjs'
import {wire, localHost, nolVM} from '../src/engine/runtime.mjs'
import {sharedRustGeometry} from '../src/engine/geo_native.mjs'
const make=()=>new UniverseStore({graphMode:'geometry'})
const sha=v=>crypto.createHash('sha256').update(JSON.stringify(v)).digest('hex')
const graph=make()
const a=await graph.createNode({name:'input',kind:'program',source:'return input + 1'})
const b=await graph.createNode({name:'multiply',kind:'program',source:'return input * 3'})
await graph.connectNodes(a.id,b.id,'pipe')
let vector=[]
try{
 for(let i=0;i<100;i++){
  const input=(i-50)/8
  const n=await graph.runGeometry(a.id,{input,useRust:true,useCache:false})
  const j=await graph.runGeometry(a.id,{input,useRust:false,useCache:false})
  assert.equal(n.backend,'rust-geometry');assert.equal(n.result,j.result);assert.deepEqual(n.outputs,j.outputs)
  vector.push([input,n.result,sha(Object.values(n.outputs))])
 }
 const custom=localHost(nolVM);custom.scalar=(_op,x,y)=>x+y+100
 const n=await graph.runGeometry(a.id,{input:2,useRust:true,useCache:true,host:custom})
 const j=await graph.runGeometry(a.id,{input:2,useRust:false,useCache:false,host:custom})
 assert.equal(n.backend,'geometry');assert.equal(n.result,j.result)
 assert.equal((await graph.runGeometry(a.id,{input:2,useRust:true})).result,9)
 const object=make()
 const s=await object.createNode({name:'echo',kind:'program',source:'return input'})
 assert.equal((await object.runGeometry(s.id,{input:{v:1},useRust:true,useCache:false})).backend,'geometry')
 const t=await object.createNode({name:'to text',kind:'program',source:'return text(input)'})
 const r=await object.runGeometry(t.id,{input:1,useRust:true,useCache:false})
 assert.equal(r.backend,'geometry');assert.equal(r.result,'1')
 const z=await object.createNode({name:'division',kind:'program',source:'return input / 0'})
 await assert.rejects(object.runGeometry(z.id,{input:1,useRust:true,useCache:false}))
 const p=make(),x=await p.createNode({name:'source',kind:'program',source:'return input'}),
  y=await p.createNode({name:'sink',kind:'program',source:'return input'})
 await p.connectNodes(x.id,y.id,'pipe')
 assert.equal((await p.runGeometry(x.id,{input:5,useRust:true,useCache:false})).result,5)
 const edge=p.edges.find(e=>e.from===x.id&&e.to===y.id&&e.kind==='pipe')
 edge.port='named'
 const named=await p.runGeometry(x.id,{input:5,useRust:true,useCache:false})
 assert.equal(named.backend,'geometry');assert.deepEqual(named.result,{named:5})
 p.nodes.get(x.id).source='return input + 1'
 await assert.rejects(p.runGeometry(x.id,{input:5,useRust:true,useCache:false}),e=>e.code==='CONFLICT')
} finally {sharedRustGeometry.dispose()}
const bin=fileURLToPath(new URL('../src/engine/'+(process.platform==='win32'?'nol-geo-native.exe':'nol-geo-native'),import.meta.url))
const frame=bytes=>{const b=Buffer.alloc(4);b.writeUInt32LE(bytes.length);return Buffer.concat([b,Buffer.from(bytes)])}
const op=(kind,arg=null)=>[kind,arg,null,1]
const example=add=>({pure:true,order:['n'],answerIds:['n'],nodes:{n:{name:'n',gate:false,storedInput:null,inputSpec:{mode:'start'},rootId:'m',mods:{m:{main:[op('LOAD','input'),op('CONST',add),op('BIN','+'),op('RETURN')],fn:{},use:{},then:[]}}}}})
const register=(id,g)=>frame(wire({op:'register',graphId:id,graph:g}))
const run=(id,input)=>frame(wire({op:'run_cached',graphId:id,input,state:{},useCache:false,includeTrace:false}))
const duplicate=Buffer.concat([Buffer.from([6,2,0,0,0]),wire('x'),wire(1),wire('x'),wire(2)])
const malformed=example(1);malformed.nodes.n.mods.m.main.pop()
const extra=example(1);extra.nodes.n.unknown=true
const frames=[register('a',example(1)),register('a',example(1)),run('a',8),
 register('a',example(2)),run('a',8),register('b',malformed),register('c',extra),
 frame(Uint8Array.from([4,1,0,0,0,255])),frame(duplicate),frame(Uint8Array.from([0,0])),
 frame(Uint8Array.from([5,255,255,255,127])),run('a','bad'),run('a',8)]
const p=spawnSync(bin,[],{input:Buffer.concat(frames),timeout:10000,maxBuffer:1024*1024,windowsHide:true})
assert.equal(p.status,0,String(p.stderr));let at=0,rows=[]
while(at<p.stdout.length){const n=p.stdout.readUInt32LE(at);at+=4;rows.push(JSON.parse(p.stdout.subarray(at,at+n)));at+=n}
assert.equal(rows.length,frames.length)
assert.equal(rows[0].ok,true);assert.equal(rows[1].ok,true);assert.equal(rows[2].result,9)
for(const i of [3,5,6,7,8,9,10,11])assert.match(rows[i].error,/^unsupported:/)
assert.equal(rows[4].result,9);assert.equal(rows[12].result,9)
console.log(JSON.stringify({status:'PASS',native_parity:100,vector_sha256:sha(vector),host_isolation:true,explicit_fallback:true,stale_edge_repaired:true,stale_source_rejected:true,malformed_frames_rejected:8,registered_graph_preserved:true}))
