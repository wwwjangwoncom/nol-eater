import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
const run=(file,args=[],input)=>spawnSync(process.execPath,[file,...args],{encoding:'utf8',input,timeout:20000,env:{...process.env,NOL_SAFE_MODE:'1'}})
const cli=(...args)=>{const p=run('nol.mjs',args);return {status:p.status,out:JSON.parse(p.stdout)}}
const input={version:'1.0.0',value:7}
const arg=JSON.stringify(input)
const sha=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex')
test('list and inspect real pinned registry',()=>{const r=cli('list');assert.equal(r.status,0);assert.equal(r.out.nodes.length,2);assert.equal(cli('inspect','demo.double.v1').out.id,'demo.double.v1')})
test('two deterministic invocations and independent output digest',()=>{for(const [id,want] of [['demo.double.v1',14],['demo.add_one.v1',8]]){const a=cli('run',id,'--input',arg),b=cli('run',id,'--input',arg);assert.equal(a.status,0);assert.equal(b.status,0);assert.equal(a.out.result.value,want);assert.equal(a.out.result_sha256,sha(want));assert.equal(a.out.result_sha256,b.out.result_sha256);assert.equal(a.out.extra_llm_calls,0);assert.ok(a.out.duration_ms>=0)}})
for(const [name,args,code] of [
 ['unknown',['run','missing','--input',arg],'UNKNOWN_NODE'],
 ['wrong version',['run','demo.double.v1','--input','{"version":"2.0.0","value":7}'],'VERSION'],
 ['wrong type',['run','demo.double.v1','--input','{"version":"1.0.0","value":"7"}'],'SCHEMA'],
 ['extra',['run','demo.double.v1','--input','{"version":"1.0.0","value":7,"extra":true}'],'SCHEMA'],
 ['nonfinite',['run','demo.double.v1','--input','{"version":"1.0.0","value":1e999}'],'SCHEMA'],
 ['malformed',['run','demo.double.v1','--input','{bad}'],'JSON'],
 ['usage',['run'],'USAGE']]){
 test(name,()=>{const r=cli(...args);assert.equal(r.status,1);assert.equal(r.out.error.code,code);assert.ok(r.out.error.message)})
}
test('MCP initialize, list, inspect, call, error',()=>{const req=[
 {jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-03-26'}},
 {jsonrpc:'2.0',method:'notifications/initialized'},
 {jsonrpc:'2.0',id:2,method:'tools/list'},
 {jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'nol_inspect',arguments:{node_id:'demo.double.v1'}}},
 {jsonrpc:'2.0',id:4,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'demo.double.v1',input}}},
 {jsonrpc:'2.0',id:5,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'missing',input}}},
 {jsonrpc:'2.0',id:6,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'demo.double.v1'}}}]
 const p=run('nol-mcp.mjs',[],req.map(JSON.stringify).join('\n')+'\n');assert.equal(p.status,0,p.stderr);const r=p.stdout.trim().split('\n').map(JSON.parse);assert.equal(r.length,6);assert.equal(r[0].result.serverInfo.name,'nol-local');assert.deepEqual(r[1].result.tools.map(t=>t.name),['nol_list','nol_inspect','nol_run','nol_run_batch']);assert.deepEqual(r[1].result.tools[3].inputSchema,{type:'object',properties:{node_id:{type:'string'},items:{type:'array',minItems:1,maxItems:10000,items:{type:'object'}},backend:{type:'string',enum:['python','rust','native-auto']}},required:['node_id','items'],additionalProperties:false});assert.equal(r[2].result.structuredContent.id,'demo.double.v1');assert.equal(r[3].result.structuredContent.result_sha256,sha(14));assert.equal(r[3].result.isError,false);assert.equal(r[4].result.isError,true);assert.equal(r[4].result.structuredContent.error.code,'UNKNOWN_NODE');assert.equal(r[5].error.code,-32602)})
