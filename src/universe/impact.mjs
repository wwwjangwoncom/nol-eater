// Session-local verified snapshot cache. Effects never reach workspace files.
import {createHash} from 'node:crypto'
import {UniverseStore} from './universe.mjs'
import {inspectBundle,stageGraph} from './address_bundle.mjs'
import {handleMediaBridge} from './media_cluster.mjs'
import {localHost,nolVM} from '../engine/runtime.mjs'
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
const allowed=new Map([['media.image','generate'],['media.video','animate_svg'],['media.audio','melody']])
const grant=[...allowed.keys(),'media.write']
const fail=m=>{throw Error('NOL_VERIFY: '+m)}
async function run(data){
 const u=new UniverseStore({graphMode:'geometry'})
 u.loadJSON(data,{trustRoleConfirm:false})
 const roots=data.nodes.filter(n=>n.kind==='program')
 if(roots.length!==1)fail('one entry required')
 if(Object.keys(data.state||{}).length)fail('state requires separate verification')
 for(const n of data.nodes){
  const a=n.analysis
  if(!['program','part','skill'].includes(n.kind)||Object.keys(a.imports||{}).length||a.events?.length||
     a.caps.some(cap=>!grant.includes(cap))||/\b(put|emit|wait|state|mail|table|parallel|random|now)\s*\(/.test(n.source))fail('unsupported dependency at '+n.name)
 }
 const media=[]
 const host={scalar:localHost(nolVM).scalar,async bridge(cap,arg){
  if(cap==='media.write'){
   if(!arg?.media?.dataUrl||typeof arg.path!=='string')fail('invalid output')
   if(media.some(([p])=>p===arg.path))fail('ambiguous output path')
   media.push([arg.path,hash(arg.media.dataUrl)])
   return {bytes:arg.media.bytes,path:arg.path}
  }
  if(!allowed.has(cap)||arg?.op!==allowed.get(cap))fail('unsupported effect '+cap)
  return handleMediaBridge(cap,arg)
 }}
 const r=await u.runGeometry(roots[0].id,{host,grant,useCache:false,useRust:false,persistState:false})
 if(r.chain.length!==data.nodes.length)fail('disconnected graph')
 return {output:hash(r.result),media:media.sort((a,b)=>a[0].localeCompare(b[0])),grade:r.result?.grade??null}
}
export function createVerifier(){
 let cache=new Map(),previous=new Map()
 return async function verify({packet,digest,change,force=false}){
  const t=performance.now(),info=await inspectBundle(packet)
  if(info.digest!==digest)fail('preview changed')
  if(change&&(!Object.hasOwn(packet.sources,change.address)||typeof change.source!=='string'||!change.source.trim()))fail('invalid edit')
  const next=new Map(),selected=new Map(),rows=[]
  let touched=0
  // Only commit memoized evidence when every graph has succeeded.
  for(const {file} of info.items){
   const g=packet.graphs[file]
   const targets=change?g.nodes.filter(n=>n.address===change.address):[]
   const key=hash([g,g.versionStore.map(k=>packet.sources[k]),targets.length?change:null])
   let proof=!force&&cache.get(key)
   const reused=!!proof
   if(!reused){
    let data=await stageGraph(packet,file,digest)
    if(targets.length){
     const fork=new UniverseStore({graphMode:'geometry'})
     fork.loadJSON(data,{trustRoleConfirm:false})
     for(const n of targets){
      if(n.locked)fail('locked star '+n.id)
      await fork.updateNode(n.id,{source:change.source},{actor:'user',recordUndo:false})
     }
     data=fork.toJSON()
    }
    proof=await run(data)
   }
   touched+=targets.length
   const old=previous.get(file)
   const diff=old?proof.media.filter(([p,h])=>!old.media.some(([q,k])=>p===q&&h===k)).length+old.media.filter(([p])=>!proof.media.some(([q])=>p===q)).length:null
   rows.push({file,reused,edited:targets.length,changed:old?hash(old)!==hash(proof):null,mediaChanges:diff,proof:hash(proof),grade:proof.grade})
   selected.set(file,proof);next.set(key,proof)
  }
  if(change&&!touched)fail('unused address')
  for(const [k,v] of cache)if(next.size<512&&!next.has(k))next.set(k,v)
  cache=next;previous=selected
  return {rows,runs:rows.filter(x=>!x.reused).length,touched,ms:performance.now()-t}
 }
}
