import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {performance} from 'node:perf_hooks'
const WORKFLOW_PIN='8594d36bba40400b7b9b1af6cb1454c871e563854ad74464f6b25acb63223838'
const CORE_PIN='7ffe6a9d13cdcea162cd869b74b16a1c599dadbb62452526bea87c054f22b679'

const registryPath=path.join(path.dirname(fileURLToPath(import.meta.url)),'registry.json')
const PIN='112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87'
const sha=value=>crypto.createHash('sha256').update(value).digest('hex')
const fileHash=bytes=>sha(bytes.toString('utf8').replace(/\r\n/g,'\n'))
const fail=(code,message)=>{throw Object.assign(new Error(message),{code})}
const srcRoot=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..')
function verifyCore(){
 const entries=[]
 for(const dir of ['engine','universe']){
  for(const name of fs.readdirSync(path.join(srcRoot,dir)).filter(x=>/\.(?:js|mjs|cjs)$/.test(x)).sort()){
   const rel='src/'+dir+'/'+name
   entries.push(rel+'\0'+fileHash(fs.readFileSync(path.join(srcRoot,dir,name)))+'\n')
  }
 }
 if(sha(entries.join(''))!==CORE_PIN)fail('INTEGRITY','Pinned execution core SHA-256 mismatch')
}
function registry(){
 verifyCore()
 const raw=fs.readFileSync(registryPath)
 if(fileHash(raw)!==PIN)fail('INTEGRITY','Pinned registry SHA-256 mismatch')
 const data=JSON.parse(raw.toString('utf8'))
 if(data.format!=='nol-cli-registry/1'||!Array.isArray(data.nodes))fail('INTEGRITY','Invalid registry format')
 const ids=new Set()
 for(const n of data.nodes){
  if(!n||typeof n.id!=='string'||ids.has(n.id)||!n.id.match(/^demo\.[a-z_]+\.v1$/))fail('INTEGRITY','Invalid node ID')
  ids.add(n.id)
  if(Object.values(n.capabilities||{}).some(Boolean))fail('INTEGRITY','Node requires forbidden capabilities')
  if(typeof n.source!=='string'||typeof n.inputSource!=='string')fail('INTEGRITY','Missing pinned source')
 }
 return data
}
function get(id){
 const data=registry()
 const node=data.nodes.find(n=>n.id===id)
 if(!node)fail('UNKNOWN_NODE','Node is not in the pinned registry')
 return {data,node}
}
function describe(n){
 return {id:n.id,name:n.name,description:n.description,universe:'NOL-EATER CLI verified examples',version:n.version,ports:n.ports,contracts:{input:n.ports.input,output:n.ports.output},source_sha256:sha(n.source),capabilities:n.capabilities}
}
export function nolList(){return {registry_sha256:PIN,universe:'NOL-EATER CLI verified examples',nodes:registry().nodes.map(describe)}}
export function nolInspect(id){return describe(get(id).node)}
function validateInput(n,input){
 if(!input||typeof input!=='object'||Array.isArray(input))fail('SCHEMA','Input must be an object')
 const keys=Object.keys(input)
 if(keys.length!==2||!keys.includes('version')||!keys.includes('value'))fail('SCHEMA','Input requires only version and value')
 if(input.version!==n.version)fail('VERSION','Input version does not match the pinned contract')
 if(typeof input.value!=='number'||!Number.isFinite(input.value))fail('SCHEMA','Value must be a finite number')
 if(keys.some(k=>k==='__proto__'||k==='constructor'||k==='prototype'))fail('SCHEMA','Forbidden key')
}
function canonical(value){
 if(value===null||typeof value!=='object')return JSON.stringify(value)
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']'
 return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}'
}
export async function nolResolve(workflow,requestedId='auto'){
 const p=path.join(path.dirname(fileURLToPath(import.meta.url)),'workflow_reuse.mjs')
 if(fileHash(fs.readFileSync(p))!==WORKFLOW_PIN)fail('INTEGRITY','Pinned workflow routing source SHA-256 mismatch')
 const verifiedIds=new Set(registry().nodes.map(n=>n.id))
 const {resolveWorkflow}=await import('./workflow_reuse.mjs')
 return resolveWorkflow(workflow,verifiedIds,requestedId)
}
export async function nolRun(id,input,workflow){
 let resolution=null
 if(workflow!==undefined){
  resolution=await nolResolve(workflow,id)
  if(!resolution.node_id)return {status:'BUILD_REQUIRED',result:null,node_suggestion:resolution.node_suggestion,workflow_resolution:resolution,extra_llm_calls:0}
  id=resolution.node_id
 }
 const {node:n}=get(id)
 validateInput(n,input)
 const {UniverseStore}=await import('../universe/universe.mjs')
 const universe=new UniverseStore({graphMode:'geometry',name:'NOL-EATER CLI verified examples'})
 const ingressId=n.id+'.input'
 await universe.createNode({id:ingressId,name:n.name+' input',source:n.inputSource,kind:'program'})
 await universe.createNode({id:n.id,name:n.name,source:n.source,kind:'program'})
 await universe.connectNodes(ingressId,n.id,'pipe',{program:'main'})
 const started=performance.now()
 const out=await universe.runGeometry(ingressId,{input,program:'main',grant:[],useCache:false,persistState:false,useRust:false})
 const duration_ms=Math.round((performance.now()-started)*1000)/1000
 const value=out.result
 if(typeof value!=='number'||!Number.isFinite(value))fail('RESULT','Result is not a finite number')
 const result={node_id:id,result:{type:'number',value},result_sha256:sha(canonical(value)),duration_ms,backend:out.backend,extra_llm_calls:0}
 return resolution?{...result,node_suggestion:null,workflow_resolution:resolution}:result
}
export function errorObject(e){return {error:{code:e?.code||'EXECUTION',message:String(e?.message||e)}}}
