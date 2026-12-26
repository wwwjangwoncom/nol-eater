// Diagnostic for a persistent cursor deficit in a linear repeated-star chain.
import assert from 'node:assert/strict'
import {UniverseStore} from '../src/universe/universe.mjs'
const u=new UniverseStore({graphMode:'geometry'})
u.loadFromFile('projects/mammoth_strike_constellation.nolproj')
const [start,,summary]=u.nodes.values()
for(const edge of [...u.edges])if(edge.from===summary.id)await u.disconnectEdge(edge.id)
const run=ticks=>u.runGeometry(start.id,{input:{...start.input,ticks},useRust:false,useCache:false})
const baseline=await run(400)
const checkpoints=steps=>steps.filter(s=>Number.isInteger(s.output?.cursor)&&s.output.cursor>0)
const good=checkpoints(baseline.steps)
assert.equal(good.length,25)
assert.equal(new Set(good.map(s=>s.address)).size,1)
// Uses only cursor checkpoints, never compares sources or consults the injection site.
// Assumption: exactly one step loses progress and no later step catches up.
function locate(steps){
 const got=checkpoints(steps)
 assert.equal(got.length,good.length)
 let lo=0,hi=got.length-1,probes=0
 while(lo<hi){
  const m=(lo+hi)>>1
  probes++
  if(got[m].output.cursor===good[m].output.cursor)lo=m+1
  else hi=m
 }
 return {id:got[lo].nodeId,probes}
}
const results=[]
for(const s of good){
 const n=u.nodes.get(s.nodeId)
 await u.updateNode(n.id,{source:n.source.replace('cursor + 16','cursor + 15')},{actor:'user'})
 try{
  const failure=await run(400).then(()=>null,e=>e)
  assert.match(failure.message,/NOL_INCOMPLETE_TICKS/)
  const found=locate(failure.steps)
  assert.equal(found.id,s.nodeId)
  assert.ok(found.probes<=5)
  results.push({name:s.nodeName,probes:found.probes})
 }finally{u.undo()}
 assert.equal(u.nodes.get(s.nodeId).address,s.address)
}
assert.deepEqual((await run(400)).result,baseline.result)
console.log(JSON.stringify({detected:results.length,max:Math.max(...results.map(x=>x.probes)),undo:true,results}))
