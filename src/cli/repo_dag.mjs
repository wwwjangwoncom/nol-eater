import crypto from 'node:crypto';
import {pyCanonical as canon,pyHash as sha} from './automation_js_canonical.mjs';
export const INDEX='repo.graph_index.v1', BUILD='build.incremental_dag.v1';
export const IDS={[INDEX]:'Index bounded actual source content and declared dependencies',[BUILD]:'Rebuild changed dependency closure in trusted in-memory session'};
const SCHEMA='nol.restricted-dag/1', MOD=1000000007, LANGS={'.py':'python','.js':'javascript','.rs':'rust','.cpp':'cpp'};
const FORMATS={
 python:['def build(deps):\n    return (','+sum(deps)) % 1000000007\n','#'],
 javascript:['export function build(deps) {\n  return (','+deps.reduce((a,b)=>a+b,0)) % 1000000007;\n}\n','//'],
 rust:['pub fn build(deps: &[i64]) -> i64 {\n    (','+deps.iter().sum::<i64>()) % 1000000007\n}\n','//'],
 cpp:['#include <vector>\nlong long build(const std::vector<long long>& deps) {\n    long long n=',';\n    for (long long v : deps) n+=v;\n    return n % 1000000007;\n}\n','//']};
const bytesSha=x=>crypto.createHash('sha256').update(x,'utf8').digest('hex');
const exact=(d,ks)=>d&&typeof d==='object'&&!Array.isArray(d)&&Object.keys(d).length===ks.length&&ks.every(k=>Object.hasOwn(d,k));
const fail=msg=>{throw Error(msg)};
const seal=x=>({...x,result_sha256:sha(x)});
export const describe=n=>({id:n,description:IDS[n],advisory_only:true,runtime_llm_calls:0});
const validPath=p=>typeof p==='string'&&p.length<=240&&/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*$/.exec(p)?.[0]===p&&p.split('/').every(x=>x!=='.'&&x!=='..'&&!x.endsWith('.'));
function language(p){const x=p.split('/').at(-1);return x.includes('.')?(LANGS['.'+x.split('.').at(-1)]??null):null}
function parse(p,s){
 const lang=language(p);if(lang===null)return [null,'unsupported_language'];
 if(s.includes('\0'))return [null,'invalid_source'];const [a,b,c]=FORMATS[lang],prefix=c+' NOL-DEPS: ';
 if(!s.startsWith(prefix)||!s.includes('\n'))return [null,'missing_or_unsupported_manifest'];
 const pos=s.indexOf('\n'),m=s.slice(0,pos),body=s.slice(pos+1);let deps;
 try{deps=JSON.parse(m.slice(prefix.length))}catch{return [null,'invalid_dependency_manifest']}
 if(!Array.isArray(deps)||deps.length>64||!deps.every(validPath)||new Set(deps).size!==deps.length||m!==prefix+canon(deps))return [null,'invalid_dependency_manifest'];
 if(!body.startsWith(a)||!body.endsWith(b))return [null,'unsupported_or_hidden_dependency'];
 const raw=body.slice(a.length,body.length-b.length);if(/^(?:0|[1-9][0-9]{0,8})$/.exec(raw)?.[0]!==raw)return [null,'invalid_or_unsupported_numeric_expression'];
 const n=Number(raw);if(n>=MOD)return [null,'numeric_bound'];return [{base:n,deps,language:lang},null];
}
function topo(rows){
 const reverse=new Map([...rows.keys()].map(k=>[k,[]])),indeg=new Map([...rows].map(([p,r])=>[p,r.deps.length]));
 for(const [p,r] of rows)for(const d of r.deps)reverse.get(d).push(p);
 const ready=[...indeg].filter(([,i])=>!i).map(([p])=>p).sort(),order=[];
 while(ready.length){const p=ready.shift();order.push(p);for(const n of reverse.get(p).sort()){indeg.set(n,indeg.get(n)-1);if(!indeg.get(n)){ready.push(n);ready.sort()}}}
 return order.length===rows.size?order:null;
}
export function index(files){
 if(!Array.isArray(files)||!files.length||files.length>4096)fail('invalid file inventory');
 const rows=new Map(),fold=new Set(),issues=[];let totalBytes=0;
 for(const f of files){
  if(!exact(f,['path','source'])||!validPath(f.path)||typeof f.source!=='string')fail('invalid source record');
  const {path:p,source:s}=f;canon(s);const size=Buffer.byteLength(s,'utf8');
  totalBytes+=size;if(size>16384||totalBytes>2*1024*1024)fail('source bytes exceed bound');
  const lower=p.toLowerCase();if(fold.has(lower))fail('duplicate/case collision');fold.add(lower);
  const [x,why]=parse(p,s),row={path:p,language:language(p),source_sha256:bytesSha(s),size_bytes:size,deps:null,base:null};
  if(why)issues.push({path:p,reason:why});else Object.assign(row,x);rows.set(p,row);
 }
 for(const p of [...rows.keys()].sort()){const r=rows.get(p);if(r.deps!==null)for(const d of r.deps)if(!rows.has(d))issues.push({path:p,reason:'missing_dependency',dependency:d})}
 let order=null;if(!issues.length){order=topo(rows);if(order===null)issues.push({path:null,reason:'cycle'})}
 const ordered=[...rows.keys()].sort().map(k=>rows.get(k));issues.sort((a,b)=>canon(a)<canon(b)?-1:canon(a)>canon(b)?1:0);
 return {schema:SCHEMA,status:issues.length?'HOLD':'READY',file_count:rows.size,files:ordered,topological_order:order,issues,graph_sha256:sha(ordered),graph_complete:!issues.length,runtime_llm_calls:0,external_actions:0};
}
export class Builder {
 #cache=new Map();
 build(files,forceFull=false){
  const graph=index(files);
  if(graph.status!=='READY')return {status:'HOLD',graph,executed:[],cache_hits:[],output_sha256:null,runtime_llm_calls:0,external_actions:0};
  const rows=new Map(graph.files.map(r=>[r.path,r])),out=new Map(),executed=[],hits=[];
  for(const p of graph.topological_order){
   const r=rows.get(p),deps=r.deps.map(d=>({path:d,artifact_sha256:out.get(d).artifact_sha256}));
   const key=sha({domain:SCHEMA,path:p,source_sha256:r.source_sha256,deps,modulus:MOD}),old=forceFull?null:this.#cache.get(p);
   let item;if(old&&old.key===key&&old.artifact_sha256===sha(old.artifact)&&old.artifact.path===p){item=old;hits.push(p)}
   else{const value=(r.base+r.deps.reduce((sum,d)=>sum+out.get(d).artifact.value,0))%MOD;
    const artifact={schema:SCHEMA,path:p,language:r.language,source_sha256:r.source_sha256,dependencies:deps,value};
    item={key,artifact,artifact_sha256:sha(artifact)};executed.push(p)}
   out.set(p,item);
  }
  this.#cache=out;
  const manifest=[...out.keys()].sort().map(p=>({path:p,artifact_sha256:out.get(p).artifact_sha256,value:out.get(p).artifact.value}));
  return {status:'PASS',graph_sha256:graph.graph_sha256,file_count:rows.size,executed,cache_hits:hits,output_manifest:manifest,output_sha256:sha(manifest),cache_scope:'private_process_local_only',runtime_llm_calls:0,external_actions:0};
 }
}
export function run(n,d){
 if(n===INDEX){if(!exact(d,['files']))fail('invalid index input');return seal(index(d.files))}
 if(n!==BUILD||!exact(d,['before','after']))fail('invalid build input');
 const b=new Builder(),base=b.build(d.before);
 if(base.status!=='PASS')return seal({status:'HOLD',reason:'baseline_invalid',build:base,runtime_llm_calls:0,external_actions:0});
 const inc=b.build(d.after),cold=new Builder().build(d.after,true),ok=inc.status==='PASS'&&cold.status==='PASS'&&inc.output_sha256===cold.output_sha256;
 return seal({status:ok?'PASS':'HOLD',incremental:inc,fresh:cold,parity:ok,runtime_llm_calls:0,external_actions:0});
}
