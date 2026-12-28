import {composeUniverse} from './radial_unified_layout.mjs'
import {RegistryLodIndex,registrySnapshot,viewDelta,sha} from './registry_lod_sync.mjs'
import {sha256Hex} from './sha256_preview.mjs'
const $=id=>document.getElementById(id),svg=$('graph'),NS='http://www.w3.org/2000/svg'
const fixture=await(await fetch('./registry_preview_fixture.json',{cache:'no-store'})).json()
const raw=registrySnapshot(fixture.registry),plugin=fixture.plugin
const demoRaw=raw.nodes.find(n=>n.id==='demo.double.v1')
if(!demoRaw||sha256Hex(fixture.demo.source)!==demoRaw.source_sha256||fixture.demo.receipt.node_id!==demoRaw.id||fixture.demo.receipt.result.value!==14||sha256Hex(String(fixture.demo.receipt.result.value))!==fixture.demo.receipt.result_sha256)throw Error('Public demo proof mismatch')
if(plugin.snapshot.nodes.length!==2||plugin.snapshot.edges.length!==1||plugin.receipt.receipts[0].output_sha256!==plugin.receipt.receipts[1].input_sha256||plugin.snapshot.edges[0].from!==plugin.receipt.receipts[0].node_id||plugin.snapshot.edges[0].to!==plugin.receipt.receipts[1].node_id||plugin.snapshot.edges[0].source_sha256!==plugin.receipt.manifest_sha256)throw Error('Plugin fixture evidence mismatch')
function el(name,attrs={},text=null){const e=document.createElementNS(NS,name);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==null)e.textContent=text;return e}
async function readSealed(name,kind){
 try{const r=await fetch(name,{cache:'no-store'});if(!r.ok)return null;const m=await r.json();const {result_sha256,...value}=m;if(sha(value)!==result_sha256||value.extra_llm_calls!==0||value.external_actions!==0)throw Error('Local manifest integrity');return m}catch{return null}
}
const modelManifest=await readSealed('./model_manifest.local.json','model'),resourceManifest=await readSealed('./resource_manifest.local.json','resource');
const unified=composeUniverse(raw,modelManifest??{providers:[],assignments:[],result_sha256:'0'.repeat(64)},plugin.snapshot,resourceManifest)
const {snapshot:registryGraph,metadata,domains,universe,providerIds,modelIds}=unified
const registryIndex=new RegistryLodIndex(registryGraph),demo=registryIndex.nodes.get(demoRaw.id),demoDomain=domains.find(g=>g.members.includes(demo.id))
const near=(n,r=180)=>({minX:Math.floor(n.x-r),maxX:Math.ceil(n.x+r),minY:Math.floor(n.y-r*.68),maxY:Math.ceil(n.y+r*.68),minZ:-80,maxZ:80})
function memberBounds(ids,pad=60){const ns=ids.map(id=>registryIndex.nodes.get(id)).filter(Boolean);return {minX:Math.min(...ns.map(n=>n.x))-pad,maxX:Math.max(...ns.map(n=>n.x))+pad,minY:Math.min(...ns.map(n=>n.y))-pad,maxY:Math.max(...ns.map(n=>n.y))+pad,minZ:-80,maxZ:80}}
const pluginBounds=memberBounds(plugin.snapshot.nodes.map(n=>n.id))
let graph='unified',index=registryIndex,zoom=.2,bounds=universe,selected=[],overview=true,current=null,scene=null
let view=[universe.minX,universe.minY,universe.maxX-universe.minX,universe.maxY-universe.minY],animation=0,animating=false
const base=el('g',{id:'baseLayer'}),edges=el('g',{id:'edgeLayer'}),nodes=el('g',{id:'nodeLayer'})
svg.append(base,edges,nodes)
const dom=new Map(),edgedom=new Map()
function camera(target,duration=560){
 const start=[...view],t0=performance.now(),seq=++animation;animating=true
 function step(t){if(seq!==animation)return;const u=Math.min(1,(t-t0)/duration),e=u*u*(3-2*u);view=start.map((v,i)=>v+(target[i]-v)*e);svg.setAttribute('viewBox',view.join(' '));if(u<1)requestAnimationFrame(step);else{animating=false;if(window.previewState)window.previewState.animation_state='settled'}}
 requestAnimationFrame(step)
}
const cameraBox=b=>[b.minX,b.minY,b.maxX-b.minX,b.maxY-b.minY]
function clearScene(){base.replaceChildren();edges.replaceChildren();nodes.replaceChildren();dom.clear();edgedom.clear();current=null}
function overviewScene(){
 clearScene();const cx=Math.round((universe.minX+universe.maxX)/2),cy=Math.round((universe.minY+universe.maxY)/2);const orbitX=(universe.maxX-universe.minX)*.42,orbitY=(universe.maxY-universe.minY)*.42;base.append(el('ellipse',{class:'orbit',cx,cy,rx:orbitX,ry:orbitY}),el('ellipse',{class:'orbit',cx,cy,rx:orbitX*.55,ry:orbitY*.55}))
 for(const g of domains){base.append(el('line',{class:'containment',x1:cx,y1:cy,x2:g.x,y2:g.y,'data-relation':'visual-containment'}))}
 const hub=el('g',{class:'hub'});hub.append(el('circle',{cx,cy,r:70}),el('text',{x:cx,y:cy-1},'NOL'),el('text',{x:cx,y:cy+22,class:'sub'},registryGraph.nodes.length+' SOURCE NODES'));base.append(hub)
 for(const g of domains){const d=el('g',{class:'domain','data-domain-id':g.id,transform:'translate('+g.x+' '+g.y+')',role:'button',tabindex:0})
  d.append(el('title',{},g.group),el('rect',{x:-66,y:-26,width:132,height:52,'data-overview-label':'true'}),el('text',{class:'name',x:0,y:-2},g.group.length>15?g.group.slice(0,15).toUpperCase()+'...':g.group.toUpperCase()),el('text',{class:'number',x:0,y:16},g.count+' node'+(g.count===1?'':'s')))
  d.addEventListener('click',()=>enterDomain(g));d.addEventListener('keydown',e=>{if(e.key==='Enter')enterDomain(g)});nodes.append(d)}
}
function setDetails(){
 const item=current?.inspector?.[0];for(const k of ['ports','code','output','showPorts','showCode','showResult'])$(k).hidden=true
 if(current?.items?.some(x=>plugin.snapshot.nodes.some(n=>n.id===x.id))&&!item){$('feature').textContent='Connect & Run in place';$('status').textContent='Two actual local CLI tools · one verified connection. Recorded synthetic execution receipt, not a live installation.';return}
 if(!item){$('feature').textContent=overview?'One universe. Many roles.':'Explore the functions';$('status').textContent=overview?registryGraph.nodes.length+' source nodes in '+domains.length+' semantic domains. '+modelIds.length+' actual listed AI models; '+(resourceManifest?.lod_snapshot?.nodes?.length||0)+' redacted resource references; '+plugin.snapshot.nodes.length+' plugin fixture nodes. Spokes are visual containment only.':'Select a real node. Zoom closer to inspect its recorded metadata.';return}
 const meta=metadata[item.id];if(meta){$('feature').textContent=meta.id||meta.label||meta.job_id||item.label;$('status').textContent=JSON.stringify(meta,null,2);if(meta.kind==='model'&&(!modelManifest||Date.now()-modelManifest.as_of>300000))$('status').textContent+='\nHistorical catalog: current eligibility HOLD';return}
 $('feature').textContent=item.detail.function_name;$('status').textContent='Source SHA-256 · '+item.source_sha256
 $('showPorts').hidden=false;if(item.id===demo.id){$('showCode').hidden=false;$('showResult').hidden=false}
}
function leaf(item){let g=dom.get(item.id);if(!g){g=el('g',{class:item.kind==='leaf'?'leaf-node':'tile','data-id':item.id,'data-kind':item.kind})
 if(item.kind==='leaf'){g.dataset.role=metadata[item.id]?.kind||'registry';g.append(el('title',{},item.label),el('line',{class:'label-leader',hidden:''}),el('circle',{r:17}),el('text',{x:0,y:34,'data-leaf-label':'true'},item.label));g.addEventListener('click',()=>{selected=[g.__item.id];zoom=1.8;bounds=near(index.nodes.get(g.__item.id),150);render(true);setDetails()})}
 else{g.append(el('rect',{x:-50,y:-20,width:100,height:40}),el('text',{y:5},item.label));g.addEventListener('click',()=>{zoom=1.8;bounds=near(g.__item,120);render(true);setDetails()})}
 nodes.append(g);dom.set(item.id,g)}g.__item=item;g.setAttribute('transform','translate('+item.x+' '+item.y+')');g.dataset.selected=String(selected.includes(item.id))}
