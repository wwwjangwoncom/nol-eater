// Reversible A/B trials in the same isolated worker used by the IDE.
import fs from 'node:fs'
import assert from 'node:assert/strict'
import {verificationSession} from '../src/universe/impact_worker.mjs'
import {inspectBundle} from '../src/universe/address_bundle.mjs'
const packet=JSON.parse(fs.readFileSync('NOL_TASK/showcase.nolbundle'))
const {digest,shared}=await inspectBundle(packet)
const address=shared.find(x=>packet.sources[x.address].includes('/series_chart.png')).address
const original=packet.sources[address]
const pair=[verificationSession(),verificationSession()]
const times={all:[],targeted:[],restore:[]}
async function check(w,change=null,force=false){
 const t=performance.now()
 const r=await w.request({packet,digest,change,force})
 assert.equal(r.ok,true,r.error)
 return {ms:performance.now()-t,runs:r.runs,proof:r.rows.map(x=>x.proof)}
}
try{
 const base=await Promise.all(pair.map(w=>check(w)))
 assert.deepEqual(base[0].proof,base[1].proof)
 for(let i=0;i<12;i++){
  const change={address,source:original.replace('#38bdf8','#'+(0x123450+i).toString(16))}
  const a=pair[Math.floor(i/2)%2],b=pair[1-Math.floor(i/2)%2]
  let delta,all
  for(const force of (i%2?[true,false]:[false,true])){
   if(force)all=await check(b,change,true)
   else delta=await check(a,change)
  }
  assert.equal(delta.runs,4)
  assert.equal(all.runs,7)
  assert.deepEqual(delta.proof,all.proof)
  assert.equal(delta.proof.filter((x,j)=>x!==base[0].proof[j]).length,4)
  const back=await check(a)
  assert.equal(back.runs,0)
  assert.deepEqual(back.proof,base[0].proof)
  assert.deepEqual((await check(b)).proof,back.proof)
  times.all.push(all.ms);times.targeted.push(delta.ms);times.restore.push(back.ms)
 }
 const median=xs=>{const s=xs.toSorted((a,b)=>a-b);return (s[5]+s[6])/2}
 const medians=Object.fromEntries(Object.entries(times).map(([k,v])=>[k,median(v)]))
 console.log(JSON.stringify({digest,cold:base.map(x=>x.ms),times,medians,speedup:medians.all/medians.targeted}))
}finally{pair.forEach(w=>w.close())}
