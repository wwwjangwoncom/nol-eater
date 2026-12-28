import {mergeModelStars} from './model_geometric_projection.mjs'
import {sha} from './registry_lod_sync.mjs'
const req=(x,m='invalid unified projection')=>{if(!x)throw Error(m)}
const sort=(a,b)=>a<b?-1:a>b?1:0
const center=[640,430]
export function composeUniverse(registry,manifest,plugin,resource=null){
 const merged=mergeModelStars(registry,manifest,plugin),metadata={...merged.metadata},ns=[...merged.snapshot.nodes],es=[...merged.snapshot.edges],ids=new Set(ns.map(n=>n.id)),edgeIds=new Set(es.map(e=>e.id))
 for(const n of resource?.lod_snapshot?.nodes||[]){req(!ids.has(n.id),'duplicate resource identity');ids.add(n.id);ns.push(n);metadata[n.id]=resource.metadata[n.id];req(metadata[n.id]?.kind==='resource','resource metadata absent')}
 for(const e of resource?.lod_snapshot?.edges||[]){req(!edgeIds.has(e.id)&&ids.has(e.from)&&ids.has(e.to),'duplicate or dangling resource edge');edgeIds.add(e.id);es.push(e)}
 const registryIds=new Set(registry.nodes.map(n=>n.id)),pluginIds=new Set(plugin.nodes.map(n=>n.id)),groups=new Map()
 for(const n of ns){const meta=metadata[n.id];let group
  if(registryIds.has(n.id))group=n.group
  else if(pluginIds.has(n.id))group='plugin fixture'
  else if(meta?.kind==='provider')group='AI '+meta.id
  else if(meta?.kind==='model'||meta?.kind==='assignment')group='AI '+meta.provider
  else if(meta?.kind==='resource')group='resource '+meta.provider
  else throw Error('Unknown node role')
  if(!groups.has(group))groups.set(group,[])
  groups.get(group).push(n)
 }
 const registryGroups=[...new Set(registry.nodes.map(n=>n.group))].sort(sort),extras=[...groups.keys()].filter(g=>!registryGroups.includes(g)).sort(sort)
 const domains=[],layout=[],outer=Math.ceil(registryGroups.length*2/3),inner=registryGroups.length-outer
 function domain(group,x,y,extra){
  const members=groups.get(group).sort((a,b)=>sort(a.id,b.id)),provider=members.find(n=>metadata[n.id]?.kind==='provider')
  domains.push({id:'domain.'+sha(group).slice(0,32),group,x,y,count:members.length,members:members.map(n=>n.id)})
  if(provider)layout.push({...provider,x,y,z:0})
  const orbit=members.filter(n=>n!==provider)
  if(!extra){for(let i=0;i<orbit.length;i++){const a=-Math.PI/2+i*2*Math.PI/orbit.length,r=orbit.length===1?0:60;layout.push({...orbit[i],x:x+Math.round(Math.cos(a)*r),y:y+Math.round(Math.sin(a)*r),z:0})}return}
  // Bounded spatial rings for actual model/resource/receipt nodes. Single members preserve center.
  let k=0,ring=0
  while(k<orbit.length){ring++;const cap=orbit.length<=10?10:ring===1?8:ring===2?17:ring*12,slots=Math.min(orbit.length-k,cap),radius=orbit.length===1&&!provider?0:175*ring
   for(let j=0;j<slots;j++){const a=-Math.PI/2+j*2*Math.PI/slots+(ring%2?0:Math.PI/slots);layout.push({...orbit[k++],x:x+Math.round(Math.cos(a)*radius),y:y+Math.round(Math.sin(a)*radius),z:0})}
  }
 }
 for(let i=0;i<registryGroups.length;i++){const out=i<outer,n=out?outer:inner,j=out?i:i-outer,a=-Math.PI/2+j*2*Math.PI/n+(out?0:Math.PI/Math.max(1,n));domain(registryGroups[i],Math.round(center[0]+Math.cos(a)*(out?500:245)),Math.round(center[1]+Math.sin(a)*(out?335:155)),false)}
 const maxExtra=Math.max(1,...extras.map(g=>groups.get(g).length)),extraRings=maxExtra<=10?1:maxExtra<=25?2:3,radius=175*extraRings,rx=Math.max(1250,extras.length*(2*radius+180)/(2*Math.PI)),ry=Math.max(960,rx*.8)
 for(let i=0;i<extras.length;i++){const a=-Math.PI/2+i*2*Math.PI/extras.length;domain(extras[i],Math.round(center[0]+Math.cos(a)*rx),Math.round(center[1]+Math.sin(a)*ry),true)}
 req(layout.length===ns.length&&domains.reduce((s,d)=>s+d.count,0)===ns.length,'layout lost members')
 // Existing logical identity and receipt edges remain unchanged; positions only presentation.
 const maxX=Math.max(...layout.map(n=>Math.abs(n.x-center[0])))+200,maxY=Math.max(...layout.map(n=>Math.abs(n.y-center[1])))+200
 return {snapshot:{revision:1,nodes:layout,edges:es},metadata,domains,universe:{minX:center[0]-maxX,maxX:center[0]+maxX,minY:center[1]-maxY,maxY:center[1]+maxY,minZ:-80,maxZ:80},providerIds:merged.providerIds,modelIds:merged.modelIds}
}
