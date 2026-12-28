'use strict';
const RELEASE='f6f78f8eb5c1b435c8564ecf09f51f6df7e92807';
const REGISTRY_PIN='112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87';
const allowed=new Set(['demo.double.v1','demo.add_one.v1']);
const $=id=>document.getElementById(id);
const put=(id,v)=>{$(id).textContent=String(v)};
const digest=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),b=>b.toString(16).padStart(2,'0')).join('');
const encode=text=>new TextEncoder().encode(text);
const status=(text,state)=>{put('status',text);$('status').dataset.state=state};
let nodes=new Map(), revision=0;
function clearReceipt() {
  for(const name of ['result','steps','llm','backend','node','hash'])put(name,'—');
  put('receipt','Run a node to produce a receipt.');
}
function updateSelection(){
  revision++;clearReceipt();const node=nodes.get($('operation').value);
  if(!node){status('Unknown node.','error');return}
  put('flow-node',node.name);put('source',node.source);status('Ready to execute locally.','ready');
}
async function run(){
  const startedRevision=revision;
  $('run').disabled=true;clearReceipt();status('Executing pinned bytecode…','running');
  try {
    const node=nodes.get($('operation').value), value=$('value').valueAsNumber;
    if(!node||!$('value').checkValidity()||!Number.isSafeInteger(value)||Math.abs(value)>1000000)throw Error('Enter an integer in the permitted range.');
    const start=performance.now();
    const input=await NOL.execute({source:node.inputSource,input:{version:node.version,value},grant:[],state:{}},{});
    const out=await NOL.execute({source:node.source,input:input.result,grant:[],state:{}},{});
    if(typeof out.result!=='number'||!Number.isFinite(out.result))throw Error('Unexpected result type.');
    const hash=await digest(encode(JSON.stringify(out.result)));
    if(startedRevision!==revision)return;
    const receipt={release_commit:RELEASE,node_id:node.id,input:{version:node.version,value},
      result:{type:'number',value:out.result},result_sha256:hash,registry_sha256:REGISTRY_PIN,
      input_address:input.id,node_address:out.id,vm_steps:input.steps+out.steps,
      backend:'browser-nol-js-interpreter',runtime_llm_calls:0,network_compute_calls:0,
      duration_ms:Math.round((performance.now()-start)*1000)/1000};
    put('result',out.result);put('steps',receipt.vm_steps);put('llm',receipt.runtime_llm_calls);
    put('backend',receipt.backend);put('node',receipt.node_id);put('hash',hash);
    put('receipt',JSON.stringify(receipt,null,2));status('Executed and hashed locally.','success');
  } catch(e) {if(startedRevision===revision)status(e.message||'Execution failed.','error')} finally {$('run').disabled=false}
}
(async()=>{
  try {
    if(typeof NOL==='undefined'||!globalThis.crypto?.subtle)throw Error('Verified engine or secure-context Web Crypto unavailable.');
    const response=await fetch('registry.json',{cache:'no-store'});if(!response.ok)throw Error('Registry unavailable.');
    const bytes=await response.arrayBuffer();
    if(await digest(bytes)!==REGISTRY_PIN)throw Error('Registry integrity check failed.');
    const registry=JSON.parse(new TextDecoder().decode(bytes));
    if(registry.format!=='nol-cli-registry/1')throw Error('Unexpected registry format.');
    for(const node of registry.nodes){
      if(!allowed.has(node.id)||nodes.has(node.id)||Object.values(node.capabilities).some(Boolean))throw Error('Unexpected registry node.');
      for(const source of [node.inputSource,node.source]) {
        const info=await NOL.execute({source,mode:'inspect'});
        if(info.caps.length||info.edges.length)throw Error('Unexpected node capabilities/dependencies.');
      }
      nodes.set(node.id,node);
    }
    if(nodes.size!==allowed.size)throw Error('Missing pinned nodes.');
    put('integrity','Registry SHA-256 matched · nol.js SRI');
    $('operation').disabled=false;$('run').disabled=false;
    $('operation').addEventListener('change',updateSelection);
    $('value').addEventListener('input',()=>{revision++;clearReceipt();status('Ready to execute locally.','ready')});
    $('run').addEventListener('click',run);
    updateSelection();
  }catch(e){status(e.message||'Integrity check failed.','error');put('integrity','FAILED · no execution')}
})();
