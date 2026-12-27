import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import {chain,validChain,verifyTrace} from '../reference/trace.mjs'
import {sha256} from '../reference/canonical.mjs'
const addr='@'+sha256('source')
const step=(id,v)=>({node_id:id,node_address:addr,input_sha256:sha256('1'),output_sha256:sha256(String(v)),status:'PASS'})
const expected=chain([step('a',2),step('b',2)])
const head=x=>x.at(-1).entry_sha256
const full=(observed=expected,overrides={})=>({expected,observed,expectedCount:2,expectedHead:head(expected),observedHead:head(observed),reproducible:true,...overrides})
test('fixture authenticated matching complete replay PASS',()=>assert.equal(verifyTrace(full()).status,'PASS'))
test('one known output mismatch FAIL without cause attribution',()=>{const r=verifyTrace(full(chain([step('a',3),step('b',2)])));assert.equal(r.status,'FAIL');assert.equal(r.candidate_id,null)})
test('single-variable perturbation without replay INCONCLUSIVE',()=>{const obs=chain([step('a',3),step('b',2)]);const r=verifyTrace(full(obs,{reproducible:false}));assert.equal(r.status,'INCONCLUSIVE');assert.equal(r.candidate_id,null)})
test('truncated trace INCONCLUSIVE',()=>assert.equal(verifyTrace(full(expected.slice(0,1))).status,'INCONCLUSIVE'))
test('tampered entry rejected before verdict',()=>{const obs=structuredClone(expected);obs[0].output_sha256=sha256('evil');assert.equal(validChain(obs,2,head(expected)),false);assert.equal(verifyTrace(full(obs)).status,'INCONCLUSIVE')})
test('reordered trace rejected',()=>assert.equal(verifyTrace(full(expected.slice().reverse())).status,'INCONCLUSIVE'))
test('recomputed chain without trusted head rejected',()=>{const obs=chain([step('a',9),step('b',2)]);assert.equal(verifyTrace(full(obs,{observedHead:head(expected)})).status,'INCONCLUSIVE')})
test('changed input or node identity inconclusive',()=>{for(const obs of [chain([{...step('a',2),input_sha256:sha256('changed')},step('b',2)]),chain([step('x',2),step('b',2)])])assert.equal(verifyTrace(full(obs)).status,'INCONCLUSIVE')})
test('uncertain observation not counted as PASS',()=>assert.equal(verifyTrace(full(chain([{...step('a',2),status:'INCONCLUSIVE'},step('b',2)]))).status,'INCONCLUSIVE'))
test('published example verifies',()=>{const ex=JSON.parse(readFileSync('docs/specs/examples/SPEC-004.json'));assert.deepEqual(verifyTrace(ex.evidence),ex.verdict)})
test('actual existing trace localization: 25 single-slot verified, 6 inconclusive twice',()=>{let last;for(let i=0;i<2;i++){const p=spawnSync(process.execPath,['NOL_TASK/trace_localize.mjs'],{encoding:'utf8',timeout:120000,env:{...process.env,NOL_SAFE_MODE:'1'}});assert.equal(p.status,0,p.stderr);const r=JSON.parse(p.stdout.trim());assert.equal(r.verifiedSingle,25);assert.equal(r.inconclusive,6);assert.equal(r.undo,true);assert.ok(r.regression.every(x=>x.status==='inconclusive'));if(last)assert.deepEqual(r,last);last=r}})
