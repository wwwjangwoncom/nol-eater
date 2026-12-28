const $=id=>document.getElementById(id)
const displayName=n=>n?.tags?.includes('example')?window.nolI18n.t(n.name):n.name

// Incremental 3D Spatial Grid for O(|visible|) rendering without scanning all nodes (H72/H74)
class ClientSpatialGrid{
 constructor(cellSize=160){
  this.cellSize=cellSize
  this.cells=new Map()
  this.nodeCell=new Map()
 }
 clear(){this.cells.clear();this.nodeCell.clear()}
 upsert(node){
  const s=this.cellSize
  const cx=Math.floor((Number(node.x)||0)/s)
  const cy=Math.floor((Number(node.y)||0)/s)
  const cz=Math.floor((Number(node.z)||0)/s)
  const key=`${cx},${cy},${cz}`
  const prev=this.nodeCell.get(node.id)
  if(prev===key)return
  if(prev!==undefined){
   const ob=this.cells.get(prev)
   if(ob){ob.ids.delete(node.id);if(!ob.ids.size)this.cells.delete(prev)}
  }
  let b=this.cells.get(key)
  if(!b){b={cx,cy,cz,ids:new Set()};this.cells.set(key,b)}
  b.ids.add(node.id)
  this.nodeCell.set(node.id,key)
 }
 remove(id){
  const prev=this.nodeCell.get(id)
  if(prev===undefined)return
  const ob=this.cells.get(prev)
  if(ob){ob.ids.delete(id);if(!ob.ids.size)this.cells.delete(prev)}
  this.nodeCell.delete(id)
 }
 queryBox(minX,maxX,minY,maxY,minZ,maxZ,limit=2000){
  const s=this.cellSize,out=[]
  const x0=Math.floor(minX/s),x1=Math.floor(maxX/s)
  const y0=Math.floor(minY/s),y1=Math.floor(maxY/s)
  const z0=Math.floor(minZ/s),z1=Math.floor(maxZ/s)
  const boxCells=(x1-x0+1)*(y1-y0+1)*(z1-z0+1)
  if(boxCells>this.cells.size||boxCells>2048){
   for(const b of this.cells.values()){
    if(b.cx>=x0&&b.cx<=x1&&b.cy>=y0&&b.cy<=y1&&b.cz>=z0&&b.cz<=z1){
     for(const id of b.ids){out.push(id);if(out.length>=limit)return out}
    }
   }
   return out
  }
  for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++)for(let z=z0;z<=z1;z++){
   const b=this.cells.get(`${x},${y},${z}`)
   if(b){for(const id of b.ids){out.push(id);if(out.length>=limit)return out}}
  }
  return out
 }
}

const state={
 nodes:[],
 edges:[],
 nodeMap:new Map(),
 spatialGrid:new ClientSpatialGrid(160),
 edgesByNode:new Map(),
 minimapSummary:null,
 minimapTiles:new Map(),
 nodeMinimapTile:new Map(),
 scoped:false,
 totalNodes:0,
 totalEdges:0,
 selected:[],
 clipboardId:null,
 filePath:null,
 name:'NOL-EATER 기본 우주',
 search:'',
 cam:{yaw:0.22,pitch:0.32,zoom:1.0,panX:0,panY:0},
 projected:[],
 dragging:null,
 paidApprovedInSession:false,
 pulses:[],
 revision:0,
 epoch:0,
 minimapDirty:true,
 pendingInputTs:0
}

window.__NOL_PERF__={
 totalDraws:0,
 lastNodesVisited:0,
 lastEdgesVisited:0,
 lastVisibleNodes:0,
 lastVisibleEdges:0,
 minimapRedraws:0,
 lastInputToVisibleMs:null,
 frameIntervalsMs:[],
 lastFrameTs:0,
 idle:true
}

function updateClientMinimapTile(id,node){
 const prev=state.nodeMinimapTile.get(id)
 if(!node){
  if(prev!==undefined){
   const t=state.minimapTiles.get(prev)
   if(t){t.count--;if(t.count<=0)state.minimapTiles.delete(prev)}
   state.nodeMinimapTile.delete(id)
  }
  state.minimapDirty=true
  return
 }
 const tx=Math.floor((Number(node.x)||0)/256),ty=Math.floor((Number(node.y)||0)/256)
 const next=`${tx},${ty}`
 if(prev===next)return
 if(prev!==undefined){
  const oldT=state.minimapTiles.get(prev)
  if(oldT){oldT.count--;if(oldT.count<=0)state.minimapTiles.delete(prev)}
 }
 let t=state.minimapTiles.get(next)
 if(!t){t={tx,ty,count:0};state.minimapTiles.set(next,t)}
 t.count++
 state.nodeMinimapTile.set(id,next)
 state.minimapDirty=true
}

function rebuildClientEdgeIndex(){
 state.edgesByNode.clear()
 for(const e of state.edges){
  let s1=state.edgesByNode.get(e.from)
  if(!s1){s1=new Set();state.edgesByNode.set(e.from,s1)}
  s1.add(e)
  let s2=state.edgesByNode.get(e.to)
  if(!s2){s2=new Set();state.edgesByNode.set(e.to,s2)}
  s2.add(e)
 }
}

function rebuildClientIndices(){
 state.spatialGrid.clear()
 state.minimapTiles.clear()
 state.nodeMinimapTile.clear()
 for(const n of state.nodes){
  state.spatialGrid.upsert(n)
  updateClientMinimapTile(n.id,n)
 }
 rebuildClientEdgeIndex()
 state.minimapDirty=true
}

function triggerPulse(nodeId){
 state.pulses.push({nodeId,t:0})
 requestAnimationFrame(stepPulses)
}
function stepPulses(){
 if(!state.pulses.length)return
 for(const p of state.pulses)p.t+=0.035
 state.pulses=state.pulses.filter(p=>p.t<1)
 draw()
 if(state.pulses.length)requestAnimationFrame(stepPulses)
}

async function api(url,method='GET',body=null){
 const opts={method,headers:{}}
 if(window.__NOL_SESSION__)opts.headers['x-nol-session']=window.__NOL_SESSION__
 if(body!==null){opts.headers['content-type']='application/json';opts.body=JSON.stringify(body)}
 const r=await fetch(url,opts)
 const data=await r.json().catch(()=>({}))
 if(!r.ok)throw Error(data.error||`HTTP ${r.status}`)
 return data
}

let toastTimer=null
function toast(msg){
 let el=document.querySelector('.toast')
 if(!el){el=document.createElement('div');el.className='toast';document.body.appendChild(el)}
 el.textContent=msg
 clearTimeout(toastTimer)
 toastTimer=setTimeout(()=>el.remove(),3200)
}

function addChat(role,text,{meta='',result=null,rejectInfo=null}={}){
 const log=$('chatLog')
 const d=document.createElement('div')
 d.className='msg '+role
 if(meta){
  const m=document.createElement('div');m.className='msg-meta';m.textContent=meta;d.appendChild(m)
 }
 const body=document.createElement('div');body.textContent=text;d.appendChild(body)
 if(result!==null&&result!==undefined){
  const r=document.createElement('div');r.className='msg-result'
  r.textContent=typeof result==='object'?JSON.stringify(result,null,2):String(result)
  d.appendChild(r)
 }
 if(rejectInfo&&rejectInfo.query&&rejectInfo.nodeId){
  const btn=document.createElement('button')
  btn.className='btn-reject-reuse'
  btn.style.cssText='margin-top:6px;font-size:12px'
  btn.textContent='이거 아니야, 새로 만들어줘'
  btn.onclick=async()=>{
   btn.disabled=true
   btn.textContent='기억을 지우고 새로 만드는 중…'
   try{
    await api('/api/local/reuse/reject','POST',{query:rejectInfo.query,nodeId:rejectInfo.nodeId})
    state.selected=[]
    await sendPrompt({overrideQuery:rejectInfo.query,forceNew:true,skipUserBubble:true})
    btn.textContent='새로 만들었습니다'
   }catch(e){
    btn.disabled=false
    btn.textContent='이거 아니야, 새로 만들어줘'
    addChat('err',e.message,{meta:'재생성 실패'})
   }
  }
  d.appendChild(btn)
 }
 log.appendChild(d)
 log.scrollTop=log.scrollHeight
}

function renderVisualResult(val,logs=[]){
 const box=$('simVisual')
 box.replaceChildren()
 if(val&&typeof val==='object'&&val.__view==='html'&&typeof val.html==='string'){
  const ifr=document.createElement('iframe');ifr.className='sim-iframe';ifr.sandbox='allow-scripts'
  ifr.srcdoc=val.html
  box.appendChild(ifr)
 }else if(val&&typeof val==='object'&&val.__view==='chart'&&Array.isArray(val.items)){
  const wrap=document.createElement('div');wrap.className='chart-bar-wrap'
  const maxV=Math.max(1,...val.items.map(i=>Math.abs(Number(i.value)||0)))
  for(const item of val.items){
   const r=document.createElement('div');r.className='chart-row'
   const pct=Math.min(100,Math.round((Math.abs(Number(item.value)||0)/maxV)*100))
   const lbl=document.createElement('span');lbl.textContent=String(item.label??'')
   const trk=document.createElement('div');trk.className='chart-track'
   const fill=document.createElement('div');fill.className='chart-fill';fill.style.width=pct+'%'
   trk.appendChild(fill)
   const b=document.createElement('b');b.textContent=String(item.value??'')
   r.append(lbl,trk,b)
   wrap.appendChild(r)
  }
  box.appendChild(wrap)
 }else if(typeof val==='number'){
  const big=document.createElement('div');big.className='sim-big-num'
  big.textContent=Number.isInteger(val)?val.toLocaleString():val
  box.appendChild(big)
 }else if(Array.isArray(val)&&val.length&&typeof val[0]==='object'&&val[0]!==null){
  const keys=[...new Set(val.flatMap(o=>Object.keys(o)))]
  const tbl=document.createElement('table');tbl.className='sim-table'
  const tr=document.createElement('tr')
  for(const k of keys){const th=document.createElement('th');th.textContent=k;tr.appendChild(th)}
  tbl.appendChild(tr)
  for(const row of val.slice(0,50)){
   const r=document.createElement('tr')
   for(const k of keys){const td=document.createElement('td');td.textContent=row[k]??'';r.appendChild(td)}
   tbl.appendChild(r)
  }
  box.appendChild(tbl)
 }else if(val&&typeof val==='object'&&!Array.isArray(val)){
  const wrap=document.createElement('div');wrap.className='sim-kv'
  for(const [k,v] of Object.entries(val)){
   const c=document.createElement('div');c.className='sim-card'
   const sm=document.createElement('small');sm.textContent=String(k)
   const b=document.createElement('b');b.textContent=typeof v==='object'?JSON.stringify(v):String(v)
   c.append(sm,b)
   wrap.appendChild(c)
  }
  box.appendChild(wrap)
 }else{
  const pre=document.createElement('pre');pre.style.margin='0'
  pre.textContent=JSON.stringify(val,null,2)
  box.appendChild(pre)
 }
 if(logs?.length){
  const lg=document.createElement('div');lg.style.cssText='margin-top:6px;font-size:11.5px;color:var(--muted)'
  lg.textContent='기록: '+logs.join(' | ')
  box.appendChild(lg)
 }
}

