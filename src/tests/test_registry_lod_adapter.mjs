import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import crypto from 'node:crypto';import {spawnSync} from 'node:child_process';import {run,NODE} from '../universe/preview/registry_lod_sync.mjs';
const root=process.cwd(),P='a'.repeat(64),pins={"registry_lod_sync.mjs":"7ce1a0438c84ae814dbce122e3f63cee47f6975301bc720eec50eb31e78f5a09","sha256_preview.mjs":"d08bcc684acd73778409f19a66efe83e210d9aa5fa5781791b08a8613d181678"},calls=[];
const call=(args,input,ok=true)=>{const p=spawnSync(process.execPath,['nol.mjs',...args],{cwd:root,input:input===undefined?undefined:JSON.stringify(input),encoding:'utf8',windowsHide:true});const out=JSON.parse(p.stdout);assert.equal(p.status===0,ok,JSON.stringify(out));calls.push({args,ok,result_sha256:out.result_sha256??null,error:out.error?.code??null});return out};
const node=(id,x)=>({id,x,y:0,z:0,source_sha256:P,pin_scope:'synthetic',group:'test',function_name:id,ports:{input:'text',output:'text'},code_sha256:P,result_sha256:null});
const snapshot={revision:1,nodes:[node('n.a',0),node('n.b',48)],edges:[{id:'e.1',from:'n.a',to:'n.b',kind:'pipe',source_sha256:P}]};
const bounds={minX:-80,maxX:100,minY:-80,maxY:80,minZ:-80,maxZ:80};
const coarse={snapshot,query:{bounds,zoom:.2}},detail={snapshot,query:{bounds,zoom:1.8,selected_ids:['n.a']}};
const list=call(['list','--automation']);assert.equal(list.nodes.filter(x=>x.id===NODE).length,1);
const desc=call(['inspect',NODE]);assert.equal(desc.id,NODE);
const wf={signature:NODE,completed_runs:3,locale:'en'};
assert.equal(call(['preflight','--workflow',JSON.stringify(wf)]).route,'VERIFIED_REUSE');
for(const d of [coarse,detail]){const expected=run(NODE,d),a=call(['run',NODE,'--input','-'],d),b=call(['run','auto','--input','-','--workflow',JSON.stringify(wf)],d);assert.deepEqual(a.result.value,expected);assert.deepEqual(a.result,b.result);assert.equal(a.result_sha256,b.result_sha256);assert.equal(a.extra_llm_calls,0)}
assert.equal(call(['run',NODE,'--input','-'],{snapshot,query:{bounds,zoom:-1}},false).error.code,'SCHEMA');
for(const [name,hash]of Object.entries(pins)){const p=path.join(root,'src','universe','preview',name),raw=fs.readFileSync(p);assert.equal(crypto.createHash('sha256').update(raw).digest('hex'),hash);try{fs.writeFileSync(p,Buffer.concat([raw,Buffer.from('\n//tamper\n')]));assert.equal(call(['inspect',NODE],undefined,false).error.code,'INTEGRITY')}finally{fs.writeFileSync(p,raw)}}
const final=call(['run',NODE,'--input','-'],detail);assert.deepEqual(final.result.value,run(NODE,detail));
const out={status:'PASS',node_id:NODE,calls:calls.length,results:calls,dependency_pins:pins,actual_backend:'javascript',native_python_rust_cpp:'HOLD',runtime_llm_calls:0};console.log(JSON.stringify(out));fs.mkdirSync('docs/benchmarks/lod-adapter',{recursive:true});fs.writeFileSync('docs/benchmarks/lod-adapter/results.json',JSON.stringify(out,null,2)+'\n');