function layoutLeafLabels(items){
 const leaves=items.filter(x=>x.kind==='leaf').map(x=>({item:x,g:dom.get(x.id)})).filter(x=>x.g)
 if(leaves.length<=1){
  for(const {g} of leaves){
   const t=g.querySelector('text[data-leaf-label]'),l=g.querySelector('.label-leader')
   if(t){t.setAttribute('x','0');t.setAttribute('y','34');t.style.textAnchor='middle'}
   if(l)l.setAttribute('hidden','')
  }
  return null
 }
 if(leaves.length===2){
  const defs=leaves.map(({item,g})=>{
   const t=g.querySelector('text[data-leaf-label]'),l=g.querySelector('.label-leader')
   t.setAttribute('x','0');t.setAttribute('y','34');t.style.textAnchor='middle'
   if(l)l.setAttribute('hidden','')
   const bb=t.getBBox(),w=bb.width||item.label.length*7.5,h=bb.height||16
   return {x1:item.x-w/2,y1:item.y+34-h*.8,x2:item.x+w/2,y2:item.y+34+h*.25}
  })
  const [a,b]=defs
  if(!(a.x1<b.x2+8&&a.x2>b.x1-8&&a.y1<b.y2+5&&a.y2>b.y1-5))return null
 }
 const prov=leaves.find(x=>metadata[x.item.id]?.kind==='provider')
 const cx=prov?prov.item.x:leaves.reduce((s,x)=>s+x.item.x,0)/leaves.length
 const cy=prov?prov.item.y:leaves.reduce((s,x)=>s+x.item.y,0)/leaves.length
 const maxR=Math.max(1,...leaves.map(x=>Math.hypot(x.item.x-cx,x.item.y-cy)))
 const circles=leaves.map(({item})=>({x1:item.x-21,y1:item.y-21,x2:item.x+21,y2:item.y+21}))
 const placed=[]
 const hit=(b,boxes,px=8,py=5)=>boxes.some(o=>b.x1<o.x2+px&&b.x2>o.x1-px&&b.y1<o.y2+py&&b.y2>o.y1-py)
 const order=[...leaves].sort((a,b)=>{
  const da=Math.hypot(a.item.x-cx,a.item.y-cy),db=Math.hypot(b.item.x-cx,b.item.y-cy)
  if(da<10&&db>=10)return -1;if(db<10&&da>=10)return 1
  if(Math.abs(da-db)>30)return db-da
  return Math.atan2(a.item.y-cy,a.item.x-cx)-Math.atan2(b.item.y-cy,b.item.x-cx)
 })
 let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity
 const expand=(x1,y1,x2,y2)=>{minX=Math.min(minX,x1);maxX=Math.max(maxX,x2);minY=Math.min(minY,y1);maxY=Math.max(maxY,y2)}
 for(const {item} of leaves)expand(item.x-22,item.y-22,item.x+22,item.y+22)
 for(const {item,g} of order){
  const t=g.querySelector('text[data-leaf-label]'),l=g.querySelector('.label-leader')
  if(!t)continue
  t.setAttribute('x','0');t.setAttribute('y','0');t.style.textAnchor='start'
  const bb=t.getBBox(),w=bb.width||item.label.length*7.5,h=bb.height||16
  const dx=item.x-cx,dy=item.y-cy,dist=Math.hypot(dx,dy),ang=dist<10?Math.PI/2:Math.atan2(dy,dx)
  const cos=Math.cos(ang),sin=Math.sin(ang)
  const makeBox=(lx,ly,anchor)=>{
   const gx=item.x+lx,gy=item.y+ly
   const x1=anchor==='start'?gx:anchor==='end'?gx-w:gx-w/2
   return {x1,y1:gy-h*.8,x2:x1+w,y2:gy+h*.25,lx,ly,anchor}
  }
  const cands=[]
  if(dist<10){
   cands.push(makeBox(0,34,'middle'),makeBox(0,-24,'middle'),makeBox(26,5,'start'),makeBox(-26,5,'end'))
  }else{
   const sideAnchor=cos>0.22?'start':cos<-0.22?'end':'middle'
   const baseR=sideAnchor==='middle'?(sin<0?28:34):24
   // 1. Direct radial placement near node
   cands.push(makeBox(Math.round(cos*baseR),Math.round(sin*baseR+(sideAnchor==='middle'?0:4)),sideAnchor))
   // 2. Vertical nudges near node
   for(const step of [20,-20,40,-40,60,-60])cands.push(makeBox(Math.round(cos*(baseR+8)),Math.round(sin*baseR+step+4),sideAnchor))
   // 3. Outer leader-line ring placement along same angle (and slight angle offsets)
   const outerR=maxR+48-dist
   if(outerR>30){
    for(const extra of [0,26,54,84]){
     for(const da of [0,0.06,-0.06,0.12,-0.12]){
      const a2=ang+da,c2=Math.cos(a2),s2=Math.sin(a2)
      const anc=c2>0.18?'start':c2<-0.18?'end':'middle'
      const rx=Math.round((maxR+48+extra)*c2-dx),ry=Math.round((maxR+48+extra)*s2-dy+(anc==='middle'?(s2<0?-4:12):4))
      cands.push(makeBox(rx,ry,anc))
     }
    }
   }
   // 4. Fallback radial + vertical sweep
   for(let ringStep=1;ringStep<=10;ringStep++){
    const off=baseR+ringStep*24
    for(const vy of [0,22,-22,44,-44,66,-66])cands.push(makeBox(Math.round(cos*off),Math.round(sin*off+vy+4),sideAnchor))
   }
  }
  let chosen=cands[0]
  for(const c of cands){if(!hit(c,placed,10,6)&&!hit(c,circles,4,4)){chosen=c;break}}
  placed.push(chosen)
  t.setAttribute('x',String(chosen.lx));t.setAttribute('y',String(chosen.ly));t.style.textAnchor=chosen.anchor
  expand(chosen.x1,chosen.y1,chosen.x2,chosen.y2)
  const ld=Math.hypot(chosen.lx,chosen.ly)
  if(l&&ld>36){
   const u=19/ld,ex=chosen.anchor==='start'?chosen.lx-4:chosen.anchor==='end'?chosen.lx+4:chosen.lx,ey=chosen.ly-4
   l.setAttribute('x1',String(Math.round(chosen.lx*u)));l.setAttribute('y1',String(Math.round(chosen.ly*u)))
   l.setAttribute('x2',String(Math.round(ex)));l.setAttribute('y2',String(Math.round(ey)))
   l.removeAttribute('hidden')
  }else if(l){l.setAttribute('hidden','')}
 }
 const pad=38
 return [Math.floor(minX-pad),Math.floor(minY-pad),Math.ceil(maxX-minX+pad*2),Math.ceil(maxY-minY+pad*2)]
}
function line(e){let n=edgedom.get(e.id);if(!n){n=el('line',{class:'graph-edge','data-edge-id':e.id,'data-relation':e.kind});edges.append(n);edgedom.set(e.id,n)}return n}
function render(animate=false){
 const t=performance.now(),next=index.query({bounds,zoom,selected_ids:selected})
 if(overview){
  const covered=next.items.reduce((a,x)=>a+x.count,0)
  if(covered!==registryGraph.nodes.length||domains.reduce((a,g)=>a+g.count,0)!==covered)throw Error('Overview count mismatch')
  if(scene!=='overview')overviewScene();scene='overview'
  current=next;$('stageBadge').textContent='UNIVERSE | '+domains.length+' DOMAINS';$('stageLegend').textContent='Dashed spokes: visual containment · not execution'
  window.previewState={graph,mode:'constellations',visible:domains.map(g=>g.id),count:covered,total:next.total_nodes,edges:0,provider_count:providerIds.length,model_count:modelIds.length,resource_count:resourceManifest?.lod_snapshot?.nodes?.length||0,overview_label_count:domains.length,leaf_label_count:0,metrics:next.metrics,view_sha256:next.view_sha256,selected:null,coverage:next.coverage,animation_state:animating?'moving':'settled'}
 }else{
  if(scene!==graph+':detail'){clearScene();scene=graph+':detail'}
  const delta=current?viewDelta(current,next):{items:{upsert:next.items,remove:[]},edges:{upsert:next.edges,remove:[]}}
  for(const k of delta.items.remove){dom.get(k)?.remove();dom.delete(k)}for(const x of delta.items.upsert)leaf(x)
  for(const x of next.items){const e=dom.get(x.id);if(e)e.dataset.selected=String(selected.includes(x.id))}
  for(const k of delta.edges.remove){edgedom.get(k)?.remove();edgedom.delete(k)}
  const pos=new Map(next.items.map(x=>[x.id,x]));let count=0,containment=0,execution=0
  for(const e of next.edges){const a=pos.get(e.from),b=pos.get(e.to);if(!a||!b)continue;const n=line(e);for(const [k,v] of Object.entries({x1:a.x,y1:a.y,x2:b.x,y2:b.y}))n.setAttribute(k,v);count++;if(['catalog_contains','CONTAINS_REFERENCE'].includes(e.kind))containment++;else execution++}
  const framedBox=layoutLeafLabels(next.items)
  current=next;$('stageBadge').textContent=execution>0?'CONNECT & RUN · VERIFIED LOCAL FIXTURE':next.detail_limited?'DENSE VIEW · ZOOM CLOSER':zoom>=1.55?'FUNCTION · PORTS · SOURCE PROOF':'DOMAIN · REAL FUNCTIONS';$('stageLegend').textContent=execution>0?'Solid line = verified execution or attachment; dashed = containment':next.detail_limited?'Whole intersecting tiles; counts may include offscreen members':'Real registered identities · exact bounded viewport'
  window.previewState={graph,mode:next.mode,visible:next.items.map(x=>x.id),count:next.items.reduce((a,x)=>a+(x.count||1),0),total:next.total_nodes,edges:count,containment_edges:containment,execution_edges:execution,provider_count:providerIds.length,model_count:modelIds.length,resource_count:resourceManifest?.lod_snapshot?.nodes?.length||0,overview_label_count:0,leaf_label_count:next.items.filter(x=>x.kind==='leaf').length,detail_limited:next.detail_limited,metrics:next.metrics,view_sha256:next.view_sha256,selected:next.inspector[0]?.id??null,coverage:next.coverage,animation_state:animating?'moving':'settled'}
  const targetBox=framedBox||cameraBox(bounds)
  if(animate){camera(targetBox);window.previewState.animation_state='moving'}else if(!animating){view=targetBox;svg.setAttribute('viewBox',view.join(' '))}
 }
 if(overview){if(animate){camera(cameraBox(bounds));window.previewState.animation_state='moving'}else if(!animating){view=cameraBox(bounds);svg.setAttribute('viewBox',view.join(' '))}}
 $('metrics').textContent=window.previewState.count+' visible members · '+window.previewState.edges+' visible relationships · '+next.metrics.nodes_visited+' leaf visits · '+next.coverage+' · '+(performance.now()-t).toFixed(1)+' ms · runtime LLM 0'
}
function enterDomain(g){graph='unified';index=registryIndex;overview=false;selected=[];zoom=1;bounds=memberBounds(g.members);render(true);setDetails()}
$('overview').onclick=()=>{graph='unified';index=registryIndex;overview=true;zoom=.2;bounds=universe;selected=[];render(true);setDetails()}
$('demoZoom').onclick=()=>enterDomain(demoDomain)
$('pluginZoom').onclick=()=>{graph='unified';index=registryIndex;overview=false;selected=[];zoom=1.8;bounds=pluginBounds;render(true);setDetails()}
$('detailZoom').onclick=()=>{graph='unified';index=registryIndex;overview=false;selected=[demo.id];zoom=1.8;bounds=near(demo,140);render(true);setDetails()}
$('showPorts').onclick=()=>{$('ports').hidden=false;$('portsValue').textContent=JSON.stringify(current.inspector[0].detail.ports,null,2)}
$('showCode').onclick=()=>{if(current.inspector[0]?.id!==demo.id)return;$('code').hidden=false;$('codeValue').textContent=fixture.demo.source}
$('showResult').onclick=()=>{if(current.inspector[0]?.id!==demo.id)return;$('output').hidden=false;$('result').textContent=JSON.stringify(fixture.demo.receipt.result,null,2);$('sha').textContent='SHA-256 '+fixture.demo.receipt.result_sha256+' · actual local CLI receipt · runtime LLM '+fixture.demo.receipt.extra_llm_calls}
svg.addEventListener('wheel',e=>{e.preventDefault();if(overview){enterDomain(demoDomain);return}zoom=Math.max(.65,Math.min(5,zoom*Math.exp(-e.deltaY/500)));const center=selected.length?index.nodes.get(selected[0]):demoDomain;bounds=near(center,Math.max(65,260/zoom));render(true);setDetails()},{passive:false})
$('modelZoom').onclick=()=>{const d=domains.find(g=>g.members.some(id=>modelIds.includes(id)));if(d)enterDomain(d)};render();setDetails();window.previewReady=true
