import assert from 'node:assert/strict'
import {UniverseStore} from '../universe/universe.mjs'
import {localHost,nolVM} from '../engine/runtime.mjs'
const u=new UniverseStore({graphMode:'geometry'})
u.loadFromFile('projects/mammoth_strike_constellation.nolproj')
const [start,,sim]=u.nodes.values()
const parts=[...u.nodes.values()].filter(n=>n.source.includes('cursor + 16'))
assert.equal(parts.length,25)
for(const e of [...u.edges])if(e.from===sim.id)await u.disconnectEdge(e.id)
const host=localHost(nolVM)
const run=async ticks=>(await u.runGeometry(start.id,{input:{...start.input,ticks},host,useRust:false,useCache:false})).result
const original=await run(72),long=await run(400)
assert.equal(long.trail.length,68)
assert.equal(long.snapshots.length,12)
for(const part of parts)await u.updateNode(part.id,{source:part.source.replace('cursor + 16','cursor + 12')},{recordUndo:false})
assert.deepEqual(await run(72),original)
await run(300)
for(const n of [301,400])await assert.rejects(run(n),/NOL_INCOMPLETE_TICKS/)
console.log('PASS 25 slots, 72 equivalent, 300 covered, 301 and 400 correctly rejected')
