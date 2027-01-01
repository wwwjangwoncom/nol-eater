import assert from 'node:assert/strict'
import path from 'node:path'
import crypto from 'node:crypto'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {spawnSync} from 'node:child_process'
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..')
const mod=await import(pathToFileURL(path.join(root,'src/cli/workflow_reuse.mjs')).href)
const pyFile=path.join(root,'src/cli/workflow_reuse.py')
const PY=`import sys,json
src=open(sys.argv[1],encoding='utf-8').read()
g={}
exec(compile(src,sys.argv[1],'exec'),g)
a=json.loads(sys.stdin.read())
try:
    r=g['resolve_workflow'](a['meta'],set(a['ids']),*a['rest'])
    print(json.dumps(r,ensure_ascii=False))
except g['WorkflowError'] as e:
    print(json.dumps({'error':{'code':e.code}}))
`
const runPy=(a)=>{const r=spawnSync(process.platform==='win32'?'python':'python3',['-I','-X','utf8','-c',PY,pyFile],{input:JSON.stringify(a),encoding:'utf8',timeout:30000});assert.equal(r.status,0,r.stderr);return JSON.parse(r.stdout)}
const runJs=(a)=>{try{return JSON.parse(JSON.stringify(mod.resolveWorkflow(a.meta,new Set(a.ids),...a.rest)))}catch(e){return {error:{code:e.code}}}}
const both=(meta,ids,rest)=>{const a={meta,ids,rest},x=runJs(a),y=runPy(a);assert.deepEqual(x,y);return x}
const meta={signature:'custom.report.v1',completed_runs:3}
const sig={input_signature:'io.table.v1',output_signature:'io.report.v1'}
const entry=(id,name,tags,description,extra={})=>({id,name,tags,description,...sig,...extra})
const ids=['report.monthly.v1','report.weekly.v1','other.a.v1','other.b.v1']
const cand={name:'Monthly Revenue Summary Maker',tags:['Revenue','Monthly','Summary'],description:'Builds a monthly revenue summary report from a table',...sig}
const catalog=[entry('report.monthly.v1','Monthly revenue summary generator',['revenue','summary','monthly'],'Build a monthly revenue summary report from the table')]
let checks=0
// 1 absent candidate: byte-identical to original output shape
{const r=both(meta,ids,['auto']);assert.equal(Object.hasOwn(r,'semantic_review'),false);assert.deepEqual(Object.keys(r),['route','node_id','resolved_by','workflow_signature','completed_runs','repeat_threshold','count_source','node_suggestion','extra_llm_calls','paid_calls_authorized']);assert.equal(r.route,'FIRST_TIME_BUILD_REQUIRED');checks++
 const r2=both(meta,ids,['auto',undefined,catalog].map(v=>v===undefined?null:v));assert.equal(Object.hasOwn(r2,'semantic_review'),false);checks++}
// 2 renamed duplicate blocks before FIRST_TIME_BUILD_REQUIRED, no suggestion, no claim of equivalence
{const r=both(meta,ids,['auto',cand,catalog]);assert.equal(r.route,'SEMANTIC_REVIEW_REQUIRED');assert.equal(r.node_id,null);assert.equal(r.node_suggestion,null);assert.deepEqual(r.semantic_review.candidate_ids,['report.monthly.v1']);assert.equal(r.semantic_review.model_calls,0);assert.equal(r.semantic_review.claim,'lexical_overlap_not_semantic_equivalence');assert.equal(r.extra_llm_calls,0);assert.ok(r.semantic_review.matches[0].score_bp>=7500);checks++}
// 3 explicit verified id reuse and exact signature reuse unchanged (no semantic_review)
{const r=both(meta,ids,['report.monthly.v1',cand,catalog]);assert.equal(r.route,'VERIFIED_REUSE');assert.equal(r.resolved_by,'explicit_verified_id');assert.equal(Object.hasOwn(r,'semantic_review'),false);checks++
 const r2=both({signature:'other.a.v1',completed_runs:9},ids,['auto',cand,catalog]);assert.equal(r2.resolved_by,'exact_verified_signature');assert.equal(Object.hasOwn(r2,'semantic_review'),false);checks++}
