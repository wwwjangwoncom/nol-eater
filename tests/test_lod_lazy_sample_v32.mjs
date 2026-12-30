import assert from 'node:assert/strict';
import {samplePoint,lcgAdvance} from '../docs/demo/lod_100k_canvas.mjs';
const N=100000,seed=0x1a36c98;
const px=new Float32Array(N),py=new Float32Array(N);
px.fill(NaN);
const clusters=[{cx:-813.123,cy:428.21,radius:114},{cx:750.55,cy:-515.1234,radius:82}];
let s=seed;
const rand=()=>((s=(Math.imul(s,1664525)+1013904223)>>>0)/4294967296);
const xs=new Float32Array(N),ys=new Float32Array(N);
for(let i=0;i<N;i++){const c=clusters[i<32123?0:1],ang=rand()*Math.PI*2,rad=Math.pow(rand(),0.62)*c.radius;xs[i]=c.cx+Math.cos(ang)*rad;ys[i]=c.cy+Math.sin(ang)*rad*0.82;}
assert.equal(lcgAdvance(seed,N*2),s);
for(let i=N-1;i>=0;i--){const c=clusters[i<32123?0:1];assert.equal(samplePoint(i,c,px,py),true);assert.equal(px[i],xs[i]);assert.equal(py[i],ys[i]);assert.equal(samplePoint(i,c,px,py),false);}
console.log(JSON.stringify({status:'PASS',coordinates_checked:N*2,exact_float32:true,order:'reverse vs original sequential',repeat_cache_reuse:N}));