function getPrimaryNode(){
 return state.selected.length?state.nodeMap.get(state.selected[0]):null
}

async function refreshUniverse(keepSelection=true,forceFull=false){
 // P1 #5: Incremental delta sync instead of full-universe re-fetch whenever possible!
 if(!forceFull&&state.revision>0&&state.nodes.length>0&&!state.scoped){
  const delta=await api(`/api/universe/delta?since=${state.revision}&epoch=${state.epoch||0}`)
  if(!delta.fullSyncRequired){
   state.revision=delta.revision
   if(delta.epoch)state.epoch=delta.epoch
   if(delta.graphMode&&delta.graphMode!==state.graphMode){
    state.graphMode=delta.graphMode
    $('modeBadge').textContent=geoModeLabel(state.graphMode)
   }
   for(const id of delta.deletedIds||[]){
    state.nodeMap.delete(id)
    state.spatialGrid.remove(id)
    updateClientMinimapTile(id,null)
   }
   for(const n of delta.changedNodes||[]){
    state.nodeMap.set(n.id,n)
    state.spatialGrid.upsert(n)
    updateClientMinimapTile(n.id,n)
   }
   if(delta.edgesChanged&&delta.edges){
    state.edges=delta.edges
    rebuildClientEdgeIndex()
    if(state.graphMode==='geometry'){
     // BANJUNG-01: edge changes / undo in geometry invalidate cached answers on nodes without bumping versionNum
     const updatedSet=new Set((delta.changedNodes||[]).map(n=>n.id))
     for(const n of state.nodeMap.values()){
      if(!updatedSet.has(n.id)){n.lastResult=null;n.lastError=null}
     }
    }
   }
   if((delta.deletedIds?.length||0)+(delta.changedNodes?.length||0)>0){
    state.nodes=[...state.nodeMap.values()]
    state.totalNodes=state.nodes.length
   }
   state.totalEdges=state.edges.length
   if(keepSelection)state.selected=state.selected.filter(id=>state.nodeMap.has(id))
   $('statsBadge').textContent=`별 ${state.totalNodes} · 연결 ${state.totalEdges} · 로컬 0토큰 ${delta.stats?.localHits||0}회`
   $('btnUndo').disabled=!(delta.undoCount>0)
   $('btnRedo').disabled=!(delta.redoCount>0)
   syncSimulator()
   draw()
   return
  }
 }
 const data=await api('/api/universe')
 state.revision=data.revision||1
 state.epoch=data.epoch||state.epoch||1
 state.scoped=!!data.scoped
 state.nodes=data.nodes||[]
 state.edges=data.edges||[]
 state.totalNodes=data.totalNodes??state.nodes.length
 state.totalEdges=data.totalEdges??state.edges.length
 state.minimapSummary=data.minimap||null
 state.nodeMap=new Map(state.nodes.map(n=>[n.id,n]))
 rebuildClientIndices()
 state.filePath=data.filePath
 state.workspaceDir=data.workspaceDir||''
 state.name=data.name||'NOL-EATER 우주'
 state.graphMode=data.graphMode||'legacy' // GEOMETRY-02: geometry = edges are the program
 $('modeBadge').textContent=geoModeLabel(state.graphMode) // GEOMETRY-03 3-2: always show which way this project runs
 if(keepSelection)state.selected=state.selected.filter(id=>state.nodeMap.has(id))
 const wsShort=state.workspaceDir?state.workspaceDir.split(/[\\/]/).slice(-2).join('\\'):'기본'
 $('workspaceBadge').textContent='작업공간: '+wsShort
 $('workspaceBadge').title=state.workspaceDir||'기본 작업공간'
 $('statsBadge').textContent=`별 ${state.totalNodes} · 연결 ${state.totalEdges} · 로컬 0토큰 ${data.stats?.localHits||0}회`
 const primary=getPrimaryNode()
 const bc=$('breadcrumb');bc.replaceChildren()
 if(primary){
  const a=document.createElement('a');a.textContent='🌌 전체 우주'
  a.onclick=()=>{state.selected=[];state.cam={yaw:0.22,pitch:0.32,zoom:1.0,panX:0,panY:0};state.minimapDirty=true;syncSimulator();draw()}
  const sep=document.createTextNode(' › ')
  const sp=document.createElement('span');sp.textContent='✦ '+displayName(primary)
  bc.append(a,sep,sp)
 }else{
  bc.textContent='🌌 전체 우주'
 }
 state.minimapDirty=true
 $('btnUndo').disabled=!(data.undoCount>0)
 $('btnRedo').disabled=!(data.redoCount>0)
 syncSimulator()
 draw()
}

function syncSimulator(){
 const n=getPrimaryNode()
 // GEOMETRY-03 3-4: show "처음부터 실행" only for a node in the middle of a new-way program
 $('btnRunFromStart').style.display=n&&geoIsMiddle(state.graphMode,state.edges,n.id,state.program)?'':'none'
 $('btnRun').textContent=n&&geoIsMiddle(state.graphMode,state.edges,n.id,state.program)?'▶ 여기부터 실행':'▶ 시뮬레이션 실행'
 $('scopePill').textContent=state.selected.length>1
  ?`대상: ${state.selected.length}개 노드`
  :n?(window.nolI18n.locale==='en'?'Target: ':'대상: ')+n.name:'대상: 새 노드'
 if(!n){
  $('simTitle').textContent=window.nolI18n.t('노드 시뮬레이터')
  $('simKindBadge').textContent='미선택'
  $('simLockBadge').style.display='none'
  if($('simConfirmBadge'))$('simConfirmBadge').style.display='none'
  if($('simRoleReason')){$('simRoleReason').textContent='';$('simRoleReason').style.display='none'}
  if($('btnAiVerifyRole'))$('btnAiVerifyRole').style.display='none'
  if($('btnSplitRole'))$('btnSplitRole').style.display='none'
  if($('btnConfirmRole'))$('btnConfirmRole').style.display='none'
  $('simMeta').textContent=''
  $('simVisual').textContent=window.nolI18n.t('왼쪽 대화창에 자연어로 지시하거나 마인드맵의 노드를 클릭하세요.')
  return
 }
 $('simTitle').textContent=displayName(n)
 // BANJUNG-02: show machine verdict / human confirmation, short plain reason, and confirm toggle button
 const rc=n.card?.roleCheck
 const helperNote=rc&&rc.bundledHelpers>0?` · 도우미 ${rc.bundledHelpers}개 묶임`:''
 $('simKindBadge').textContent=n.kind+(n.verified?' · '+window.nolI18n.t('검증됨'):'')+(rc?` · ${window.nolI18n.t(rc.label)}`:'')+helperNote
 $('simKindBadge').title=rc?[`역할: ${n.card.role||'(비어 있음)'}`,...(rc.reasons||[])].join('\n'):''
 $('simLockBadge').style.display=n.locked?'inline-block':'none'
 const ru=geoRoleUiState(n)
 if($('simConfirmBadge')){
  $('simConfirmBadge').textContent=ru.confirmLabel
  $('simConfirmBadge').style.display=ru.visible?'inline-block':'none'
  $('simConfirmBadge').title=ru.aiDetail||ru.reason||''
 }
 if($('simRoleReason')){
  $('simRoleReason').textContent=ru.reason
  $('simRoleReason').title=ru.aiDetail||(rc?(rc.reasons||[]).join('\n'):'')
  $('simRoleReason').style.display=ru.visible&&ru.reason?'inline-block':'none'
 }
 if($('btnAiVerifyRole')){
  $('btnAiVerifyRole').style.display=ru.visible?'':'none'
 }
 if($('btnSplitRole')){
  $('btnSplitRole').style.display=ru.visible&&ru.showSplitBtn?'':'none'
 }
 if($('btnConfirmRole')){
  $('btnConfirmRole').style.display=ru.visible?'':'none'
  $('btnConfirmRole').textContent=ru.btnText
  $('btnConfirmRole').disabled=ru.btnDisabled
  $('btnConfirmRole').title=ru.title
 }
 if(n.lastError){
  $('simStatus').textContent='오류'
  const errEl=document.createElement('span');errEl.style.color='var(--danger)';errEl.textContent=String(n.lastError)
  $('simVisual').replaceChildren(errEl)
 }else if(n.lastResult){
  $('simMeta').textContent=`${n.lastResult.backend} · ${n.lastResult.elapsedMs}ms`
  $('simStatus').textContent=`${n.lastResult.steps}스텝`
  renderVisualResult(n.lastResult.result,n.lastResult.logs)
 }else{
  $('simMeta').textContent=''
  $('simStatus').textContent='대기'
  $('simVisual').textContent=window.nolI18n.t('▶ 시뮬레이션 실행을 누르면 이 노드가 실시간 작동합니다.')
 }
}

// =========================================================================
// 3D Semantic-Zoom Universe Mindmap + Minimap
// =========================================================================
const cv=$('universeCanvas'),ctx=cv.getContext('2d')
const mm=$('minimap'),mctx=mm.getContext('2d')

function projectPoint(x,y,z,w,h){
 const {yaw,pitch,zoom,panX,panY}=state.cam
 const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch)
 const rx=x*cy+z*sy,rz=z*cy-x*sy
 const ry=y*cp-rz*sp,depth=rz*cp+y*sp
 const scale=zoom*620/Math.max(120,620+depth)
 return {sx:w/2+panX+rx*scale,sy:h/2+panY+ry*scale,depth,scale}
}