test('MCP parse error',()=>{assert.equal(JSON.parse(run('nol-mcp.mjs',[],'{bad}\n').stdout).error.code,-32700)})

test('MCP batch real pinned synthetic fixture, receipt and deterministic replay',()=>{
 const fixture=readFileSync('fixtures/patec_1000.jsonl'),gold=readFileSync('fixtures/gold.jsonl');
 assert.equal(createHash('sha256').update(fixture).digest('hex'),'172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570');
 assert.equal(createHash('sha256').update(gold).digest('hex'),'ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726');
 const items=fixture.toString('utf8').trim().split('\n').slice(0,2).map(s=>{const {task,text}=JSON.parse(s);return {task,text}});
 const expected=gold.toString('utf8').trim().split('\n').slice(0,2).map(s=>JSON.parse(s).label);
 const node_id='p_bench.patec_3way.v1',backend='python';
 const req=[1,2].map(id=>({jsonrpc:'2.0',id,method:'tools/call',params:{name:'nol_run_batch',arguments:{node_id,items,backend}}}));
 const p=run('nol-mcp.mjs',[],req.map(JSON.stringify).join('\n')+'\n');
 assert.equal(p.status,0,p.stderr);const rows=p.stdout.trim().split('\n').map(JSON.parse);assert.equal(rows.length,2);
 const want=createHash('sha256').update(expected.map(label=>JSON.stringify({label})+'\n').join('')).digest('hex');
 for(const [i,row] of rows.entries()){
  assert.equal(row.id,i+1);assert.equal(row.result.isError,false);const r=row.result.structuredContent;
  assert.deepEqual(JSON.parse(row.result.content[0].text),r);assert.equal(r.count,2);assert.equal(r.backend,'python-automation');assert.equal(r.extra_llm_calls,0);
  assert.equal(r.result_sha256,want);assert.equal(r.rows.length,2);
  for(const [j,item] of r.rows.entries()){assert.deepEqual(item.result.value,{label:expected[j]});assert.equal(item.result_sha256,sha({label:expected[j]}));}
 }
});
test('MCP batch rejects invalid arguments, empty/oversized batches, and unsupported node',()=>{
 const node_id='p_bench.patec_3way.v1',backend='python',item={task:'lead',text:'synthetic test'};
 const cases=[
  [{node_id,backend},-32602],
  [{node_id,items:[item],backend:'cpp'},-32602],
  [{node_id,items:[item],backend,extra:true},-32602],
  [{node_id,items:[],backend},'SCHEMA'],
  [{node_id,items:Array.from({length:10001},()=>item),backend},'SCHEMA'],
  [{node_id,items:Array.from({length:500},()=>({task:'lead',text:'x'.repeat(5000)})),backend},'SCHEMA','Canonical batch input exceeds 2MB'],
  [{node_id,items:['not an object'],backend},'SCHEMA'],
  [{node_id:'does.not.exist.v1',items:[item],backend},'UNSUPPORTED'],
  [{node_id:'demo.double.v1',items:[item],backend},'UNSUPPORTED']
 ];
 const req=cases.map(([args],id)=>({jsonrpc:'2.0',id,method:'tools/call',params:{name:'nol_run_batch',arguments:args}}));
 const p=run('nol-mcp.mjs',[],req.map(JSON.stringify).join('\n')+'\n');assert.equal(p.status,0,p.stderr);
 const rows=p.stdout.trim().split('\n').map(JSON.parse);assert.equal(rows.length,cases.length);
 for(const [i,row] of rows.entries()){
  assert.equal(row.id,i);const code=cases[i][1];
  if(typeof code==='number')assert.equal(row.error.code,code);
  else {assert.equal(row.result.isError,true);assert.equal(row.result.structuredContent.error.code,code);if(cases[i][2])assert.equal(row.result.structuredContent.error.message,cases[i][2]);}
 }
});
