import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..')
const cli=(which,args)=>{
 const command=which==='js'?process.execPath:process.platform==='win32'?'python':'python3'
 const r=spawnSync(command,[path.join(root,which==='js'?'nol.mjs':'nol.py'),...args],{encoding:'utf8',cwd:root,timeout:30000})
 return [r.status,JSON.parse(r.stdout)]
}
const js=(args)=>cli('js',args),py=(args)=>cli('py',args)
const meta=(signature,completed_runs=3,locale='en')=>({signature,completed_runs,locale})
const input={version:'1.0.0',value:7}
const preflight=(m)=>['preflight','--workflow',JSON.stringify(m)]
const run=(id,v,m)=>['run',id,'--input',JSON.stringify(v),...(m===undefined?[]:['--workflow',JSON.stringify(m)])]
let checks=0
for(const [m,route,prompt] of [
 [meta('demo.double.v1',999),'VERIFIED_REUSE',null],
 [meta('custom.report.v1',0),'FIRST_TIME_BUILD_REQUIRED',null],
 [meta('custom.report.v1',2),'FIRST_TIME_BUILD_REQUIRED',null],
 [meta('custom.report.v1',3),'FIRST_TIME_BUILD_REQUIRED','Add this as a reusable NOL-EATER node?'],
 [meta('custom.report.v1',3,'ko-KR'),'FIRST_TIME_BUILD_REQUIRED','놀이터에 추가할까요?'],
 [meta('custom.report.v1',3,'fr'),'FIRST_TIME_BUILD_REQUIRED','Add this as a reusable NOL-EATER node?']
]){
 const [a,x]=js(preflight(m)),[b,y]=py(preflight(m))
 assert.equal(a,0);assert.equal(b,0);assert.deepEqual(x,y);assert.equal(x.route,route);assert.equal(x.node_suggestion,prompt);assert.equal(x.count_source,'caller_metadata_unverified');assert.equal(x.extra_llm_calls,0);checks++
}
for(const exec of [js,py]){
 const [a,old]=exec(run('demo.double.v1',input)),[b,now]=exec(run('auto',input,meta('demo.double.v1',8)))
 assert.equal(a,0);assert.equal(b,0);assert.equal(old.result_sha256,now.result_sha256);assert.equal(now.result_sha256,'8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61');assert.equal(now.result.value,14);assert.equal(now.node_suggestion,null);assert.equal(now.workflow_resolution.route,'VERIFIED_REUSE');assert.equal(Object.hasOwn(old,'node_suggestion'),false);checks++
 const [c,unknown]=exec(run('auto',{},meta('custom.report.v1',3)));assert.equal(c,0);assert.equal(unknown.status,'BUILD_REQUIRED');assert.equal(unknown.result,null);assert.equal(unknown.workflow_resolution.paid_calls_authorized,false);assert.equal(Object.hasOwn(unknown,'result_sha256'),false);checks++
 const [e,explicit]=exec(run('demo.add_one.v1',input,meta('custom.report.v1',7)));assert.equal(e,0);assert.equal(explicit.result.value,8);assert.equal(explicit.node_suggestion,null);checks++
 const [f,conflict]=exec(run('demo.add_one.v1',input,meta('demo.double.v1',3)));assert.notEqual(f,0);assert.equal(conflict.error.code,'WORKFLOW_CONFLICT');checks++
 for(const invalid of [{},{signature:'../secret',completed_runs:3},{signature:'custom.x',completed_runs:-1},{signature:'custom.x',completed_runs:2.5},{signature:'custom.x',completed_runs:true},{signature:'custom.x',completed_runs:3,verified_ids:['custom.x']},{signature:'custom.x',completed_runs:1000001},{signature:'custom.x',completed_runs:3,locale:'../../x'}]){
  const [v,err]=exec(preflight(invalid));assert.notEqual(v,0);assert.equal(err.error.code,'WORKFLOW_SCHEMA');checks++
 }
}
const [badBackend,badBackendResult]=py([...run('auto',{},meta('custom.report.v1',3)),'--backend','invalid']);assert.notEqual(badBackend,0);assert.equal(badBackendResult.error.code,'UNSUPPORTED');checks++
const qa=py(run('auto',{records:[{id:'A'},{id:'A'}]},meta('qa.dedup.ids.v1',7)))
assert.equal(qa[0],0);assert.deepEqual(qa[1].result.value.duplicates,['A']);assert.equal(qa[1].node_suggestion,null);checks++
const rpc=(args,id)=>({jsonrpc:'2.0',id,method:'tools/call',params:{name:'nol_run',arguments:args}})
const reqs=[rpc({node_id:'auto',input:{},workflow:meta('custom.report.v1',3,'ko'),preflight:true},1),
 rpc({node_id:'auto',input,workflow:meta('demo.double.v1',8)},2),
 rpc({node_id:'auto',input:{},workflow:meta('custom.report.v1',3)},3),
 rpc({node_id:'demo.double.v1',input},4),
 rpc({node_id:'auto',input:{},preflight:true},5)]
const r=spawnSync(process.execPath,[path.join(root,'nol-mcp.mjs')],{input:reqs.map(JSON.stringify).join('\n')+'\n',encoding:'utf8',cwd:root,timeout:30000})
assert.equal(r.status,0)
const msgs=r.stdout.trim().split('\n').map(JSON.parse)
assert.equal(msgs[0].result.structuredContent.node_suggestion,'놀이터에 추가할까요?')
assert.equal(msgs[1].result.structuredContent.result.value,14)
assert.equal(msgs[1].result.structuredContent.node_suggestion,null)
assert.equal(msgs[2].result.structuredContent.status,'BUILD_REQUIRED')
assert.equal(msgs[3].result.structuredContent.result_sha256,msgs[1].result.structuredContent.result_sha256)
assert.equal(msgs[4].error.code,-32602);checks+=5
// Pin mismatch must fail closed. Change isolated test checkout only; restore even on failure.
for(const [which,name] of [['js','workflow_reuse.mjs'],['py','workflow_reuse.py']]){
 const p=path.join(root,'src/cli',name),orig=fs.readFileSync(p)
 try{fs.appendFileSync(p,'\n# test tamper\n');const [rc,err]=cli(which,preflight(meta('demo.double.v1')));assert.notEqual(rc,0);assert.equal(err.error.code,'INTEGRITY');checks++}finally{fs.writeFileSync(p,orig)}
}
console.log(JSON.stringify({ok:true,checks,js_python_preflight_parity:6,mcp_checks:5,verified_result_hash_preserved:true,extra_llm_calls:0,gui_live_verified:false},null,2))
