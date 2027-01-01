import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import fs from 'node:fs';import path from 'node:path';
import {fileURLToPath} from 'node:url';import {spawnSync} from 'node:child_process';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const probe=spawnSync(process.env.PYTHON||(process.platform==='win32'?'python':'python3'),
  ['-I','-S','-c','import sys; sys.stdout.buffer.write(sys.executable.encode("utf-8"))'],{encoding:'utf8',timeout:15000});
assert.equal(probe.status,0,probe.error?.message||probe.stderr);
const python=probe.stdout;
assert(path.isAbsolute(python));
const env={...process.env,NOL_SAFE_MODE:'1'};
for(const key of Object.keys(env))if(key.toUpperCase()==='PATH')delete env[key];
env.PATH='';
const priority={notion:'notion.poll_diff.v1',radar:'radar.metrics_diff.v1',mail:'mail.triage_filter.v1',slack:'slack.thread_diff.v1'},fixture={};
for(const [k,id] of Object.entries(priority))fixture[id]=JSON.parse(fs.readFileSync(path.join(root,'fixtures/automation_priority',k+'.json'),'utf8'));
for(const n of fs.readdirSync(path.join(root,'fixtures/automation_secondary')).filter(x=>x.endsWith('.json')))fixture[n.slice(0,-5)]=JSON.parse(fs.readFileSync(path.join(root,'fixtures/automation_secondary',n),'utf8'));
let pos=0,neg=0,cliCalls=0;
function call(bin,app,args){cliCalls++;const p=spawnSync(bin,[path.join(root,app),...args],{cwd:root,env,encoding:'utf8',timeout:15000});assert(!p.error,p.error?.message);return {exit:p.status,data:JSON.parse(p.stdout)}}
const js=(...args)=>call(process.execPath,'nol.mjs',args),py=(...args)=>call(python,'nol.py',args);
function parity(id,v,good=true){const args=['run',id,'--input',JSON.stringify(v)],a=js(...args),b=py(...args);assert.equal(a.exit,b.exit,id);if(good){assert.equal(a.exit,0,JSON.stringify(a.data));assert.equal(a.data.backend,'javascript-automation');assert.equal(a.data.extra_llm_calls,0);assert.deepEqual(a.data.result,b.data.result,id);assert.equal(a.data.result_sha256,b.data.result_sha256,id);pos++;return a.data}else{assert.equal(a.exit,1);assert.equal(a.data.error.code,b.data.error.code,id);neg++;return a.data}}
const ids=Object.keys(fixture).sort(),list=js('list','--automation');assert.equal(list.exit,0);assert.ok(ids.every(id=>list.data.nodes.some(n=>n.id===id)));assert.equal(ids.length,11);
const hashes={};for(const id of ids){let a=parity(id,fixture[id]);assert.equal(js('inspect',id).data.id,id);assert.equal(js('run',id,'--input',JSON.stringify(fixture[id])).data.result_sha256,a.result_sha256);hashes[id]=a.result_sha256;parity(id,{},false)}
let n=structuredClone(fixture[priority.notion]);n.rows[0].last_edited_time='2028-02-29T09:00:00.000002+09:00';n.seen.r1='2028-02-29T00:00:00.000001Z';parity(priority.notion,n);
n.rest=true;parity(priority.notion,n);n.now_kst='2028-02-29T05:00:00+09:00';parity(priority.notion,n);n.rows[0].last_edited_time='2028-02-30T00:00:00Z';parity(priority.notion,n,false);
n=structuredClone(fixture[priority.notion]);n.rows[0].last_edited_time='0001-01-01T00:00:00Z';parity(priority.notion,n);
n=structuredClone(fixture[priority.notion]);n.rows[0].last_edited_time='1969-12-31T23:59:59.999999Z';parity(priority.notion,n);
let r=structuredClone(fixture[priority.radar]);r.rest=true;parity(priority.radar,r);r.now_kst='2028-02-29T05:00:00+09:00';parity(priority.radar,r);r.curr=r.prev;parity(priority.radar,r);r.curr.github.stars=-1;parity(priority.radar,r,false);
let m=structuredClone(fixture[priority.mail]);m.messages=[{id:'unicode',sender:'other@example.org',subject:'Straße',labels:[],is_reply:false}];m.mute_keywords=['STRASSE'];parity(priority.mail,m);
m.messages=[{id:'label',sender:'notify@example.org',subject:'일반',labels:['AbC'],is_reply:false}];m.mute_keywords=['abc'];parity(priority.mail,m);
m.messages=[{id:'spoof',sender:'a@example.org, b <trusted@example.org>',subject:'foo',labels:[],is_reply:false}];parity(priority.mail,m,false);
let sl=structuredClone(fixture[priority.slack]);sl.messages=[{ts:'99999999999999999999.123456789012345678',user:'U_OTHER',text:'a'},{ts:'99999999999999999999.123456789012345679',user:'U_SELF',text:'b'}];sl.last_ts='99999999999999999999.123456789012345677';parity(priority.slack,sl);sl.messages.push({...sl.messages[0],text:'collision'});parity(priority.slack,sl,false);
for(const id of ids){const raw='{"x":1,"x":2}';const a=js('run',id,'--input',raw),b=py('run',id,'--input',raw);assert.equal(a.exit,1);assert.equal(a.data.error.code,b.data.error.code);neg++}
const reqs=[{jsonrpc:'2.0',id:1,method:'tools/list'},{jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'nol_list',arguments:{automation:true}}},...ids.map((id,i)=>({jsonrpc:'2.0',id:i+3,method:'tools/call',params:{name:'nol_run',arguments:{node_id:id,input:fixture[id]}}}))];
const mcp=spawnSync(process.execPath,[path.join(root,'nol-mcp.mjs')],{cwd:root,env,encoding:'utf8',input:reqs.map(JSON.stringify).join('\n')+'\n',timeout:15000});assert.equal(mcp.status,0,mcp.stderr);const replies=mcp.stdout.trim().split('\n').map(JSON.parse);assert.equal(replies.length,13);assert.deepEqual(replies[0].result.tools.map(t=>t.name).sort(),['nol_inspect','nol_list','nol_run','nol_run_batch']);assert.ok(ids.every(id=>replies[1].result.structuredContent.nodes.some(n=>n.id===id)));
for(let i=0;i<ids.length;i++){const out=replies[i+2].result;assert.equal(out.isError,false);assert.equal(out.structuredContent.result_sha256,hashes[ids[i]])}
// Original automation calls above deliberately had empty PATH. Only this
// separate batch bridge check uses the real local Python environment.
const batchItems=[{task:'quote',text:'currency=USD;qty=2;unit=1000'},{task:'lead',text:'intent=buy;machine=rolling_mill;verified=1'}];
const batchReq={jsonrpc:'2.0',id:100,method:'tools/call',params:{name:'nol_run_batch',arguments:{node_id:'p_bench.patec_3way.v1',items:batchItems,backend:'python'}}};
const batchProc=spawnSync(process.execPath,[path.join(root,'nol-mcp.mjs')],{cwd:root,env:{...process.env,NOL_SAFE_MODE:'1'},encoding:'utf8',input:JSON.stringify(batchReq)+'\n',timeout:15000});
assert.equal(batchProc.status,0,batchProc.stderr);
const batchReply=JSON.parse(batchProc.stdout).result;
assert.equal(batchReply.isError,false,JSON.stringify(batchReply));
const batch=batchReply.structuredContent;
assert.equal(batch.backend,'python-automation');assert.equal(batch.count,2);assert.equal(batch.extra_llm_calls,0);
const expectedBatch=['USD:2000','qualified'],aggregate=createHash('sha256');
for(let i=0;i<expectedBatch.length;i++){const raw=JSON.stringify({label:expectedBatch[i]});assert.equal(batch.rows[i].result.value.label,expectedBatch[i]);assert.equal(batch.rows[i].result_sha256,createHash('sha256').update(raw).digest('hex'));aggregate.update(raw+'\n')}
assert.equal(batch.result_sha256,aggregate.digest('hex'));
const auto=js('run','auto','--input',JSON.stringify(fixture[priority.notion]),'--workflow',JSON.stringify({signature:priority.notion,completed_runs:2,locale:'ko'}));assert.equal(auto.exit,0);assert.equal(auto.data.result_sha256,hashes[priority.notion]);assert.equal(auto.data.workflow_resolution.route,'VERIFIED_REUSE');
const demo=js('run','demo.add_one.v1','--input','{"version":"1.0.0","value":5}');assert.equal(demo.data.result.value,6);assert.equal(js('list').data.nodes.length,2);assert.equal(js('inspect','demo.add_one.v1').data.id,'demo.add_one.v1');
console.log(JSON.stringify({status:'PASS',native_js_nodes:ids.length,positive_cross_backend:pos,negative_cross_backend:neg,cli_calls:cliCalls,mcp_calls:replies.length,mcp_fixture_hashes:11,mcp_patec_batch:'PASS',workflow_reuse:'PASS',original_demo:'PASS',hashes,environment:'PATH empty for original automation calls; separate actual MCP PATEC batch uses real Python bridge',extra_llm_calls:0},null,2));
