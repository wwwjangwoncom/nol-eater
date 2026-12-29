import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync,spawn} from 'node:child_process'
import {nolList,nolInspect,nolRun} from '../cli/nol_core.mjs'
import {UniverseStore} from '../universe/universe.mjs'
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..')
const registryPath=path.join(root,'src/cli/registry.json')
const cli=(...args)=>{const p=spawnSync(process.execPath,[path.join(root,'nol.mjs'),...args],{encoding:'utf8',timeout:15000,env:{...process.env,NOL_SAFE_MODE:'1'}});return {status:p.status,out:JSON.parse(p.stdout),stderr:p.stderr}}
async function transcript(requests){
 const p=spawn(process.execPath,[path.join(root,'nol-mcp.mjs')],{stdio:['pipe','pipe','pipe'],env:{...process.env,NOL_SAFE_MODE:'1'}})
 let output='',errors=''
 p.stdout.setEncoding('utf8');p.stdout.on('data',d=>output+=d)
 p.stderr.setEncoding('utf8');p.stderr.on('data',d=>errors+=d)
 p.stdin.end(requests.map(x=>JSON.stringify(x)).join('\n')+'\n')
 const exit=await new Promise((resolve,reject)=>{p.on('exit',resolve);p.on('error',reject)})
 assert.equal(exit,0,errors)
 return output.trim().split('\n').map(JSON.parse)
}
const input={version:'1.0.0',value:5}
const list=nolList();assert.equal(list.nodes.length,2)
assert.equal(nolInspect('demo.add_one.v1').ports.input,'scalar@^1.0.0')
for(const n of list.nodes){
 const first=cli('run',n.id,'--input',JSON.stringify(input))
 const second=cli('run',n.id,'--input',JSON.stringify(input))
 assert.equal(first.status,0,JSON.stringify(first.out))
 assert.equal(second.status,0)
 assert.equal(first.out.result_sha256,second.out.result_sha256)
 assert.equal(first.out.extra_llm_calls,0)
 const reg=JSON.parse(fs.readFileSync(registryPath,'utf8')).nodes.find(x=>x.id===n.id)
 const u=new UniverseStore({graphMode:'geometry'})
 await u.createNode({id:n.id+'.input',name:'input',source:reg.inputSource})
 await u.createNode({id:n.id,name:n.name,source:reg.source})
 await u.connectNodes(n.id+'.input',n.id,'pipe',{program:'main'})
 const gui=await u.runGeometry(n.id+'.input',{input,useRust:false,persistState:false,useCache:false})
 assert.deepEqual(first.out.result,{type:'number',value:gui.result})
}
for(const [args,code] of [
 [['run','missing','--input',JSON.stringify(input)],'UNKNOWN_NODE'],
 [['run','demo.add_one.v1','--input',JSON.stringify({version:'2.0.0',value:5})],'VERSION'],
 [['run','demo.add_one.v1','--input',JSON.stringify({version:'1.0.0',value:'5'})],'SCHEMA'],
 [['run','demo.add_one.v1','--input','{"version":"1.0.0","value":5,"source":"return 99"}'],'SCHEMA'],
 [['run','demo.add_one.v1','--input','{"version":"1.0.0","value":5,"network":true}'],'SCHEMA'],
 [['run','demo.add_one.v1','--input','{bad}'],'JSON']
]){const r=cli(...args);assert.notEqual(r.status,0);assert.equal(r.out.error.code,code)}
const m=await transcript([
 {jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-03-26'}},
 {jsonrpc:'2.0',method:'notifications/initialized'},
 {jsonrpc:'2.0',id:2,method:'tools/list'},
 {jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'nol_list',arguments:{}}},
 {jsonrpc:'2.0',id:4,method:'tools/call',params:{name:'nol_inspect',arguments:{node_id:'demo.add_one.v1'}}},
 {jsonrpc:'2.0',id:5,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'demo.add_one.v1',input}}},
 {jsonrpc:'2.0',id:6,method:'unknown'},
 {jsonrpc:'2.0',id:7,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'missing',input}}},
 {id:8,method:'tools/list'},
 {jsonrpc:'2.0',id:9,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'demo.add_one.v1'}}}
])
assert.equal(m.length,9);assert.equal(m[0].result.serverInfo.name,'nol-local')
assert.deepEqual(m[1].result.tools.map(t=>t.name).sort(),['nol_inspect','nol_list','nol_run','nol_run_batch']);assert.equal(m[4].result.structuredContent.result.value,6)
assert.equal(m[5].error.code,-32601);assert.equal(m[6].result.isError,true)
assert.equal(m[7].error.code,-32600);assert.equal(m[8].error.code,-32602)
const batch=await transcript([{jsonrpc:'2.0',id:10,method:'tools/call',params:{name:'nol_run_batch',arguments:{node_id:'p_bench.patec_3way.v1',items:[{task:'lead',text:'intent=buy;machine=rolling_mill;verified=1'}],backend:'python'}}}])
assert.equal(batch.length,1);assert.equal(batch[0].result.isError,false,JSON.stringify(batch[0]));const batchValue=batch[0].result.structuredContent;assert.equal(batchValue.count,1);assert.equal(batchValue.rows[0].result.value.label,'qualified');assert.equal(batchValue.extra_llm_calls,0);assert.match(batchValue.result_sha256,/^[0-9a-f]{64}$/)
const malformed=spawnSync(process.execPath,[path.join(root,'nol-mcp.mjs')],{encoding:'utf8',input:'{bad}\n',timeout:15000})
assert.equal(JSON.parse(malformed.stdout).error.code,-32700)
const original=fs.readFileSync(registryPath)
try{fs.writeFileSync(registryPath,original.toString('utf8').replace(/\n/g,'\r\n'));assert.equal(cli('list').status,0)}finally{fs.writeFileSync(registryPath,original)}
try{
 fs.writeFileSync(registryPath,Buffer.concat([original,Buffer.from(' ')]))
 assert.equal(cli('list').out.error.code,'INTEGRITY')
}finally{fs.writeFileSync(registryPath,original)}
const badContract=new UniverseStore({graphMode:'geometry'})
await badContract.createNode({id:'producer',name:'producer',source:'// @nol-out scalar@2.0.0\nreturn input'})
await badContract.createNode({id:'consumer',name:'consumer',source:'// @nol-in scalar@^1.0.0\nreturn input'})
await assert.rejects(()=>badContract.connectNodes('producer','consumer','pipe',{program:'main'}),/NOL_UNIT/)
const tamperPath=path.join(root,'src/engine/__ticket07_tamper__.js')
try{fs.writeFileSync(tamperPath,'// test-only tamper\n');assert.equal(cli('list').out.error.code,'INTEGRITY')}
finally{fs.unlinkSync(tamperPath)}
const evidence=path.join(root,'NOL_TASK/ticket07_cli_mcp_evidence.json')
fs.writeFileSync(evidence,JSON.stringify({list:nolList(),inspect:nolInspect('demo.add_one.v1'),run:cli('run','demo.add_one.v1','--input',JSON.stringify(input)).out,mcp_transcript:m},null,2)+'\n')
console.log(JSON.stringify({ok:true,nodes:2,hash_repeat:2,gui_parity:2,negative:9,mcp_messages:m.length}))
