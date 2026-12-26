import fs from 'node:fs'
import assert from 'node:assert/strict'
import {UniverseStore} from '../universe/universe.mjs'
import {inspectBundle} from '../universe/address_bundle.mjs'
import {verificationSession} from '../universe/impact_worker.mjs'
const make=()=>new UniverseStore({graphMode:'geometry'})
const root=make(),start=await root.createNode({name:'entry',kind:'program',source:'return input'})
const branches=[]
for(let k=1;k<=12;k++){
 const v=make()
 v.loadJSON(structuredClone(root.toJSON()))
 await v.updateNode(start.id,{source:'return input + '+k})
 branches.push(v)
}
assert.equal(new Set(branches.map(u=>u.epoch+':'+u.revision)).size,1)
for(let i=0;i<4;i++)await Promise.all(branches.map(async(u,j)=>{
 const r=await u.runGeometry(start.id,{input:40,useRust:true,useCache:false})
 assert.equal(r.backend,'rust-geometry')
 assert.equal(r.result,41+j)
}))
const packet=JSON.parse(fs.readFileSync('NOL_TASK/showcase.nolbundle'))
const {digest,shared}=await inspectBundle(packet)
const address=shared.find(x=>packet.sources[x.address].includes('series_chart')).address
const change={address,source:packet.sources[address].replace('#38bdf8','#ffc857')}
const session=verificationSession()
const verify=async(opts={})=>{
 const r=await session.request({packet,digest,...opts})
 assert.equal(r.ok,true,r.error)
 return r
}
try{
 const proof=r=>r.rows.map(x=>x.proof)
 const initial=await verify()
 assert.equal(initial.runs,7)
 const fork=await verify({change})
 assert.equal(fork.runs,4)
 assert.equal(fork.rows.filter(x=>x.changed).length,4)
 assert.equal(fork.rows.reduce((n,x)=>n+x.mediaChanges,0),4)
 assert.deepEqual(proof(fork),proof(await verify({change,force:true})))
 const back=await verify()
 assert.equal(back.runs,0)
 assert.deepEqual(proof(initial),proof(back))
 const modified=structuredClone(packet)
 modified.graphs['diet_tracker.nolproj'].nodes[0].input.startKg=83
 const d=(await inspectBundle(modified)).digest
 const one=await verify({packet:modified,digest:d})
 assert.equal(one.runs,1)
 assert.equal(one.rows.find(r=>!r.reused).file,'diet_tracker.nolproj')
 assert.deepEqual(proof(one),proof(await verify({packet:modified,digest:d,force:true})))
 const denied=await session.request({packet,digest,change:{address,source:'return bridge("media.read", input)'}})
 assert.equal(denied.ok,false)
 assert.deepEqual(proof(initial),proof(await verify()))
 const locked=structuredClone(packet)
 locked.graphs['youtube_simulator.nolproj'].nodes.find(n=>n.address===address).locked=true
 const blocked=await session.request({packet:locked,digest:(await inspectBundle(locked)).digest,change})
 assert.equal(blocked.ok,false)
 assert.match(blocked.error,/locked/)
 assert.equal((await verify()).runs,0)
 console.log('PASS 48 native branches, 7/4/0/1, full parity, effect and lock rejection')
}finally{session.close()}