// 4 incompatible or missing signatures are never clear duplicates
for(const c of [[{output_signature:'io.other.v1'}],[{input_signature:'io.other.v1'}],[{input_signature:null,output_signature:null}]]){
 const cat=[entry('report.monthly.v1','Monthly revenue summary generator',['revenue','summary','monthly'],'Build a monthly revenue summary report from the table',c[0])]
 for(const k of Object.keys(c[0]))if(c[0][k]===null)delete cat[0][k]
 const r=both(meta,ids,['auto',cand,cat]);assert.equal(r.route,'FIRST_TIME_BUILD_REQUIRED');assert.deepEqual(r.semantic_review.candidate_ids,[]);assert.equal(r.semantic_review.matches[0].signature_compatible,false);assert.equal(r.node_suggestion,'Add this as a reusable NOL-EATER node?');checks++
}
{const noSig={name:cand.name,tags:cand.tags,description:cand.description};const r=both(meta,ids,['auto',noSig,catalog]);assert.equal(r.route,'FIRST_TIME_BUILD_REQUIRED');checks++}
// 5 missing evidence (no tags / no description) cannot be clear
for(const drop of ['tags','description']){const c={...cand};delete c[drop];const r=both(meta,ids,['auto',c,catalog]);assert.equal(r.route,'FIRST_TIME_BUILD_REQUIRED');assert.ok(r.semantic_review.matches.length===0||r.semantic_review.matches[0].missing_evidence.includes(drop));checks++}
// 6 non-duplicate with compatible signatures
{const c={name:'Invoice PDF exporter',tags:['invoice','pdf'],description:'Exports invoices as PDF files',...sig};const r=both(meta,ids,['auto',c,catalog]);assert.equal(r.route,'FIRST_TIME_BUILD_REQUIRED');assert.equal(r.semantic_review.status,'NO_CLEAR_DUPLICATE');checks++}
// 7 stable ties: identical descriptors ordered by id regardless of catalog order; Unicode casefold/NFKC/Korean
{const d=(id)=>entry(id,'Monthly revenue summary generator',['revenue','summary','monthly'],'Build a monthly revenue summary report from the table')
 const a=both(meta,ids,['auto',cand,[d('other.b.v1'),d('other.a.v1'),d('report.weekly.v1')]]),b=both(meta,ids,['auto',cand,[d('report.weekly.v1'),d('other.a.v1'),d('other.b.v1')]])
 assert.deepEqual(a.semantic_review.candidate_ids,['other.a.v1','other.b.v1','report.weekly.v1']);assert.deepEqual(a,b);checks++
 const ko={name:'월간 매출 요약 ＭＡＫＥＲ Straße',tags:['매출','월간'],description:'월간 매출 요약 보고서 STRASSE',...sig}
 const kc=[entry('report.monthly.v1','월간 매출 요약 maker strasse',['월간','매출'],'월간 매출 요약 보고서 strasse')]
 const r=both(meta,ids,['auto',ko,kc]);assert.equal(r.route,'SEMANTIC_REVIEW_REQUIRED');checks++}
// 8 malformed / oversized / untrusted
const bad=[
 ['auto',[]],['auto',{}],['auto',{name:''}],['auto',{name:'x',extra:1}],['auto',{name:'x',tags:'a'}],['auto',{name:'x',tags:Array(17).fill('a')}],
 ['auto',{name:'x'.repeat(129)}],['auto',{name:'x',description:'d'.repeat(1025)}],['auto',{name:'x',input_signature:'Bad Sig'}],['auto',{name:'x',tags:[5]}],
 ['auto',cand,{}],['auto',cand,Array(257).fill(catalog[0])],['auto',cand,[{...catalog[0],id:'not.verified.v1'}]],['auto',cand,[catalog[0],catalog[0]]],['auto',cand,[{...catalog[0],extra:1}]],['auto',cand,[{name:'x'}]]]
for(const rest of bad){const r=both(meta,ids,rest);assert.equal(r.error?.code,'WORKFLOW_SCHEMA',JSON.stringify(rest).slice(0,80));checks++}
// 9 catalog ids must come from trusted verified set, never from untrusted meta
{const r=both({...meta,verified_ids:['report.monthly.v1']},ids,['auto']);assert.equal(r.error.code,'WORKFLOW_SCHEMA');checks++}
// 10 Real pinned CLI registry integration; caller cannot import or forge a catalog.
const portSig=s=>'sha256:'+crypto.createHash('sha256').update(s).digest('hex')
const candidate={name:'Add one',tags:['demo','add_one'],description:'Adds one to a finite number.',input_signature:portSig('scalar@^1.0.0'),output_signature:portSig('scalar@1.0.0')}
const liveMeta={signature:'custom.add.v1',completed_runs:3,candidate}
for(const [bin,entry] of [[process.execPath,'nol.mjs'],[process.platform==='win32'?'python':'python3','nol.py']]){
 const cli=(args)=>{const r=spawnSync(bin,[path.join(root,entry),...args],{cwd:root,encoding:'utf8',timeout:30000});return [r.status,JSON.parse(r.stdout)]}
 const [pc,proposal]=cli(['preflight','--workflow',JSON.stringify(liveMeta)]);assert.equal(pc,0);assert.equal(proposal.route,'SEMANTIC_REVIEW_REQUIRED');assert.equal(proposal.node_id,null);assert.ok(proposal.semantic_review.candidate_ids.includes('demo.add_one.v1'));checks++
 const [rc,run]=cli(['run','auto','--input','{}','--workflow',JSON.stringify(liveMeta)]);assert.equal(rc,0);assert.equal(run.status,'SEMANTIC_REVIEW_REQUIRED');assert.equal(run.result,null);assert.equal(run.extra_llm_calls,0);assert.equal(Object.hasOwn(run,'result_sha256'),false);checks++
 const [fc,forged]=cli(['preflight','--workflow',JSON.stringify({...liveMeta,catalog:[candidate]})]);assert.equal(fc,1);assert.equal(forged.error.code,'WORKFLOW_SCHEMA');checks++
 const [ec,exact]=cli(['run','demo.add_one.v1','--input','{"version":"1.0.0","value":2}','--workflow',JSON.stringify(liveMeta)]);assert.equal(ec,0);assert.equal(exact.result.value,3);assert.equal(exact.workflow_resolution.route,'VERIFIED_REUSE');checks++
}
console.log(JSON.stringify({ok:true,checks,js_python_parity:true,method:mod.METHOD,model_calls:0},null,2))