function draw(){
 const nowTs=performance.now()
 if(window.__NOL_PERF__.lastFrameTs>0){
  const dt=nowTs-window.__NOL_PERF__.lastFrameTs
  if(dt>0&&dt<500){
   window.__NOL_PERF__.frameIntervalsMs.push(dt)
   if(window.__NOL_PERF__.frameIntervalsMs.length>600)window.__NOL_PERF__.frameIntervalsMs.shift()
  }
 }
 window.__NOL_PERF__.lastFrameTs=nowTs
 window.__NOL_PERF__.totalDraws++
 window.__NOL_PERF__.idle=false

 const rect=cv.parentElement.getBoundingClientRect()
 const w=cv.width=Math.max(300,Math.floor(rect.width))
 const h=cv.height=Math.max(180,Math.floor(rect.height))
 ctx.clearRect(0,0,w,h)

 const zoom=state.cam.zoom
 const lod=window.nolI18n.t(zoom<0.65?'은하 전체':zoom<1.55?'별자리·기능':'내부 별 구조')
 $('zoomBadge').textContent=(window.nolI18n.locale==='en'?`Zoom ${zoom.toFixed(2)}× · `:`확대 ${zoom.toFixed(2)}x · `)+lod

 // Minimalist low-CPU/GPU spatial ring (no decorative starfield or gradient allocations per P2 #11)
 ctx.strokeStyle='rgba(70,135,145,0.12)'
 ctx.lineWidth=1
 ctx.beginPath()
 ctx.arc(w/2+state.cam.panX,h/2+state.cam.panY,220*zoom,0,Math.PI*2)
 ctx.stroke()

 const q=state.search.toLowerCase().trim()
 const pmap=new Map(),list=[]
 // Audit #4 / H72 / H74: Query incremental spatial grid for viewport candidates (NO all-node scan!)
 const MAX_VISIBLE=1500
 const worldHalf=(Math.max(w,h)/Math.max(0.15,zoom))*1.45+320
 const worldCx=-state.cam.panX/Math.max(0.15,zoom)
 const worldCy=-state.cam.panY/Math.max(0.15,zoom)
 const candIds=state.spatialGrid.queryBox(
  worldCx-worldHalf,worldCx+worldHalf,
  worldCy-worldHalf,worldCy+worldHalf,
  -worldHalf,worldHalf,
  MAX_VISIBLE*3
 )
 let nodesVisited=0
 for(let i=0;i<candIds.length;i++){
  nodesVisited++
  const n=state.nodeMap.get(candIds[i])
  if(!n)continue
  const p=projectPoint(n.x,n.y,n.z,w,h)
  if(p.sx<-80||p.sx>w+80||p.sy<-80||p.sy>h+80)continue
  const item={node:n,...p}
  pmap.set(n.id,item);list.push(item)
  if(list.length>=MAX_VISIBLE)break
 }
 for(const selId of state.selected){
  if(!pmap.has(selId)&&state.nodeMap.has(selId)){
   const n=state.nodeMap.get(selId)
   const item={node:n,...projectPoint(n.x,n.y,n.z,w,h)}
   pmap.set(n.id,item);list.push(item)
  }
 }

 // H72: Visible-edge adjacency traversal ONLY (NO all-edge scan!)
 const drawnEdges=new Set()
 let edgesVisited=0
 for(const visId of pmap.keys()){
  const adj=state.edgesByNode.get(visId)
  if(!adj)continue
  for(const e of adj){
   edgesVisited++
   if(drawnEdges.has(e))continue
   const a=pmap.get(e.from),b=pmap.get(e.to)
   if(!a||!b)continue
   drawnEdges.add(e)
   const active=state.selected.includes(e.from)||state.selected.includes(e.to)
   ctx.strokeStyle=e.kind==='pipe'?'#c2fa62':e.kind==='ref'?'#6ce1d4':e.kind==='contain'?'#5f7f73':'#7ab8ff'
   ctx.globalAlpha=active?0.95:zoom<0.6?0.25:0.55
   ctx.lineWidth=active?2.4:1.3
   // GEOMETRY-02: an edge that does not affect execution is dashed and always says so
   const noExec=geoNoExecEdge(state.graphMode,e)
   if(noExec)ctx.setLineDash([3,5])
   ctx.beginPath();ctx.moveTo(a.sx,a.sy);ctx.lineTo(b.sx,b.sy);ctx.stroke()
   if(noExec)ctx.setLineDash([])
   if(noExec){
    ctx.fillStyle='#9aa7a2';ctx.font='11px Segoe UI, sans-serif';ctx.textAlign='center'
    ctx.fillText(window.nolI18n.t(e.label||'실행과 무관'),(a.sx+b.sx)/2,(a.sy+b.sy)/2-5)
   }else if(zoom>=0.85&&e.label){
    ctx.fillStyle='#a8c8bc';ctx.font='11px Segoe UI, sans-serif';ctx.textAlign='center'
    ctx.fillText(e.label,(a.sx+b.sx)/2,(a.sy+b.sy)/2-5)
   }
  }
 }
 ctx.globalAlpha=1
 window.__NOL_PERF__.lastNodesVisited=nodesVisited
 window.__NOL_PERF__.lastEdgesVisited=edgesVisited
 window.__NOL_PERF__.lastVisibleNodes=list.length
 window.__NOL_PERF__.lastVisibleEdges=drawnEdges.size

 list.sort((a,b)=>b.depth-a.depth)
 state.projected=list

 for(const item of list){
  const {node:n,sx,sy,scale}=item
  if(sx<-140||sx>w+140||sy<-140||sy>h+140)continue
  const isSel=state.selected.includes(n.id)
  const isMatch=!q||n.name.toLowerCase().includes(q)||(n.tags||[]).join(' ').includes(q)
  ctx.globalAlpha=isMatch?1:0.22
  const r=Math.max(6,Math.min(26,(n.kind==='cluster'?16:n.kind==='part'?11:13)*Math.sqrt(Math.max(0.3,scale))))
  item.r=r
  if(state.dragging?.node&&state.dragging.dropTargetId===n.id){
   ctx.beginPath();ctx.arc(sx,sy,r+12,0,Math.PI*2)
   ctx.strokeStyle='#c2fa62';ctx.lineWidth=2.5;ctx.setLineDash([4,3]);ctx.stroke();ctx.setLineDash([])
   ctx.font='700 11px Segoe UI, sans-serif';ctx.fillStyle='#c2fa62';ctx.textAlign='center'
   ctx.fillText(window.nolI18n.t('놓으면 연결·설치!'),sx,sy+r+24)
  }
  if(isSel){
   ctx.beginPath();ctx.arc(sx,sy,r+7,0,Math.PI*2)
   ctx.fillStyle='rgba(194,250,98,0.22)';ctx.fill()
  }
  const starColor=n.lastError?'#ff7c7c':n.kind==='cluster'?'#f7c96e':n.kind==='part'?'#6ce1d4':n.originKind==='external-bridge'?'#7ab8ff':'#c2fa62'
  ctx.beginPath();ctx.arc(sx,sy,r,0,Math.PI*2)
  ctx.fillStyle=starColor
  ctx.fill()
  ctx.lineWidth=isSel?2.2:1.0
  ctx.strokeStyle=n.locked?'#ffcf6b':isSel?'#ffffff':'rgba(255,255,255,0.25)'
  ctx.stroke()

  // Animated cosmic signal pulse ring when executing!
  for(const pulse of state.pulses){
   if(pulse.nodeId===n.id){
    ctx.beginPath();ctx.arc(sx,sy,r+pulse.t*42,0,Math.PI*2)
    ctx.strokeStyle=`rgba(194,250,98,${1-pulse.t})`;ctx.lineWidth=2.5;ctx.stroke()
   }
  }
  if(zoom>=0.55||isSel||n.kind==='cluster'){
   ctx.font=(isSel?'700 ':'')+'12px Segoe UI, Malgun Gothic, sans-serif'
   ctx.textAlign='center';ctx.fillStyle=isSel?'#ffffff':'#dceee7'
   ctx.fillText((n.locked?'🔒 ':'')+displayName(n).slice(0,22),sx,sy-r-7)
  }
  if(zoom>=1.55&&n.analysis){
   const fns=n.analysis.fns||[]
   const detail=fns.length?`기능: ${fns.slice(0,3).join(', ')}`:`${n.analysis.opCount} ops`
   ctx.font='10.5px Consolas, monospace';ctx.fillStyle='#8fd8cb'
   ctx.fillText(detail,sx,sy+r+14)
  }

  // 1-Node 1-Role Cluster Unfolding for selected node: [입력] -> [노드/내부함수] -> [출력]
  if(isSel){
   const inLabel=n.input!==null&&n.input!==undefined?JSON.stringify(n.input).slice(0,18):'없음'
   const outVal=n.lastResult?n.lastResult.result:null
   const outLabel=outVal!==null&&outVal!==undefined?JSON.stringify(outVal).slice(0,22):'대기'
   const satIn={x:sx-110,y:sy}
   const satOut={x:sx+110,y:sy}
   // Input satellite node -> Center logic node
   ctx.strokeStyle='#7ab8ff';ctx.lineWidth=1.8
   ctx.beginPath();ctx.moveTo(satIn.x+8,satIn.y);ctx.lineTo(sx-r-2,sy);ctx.stroke()
   ctx.fillStyle='#7ab8ff';ctx.beginPath();ctx.arc(satIn.x,satIn.y,8,0,Math.PI*2);ctx.fill()
   ctx.font='11px Segoe UI, sans-serif';ctx.fillStyle='#b7d8ff';ctx.textAlign='center'
   ctx.fillText((window.nolI18n.locale==='en'?'Input: ':'입력: ')+inLabel,satIn.x,satIn.y-13)
   // Center logic node -> Output satellite node
   ctx.strokeStyle='#c2fa62';ctx.lineWidth=1.8
   ctx.beginPath();ctx.moveTo(sx+r+2,sy);ctx.lineTo(satOut.x-8,satOut.y);ctx.stroke()
   ctx.fillStyle='#6ce1d4';ctx.beginPath();ctx.arc(satOut.x,satOut.y,8,0,Math.PI*2);ctx.fill()
   ctx.fillStyle='#aef4e9'
   ctx.fillText((window.nolI18n.locale==='en'?'Output: ':'출력: ')+outLabel,satOut.x,satOut.y-13)
   // Internal 1-role function sub-nodes below
   const fns=n.analysis?.fns||[]
   fns.slice(0,4).forEach((fnName,idx)=>{
    const fx=sx+(idx-(Math.min(fns.length,4)-1)/2)*78
    const fy=sy+64
    ctx.strokeStyle='rgba(108,225,212,0.55)';ctx.lineWidth=1.2
    ctx.beginPath();ctx.moveTo(sx,sy+r+2);ctx.lineTo(fx,fy-6);ctx.stroke()
    ctx.fillStyle='#f7c96e';ctx.beginPath();ctx.arc(fx,fy,6,0,Math.PI*2);ctx.fill()
    ctx.font='10.5px Consolas, monospace';ctx.fillStyle='#f7dfab'
    ctx.fillText(fnName,fx,fy+17)
   })
  }
 }
 ctx.globalAlpha=1

 // Cached incremental tile minimap: renders aggregated spatial tiles (NO all-node scan, NO 800-node truncation!)
 if(state.minimapDirty){
  state.minimapDirty=false
  window.__NOL_PERF__.minimapRedraws++
  mctx.clearRect(0,0,mm.width,mm.height)
  mctx.fillStyle='rgba(20,38,32,0.5)';mctx.fillRect(0,0,mm.width,mm.height)
  const tiles=state.scoped&&state.minimapSummary?.tiles?.length
   ?state.minimapSummary.tiles
   :[...state.minimapTiles.values()]
  for(const t of tiles){
   const wx=(t.tx+0.5)*256,wy=(t.ty+0.5)*256
   const mx=mm.width/2+wx*0.12,my=mm.height/2+wy*0.1
   const sz=Math.min(8,3+Math.floor(Math.log2(Math.max(1,t.count))))
   mctx.fillStyle='#6ce1d4'
   mctx.fillRect(mx-sz/2,my-sz/2,sz,sz)
  }
  for(const selId of state.selected){
   const sn=state.nodeMap.get(selId)
   if(!sn)continue
   const mx=mm.width/2+sn.x*0.12,my=mm.height/2+sn.y*0.1
   mctx.fillStyle='#c2fa62'
   mctx.fillRect(mx-3,my-3,6,6)
  }
 }
 if(state.pendingInputTs>0){
  window.__NOL_PERF__.lastInputToVisibleMs=Math.round((performance.now()-state.pendingInputTs)*100)/100
  state.pendingInputTs=0
 }
 window.__NOL_PERF__.idle=state.pulses.length===0
}

