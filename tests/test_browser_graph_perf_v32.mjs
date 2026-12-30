#!/usr/bin/env node
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
import {executeGraph as candidate} from '../docs/demo/live_runner.mjs';
const baseline=process.argv[2] ? (await import(pathToFileURL(path.resolve(process.argv[2])).href)).executeGraph : null;
const node=(uid,defId,params={})=>({uid,defId,params});
const edge=(from,to,toPort='in')=>({id:from+'-'+to+'-'+toPort,from,to,toPort});
function wide(n){
 const nodes=[],edges=[];
 for(let i=0;i<n/2;i++){
  const k=String(i).padStart(6,'0'),s='a'+k,t='z'+k;
  nodes.push(node(s,'value.number.v1',{value:i}),node(t,'validate.range.v1',{min:0,max:n}));
  edges.push(edge(s,t));
 }
 return {nodes,edges};
}
const stable=r=>JSON.stringify(r,(k,v)=>k==='elapsed_ms'?undefined:v);
function parity(g,extra={}){
 const a=candidate({...g,...extra});
 if(baseline) assert.equal(stable(a),stable(baseline({...g,...extra})));
 return a;
}
const g=wide(1000); const r=parity(g);
assert.equal(r.status,'PASS');assert.equal(r.nodes_executed,1000);
assert.deepEqual(r.trace.map(x=>x.uid),g.nodes.map(x=>x.uid).sort());
let checked=0;
for(let i=0;i<5;i++){
 const offset=i*137;
 const perm={nodes:[...g.nodes.slice(offset),...g.nodes.slice(0,offset)].reverse(),edges:[...g.edges].reverse()};
 assert.equal(parity(perm).result_sha256,r.result_sha256);checked++;
}
const invalid={...g,nodes:g.nodes.map(x=>x.uid==='z000000'?{...x,params:{min:9999,max:1}}:x)};
assert.equal(parity(invalid).status,'FAULT_LOCALIZED');
const cycle={nodes:[node('x','validate.range.v1'),node('y','validate.range.v1')],edges:[edge('x','y'),edge('y','x')]};
assert.equal(parity(cycle).status,'INVALID_GRAPH');
assert.equal(parity(g,{targets:['z000000']}).nodes_executed,2);
const cache=new Map();candidate({...g,cache});
const warm=candidate({...g,cache});assert.equal(warm.nodes_reused,1000);assert.equal(warm.result_sha256,r.result_sha256);
const changed={...g,nodes:g.nodes.map(x=>x.uid==='a000000'?{...x,params:{value:1}}:x)};
const incremental=candidate({...changed,cache});assert.equal(incremental.nodes_executed,2);assert.equal(incremental.nodes_reused,998);assert.equal(incremental.result_sha256,candidate(changed).result_sha256);
for(const malformed of [{nodes:[null,...g.nodes.slice(0,2)],edges:g.edges.slice(0,1)},{nodes:g.nodes.slice(0,2),edges:[null,...g.edges.slice(0,1)]}]){
 assert.equal(candidate(malformed).status,'INVALID_GRAPH');
}
for(const malformed of [{nodes:null},{edges:null},{nodes:[{uid:'x'}]},{nodes:[node('x','value.number.v1',{value:NaN})]}])assert.equal(candidate(malformed).status,'INVALID_GRAPH');
const invalidMany={...g,nodes:g.nodes.map(x=>x.defId==='validate.range.v1'?{...x,params:{oops:1}}:x)};
assert.equal(parity(invalidMany).status,'INVALID_GRAPH');
const rows=[];
const median=xs=>[...xs].sort((a,b)=>a-b)[Math.floor(xs.length/2)];
for(const n of [1000,10000]){
 const graph=wide(n),expect=candidate(graph);
 for(const warmCache of [false,true]){
  const modes=baseline?[['baseline',baseline],['candidate',candidate]]:[['candidate',candidate]];
  const caches=new Map(modes.map(([name,fn])=>{const c=warmCache?new Map():null;if(c)fn({...graph,cache:c});return [name,c]}));
  const timings=new Map(modes.map(([name])=>[name,[]]));
  for(let i=0;i<5;i++){
   for(const [name,fn] of i%2?[...modes].reverse():modes){
    const t=performance.now(),got=fn({...graph,cache:caches.get(name)}),dt=performance.now()-t;
    assert.equal(got.status,'PASS');assert.equal(got.result_sha256,expect.result_sha256);assert.equal(got.topology_sha256,expect.topology_sha256);
    timings.get(name).push(dt);
   }
  }
  for(const [name,times] of timings)rows.push({n,mode:warmCache?'warm':'cold',implementation:name,median_ms:median(times),raw_ms:times,result_sha256:expect.result_sha256,topology_sha256:expect.topology_sha256});
 }
}
console.log(JSON.stringify({status:'PASS',same_boundary:'executeGraph with SHA receipts and outputs',permutations:checked,incremental:{recomputed:incremental.nodes_executed,reused:incremental.nodes_reused},malformed_cases:6,rows},null,2));

