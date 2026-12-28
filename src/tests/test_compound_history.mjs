import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {runCompound} from '../cli/compound_history.mjs'
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'nol-workflow-test-'))
let checks=0
const opts={historyDir:temp}
const plan=(value=7,locale='ko')=>({locale,steps:[{node_id:'demo.double.v1',input:{version:'1.0.0',value}},{node_id:'demo.double.v1',from_previous:true}]})
try{
 const a=await runCompound(plan(),opts),b=await runCompound(plan(9),opts),c=await runCompound(plan(),opts)
 assert.equal(a.completed_runs,1);assert.equal(b.completed_runs,2);assert.equal(c.completed_runs,3);checks++
 assert.equal(a.node_suggestion,null);assert.equal(b.node_suggestion,null);assert.equal(c.node_suggestion,'놀이터에 추가할까요?');checks++
 assert.equal(a.workflow_signature,b.workflow_signature);assert.equal(a.result_sha256,c.result_sha256);assert.notEqual(a.result_sha256,b.result_sha256);checks++
 assert.equal(c.results[1].result.value,28);assert.equal(c.extra_llm_calls,0);checks++
 const raw=fs.readFileSync(path.join(temp,'history.json'),'utf8')
 assert.deepEqual(JSON.parse(raw),{format:'nol-compound-history/1',counts:{[a.workflow_signature]:3}});checks++
 const failure=plan();failure.steps[0].input.version='wrong'
 await assert.rejects(()=>runCompound(failure,opts),e=>e.code==='VERSION');assert.equal(fs.readFileSync(path.join(temp,'history.json'),'utf8'),raw);checks++
 const unknown=plan();unknown.steps[1]={node_id:'not.known.v1',input:{}}
 await assert.rejects(()=>runCompound(unknown,opts),e=>e.code==='UNKNOWN_NODE');checks++
 const topology=plan();topology.steps[1]={node_id:'demo.double.v1',input:{version:'1.0.0',value:3}}
 const d=await runCompound(topology,opts);assert.notEqual(d.workflow_signature,a.workflow_signature);assert.equal(d.completed_runs,1);checks++
 assert.equal((await runCompound(plan(7,'en'),opts)).node_suggestion,'Add this as a reusable NOL-EATER node?');checks++
 fs.writeFileSync(path.join(temp,'write.lock'),'busy')
 await assert.rejects(()=>runCompound(plan(),opts),e=>e.code==='HISTORY_BUSY');fs.unlinkSync(path.join(temp,'write.lock'));checks++
 fs.writeFileSync(path.join(temp,'history.json'),'corrupt')
 await assert.rejects(()=>runCompound(plan(),opts),e=>e.code==='HISTORY_INTEGRITY');assert.equal(fs.readFileSync(path.join(temp,'history.json'),'utf8'),'corrupt');checks++
 console.log(JSON.stringify({ok:true,checks,first_result_sha256:a.result_sha256,workflow_signature:a.workflow_signature,extra_llm_calls:0}))
}finally{fs.rmSync(temp,{recursive:true,force:true})}