function hitTest(x,y){
 for(let i=state.projected.length-1;i>=0;i--){
  const p=state.projected[i]
  if(Math.hypot(x-p.sx,y-p.sy)<=(p.r||12)+6)return p
 }
 return null
}

cv.onwheel=e=>{e.preventDefault();state.cam.zoom=Math.max(0.2,Math.min(6,state.cam.zoom*Math.exp(-e.deltaY*0.0014)));draw()}
cv.onpointerdown=e=>{
 cv.setPointerCapture(e.pointerId)
 const rect=cv.getBoundingClientRect()
 const hit=hitTest(e.clientX-rect.left,e.clientY-rect.top)
 state.dragging={
  x:e.clientX,y:e.clientY,moved:false,node:hit?hit.node:null,
  origX:hit?hit.node.x:0,origY:hit?hit.node.y:0,
  yaw:state.cam.yaw,pitch:state.cam.pitch,panX:state.cam.panX,panY:state.cam.panY,
  panMode:e.button===2||e.altKey
 }
 if(hit){
  if(e.shiftKey){
   if(state.selected.includes(hit.node.id))state.selected=state.selected.filter(id=>id!==hit.node.id)
   else state.selected=[...state.selected,hit.node.id]
  }else{
   state.selected=[hit.node.id]
  }
  state.minimapDirty=true
  syncSimulator();draw()
 }
}
cv.onpointermove=e=>{
 if(!state.dragging)return
 const dx=e.clientX-state.dragging.x,dy=e.clientY-state.dragging.y
 if(Math.hypot(dx,dy)>4)state.dragging.moved=true
 if(state.dragging.node){
  state.dragging.node.x=Math.round(state.dragging.origX+dx/state.cam.zoom)
  state.dragging.node.y=Math.round(state.dragging.origY+dy/state.cam.zoom)
  state.spatialGrid.upsert(state.dragging.node)
  updateClientMinimapTile(state.dragging.node.id,state.dragging.node)
  // Check if hovering over another node for instant Drop-to-Install wiring!
  const rect=cv.getBoundingClientRect()
  const mx=e.clientX-rect.left,my=e.clientY-rect.top
  const over=state.projected.findLast(p=>p.node.id!==state.dragging.node.id&&Math.hypot(mx-p.sx,my-p.sy)<=(p.r||14)+16)
  state.dragging.dropTargetId=over?over.node.id:null
  draw()
 }else if(state.dragging.panMode){
  state.cam.panX=state.dragging.panX+dx;state.cam.panY=state.dragging.panY+dy;draw()
 }else{
  state.cam.yaw=state.dragging.yaw+dx*0.008
  state.cam.pitch=Math.max(-1.3,Math.min(1.3,state.dragging.pitch+dy*0.008))
  draw()
 }
}
cv.onpointerup=async()=>{
 if(state.dragging?.node&&state.dragging.moved){
  const n=state.dragging.node
  const dropId=state.dragging.dropTargetId
  if(dropId&&dropId!==n.id){
   // Drop-to-Install! Snap back slightly & instantly wire n -> target and execute in 0 tokens!
   n.x=state.dragging.origX;n.y=state.dragging.origY
   state.dragging=null
   try{
    // GEOMETRY-02: in a geometry universe a second line into the same node is a MERGE -> every line needs an input name
    let port=null
    if(state.graphMode==='geometry'){
     const ins=state.edges.filter(e=>e.kind==='pipe'&&e.to===dropId&&(e.program||'main')==='main')
     if(ins.length){
      for(const e of ins.filter(e=>!e.port)){
       const nm=prompt(`[${state.nodeMap.get(e.from)?.name||e.from}]에서 오는 기존 선의 입력 이름 (합치기)`, 'a')
       if(!nm){toast('합치기를 취소했습니다.');await refreshUniverse();return}
       await api('/api/universe/edge/port','POST',{edgeId:e.id,port:nm})
      }
      port=prompt(`[${n.name}]에서 오는 새 선의 입력 이름 (합치기)`, 'b')
      if(!port){toast('합치기를 취소했습니다.');await refreshUniverse();return}
     }
    }
    await api('/api/universe/connect','POST',{fromId:n.id,toId:dropId,kind:'pipe',port})
    markGuideStep(2)
    state.selected=[n.id]
    const targetName=state.nodeMap.get(dropId)?.name||dropId
    const out=await api('/api/nol/execute','POST',{nodeId:n.id,mode:'run',backend:$('backendSelect').value,grant:[]}).catch(()=>null)
    await refreshUniverse()
    toast(`갖다 붙이기 완료: [${n.name}] → [${targetName}] (0토큰)`)
    addChat('ai',`[${n.name}]을(를) [${targetName}]에 갖다 붙여 즉시 연결·설치했습니다.`,{
     meta:'드래그 조립 · 0토큰',
     result:out?out.result:null
    })
   }catch(e){toast(e.message)}
   return
  }
  await api(`/api/universe/nodes/${encodeURIComponent(n.id)}`,'PATCH',{x:n.x,y:n.y,z:n.z})
 }
 state.dragging=null
}
cv.ondblclick=e=>{
 const rect=cv.getBoundingClientRect()
 const hit=hitTest(e.clientX-rect.left,e.clientY-rect.top)
 if(hit){
  state.selected=[hit.node.id]
  state.cam.zoom=Math.max(1.8,state.cam.zoom)
  state.cam.panX=-hit.node.x*0.85
  state.cam.panY=-hit.node.y*0.85
  triggerPulse(hit.node.id)
  syncSimulator();draw()
  toast(`✦ [${hit.node.name}] 내부 별자리로 진입`)
 }
}
cv.oncontextmenu=e=>e.preventDefault()

// =========================================================================
// Unified Left LLM Chat (Local 0-token first -> Automatic External LLM)
// =========================================================================
// ==geometry-ui-helpers== (GEOMETRY-03 bundle 3; plain functions, no DOM — tested in src/tests/test_geometry_ui.mjs)
function geoModeLabel(graphMode){
 return graphMode==='geometry'?'방식: 새 방식 (선으로 이은 대로 실행)':'방식: 옛 방식 (코드 글자로 이은 대로 실행)'
}
function geoIncoming(edges,nodeId,program){
 return (edges||[]).filter(e=>e.kind==='pipe'&&e.to===nodeId&&(e.program||'main')===(program||'main'))
}
function geoIsMiddle(graphMode,edges,nodeId,program){
 return graphMode==='geometry'&&geoIncoming(edges,nodeId,program).length>0
}
function geoNoExecEdge(graphMode,e){
 // an edge that does not change a run is dashed and says so (control/event; any non-pipe line in the new way)
 if(e.affectsExecution===false)return true
 return graphMode==='geometry'&&(e.kind==='control'||e.kind==='event')
}
function geoNewProjectBody(wantNew){
 return {name:'새 우주',seedExamples:false,graphMode:wantNew?'geometry':'legacy'}
}
function geoRunMessage(out){
 if(!out||!out.runKind)return ''
 return out.runLabel||''
}
function geoParseValue(text){
 const t=String(text??'').trim()
 if(t==='')throw Error('값을 적어 주세요.')
 try{return JSON.parse(t)}catch{return t} // 42, true, [1,2], {"a":1} → 그 값 / 그 밖의 글자는 글자 그대로
}
function geoStepCount(steps){
 return Array.isArray(steps)?steps.length:(Number(steps)||0)
}
function geoFindEdgesToDisconnect(edges,selectedIds,program){
 const list=edges||[],sel=selectedIds||[],prog=program||'main'
 const matchProg=e=>e.kind!=='pipe'||(e.program||'main')===prog
 if(sel.length>=2){
  const [a,b]=sel
  const between=list.filter(e=>matchProg(e)&&((e.from===a&&e.to===b)||(e.from===b&&e.to===a)))
  return {mode:'pair',edges:between}
 }
 if(sel.length===1){
  const id=sel[0]
  const touching=list.filter(e=>matchProg(e)&&(e.from===id||e.to===id))
  return {mode:'single',edges:touching}
 }
 return {mode:'none',edges:[]}
}
function geoParseNewProjectChoice(choice){
 if(choice===null||choice===undefined)return {cancelled:true}
 const t=String(choice).trim()
 if(t===''||t==='1'||t==='새'||t==='새 방식'||t==='geometry')return {cancelled:false,body:geoNewProjectBody(true)}
 if(t==='2'||t==='옛'||t==='옛 방식'||t==='legacy')return {cancelled:false,body:geoNewProjectBody(false)}
 return {cancelled:false,invalid:true}
}
function geoRoleUiState(node){
 if(!node)return {visible:false,label:'',confirmState:'none',confirmLabel:'아직 확인 안 함',reason:'',aiDetail:'',showSplitBtn:false,btnText:'한 가지 일 맞아요',btnDisabled:true,nextConfirmed:true,title:''}
 const rc=node.card?.roleCheck||null
 if(!rc)return {visible:false,label:'',confirmState:'none',confirmLabel:'아직 확인 안 함',reason:'',aiDetail:'',showSplitBtn:false,btnText:'한 가지 일 맞아요',btnDisabled:true,nextConfirmed:true,title:''}
 const confirmed=rc.confirmedByHuman===true
 const aiConfirmed=rc.confirmedByAI===true
 const isFail=rc.verdict==='fail'
 const confirmState=rc.confirmState||(confirmed?'human':(aiConfirmed?'ai':'none'))
 const confirmLabel=rc.confirmLabel||(confirmState==='human'?'사람이 확인함':(confirmState==='ai'?'AI가 확인함':'아직 확인 안 함'))
 const firstReason=Array.isArray(rc.reasons)&&rc.reasons.length?String(rc.reasons[0]):''
 const av=rc.aiVerifier||null
 const rev=node.card?.aiRoleReview||rc.aiReview||null
 let reason=''
 let aiDetail=''
 if(confirmed){
  reason=rc.bundledHelpers>0?`사람이 확인함 · 도우미 ${rc.bundledHelpers}개 묶임`:'사람이 한 가지 일로 확인함'
 }else if(aiConfirmed&&av){
  const who=[av.provider,av.model].filter(Boolean).join('/')
  const when=av.at?new Date(av.at).toLocaleString('ko-KR'):''
  reason=`${who||'AI'} 확인 · ${av.reason||''}`
  aiDetail=`확인 AI: ${who}\n확인 시각: ${when}\n만든 AI: ${av.creatorAi||'모름'}\n이유: ${av.reason||''}`
 }else if(rev&&rev.reason){
  reason=rev.reason
  aiDetail=`AI 검토(${rev.verifierProvider||rev.provider||''}): ${rev.reason}`
 }else{
  reason=firstReason
 }
 const showSplitBtn=!confirmed&&!aiConfirmed&&!!(node.card?.aiRoleReview?.splitPlan||rc.aiReview?.hasSplitPlan)
 return {
  visible:true,
  label:rc.label||'',
  confirmState,
  confirmLabel,
  reason,
  aiDetail,
  showSplitBtn,
  btnText:confirmed?'✓ 한 가지 일 맞아요':'한 가지 일 맞아요',
  btnDisabled:isFail,
  nextConfirmed:!confirmed,
  title:isFail
   ?'여러 역할로 판정된 노드는 먼저 역할이나 코드를 고쳐야 확인할 수 있어요.'
   :(confirmed?'다시 누르면 확인을 취소합니다.':'이 노드가 한 가지 일만 하는지 확인하고 1node1role 표시를 붙입니다.')
 }
}
function geoAiVerifyPlanMessage(plan){
 if(!plan)return 'AI 확인을 진행할까요?'
 const parts=[plan.summaryKo||`고른 ${plan.totalSelected||0}개 중 AI를 ${plan.plannedCalls||0}번 부릅니다.`]
 if(plan.provider)parts.push(`확인 AI: ${plan.provider}${plan.model?'/'+plan.model:''}`)
 if(Number.isFinite(plan.remainingBudget))parts.push(`남은 예산: ${plan.remainingBudget}회`)
 parts.push('계속할까요?')
 return parts.join('\n')
}
function geoSplitConfirmMessage(preview){
 if(!preview)return '이 노드를 쪼갤까요?'
 return [
  `[${preview.nodeName||'노드'}] 쪼갤 모양 미리보기:`,
  preview.previewKo||'',
  '',
  preview.reasonKo||'200개 이상의 입력으로 원본과 비교해 전부 같을 때만 바꿉니다. 실행 취소 1번으로 원본이 돌아옵니다.',
  '계속해서 비교 후 쪼갤까요?'
 ].join('\n')
}
function geoReuseSummary(res){
 if(!res)return null
 if(res.reuse&&res.reuse.canReject){
  return {nodeId:res.reuse.nodeId||res.reuseNodeId||res.node?.id||null,why:res.reuse.why||'',canReject:true}
 }
 if(res.reused&&res.canReject){
  return {nodeId:res.reuseNodeId||res.node?.id||null,why:res.reuseWhy||'',canReject:true}
 }
 return null
}
// ==end-geometry-ui-helpers==

