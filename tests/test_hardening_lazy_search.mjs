import assert from 'node:assert/strict';
import {executeGraph,NODE_CATALOG} from '../docs/demo/live_runner.mjs';
import {createHierarchySearchIndex} from '../docs/demo/lod_100k_canvas.mjs';
let calls={yes:0,no:0,shared:0};
const catalog=[...NODE_CATALOG,{id:'test.bool',inPorts:[],outType:'boolean',cacheable:false,exec:(_,p)=>p.value},
  ...['yes','no','shared'].map(id=>({id:'test.'+id,inPorts:[],outType:'number',cacheable:false,exec:()=>{calls[id]++;if(id==='no')throw new Error('inactive');return 7;}}))];
const node=(uid,defId,params={})=>({uid,defId,params});
const edges=[{id:'c',from:'c',to:'sel',toPort:'condition'},{id:'t',from:'yes',to:'sel',toPort:'whenTrue'},{id:'f',from:'no',to:'sel',toPort:'whenFalse'}];
const nodes=[node('c','test.bool',{value:true}),node('yes','test.yes'),node('no','test.no'),node('sel','condition.select.v1')];
const r=executeGraph({nodes,edges,catalog});
assert.equal(r.status,'PASS');assert.equal(calls.no,0);assert.equal(calls.yes,1);assert.equal(r.node_status.no,'dormant');assert.equal(r.edge_status.f,'dormant');assert.equal(r.outputs.sel,7);
const x=executeGraph({nodes:nodes.map(n=>n.uid==='c'?{...n,params:{value:false}}:n),edges,catalog});
assert.equal(x.status,'FAULT_LOCALIZED');assert.equal(calls.no,1);assert.equal(calls.yes,1);assert.equal(x.node_status.yes,'dormant');
const y=executeGraph({nodes,edges,catalog,targets:['sel','no']});assert.equal(calls.no,2);assert.equal(y.status,'FAULT_LOCALIZED');assert.equal(y.outputs.sel,7);
const missing=executeGraph({nodes,edges:edges.filter(e=>e.id!=='f'),catalog});assert.equal(missing.status,'INVALID_GRAPH');
const cache=new Map();const z=executeGraph({nodes,edges,catalog,cache});const w=executeGraph({nodes,edges,catalog,cache});assert.equal(z.result_sha256,w.result_sha256);assert.equal(calls.no,2);
// Shared producer is live exactly once even though inactive consumer is dormant.
const sharedNodes=[node('c','test.bool',{value:true}),node('s','test.shared'),node('sel','condition.select.v1')];
const sharedEdges=[{id:'c',from:'c',to:'sel',toPort:'condition'},{id:'t',from:'s',to:'sel',toPort:'whenTrue'},{id:'f',from:'s',to:'sel',toPort:'whenFalse'}];
const sh=executeGraph({nodes:sharedNodes,edges:sharedEdges,catalog});assert.equal(sh.status,'PASS');assert.equal(calls.shared,1);assert.equal(sh.edge_status.f,'dormant');
// Nested conditional is not evaluated on dormant input; faulting control calls neither data arm.
const nestedNodes=[...nodes,node('inner','condition.select.v1'),node('ic','test.bool',{value:false}),node('its','test.yes')];
const nestedEdges=edges.filter(e=>e.id!=='f').concat([{id:'nf',from:'inner',to:'sel',toPort:'whenFalse'},{id:'ic',from:'ic',to:'inner',toPort:'condition'},{id:'it',from:'its',to:'inner',toPort:'whenTrue'},{id:'iff',from:'no',to:'inner',toPort:'whenFalse'}]);
const pre={...calls};const nested=executeGraph({nodes:nestedNodes,edges:nestedEdges,catalog});assert.equal(nested.status,'PASS');assert.equal(calls.no,pre.no);assert.equal(nested.node_status.inner,'dormant');assert.equal(nested.node_status.ic,'dormant');
const badCatalog=[...catalog,{id:'test.badbool',inPorts:[],outType:'boolean',cacheable:false,exec:()=>{throw new Error('condition failed')}}];
const bpre={...calls};const conditionFault=executeGraph({nodes:nodes.map(n=>n.uid==='c'?node('c','test.badbool'):n),edges,catalog:badCatalog});assert.equal(conditionFault.status,'FAULT_LOCALIZED');assert.equal(calls.yes,bpre.yes);assert.equal(calls.no,bpre.no);
// Preserve unrelated eager component ordering, including acyclic ancestor of cycle.
const orderSeen=[];const orderCatalog=[...catalog,{id:'test.effect',inPorts:[],outType:'number',cacheable:false,exec:(_,p)=>{orderSeen.push(p.id);return 1;}},{id:'test.link',inPorts:[{name:'x',type:'number'},{name:'y',type:'number'}],outType:'number',exec:x=>1}];
const effects=[node('a','test.effect',{id:'a'}),node('z','test.effect',{id:'z'}),node('t','merge.add.v1')],effectEdges=[{id:'a',from:'a',to:'t',toPort:'left'},{id:'z',from:'z',to:'t',toPort:'right'}];
executeGraph({nodes:effects,edges:effectEdges,catalog:orderCatalog});const expectedOrder=orderSeen.splice(0);
executeGraph({nodes:[...effects,...nodes],edges:[...effectEdges,...edges.map(e=>({...e,id:'l'+e.id}))],catalog:orderCatalog});assert.deepEqual(orderSeen.splice(0),expectedOrder);
const cycleNodes=[...nodes,node('ancestor','test.effect',{id:'ancestor'}),node('loop1','test.link'),node('loop2','test.link')];
const cycleEdges=[...edges,{id:'ca',from:'ancestor',to:'loop1',toPort:'x'},{id:'cb',from:'loop2',to:'loop1',toPort:'y'},{id:'cc',from:'loop1',to:'loop2',toPort:'x'},{id:'cd',from:'sel',to:'loop2',toPort:'y'}];
const cycle=executeGraph({nodes:cycleNodes,edges:cycleEdges,catalog:orderCatalog});assert.equal(cycle.status,'INVALID_GRAPH');assert.equal(cycle.node_status.ancestor,'ok');assert.equal(orderSeen.includes('ancestor'),true);
// A cache hit must be branch-specific, with no reads of dormant input.
const cacheFlip=new Map();
const flipNodes=[node('c','test.bool',{value:true}),node('yes','value.number.v1',{value:11}),node('no','value.number.v1',{value:22}),node('sel','condition.select.v1')];
const flipA=executeGraph({nodes:flipNodes,edges,catalog,cache:cacheFlip});
const flipB=executeGraph({nodes:flipNodes.map(n=>n.uid==='c'?{...n,params:{value:false}}:n),edges,catalog,cache:cacheFlip});
const flipC=executeGraph({nodes:flipNodes,edges,catalog,cache:cacheFlip});
assert.equal(flipA.outputs.sel,11);assert.equal(flipB.outputs.sel,22);assert.equal(flipC.outputs.sel,11);assert.equal(flipA.result_sha256,flipC.result_sha256);assert.notEqual(flipA.result_sha256,flipB.result_sha256);
assert.equal(flipA.node_status.no,'dormant');assert.equal(flipB.node_status.yes,'dormant');assert.equal(flipC.node_status.no,'dormant');
const idx=createHierarchySearchIndex();const records=[{kind:'domain',id:'D',label:'한글 Domain',domainId:'D'},{kind:'node',id:'node-a',label:'Alpha',domainId:'D'},{kind:'node',id:'node-b',label:'ALPHABET',domainId:'X'}];
for(const e of records)idx.upsert(e);
for(const q of ['a','al','alpha','한','한글','node-','B','missing'])assert.deepEqual(idx.search(q).hits.map(x=>x.id),records.filter(x=>[x.id,x.label].some(s=>s.toLowerCase().includes(q.toLowerCase()))).map(x=>x.id));
assert.deepEqual(idx.search('alpha',{domainId:'D'}).hits.map(x=>x.id),['node-a']);
assert.equal(idx.upsert(records[1]),false);idx.upsert({...records[1],label:'Beta'});assert.deepEqual(idx.search('alpha').hits.map(x=>x.id),['node-b']);idx.remove('node','node-b');assert.equal(idx.search('alpha').hits.length,0);idx.upsert({...records[1],label:'Beta',domainId:'X'});assert.equal(idx.search('beta',{domainId:'D'}).hits.length,0);assert.equal(idx.search('beta',{domainId:'X'}).hits[0].id,'node-a');
for(let i=0;i<10000;i++)idx.upsert({kind:'node',id:'id-'+i,label:'item-'+i,domainId:'X'});
const common=idx.search('item-',{limit:12});assert.equal(common.hits.length,12);assert.deepEqual(common.hits.map(x=>x.id),Array.from({length:12},(_,i)=>'id-'+i));const q=idx.search('item-9999');assert.equal(q.hits[0].id,'id-9999');assert.ok(q.visited<idx.stats().entries);
console.log(JSON.stringify({lazy:'PASS',inactive_calls:0,explicit_target_calls:2,search:'PASS',index_entries:idx.stats().entries,selective_visited:q.visited,common_visited:common.visited,common_returned:common.hits.length,updates:idx.stats().updates}));
