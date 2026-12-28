import {pyHash as sha} from './automation_js_canonical.mjs';
export const ID='repo.snapshot_delta.v1',IDS={[ID]:'Apply explicit snapshot delta against verified prior content hash'};
export const describe=n=>({id:n,description:IDS[n],advisory_only:true,runtime_llm_calls:0});
const exact=(x,k)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.length&&k.every(a=>Object.hasOwn(x,a));
const fail=()=>{throw Error('invalid delta')};
const path=p=>typeof p==='string'&&p.length<=240&&/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*$/.exec(p)?.[0]===p&&p.split('/').every(v=>v!=='.'&&v!=='..'&&!v.endsWith('.'));
function records(rows){if(!Array.isArray(rows)||rows.length>4096)fail();let m=new Map(),fold=new Set(),total=0;for(const r of rows){if(!exact(r,['path','source'])||!path(r.path)||typeof r.source!=='string'||(typeof r.source.isWellFormed==='function'&&!r.source.isWellFormed()))fail();let n=Buffer.byteLength(r.source,'utf8');total+=n;if(fold.has(r.path.toLowerCase())||n>16384||total>2097152)fail();fold.add(r.path.toLowerCase());m.set(r.path,r.source)}return m}
const ordered=m=>[...m.keys()].sort().map(path=>({path,source:m.get(path)}));
const seal=x=>({...x,result_sha256:sha(x)});
export function run(n,d){
if(n!==ID||!exact(d,['prior','prior_sha256','event_status','events']))fail();
const old=records(d.prior);if(typeof d.prior_sha256!=='string'||sha(ordered(old))!==d.prior_sha256)fail();
if(!['controlled_transaction','unknown','overflow','untrusted','ambiguous'].includes(d.event_status))fail();
const base={prior_sha256:d.prior_sha256,runtime_llm_calls:0,external_actions:0,advisory_only:true};
if(d.event_status!=='controlled_transaction')return seal({...base,status:'HOLD',reason:'full_rescan_required',snapshot:null,snapshot_sha256:null});
if(!Array.isArray(d.events)||d.events.length>4096)fail();const next=new Map(old),used=new Set();
for(const e of d.events){if(!e||!['upsert','delete','rename'].includes(e.op))fail();const keys={upsert:['op','path','source'],delete:['op','path'],rename:['op','path','to','source']}[e.op];if(!exact(e,keys)||!path(e.path))fail();const p=e.path,ps=[p];if(e.op==='rename'){if(!path(e.to)||e.to.toLowerCase()===p.toLowerCase())fail();ps.push(e.to)}if(ps.some(x=>used.has(x.toLowerCase())))fail();for(const x of ps)used.add(x.toLowerCase());if(e.op!=='upsert'){if(!next.has(p))fail();next.delete(p)}if(e.op!=='delete'){const q=e.op==='rename'?e.to:p;if(e.op==='rename'&&next.has(q))fail();next.set(q,e.source)}}
const after=ordered(next);records(after);return seal({...base,status:'READY',reason:null,snapshot:after,snapshot_sha256:sha(after),reused_paths:[...old.keys()].filter(p=>next.has(p)&&!used.has(p.toLowerCase())).sort(),event_count:d.events.length});
}