async function executeSelectedNode(silent=false,{fromStart=false}={}){
 const n=getPrimaryNode();if(!n)return null
 try{
  const out=await api('/api/nol/execute','POST',{nodeId:n.id,mode:'run',backend:$('backendSelect').value,grant:[],program:state.program||'main',fromStart})
  if(out.runLabel&&!silent)toast(geoRunMessage(out))
  // Optional server-supplied explicit workflow metadata; never infer repeatability from free text.
  if(!silent&&(out.node_suggestion==='Add this as a reusable NOL-EATER node?'||out.node_suggestion==='놀이터에 추가할까요?'))toast(out.node_suggestion)
  const resObj={result:out.result,logs:out.logs||[],backend:out.backend||'auto',elapsedMs:out.elapsedMs||0,steps:geoStepCount(out.steps),cached:!!out.cached}
  n.lastError=null
  n.lastResult=resObj
  if(out.startNodeId&&state.nodeMap.has(out.startNodeId)){
   const sn=state.nodeMap.get(out.startNodeId)
   sn.lastError=null;sn.lastResult=resObj
  }
  syncSimulator()
  draw()
  await refreshUniverse()
  // Keep displayed result on the clicked middle node right after "처음부터 실행"
  if(fromStart&&out.startNodeId&&out.startNodeId!==n.id){
   const cur=state.nodeMap.get(n.id)
   if(cur&&!cur.lastResult){cur.lastResult=resObj;syncSimulator()}
  }
  return out
 }catch(e){
  n.lastError=e.message
  syncSimulator()
  draw()
  throw e
 }
}

async function sendPrompt(opts={}){
 const isEv=opts&&typeof opts==='object'&&('preventDefault' in opts)
 const cfg=isEv?{}:(opts||{})
 const q=(cfg.overrideQuery!==undefined?String(cfg.overrideQuery):$('nlInput').value).trim()
 if(!q)return
 if(cfg.overrideQuery===undefined)$('nlInput').value=''
 if(!cfg.skipUserBubble)addChat('user',q)
 $('btnSend').disabled=true
 try{
  const providerChoice=$('llmProvider').value
  const forceNew=cfg.forceNew===true
  // 1. 뜻을 몰라도 확실한 0토큰 로컬 기억(똑같은 문장 / AI 표시 상수 / AutoParts)을 먼저 확인한다. 고치기 여부는 AI가 판단한다.
  if(providerChoice==='auto'&&!forceNew){
   const r=await api('/api/local/design','POST',{query:q,apply:true,targetNodeId:null,forceNew:false})
   // Only accept local hit if it's an exact pattern/AutoParts/invert/name reuse match OR no specific node is selected for editing
   if(r.handled&&(r.engine==='universe-pattern-reuse'||r.engine==='autoparts-wasm'||r.engine==='local-clone-invert'||r.engine==='local-invert-reuse'||r.engine==='universe-exact-reuse'||state.selected.length===0)){
    if(r.node)state.selected=[r.node.id]
    else if(r.reuseNodeId)state.selected=[r.reuseNodeId]
    await refreshUniverse()
    const reuseInfo=geoReuseSummary(r)
    const rejectInfo=reuseInfo&&reuseInfo.nodeId?{query:q,nodeId:reuseInfo.nodeId}:null
    if(r.result!==undefined){
     addChat('ai',r.message||`${r.name}을(를) 로컬에서 즉시 실행했습니다.`,{meta:'로컬 지능 · 0토큰',result:r.result,rejectInfo})
     $('simTitle').textContent=r.name
     $('simMeta').textContent='로컬 0토큰 실행'
     renderVisualResult(r.result)
    }else{
     addChat('ai',r.message,{meta:'로컬 지능 · 0토큰',rejectInfo})
     try{const out=await executeSelectedNode(true);if(out)addChat('ai','시뮬레이터에서 바로 실행했습니다.',{meta:out.backend,result:out.result})}catch{}
    }
    return
   }
  }

  // 2. Automatically escalate to External LLM (구독은 추가 요금 확인창과 섞지 않는다)
  const SUB_SET=new Set(['ChatGPTPlan','ClaudePlan','GeminiPlan'])
  let allowPaid=state.paidApprovedInSession
  const subSt=(providerChoice==='auto'||SUB_SET.has(providerChoice))?await api('/api/subscriptions').catch(()=>({plans:[]})):{plans:[]}
  const hasEnabledSub=(subSt.plans||[]).some(x=>x.enabled)
  // 사용자가 UI에서 구독을 켜고 직접 대화창에서 보낼 때는 세션 호출 예산이 0이면 자동으로 열어 준다
  if(hasEnabledSub&&(providerChoice==='auto'||SUB_SET.has(providerChoice))){
   const bSt=await api('/api/budget').catch(()=>null)
   if(bSt&&bSt.maxExternalCalls===0){
    await api('/api/budget','POST',{maxExternalCalls:50}).catch(()=>{})
   }
  }
  if(providerChoice!=='Mock'&&!SUB_SET.has(providerChoice)&&!allowPaid){
   if(!hasEnabledSub){
    const {providers}=await api('/api/credentials')
    const list=providerChoice==='auto'?Object.values(providers):[providers[providerChoice]].filter(Boolean)
    if(list.some(v=>v.configured&&v.enabled&&v.tier==='paid')){
     if(confirm('유료 티어로 설정된 외부 LLM 모델을 호출합니다. 계속하시겠습니까?')){
      allowPaid=true;state.paidApprovedInSession=true
     }
    }
   }
  }

  const dev=await api('/api/llm/develop','POST',{
   request:q,
   selectedIds:forceNew?[]:state.selected,
   providers:providerChoice==='auto'?null:[providerChoice],
   allowPaid,
   autoApply:true,
   forceNew
  })
  markGuideStep(1)
  const fmtTokMeta=(d)=>{
   if(typeof d.tokens==='number'){
    selfhostUiState.tokens+=d.tokens
    selfhostUiState.cachedTokens+=(d.tokenAccounting?.cachedTokens||0)
    selfhostUiState.totalCalls+=1
    refreshSelfHostUI()
   }
   const hidden=d.tokenAccounting?.hiddenTokens?` (숨은 ${d.tokenAccounting.hiddenTokens} 포함)`:''
   const notice=d.notice?` · ${d.notice}`:''
   return `${d.provider}${d.mock?' (모의)':''} · ${d.model} · ${d.tokens??'—'} 토큰${hidden}${notice}`
  }
  if(dev.kind==='chat'){
   addChat('ai',dev.reply,{meta:fmtTokMeta(dev)})
   return
  }
  if(dev.kind==='op'){
   if(dev.node){state.selected=[dev.node.id];triggerPulse(dev.node.id)}
   await refreshUniverse()
   const reuseInfo=geoReuseSummary(dev)
   const rejectInfo=reuseInfo&&reuseInfo.nodeId?{query:q,nodeId:reuseInfo.nodeId}:null
   addChat('ai',dev.reply,{
    meta:`${dev.reused?'기존 프로그램 재사용':'초경량 그래프 명령('+dev.op+')'} · ${fmtTokMeta(dev)}`,
    result:dev.execResult?dev.execResult.result:null,
    rejectInfo
   })
   return
  }
  if(dev.node){state.selected=[dev.node.id];triggerPulse(dev.node.id)}
  await refreshUniverse()
  const chk=dev.testReport?.checks||0
  addChat('ai',`[${dev.node?.name||'새 별'}] 생성 및 자동 실행 완료`+(chk?` (검증 ${chk}건 통과)`:''),{
   meta:fmtTokMeta(dev),
   result:dev.execResult?dev.execResult.result:null
  })
 }catch(e){
  addChat('err',e.message,{meta:'실행 중단'})
 }finally{
  $('btnSend').disabled=false
  $('nlInput').focus()
 }
}

// Beginner 1-click starter cards & 3-step progress tracker
document.querySelectorAll('.starter-btn').forEach(b=>{
 b.onclick=()=>{
  $('nlInput').value=b.dataset.prompt||''
  sendPrompt()
 }
})
function markGuideStep(n){
 const el=$('gs'+n);if(el)el.classList.add('done')
}

$('btnSend').onclick=sendPrompt
$('nlInput').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendPrompt()}}
$('btnNewTarget').onclick=()=>{state.selected=[];syncSimulator();draw();toast('새 노드 생성 모드로 전환했습니다.')}

// =========================================================================
// Mindmap & Simulator Controls
// =========================================================================
$('searchBox').oninput=e=>{
 state.search=e.target.value
 const q=state.search.trim()
 if(q.startsWith('@')&&q.length>=8){
  const found=state.nodes.find(n=>n.address&&n.address.startsWith(q))
  if(found){
   state.selected=[found.id]
   state.cam.panX=-found.x*state.cam.zoom
   state.cam.panY=-found.y*state.cam.zoom
   state.minimapDirty=true
   syncSimulator()
  }
 }
 draw()
}
$('btnResetView').onclick=()=>{state.cam={yaw:0.22,pitch:0.32,zoom:1.0,panX:0,panY:0};draw()}
async function connectNodesWithMergePrompt(fromId,toId){
 const fromNode=state.nodeMap.get(fromId),toNode=state.nodeMap.get(toId)
 if(!fromNode||!toNode)throw Error('연결할 노드를 찾을 수 없습니다.')
 let port=null
 if(state.graphMode==='geometry'){
  const prog=state.program||'main'
  const ins=geoIncoming(state.edges,toId,prog)
  if(ins.length){
   for(const e of ins.filter(x=>!x.port)){
    const nm=prompt(`[${state.nodeMap.get(e.from)?.name||e.from}]에서 오는 기존 선의 입력 이름 (합치기)`,'a')
    if(!nm){toast('합치기를 취소했습니다.');await refreshUniverse();return null}
    await api('/api/universe/edge/port','POST',{edgeId:e.id,port:nm.trim()})
   }
   port=prompt(`[${fromNode.name}]에서 오는 새 선의 입력 이름 (합치기)`,'b')
   if(!port){toast('합치기를 취소했습니다.');await refreshUniverse();return null}
   port=port.trim()
  }
 }
 return await api('/api/universe/connect','POST',{fromId,toId,kind:'pipe',port,program:state.program||'main'})
}

