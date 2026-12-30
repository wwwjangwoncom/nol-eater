// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import fs from 'node:fs'
import crypto from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {UniverseStore as Current} from '../src/universe/universe.mjs'
const baseline='c0539dbf803005da9cce8789d57559150e3b99a4'
const temp=fileURLToPath(new URL('../src/universe/.geometry-baseline-'+process.pid+'.mjs',import.meta.url))
const original=execFileSync('git',['show',baseline+':src/universe/universe.mjs'])
fs.writeFileSync(temp,original,{flag:'wx'})
try {
const {UniverseStore:Original}=await import(pathToFileURL(temp))
const sha=o=>crypto.createHash('sha256').update(JSON.stringify(o)).digest('hex')
const fixture=(C,n)=>{const u=new C({graphMode:'geometry'})
 for(let i=0;i<n;i++)u.nodes.set('node'+i,{id:'node'+i,name:'node'+i,kind:'program',source:'return input'})
 u.edges=Array.from({length:n-1},(_,i)=>({id:'edge'+i,kind:'pipe',from:'node0',to:'node'+(i+1)}))
 return u
}
const rows=[]
const quantile=(xs,p)=>[...xs].sort((a,b)=>a-b)[Math.ceil(p*xs.length)-1]
for(const n of [1000,5000,10000]){
 const old=fixture(Original,n),fresh=fixture(Current,n),samples=[[],[]]
 for(const tieBreak of ['asc','desc']){
  const o=old.resolveGeometryGraph('node0',{tieBreak}),f=fresh.resolveGeometryGraph('node0',{tieBreak})
  assert.deepEqual(f.order,o.order);assert.deepEqual(f.sinks,o.sinks);assert.deepEqual(f.edgeIds,o.edgeIds)
 }
 for(let i=0;i<7;i++)for(const k of (i%2===0?[0,1]:[1,0])){
  const u=k===0?old:fresh,ts=performance.now(),g=u.resolveGeometryGraph('node0')
  if(i>=2)samples[k].push(performance.now()-ts)
  assert.equal(g.order.length,n)
 }
 const pct=xs=>({p50_ms:quantile(xs,.5),p95_ms:quantile(xs,.95),raw_ms:xs})
 rows.push({n,edges:n-1,baseline:pct(samples[0]),candidate:pct(samples[1]),order_sha256:sha(fresh.resolveGeometryGraph('node0').order)})
}
console.log(JSON.stringify({scope:'synthetic wide DAG resolver only, not end-to-end',baseline,rounds:5,rows},null,2))
} finally {fs.unlinkSync(temp)}
