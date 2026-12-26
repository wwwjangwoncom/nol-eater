import fs from 'node:fs'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
process.chdir(fileURLToPath(new URL('./',import.meta.url)))
const read=p=>fs.readFileSync(p,'utf8').replace(/^\uFEFF/,'')
const json=p=>JSON.parse(read(p))
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex')
const grader=hash('src/grader/grader_worker.mjs')
const proof='NOL_TASK/verified_56.txt'
const exists=fs.statSync(proof,{throwIfNoEntry:false})?.isFile()===true
const lines=[]
function log(s){lines.push(s);console.log(s)}
log('Grader SHA-256 '+grader)
log(proof+' '+(exists?'present':'missing'))
assert.equal(grader,'16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208')
assert.ok(exists)
function run(path){
 return execFileSync(process.execPath,[path],{encoding:'utf8',timeout:180000,env:{SystemRoot:process.env.SystemRoot,PATH:process.env.PATH}}).trim()
}
const tick=run('src/tests/test_tick_coverage.mjs')
assert.match(tick,/^PASS /)
const native=fs.existsSync('src/engine/nol-geo-native'+(process.platform==='win32'?'.exe':''))?run('src/tests/test_branch_impact.mjs'):'SKIP (native binary absent)'
const {UniverseStore}=await import('./src/universe/universe.mjs')
async function exercise(file,guarded){
 const u=new UniverseStore({graphMode:'geometry'})
 u.loadFromFile(file)
 const [start,,summary]=u.nodes.values()
 for(const e of [...u.edges])if(e.from===summary.id)await u.disconnectEdge(e.id)
 const parts=[...u.nodes.values()].filter(n=>n.source.includes('cursor + 16'))
 assert.equal(parts.length,25)
 for(const n of parts)await u.updateNode(n.id,{source:n.source.replace('cursor + 16','cursor + 12')},{recordUndo:false})
 const requested=400
 const run=()=>u.runGeometry(start.id,{input:{...start.input,ticks:requested},useRust:false,useCache:false})
 if(guarded){
  const failure=await run().then(()=>null,e=>e)
  assert.match(failure.message,/NOL_INCOMPLETE_TICKS/)
  return failure.message.match(/NOL_INCOMPLETE_TICKS/)[0]
 }
 const {steps,result}=await run()
 const actual=steps.filter(s=>Number.isInteger(s.output?.cursor)).at(-1).output.cursor
 const clearPct=result.summary.clearPct
 assert.equal(actual,300)
 assert.equal(clearPct,100)
 return {actual,requested,clearPct}
}
const guard={before:await exercise('NOL_TASK/pre_guard_03.nolproj',false),after:await exercise('projects/mammoth_strike_constellation.nolproj',true)}
const trace=JSON.parse(run('NOL_TASK/trace_localize.mjs'))
assert.equal(trace.detected,25)
assert.equal(trace.results.length,25)
assert.equal(trace.max,Math.max(...trace.results.map(r=>r.probes)))
assert.ok(trace.max<=5 && trace.undo===true)
const impact=JSON.parse(run('NOL_TASK/impact_benchmark.mjs'))
const old=json('NOL_TASK/impact_03b.json')
assert.equal(impact.digest,old.digest)
const ui=json('NOL_TASK/webview_03b.json')
const web=['base','auto','back'].map(k=>Number(ui[k].match(/([\d.]+) ms$/)[1]))
const count=Object.keys(json('NOL_TASK/showcase.nolbundle').graphs).length
assert.equal(count,7)
const keys=['all','targeted','restore']
for(const k of keys){
 const a=impact.times[k].toSorted((x,y)=>x-y)
 assert.equal(a.length,12)
 assert.ok(a.every(v=>Number.isFinite(v)&&v>0))
 assert.equal(impact.medians[k],(a[5]+a[6])/2)
}
const fmt=n=>n.toFixed(2)
const display=m=>keys.map(k=>fmt(m[k])).join(' / ')
const {all,targeted,restore}=impact.medians
const ratios=[all/targeted,all/restore]
const model={source:'illustrative scenario',date:'2026-12-26',usdPerMillion:1,assumedAvoidedTokens:1000}
model.usd=model.usdPerMillion*model.assumedAvoidedTokens/1e6
const host=process.platform+' '+process.arch+' Node '+process.version
log('03b | '+host+' | '+count+' examples | 12 warm trials')
log('Full vs Targeted vs Restore (median ms) '+display(impact.medians))
log('Full/Targeted '+fmt(ratios[0])+'x | Full/Restore '+fmt(ratios[1])+'x | proofs matched')
log('Silent bug blocked | '+guard.before.actual+'/'+guard.before.requested+' ticks, '+guard.before.clearPct+'% cleared -> '+guard.after)
log('Trace localization | '+trace.detected+'/25 | maxProbes '+trace.max+' | undo '+trace.undo)
log('Native isolation | '+native)
log('Local replay | additional LLM calls 0 | paid API $0 | measured token savings unknown')
log('Archive only | Node medians (ms) '+display(old.medians)+' | WebView2 sample (ms) '+web.join(' / '))
log('MODEL ASSUMPTION (price/1M tokens, source date) | $'+model.usdPerMillion+'/1M | illustrative '+model.date+' | '+model.assumedAvoidedTokens+' assumed avoided = $'+model.usd.toFixed(3)+' (unmeasured)')
const receipt=lines.join('\n')+'\n'
const report={host,grader,verifiedSha256:hash(proof),count,impact,ratios,guard,tick,trace,native,archive:{node:old.medians,web},model,receipt}
const md='# 03b replay receipt\n\n```text\n'+receipt+'```\n\n'+tick+'\n\nOnly trusted in-memory examples. Ratios use unrounded medians. The archive is historical. No invoice comparison. See [limits](README.md) and [samples](results.json).\n'
const j='results.json',m='RESULTS.md'
for(const p of [j,m]) {
 const s=fs.lstatSync(p,{throwIfNoEntry:false})
 if(s)assert.ok(s.isFile()&&s.nlink===1)
}
fs.writeFileSync(j,JSON.stringify(report,null,2)+'\n')
fs.writeFileSync(m,md)
assert.deepEqual(json(j),report)
assert.equal(read(m).split('```text\n')[1].split('```')[0],receipt)