$('btnAddNode').onclick=async()=>{
 try{
  const res=await api('/api/universe/nodes','POST',{name:'새 노드 '+(state.nodes.length+1),source:'return input',input:null})
  state.selected=[res.node.id];await refreshUniverse();toast('새 노드를 추가했습니다. "입력 바꾸기"나 "</> 내부"로 입력과 코드를 고칠 수 있어요.')
 }catch(e){toast(e.message)}
}
$('btnConnectPipe').onclick=async()=>{
 if(state.selected.length<2){toast('Shift+클릭으로 [앞 노드] 다음 [뒤 노드]를 차례로 선택하세요.');return}
 try{
  if(state.graphMode==='geometry'){
   const out=await connectNodesWithMergePrompt(state.selected[0],state.selected[1])
   if(!out)return
   markGuideStep(2)
   await refreshUniverse()
   toast(`선으로 이었습니다: [${state.nodeMap.get(state.selected[0])?.name||''}] → [${state.nodeMap.get(state.selected[1])?.name||''}]`)
  }else{
   await api('/api/universe/attach','POST',{partId:state.selected[1],targetId:state.selected[0],position:'after'})
   markGuideStep(2)
   await refreshUniverse();toast('별 가지를 파이프라인에 부착했습니다.')
  }
 }catch(e){toast(e.message)}
}
$('btnDisconnectEdge').onclick=async()=>{
 const found=geoFindEdgesToDisconnect(state.edges,state.selected,state.program)
 if(found.mode==='none'){toast('선을 끊을 노드를 선택하세요 (두 노드를 Shift+클릭하면 그 사이 선을 바로 끊어요).');return}
 if(!found.edges.length){toast(found.mode==='pair'?'고른 두 노드 사이에 이어진 선이 없습니다.':'고른 노드에 이어진 선이 없습니다.');return}
 try{
  let target=found.edges[0]
  const labelOf=e=>`[${state.nodeMap.get(e.from)?.name||e.from}] → [${state.nodeMap.get(e.to)?.name||e.to}]${e.port?` (입력 ${e.port})`:''}`
  if(found.edges.length===1){
   if(found.mode==='single'&&!confirm(`이 선을 끊을까요?\n${labelOf(target)}`))return
  }else{
   const listText=found.edges.map((e,i)=>`${i+1}) ${labelOf(e)}`).join('\n')
   const pick=prompt(`끊을 선 번호를 입력하세요:\n${listText}`,'1')
   if(pick===null)return
   const idx=Number(pick.trim())-1
   if(!Number.isInteger(idx)||idx<0||idx>=found.edges.length){toast('올바른 선 번호를 입력하세요.');return}
   target=found.edges[idx]
  }
  await api('/api/universe/disconnect','POST',{edgeId:target.id})
  await refreshUniverse()
  toast(`선을 끊었습니다: ${labelOf(target)}`)
 }catch(e){toast(e.message)}
}
$('btnDetachBranch').onclick=async()=>{
 const n=getPrimaryNode();if(!n){toast('탈착할 별 노드를 먼저 선택하세요.');return}
 try{
  const r=await api('/api/universe/detach','POST',{nodeId:n.id})
  await refreshUniverse()
  toast(`[${n.name}] 별을 탈착했습니다`+(r.rebridged?' (앞뒤 자동 재연결됨)':''))
 }catch(e){toast(e.message)}
}
// GEOMETRY-02: 바꾸기 — Shift+클릭으로 [바꿀 노드] 다음 [새 노드]를 고르면 선만 옮겨 끼운다 (geometry 우주)
$('btnReplace').onclick=async()=>{
 if(state.graphMode!=='geometry'){toast('바꾸기는 geometry(선이 프로그램인) 우주에서만 됩니다.');return}
 if(state.selected.length<2){toast('Shift+클릭으로 [바꿀 노드]와 [새 노드]를 차례로 선택하세요.');return}
 const [oldId,newId]=state.selected
 try{
  await api('/api/universe/replace','POST',{oldId,newId})
  state.selected=[newId]
  await refreshUniverse()
  toast(`[${state.nodeMap.get(oldId)?.name||oldId}] 자리에 [${state.nodeMap.get(newId)?.name||newId}]를 끼웠습니다 (선만 바뀜).`)
 }catch(e){toast(e.message)}
}
// GEOMETRY-03 3-3: 값 노드 / 답 표시 / 문지기 / 입력 이름 / 없어도 됨 (새 방식 우주)
function needGeometry(what){
 if(state.graphMode==='geometry')return true
 toast(`${what}는 새 방식(선이 프로그램) 우주에서만 됩니다. 새 프로젝트를 새 방식으로 만드세요.`);return false
}
$('btnValueNode').onclick=async()=>{
 if(!needGeometry('값 노드'))return
 const text=prompt('이 노드가 내보낼 값 (예: 70, "안녕", [1,2,3])','0');if(text===null)return
 try{
  const value=geoParseValue(text)
  const res=await api('/api/universe/nodes','POST',{name:'값 '+String(text).slice(0,12),kind:'data',source:'return input',input:value,card:{role:'빈 입력을 값으로 바꾼다'}})
  state.selected=[res.node.id];await refreshUniverse();toast('값 노드를 만들었습니다. 선으로 이어 쓰세요.')
 }catch(e){toast(e.message)}
}
$('btnOutputMark').onclick=async()=>{
 if(!needGeometry('답 표시'))return
 const n=getPrimaryNode();if(!n){toast('답으로 쓸 노드를 먼저 고르세요.');return}
 const on=!(Array.isArray(n.outputOf)&&n.outputOf.includes(state.program||'main'))
 try{await api('/api/universe/output','POST',{nodeId:n.id,on,program:state.program||'main'});await refreshUniverse();toast(on?`[${n.name}]을(를) 답으로 표시했습니다.`:`[${n.name}]의 답 표시를 지웠습니다.`)}catch(e){toast(e.message)}
}
$('btnGate').onclick=async()=>{
 if(!needGeometry('문지기'))return
 const n=getPrimaryNode();if(!n){toast('문지기로 만들 노드를 먼저 고르세요.');return}
 const on=n.gate!==true
 try{await api('/api/universe/gate','POST',{nodeId:n.id,on});await refreshUniverse();toast(on?`[${n.name}]은(는) 이제 문지기입니다. 코드가 true면 통과, false면 뒤쪽은 실행하지 않습니다.`:`[${n.name}]은(는) 이제 문지기가 아닙니다.`)}catch(e){toast(e.message)}
}
$('btnPortName').onclick=async()=>{
 if(!needGeometry('입력 이름'))return
 const n=getPrimaryNode();if(!n){toast('선이 들어오는 노드를 먼저 고르세요.');return}
 const ins=geoIncoming(state.edges,n.id,state.program)
 if(!ins.length){toast(`[${n.name}]으로 들어오는 선이 없습니다.`);return}
 try{
  for(const e of ins){
   const from=state.nodeMap.get(e.from)?.name||e.from
   const nm=prompt(`[${from}] → [${n.name}] 선의 입력 이름 (비우면 이름 없음)`,e.port||'')
   if(nm===null)continue
   await api('/api/universe/edge/port','POST',{edgeId:e.id,port:nm.trim()||null})
  }
  await refreshUniverse();toast('입력 이름을 바꿨습니다.')
 }catch(e){toast(e.message);await refreshUniverse()}
}
$('btnOptional').onclick=async()=>{
 if(!needGeometry('"없어도 됨"'))return
 const n=getPrimaryNode();if(!n){toast('합치기 노드를 먼저 고르세요.');return}
 const named=geoIncoming(state.edges,n.id,state.program).filter(e=>e.port)
 if(!named.length){toast('이름 있는 입력이 없습니다. 먼저 "입력 이름 붙이기"를 하세요.');return}
 const nm=prompt(`"없어도 됨"을 켜거나 끌 입력 이름: ${named.map(e=>e.port+(e.optional?'(없어도 됨)':'')).join(', ')}`,named[0].port);if(!nm)return
 const e=named.find(x=>x.port===nm.trim());if(!e){toast('그런 입력 이름이 없습니다.');return}
 try{await api('/api/universe/edge/optional','POST',{edgeId:e.id,on:!e.optional});await refreshUniverse();toast(e.optional?`입력 "${e.port}"은(는) 이제 꼭 있어야 합니다.`:`입력 "${e.port}"은(는) 이제 없어도 됩니다.`)}catch(err){toast(err.message)}
}
$('btnRunFromStart').onclick=async()=>{try{await executeSelectedNode(false,{fromStart:true})}catch(e){toast(e.message)}}

