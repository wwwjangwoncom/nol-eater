import {createHierarchySearchIndex} from '../docs/demo/lod_100k_canvas.mjs';
import {createHash} from 'node:crypto';
import {performance} from 'node:perf_hooks';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';

const norm = x => String(x ?? '').trim().toLowerCase();
const sha = x => createHash('sha256').update(JSON.stringify(x)).digest('hex');
const fileSha = createHash('sha256').update(readFileSync(new URL('../docs/demo/lod_100k_canvas.mjs', import.meta.url))).digest('hex');
assert.equal(fileSha,'54aa8a30a4e30f4b92cedf846ce29b35e68a00c8932535ca80a6be2b87ba1cb4');
const percentile=(arr,p)=>[...arr].sort((a,b)=>a-b)[Math.ceil(arr.length*p)-1];
const stats=arr=>({n:arr.length,p50_ms:percentile(arr,.5),p95_ms:percentile(arr,.95),raw_ms:arr});
function oracle(rows, query, {limit=12,domainId=null,preferExact=false}={}) {
  const q=norm(query);
  const matching=[];
  let order=0;
  for(const row of rows.values()){
    const a=norm(row.id), b=norm(row.label);
    if((domainId===null || row.domainId===String(domainId)) && (a.includes(q)||b.includes(q))) matching.push({row,order,exact:a===q||b===q});
    order++;
  }
  matching.sort((x,y)=>(x.row.kind==='domain'?0:1)-(y.row.kind==='domain'?0:1)||(preferExact?(Number(y.exact)-Number(x.exact)):0)||x.order-y.order);
  return matching.slice(0,limit).map(x=>x.row);
}
const timed=fn=>{const start=performance.now(), result=fn();return [performance.now()-start,result]};
const sizes=[];
for(const n of [10000,100000]) {
  const rows=new Map();
  for(let i=0;i<20;i++){const id='domain-'+i;rows.set('domain:'+id,{kind:'domain',id,label:'Workshop '+i,domainId:id});}
  for(let i=0;i<n;i++){
    const id='node-'+String(i).padStart(6,'0');
    rows.set('node:'+id,{kind:'node',id,label:'Workflow operation '+i+(i%5000===17?' RareQuartz':''),domainId:'domain-'+(i%20)});
  }
  const index=createHierarchySearchIndex();
  const [build_ms]=timed(()=>{for(const row of rows.values())index.upsert(row)});
  const queryResults=[];
  for(const [name,query,options] of [
    ['selective','rarequartz',{}],['common','workflow',{}],['exact','node-000017',{limit:1,preferExact:true}],['domain-filter-common','workflow',{domainId:'domain-7'}]
  ]) {
    const oracleExpected=oracle(rows,query,options);
    for(let j=0;j<5;j++){assert.deepEqual(index.search(query,options).hits,oracleExpected);oracle(rows,query,options);}
    const linear=[],indexed=[];let observed;
    for(let j=0;j<30;j++){
      let a,b;
      if(j%2===0){a=timed(()=>oracle(rows,query,options));b=timed(()=>index.search(query,options));}
      else{b=timed(()=>index.search(query,options));a=timed(()=>oracle(rows,query,options));}
      assert.deepEqual(b[1].hits,a[1]);assert.deepEqual(b[1].hits,oracleExpected);
      linear.push(a[0]);indexed.push(b[0]);observed=b[1];
    }
    queryResults.push({name,query,options,linear:stats(linear),indexed:stats(indexed),visited:observed.visited,candidates:observed.candidates,returned:observed.hits.length,result_sha256:sha(observed.hits)});
  }
  const update=[],remove=[],insert=[];
  for(let i=0;i<30;i++){
    const id='node-'+String(i+100).padStart(6,'0'), key='node:'+id, original=rows.get(key);
    const replaced={...original,label:'NewMarker-'+i,domainId:'domain-19'};
    const [u,r]=timed(()=>index.upsert(replaced));assert.equal(r,true);update.push(u);
    rows.set(key,replaced);
    assert.deepEqual(index.search(replaced.label,{domainId:'domain-19'}).hits,oracle(rows,replaced.label,{domainId:'domain-19'}));
    const [d,rr]=timed(()=>index.remove('node',id));assert.equal(rr,true);remove.push(d);rows.delete(key);
    assert.deepEqual(index.search(replaced.label).hits,oracle(rows,replaced.label));
    const [a,ar]=timed(()=>index.upsert(original));assert.equal(ar,true);insert.push(a);rows.set(key,original);
    assert.deepEqual(index.search(id,{limit:1,preferExact:true}).hits,oracle(rows,id,{limit:1,preferExact:true}));
  }
  for(const r of queryResults)assert.deepEqual(index.search(r.query,r.options).hits,oracle(rows,r.query,r.options));
  sizes.push({nodes:n,domains:20,build_ms,queryResults,update:stats(update),remove:stats(remove),insert:stats(insert),stats:index.stats(),rss_bytes:process.memoryUsage().rss});
}
console.log(JSON.stringify({status:'PASS',scope:'Synthetic Node.js index-only test, single cloud host, serial alternating timings, five warmups then 30 measured repetitions; linear oracle scans and sorts; index buildup excluded from query latency; wall-clock timing includes lookup and result allocation; not browser FPS or dynamic geometry.',source_commit:'hybrid candidate derived from e989c458dca7e563cc12b8d2a1f0b34c8c12c0bb',source_sha256:fileSha,node:process.version,runtime_llm_calls:0,sizes},null,2));
