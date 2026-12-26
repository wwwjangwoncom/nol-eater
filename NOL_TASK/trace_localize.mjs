// Deterministic diagnostic for the linear repeated-star chain.
// Community feedback: Mahmoud Angelović — validate localization by isolated replay.
import assert from 'node:assert/strict'
import {isDeepStrictEqual as equal} from 'node:util'
import {UniverseStore} from '../src/universe/universe.mjs'

const u=new UniverseStore({graphMode:'geometry'})
u.loadFromFile('projects/mammoth_strike_constellation.nolproj')
const [start,,summary]=u.nodes.values()
for(const edge of [...u.edges])if(edge.from===summary.id)await u.disconnectEdge(edge.id)
const options={input:{...start.input,ticks:400},useRust:false,useCache:false,persistState:false}
const run=async store=>{
 try{return {ok:true,...await store.runGeometry(start.id,options)}}
 catch(e){return {ok:false,error:e.message,steps:e.steps??[]}}
}
const checkpoints=steps=>steps.filter(s=>Number.isInteger(s.output?.cursor)&&s.output.cursor>0)
// Stable semantic trace, excluding timing and backend metadata.
const trace=r=>r.steps.map(s=>({nodeId:s.nodeId,input:s.input,output:s.output,ok:s.ok,error:s.error,skipped:s.skipped,skippedPorts:s.skippedPorts}))
const sameRun=(a,b)=>a.ok===b.ok&&a.error===b.error&&equal(a.result,b.result)&&equal(trace(a),trace(b))
const baseline=await run(u)
assert.equal(baseline.ok,true)
const good=checkpoints(baseline.steps)
assert.equal(good.length,25)
assert.equal(new Set(good.map(s=>s.address)).size,1)
assert.equal(sameRun(await run(u),baseline),true,'baseline must be reproducible')
const trusted=new Map(good.map(s=>[s.nodeId,u.nodes.get(s.nodeId).source]))
const inconclusive=(reason,probes=0,replays=0)=>({status:'inconclusive',id:null,reason,probes,replays})

// Candidate selection uses only aligned cursor checkpoints, not fault injection sites.
// Bisection is valid only for a persistent suffix of mismatches.
// Single-slot ablation runs in an isolated snapshot, never edits the observed graph.
async function locate(store,observed){
 const got=checkpoints(observed.steps??[])
 if(got.length!==good.length||got.some((s,i)=>s.nodeId!==good[i].nodeId))
  return inconclusive('checkpoint identity/length mismatch')
 const mismatch=got.map((s,i)=>s.output.cursor!==good[i].output.cursor)
 const first=mismatch.indexOf(true)
 if(first<0)return inconclusive('no cursor divergence')
 if(mismatch.slice(first).some(v=>!v))return inconclusive('non-monotonic or compensating cursor divergence')
 let lo=0,hi=got.length-1,probes=0
 while(lo<hi){
  const m=(lo+hi)>>1;probes++
  if(!mismatch[m])lo=m+1
  else hi=m
 }
 const id=got[lo].nodeId
 const source=trusted.get(id)
 if(source===undefined)return inconclusive('trusted baseline unavailable',probes)
 // Clone all graph state. Replay the observed faulty state to rule out inconsistent traces.
 const snapshot=structuredClone(store.toJSON())
 const replay=new UniverseStore({graphMode:'geometry'})
 replay.loadJSON(structuredClone(snapshot))
 const repeated=await run(replay)
 if(!sameRun(repeated,observed))return inconclusive('faulty execution not reproducible',probes,1)
 // A single candidate must restore ALL stable trace outputs AND final result.
 const isolatedBefore=structuredClone(stateOf(replay))
 try{await replay.updateNode(id,{source},{actor:'user'})}
 catch{return inconclusive('candidate ablation unavailable',probes,1)}
 const isolatedAfter=stateOf(replay)
 const otherNodes=state=>state.nodes.filter(n=>n[0]!==id)
 if(!equal(otherNodes(isolatedBefore),otherNodes(isolatedAfter))||!equal(isolatedBefore.edges,isolatedAfter.edges)||!equal(isolatedBefore.state,isolatedAfter.state))
  return inconclusive('ablation changed another slot or graph state',probes,1)
 const repaired=await run(replay)
 const repairedAgain=await run(replay)
 if(!sameRun(repaired,baseline)||!sameRun(repairedAgain,baseline))
  return inconclusive('single-slot ablation did not restore baseline',probes,3)
 // Evidence restricted to this deterministic graph/input, not proof of universal causality.
 return {status:'verified',id,probes,replays:3}
}

const results=[]
const stateOf=store=>({nodes:[...store.nodes.values()].map(n=>[n.id,n.address,n.source]),edges:store.edges,state:store.state})
const pristine=structuredClone(stateOf(u))
async function scenario(changes,check){
 let edits=0
 try{
  for(const [index,delta] of changes){
   const id=good[index].nodeId, n=u.nodes.get(id)
   const altered=n.source.replace('cursor + 16','cursor + '+(16+delta))
   assert.notEqual(altered,n.source)
   await u.updateNode(id,{source:altered},{actor:'user'});edits++
  }
  const observed=await run(u),faulty=structuredClone(stateOf(u))
  const found=await locate(u,observed)
  assert.deepEqual(stateOf(u),faulty,'ablation must not alter live graph')
  await check(found,observed)
  return found
 }finally{
  for(let i=0;i<edits;i++)assert.equal(u.undo().ok,true)
  assert.deepEqual(stateOf(u),pristine,'undo must restore graph and state')
  assert.equal(sameRun(await run(u),baseline),true,'undo must restore baseline execution')
 }
}
for(let i=0;i<good.length;i++){
 const found=await scenario([[i,-1]],(r,f)=>{
  assert.equal(f.ok,false);assert.match(f.error,/NOL_INCOMPLETE_TICKS/)
  assert.equal(r.status,'verified');assert.equal(r.id,good[i].nodeId);assert.ok(r.probes<=5)
 })
 results.push({name:good[i].nodeName,probes:found.probes,replays:found.replays})
}
const regression=[]
for(const [name,changes] of [
 ['two independent deficits',[[3,-1],[17,-1]]],
 ['deficit then compensation',[[3,-1],[17,1]]],
 ['surplus then compensation',[[3,1],[17,-1]]],
 ['no fault',[]],
]){
 const found=await scenario(changes,r=>{assert.equal(r.status,'inconclusive');assert.equal(r.id,null)})
 regression.push({name,status:found.status,reason:found.reason})
}
const truncated={...baseline,steps:baseline.steps.slice(0,3)}
const wrongLength=await locate(u,truncated);assert.equal(wrongLength.status,'inconclusive');assert.equal(wrongLength.id,null)
regression.push({name:'truncated trace',status:wrongLength.status,reason:wrongLength.reason})
const nonrepro=structuredClone(baseline)
const altered=checkpoints(nonrepro.steps)
for(let i=10;i<altered.length;i++)altered[i].output.cursor--
const inconsistent=await locate(u,nonrepro);assert.equal(inconsistent.status,'inconclusive');assert.equal(inconsistent.id,null)
regression.push({name:'inconsistent replay',status:inconsistent.status,reason:inconsistent.reason})
assert.deepEqual(stateOf(u),pristine)
console.log(JSON.stringify({detected:results.length,max:Math.max(...results.map(x=>x.probes)),undo:true,verifiedSingle:results.length,inconclusive:regression.length,results,regression}))