$('btnGroup').onclick=async()=>{
 if(state.selected.length<2){toast('Shift+클릭으로 2개 이상 선택하세요.');return}
 try{
  const res=await api('/api/universe/group','POST',{ids:state.selected,name:'노드 덩어리'})
  state.selected=[res.node.id];await refreshUniverse();toast('노드 덩어리로 묶었습니다.')
 }catch(e){toast(e.message)}
}
$('btnCopyInd').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 try{
  const res=await api('/api/universe/copy','POST',{sourceId:n.id,mode:'independent'})
  state.selected=[res.node.id];await refreshUniverse();toast('독립 복사본을 만들었습니다.')
 }catch(e){toast(e.message)}
}
$('btnCopyShared').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 try{
  const res=await api('/api/universe/copy','POST',{sourceId:n.id,mode:'shared'})
  state.selected=[res.node.id];await refreshUniverse();toast('공유 참조 노드를 만들었습니다.')
 }catch(e){toast(e.message)}
}
$('btnLock').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 try{
  await api(`/api/universe/nodes/${encodeURIComponent(n.id)}`,'PATCH',{locked:!n.locked})
  await refreshUniverse();toast(n.locked?'잠금 해제':'노드 잠금 (AI 수정 차단)')
 }catch(e){toast(e.message)}
}
$('btnDeleteNode').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 if(!confirm(`"${n.name}" 노드를 삭제할까요?`))return
 try{
  await api(`/api/universe/nodes/${encodeURIComponent(n.id)}`,'DELETE')
  state.selected=[];await refreshUniverse(false);toast('노드를 삭제했습니다.')
 }catch(e){toast(e.message)}
}
$('btnUndo').onclick=async()=>{try{const r=await api('/api/universe/undo','POST');toast(r.ok?'취소: '+r.label:r.message);await refreshUniverse()}catch(e){toast(e.message)}}
$('btnRedo').onclick=async()=>{try{const r=await api('/api/universe/redo','POST');toast(r.ok?'다시 실행: '+r.label:r.message);await refreshUniverse()}catch(e){toast(e.message)}}
$('btnTidy').onclick=async()=>{try{const r=await api('/api/universe/tidy','POST');toast(`예제 ${r.examplesMoved}개를 우측 구역으로 정리했습니다.`);await refreshUniverse()}catch(e){toast(e.message)}}
$('btnEditInput').onclick=async()=>{
 const n=getPrimaryNode();if(!n){toast('입력값을 바꿀 노드를 먼저 고르세요.');return}
 const cur=n.input===null||n.input===undefined?'':(typeof n.input==='string'?n.input:JSON.stringify(n.input))
 const text=prompt(`[${n.name}]의 입력값 (예: 10, "안녕", [1,2,3], {"a":1})`,cur)
 if(text===null)return
 try{
  const val=text.trim()===''?null:geoParseValue(text)
  await api(`/api/universe/nodes/${encodeURIComponent(n.id)}`,'PATCH',{input:val})
  await refreshUniverse()
  toast(`[${n.name}]의 입력값을 바꿨습니다.`)
 }catch(e){toast(e.message)}
}
if($('btnConfirmRole'))$('btnConfirmRole').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 const ru=geoRoleUiState(n)
 if(ru.btnDisabled){toast(ru.title);return}
 try{
  await api('/api/universe/role/confirm','POST',{nodeId:n.id,confirmed:ru.nextConfirmed})
  await refreshUniverse()
  toast(ru.nextConfirmed?`[${n.name}] 한 가지 일로 확인했습니다 (1node1role).`:`[${n.name}] 확인을 취소했습니다.`)
 }catch(e){toast(e.message)}
}
if($('btnAiVerifyRole'))$('btnAiVerifyRole').onclick=async()=>{
 const ids=state.selected.length?state.selected:(getPrimaryNode()?[getPrimaryNode().id]:[])
 if(!ids.length){toast('확인할 노드를 먼저 선택하세요.');return}
 const providerChoice=$('llmProvider')?$('llmProvider').value:'auto'
 try{
  const plan=await api('/api/universe/role/ai-verify/plan','POST',{
   nodeIds:ids,
   provider:providerChoice==='auto'?null:providerChoice,
   allowPaid:state.paidApprovedInSession,
  })
  if(!plan.budgetEnough){
   const msg=plan.maxExternalCalls===0
    ?'외부 AI 호출 예산이 0회여서 AI를 부르지 않았습니다.'
    :`남은 AI 예산(${plan.remainingBudget}회)이 필요한 호출 수(${plan.plannedCalls}회)보다 부족합니다.`
   toast(msg)
   addChat('ai',msg,{meta:'AI 확인 중단 · 0회 호출'})
   return
  }
  if(ids.length>1||plan.plannedCalls>0){
   if(!confirm(geoAiVerifyPlanMessage(plan)))return
  }
  let allowPaid=state.paidApprovedInSession
  if(plan.paidApprovalRequired&&!allowPaid){
   if(!confirm(`${plan.provider} 유료 모델을 ${plan.plannedCalls}번 호출합니다. 승인하시겠습니까?`))return
   allowPaid=true;state.paidApprovedInSession=true
  }
  const out=await api('/api/universe/role/ai-verify','POST',{
   nodeIds:ids,
   provider:providerChoice==='auto'?null:providerChoice,
   allowPaid,
  })
  await refreshUniverse()
  const lines=(out.results||[]).map(r=>`[${r.name||r.nodeId}] ${r.confirmLabel||r.status}: ${r.reason||''}`)
  addChat('ai',`AI 확인 완료 (호출 ${out.callsMade||0}회, 재사용 ${out.reusedCount||0}회)\n`+lines.join('\n'),{meta:`AI 확인 · ${out.provider||''}`})
  toast(`AI 확인 완료 (호출 ${out.callsMade||0}회)`)
 }catch(e){
  toast(e.message)
  addChat('err',e.message,{meta:'AI 확인 실패'})
 }
}
if($('btnSplitRole'))$('btnSplitRole').onclick=async()=>{
 const n=getPrimaryNode();if(!n){toast('쪼갤 노드를 먼저 선택하세요.');return}
 try{
  const prev=await api('/api/universe/role/split/preview','POST',{nodeId:n.id})
  if(!prev.splittable){
   toast(prev.reasonKo||'자동으로 쪼갤 수 없는 노드입니다.')
   addChat('ai',prev.reasonKo||'자동으로 쪼갤 수 없는 노드입니다.',{meta:'쪼개기 불가'})
   return
  }
  if(!confirm(geoSplitConfirmMessage(prev)))return
  const out=await api('/api/universe/role/split','POST',{nodeId:n.id,program:state.program||'main'})
  if(out.entryNodeId)state.selected=[out.entryNodeId]
  await refreshUniverse()
  addChat('ai',out.reasonKo,{meta:`안전 쪼개기 완료 · ${out.testedCount}건 비교`})
  toast(`"${n.name}" 쪼개기 완료 (${out.testedCount}건 일치 · Ctrl+Z로 되돌리기 가능)`)
 }catch(e){
  toast(e.message)
  addChat('err',e.message,{meta:'쪼개기 중단 (원본 유지)'})
 }
}
// GEOMETRY-03 3-4: a node in the middle runs "여기부터" (this button) — "처음부터" is the separate ⏮ button
$('btnRun').onclick=async()=>{try{await executeSelectedNode(false)}catch(e){toast(e.message)}}

async function buildTarget(target){
 const n=getPrimaryNode();if(!n){toast('배포할 노드를 선택하세요.');return}
 toast('빌드 중…')
 try{
  const r=await api('/api/nol/compile','POST',{nodeId:n.id,target})
  markGuideStep(3)
  addChat('ai',`독립 배포 파일 생성 완료 (${r.mode})`,{meta:'빌드',result:r.out})
  toast('빌드 완료: '+r.out)
 }catch(e){toast(e.message)}
}
$('btnBuildExe').onclick=()=>buildTarget('native')
$('btnBuildWasm').onclick=()=>buildTarget('wasm')
$('btnBuildPkg').onclick=()=>buildTarget('nolpkg')

// Optional Internal Code Peek Modal
$('btnPeekCode').onclick=()=>{
 const n=getPrimaryNode();if(!n){toast('노드를 먼저 선택하세요.');return}
 $('codeModalTitle').textContent=`내부 NOL 구조 · ${n.name}`
 $('codeAddress').textContent=n.address?n.address.slice(0,18)+'…':'@—'
 $('codeAddress').dataset.full=n.address||''
 if($('codeNameInput'))$('codeNameInput').value=n.name||''
 if($('codeInputEditor'))$('codeInputEditor').value=n.input===null||n.input===undefined?'':(typeof n.input==='string'?n.input:JSON.stringify(n.input))
 $('codeEditor').value=n.source
 const rel=state.edges.filter(e=>e.from===n.id||e.to===n.id)
 $('codeEdges').textContent=rel.length?'연결: '+rel.map(e=>`${state.nodeMap.get(e.from)?.name||e.from} → ${state.nodeMap.get(e.to)?.name||e.to}`).join(', '):'연결 없음'
 $('modalCode').showModal()
}
$('codeAddress').onclick=()=>{const f=$('codeAddress').dataset.full;if(f){navigator.clipboard?.writeText(f);toast('주소 복사됨')}}
$('btnSaveCode').onclick=async()=>{
 const n=getPrimaryNode();if(!n)return
 try{
  const patch={source:$('codeEditor').value}
  if($('codeNameInput')){
   const nm=$('codeNameInput').value.trim()
   if(nm&&nm!==n.name)patch.name=nm
  }
  if($('codeInputEditor')){
   const rawIn=$('codeInputEditor').value
   const nextIn=rawIn.trim()===''?null:geoParseValue(rawIn)
   if(JSON.stringify(nextIn)!==JSON.stringify(n.input??null))patch.input=nextIn
  }
  state.pendingInputTs=performance.now()
  await api(`/api/universe/nodes/${encodeURIComponent(n.id)}`,'PATCH',patch)
  $('modalCode').close();await refreshUniverse();toast('노드 설정과 코드를 반영했습니다.')
 }catch(e){toast(e.message)}
}

// Project & Local Workspace
$('btnWorkspace').onclick=async()=>{
 try{
  const r=await api('/api/workspace','POST',{browse:true})
  if(!r.cancelled){
   state.selected=[]
   toast('작업공간 지정 완료: '+r.workspaceDir)
   addChat('ai',`로컬 작업공간이 연결되었습니다:\n${r.workspaceDir}\n(프로젝트 저장·배포 파일이 이 폴더에 기록됩니다.)`,{meta:'작업공간'})
   await refreshUniverse(false,true)
  }
 }catch(e){toast(e.message)}
}
$('btnScanWs').onclick=async()=>{
 try{
  const r=await api('/api/workspace/scan','POST',{})
  toast(`작업공간 스캔: ${r.imported.length}개 파일을 우주의 별로 불러왔습니다.`)
  if(r.imported.length)addChat('ai',`로컬 폴더에서 ${r.imported.length}개 파일을 별 노드로 편입했습니다:\n${r.imported.join(', ')}`,{meta:'작업공간 스캔 · 0토큰'})
  await refreshUniverse()
 }catch(e){toast(e.message)}
}
// GEOMETRY-03 3-1/3-2 + BANJUNG-01: Cancel truly cancels (never wipes the workspace to create a legacy project).
$('btnNew').onclick=async()=>{
 const choice=prompt('새 프로젝트를 만듭니다 (지금 화면은 비워집니다).\n1 = 새 방식 (선으로 이은 대로 실행, 추천)\n2 = 옛 방식 (코드 글자로 이은 대로 실행)\n[취소]를 누르면 만들지 않습니다.','1')
 const parsed=geoParseNewProjectChoice(choice)
 if(parsed.cancelled){toast('새 프로젝트 만들기를 취소했습니다.');return}
 if(parsed.invalid){toast('1(새 방식) 또는 2(옛 방식)을 입력해 주세요.');return}
 try{
  const out=await api('/api/project/new','POST',parsed.body)
  state.selected=[];await refreshUniverse(false,true)
  toast(out.graphMode==='geometry'?'새 방식 프로젝트를 만들었습니다.':'옛 방식 프로젝트를 만들었습니다.')
 }catch(e){toast(e.message)}
}
$('btnSave').onclick=async()=>{try{const r=await api('/api/project/save','POST',{browse:!state.filePath});if(!r.cancelled)toast('저장 완료: '+r.filePath);await refreshUniverse()}catch(e){toast(e.message)}}
$('btnOpen').onclick=async()=>{try{const r=await api('/api/project/open','POST',{browse:true});if(!r.cancelled){state.selected=[];await refreshUniverse(false,true)}}catch(e){toast(e.message)}}
$('btnImport').onclick=async()=>{try{const r=await api('/api/nol/import','POST',{browse:true});if(!r.cancelled){if(r.root)state.selected=[r.root.id];toast(r.notes||'가져오기 완료');await refreshUniverse()}}catch(e){toast(e.message)}}
$('btnInternetHarvest').onclick=async()=>{
 const url=prompt('인터넷에서 가져올 오픈소스 파일 URL을 입력하세요 (GitHub / Raw JS / NOL):\n예) https://raw.githubusercontent.com/.../utils.js')
 if(!url||!url.trim())return
 toast('인터넷 연결 별로 오픈소스를 수집·분해 중…')
 try{
  const r=await api('/api/internet/harvest','POST',{url:url.trim()})
  if(r.cluster)state.selected=[r.cluster.id]
  await refreshUniverse(false)
  const names=r.parts.map(p=>`${p.name}${p.executable?'(실행가능)':'(참조)'}`).join(', ')
  addChat('ai',`🌐 [인터넷 연결] 별로 오픈소스를 내려받아 ${r.parts.length}개의 탈부착 별(실행 가능 ${r.executableCount}개)로 분해했습니다:\n${names}\n원하는 별 하나만 선택해 [탈착]하거나 다른 별에 연결해 바로 쓸 수 있습니다.`,{meta:`오픈소스 수집 · SHA-256 ${r.sha256.slice(0,12)} · 0토큰`})
  toast(`오픈소스 별 ${r.parts.length}개 분해 완료`)
 }catch(e){toast(e.message);addChat('err',e.message,{meta:'인터넷 수집 실패'})}
}
$('btnDream').onclick=async()=>{
 toast('🌙 꿈꾸는 엔진 실행 중 (외부 AI 호출 0회, 1,000건 검증)…')
 try{
  const r=await api('/api/dream/run','POST',{})
  await refreshUniverse()
  addChat('ai',`🌙 꿈꾸기 완료: ${r.summaryKo}`,{meta:'꿈꾸는 엔진 · 0토큰'})
  toast(r.summaryKo)
 }catch(e){toast(e.message);addChat('err',e.message,{meta:'꿈꾸기 중단'})}
}

$('btnAutoParts').onclick=async()=>{
 const {parts}=await api('/api/autoparts')
 const box=$('autoPartsList');box.replaceChildren()
 for(const p of parts){
  const d=document.createElement('div');d.className='list-item'
  const left=document.createElement('div')
  const b=document.createElement('b');b.textContent=String(p.name||'')
  const sp=document.createElement('span');sp.className='badge';sp.style.marginLeft='6px';sp.textContent=String(p.command||'')
  left.append(b,sp)
  const pill=document.createElement('span');pill.className='pill';pill.textContent=`재사용 ${p.hits||0}회`
  d.append(left,pill)
  box.appendChild(d)
 }
 $('modalAutoParts').showModal()
}

async function renderCreds(){
 const {providers}=await api('/api/credentials')
 const box=$('credsList');box.replaceChildren()
 for(const [p,v] of Object.entries(providers)){
  const d=document.createElement('div');d.className='list-item'
  const left=document.createElement('div')
  const b=document.createElement('b');b.textContent=p
  const txt=document.createTextNode(` · ${v.configured?v.masked:'미설정'} · ${v.effectiveModel||v.defaultModel||'미지정'} (${v.tier}) · ${v.verified?'검증됨':'미검증'}`)
  left.append(b,txt)
  const badge=document.createElement('span');badge.className='badge';badge.textContent=v.enabled?'활성':'비활성'
  d.append(left,badge)
  box.appendChild(d)
 }
 if(!Object.keys(providers).length){
  const sm=document.createElement('small');sm.style.color='var(--muted)';sm.textContent='등록된 API 키가 없습니다.'
  box.appendChild(sm)
 }
}
async function renderSubs(){
 const box=$('subsList')
 if(!box)return
 try{
  const {plans}=await api('/api/subscriptions')
  box.replaceChildren()
  const names={ChatGPTPlan:'ChatGPT 구독',ClaudePlan:'Claude 구독',GeminiPlan:'Gemini 구독'}
  for(const pl of plans||[]){
   const d=document.createElement('div');d.className='list-item'
   const left=document.createElement('div')
   const b=document.createElement('b');b.textContent=names[pl.provider]||pl.provider
   const st=document.createTextNode(` · ${pl.label}${pl.enabled?' · 켜짐':' · 꺼짐'}${pl.problem?' ('+pl.problem+')':''}`)
   left.append(b,st)
   const right=document.createElement('div');right.className='row';right.style.gap='4px'
   const toggle=document.createElement('button')
   toggle.textContent=pl.enabled?'끄기':'켜기'
   toggle.onclick=async()=>{
    try{
     if(!pl.enabled&&!localStorage.getItem('nol_sub_notice_seen')){
      alert('이 버튼은 네 구독 한도를 써요. 추가 API 요금 대신 내 구독 한도에서 차감됩니다.')
      localStorage.setItem('nol_sub_notice_seen','1')
     }
     await api('/api/subscriptions','POST',{provider:pl.provider,enabled:!pl.enabled})
     await renderSubs()
    }catch(e){toast(e.message)}
   }
   right.appendChild(toggle)
   if(pl.provider==='ChatGPTPlan'&&pl.loggedIn){
    const lo=document.createElement('button');lo.textContent='로그아웃'
    lo.onclick=async()=>{try{await api('/api/subscriptions/logout','POST',{provider:'ChatGPTPlan'});await renderSubs();toast('ChatGPT 구독 로그아웃 완료')}catch(e){toast(e.message)}}
    right.appendChild(lo)
   }
   d.append(left,right)
   box.appendChild(d)
  }
 }catch(e){box.textContent='구독 상태를 불러오지 못했습니다.'}
}
async function enableOrLoginSub(provider){
 try{
  if(!localStorage.getItem('nol_sub_notice_seen')){
   alert('이 버튼은 네 구독 한도를 써요. 추가 API 요금 대신 내 구독 한도에서 차감됩니다.')
   localStorage.setItem('nol_sub_notice_seen','1')
  }
  const {plans}=await api('/api/subscriptions')
  const cur=(plans||[]).find(x=>x.provider===provider)
  if(provider==='ChatGPTPlan'){
   if(!cur?.loggedIn){
    const r=await api('/api/subscriptions/login','POST',{provider})
    toast(r.message||'브라우저에서 ChatGPT 로그인을 마쳐 주세요.')
   }else{
    await api('/api/subscriptions','POST',{provider,enabled:true})
    toast('ChatGPT 구독을 켰습니다.')
   }
  }else{
   if(!cur?.installed){toast('프로그램이 안 깔려 있어요.');return}
   if(cur.loggedIn===false){
    const r=await api('/api/subscriptions/login','POST',{provider})
    toast(r.message||'공식 로그인 창을 열었습니다.')
   }
   await api('/api/subscriptions','POST',{provider,enabled:true})
   toast(`${provider} 구독을 켰습니다.`)
  }
  await renderSubs()
 }catch(e){toast(e.message)}
}
if($('btnSubChatGPT'))$('btnSubChatGPT').onclick=()=>enableOrLoginSub('ChatGPTPlan')
if($('btnSubClaude'))$('btnSubClaude').onclick=()=>enableOrLoginSub('ClaudePlan')
if($('btnSubGemini'))$('btnSubGemini').onclick=()=>enableOrLoginSub('GeminiPlan')

// Self-Hosting Live Token Badge + Safe Mode Toggle + Auto-Fallback Alert Banner
const selfhostUiState={tokens:0,cachedTokens:0,totalCalls:0,safeMode:false}
async function refreshSelfHostUI(){
 try{
  const st=await api('/api/selfhost/status')
  selfhostUiState.safeMode=!!st.safeMode
  const btn=$('btnSafeMode')
  if(btn)btn.textContent=st.safeMode?'🛡️ 안전모드: 켜짐':'🛡️ 안전모드'
  const out=await api('/api/selfhost/run','POST',{
   slot:'token_display',
   input:{tokens:selfhostUiState.tokens,cachedTokens:selfhostUiState.cachedTokens,totalCalls:selfhostUiState.totalCalls,large:false}
  })
  const badge=$('selfhostTokenBadge')
  if(badge&&out?.value){
   badge.textContent=out.value.label||badge.textContent
   if(out.value.fontSizePx)badge.style.fontSize=`${out.value.fontSizePx}px`
   badge.style.fontWeight=out.value.bold?'700':'400'
  }
  const banner=$('selfhostAlertBanner')
  if(banner){
   if(out?.fellBack&&out?.alert){
    banner.textContent=`⚠️ ${out.alert.reason}`
    banner.style.display='block'
   }else if(st.safeMode){
    banner.textContent='🛡️ 안전 모드가 켜져 있습니다. 모든 셀프호스팅 NOL 별 대신 원래 JS 비상구로 실행 중입니다.'
    banner.style.display='block'
   }else{
    banner.style.display='none'
   }
  }
 }catch{}
}
if($('btnSafeMode')){
 $('btnSafeMode').onclick=async()=>{
  try{
   await api('/api/selfhost/safe-mode','POST',{enabled:!selfhostUiState.safeMode})
   await refreshSelfHostUI()
   toast(selfhostUiState.safeMode?'안전 모드를 켰습니다 (원래 JS 비상구).':'안전 모드를 껐습니다 (NOL 별 활성).')
  }catch(e){toast('안전 모드 전환 실패: '+e.message,true)}
 }
}
setTimeout(()=>refreshSelfHostUI(),600)
$('btnCreds').onclick=async()=>{await renderSubs();await renderCreds();$('modalCreds').showModal()}
$('btnSaveCred').onclick=async()=>{
 try{
  const r=await api('/api/credentials','POST',{
   provider:$('credProvider').value,apiKey:$('credKey').value,
   model:$('credModel').value.trim(),endpoint:$('credEndpoint').value.trim(),tier:$('credTier').value
  })
  $('credKey').value=''
  toast(r.warnings?.length?r.warnings[0]:'Windows DPAPI로 안전 저장됨')
  await renderCreds()
 }catch(e){toast(e.message)}
}

window.onkeydown=e=>{
 const inText=document.activeElement&&(document.activeElement.tagName==='TEXTAREA'||document.activeElement.tagName==='INPUT')
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();$('btnSave').click()}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){e.preventDefault();$('searchBox').focus()}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'&&!inText){e.preventDefault();$('btnUndo').click()}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='y'&&!inText){e.preventDefault();$('btnRedo').click()}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='c'&&!inText){
  const n=getPrimaryNode()
  if(n){state.clipboardId=n.id;toast(`복사됨: ${n.name}`)}
 }
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='v'&&!inText&&state.clipboardId){
  e.preventDefault()
  api('/api/universe/copy','POST',{sourceId:state.clipboardId,mode:'independent'}).then(res=>{
   if(res.node)state.selected=[res.node.id]
   return refreshUniverse()
  }).then(()=>toast('붙여넣기 완료')).catch(err=>toast(err.message))
 }
 if(e.key==='Escape'&&!inText){state.selected=[];state.minimapDirty=true;syncSimulator();draw()}
}
window.onresize=draw
window.addEventListener('nol-locale-change',()=>{syncSimulator();draw()})

refreshUniverse(false)
