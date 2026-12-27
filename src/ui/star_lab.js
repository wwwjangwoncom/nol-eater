// Same-origin UI. Never evaluate or render server text as markup.
(()=>{
 const open=document.createElement('button')
 open.textContent='별 실험실'
 open.id='starLab'
 document.getElementById('btnOpen').after(open)
 const box=document.createElement('dialog')
 box.style.cssText='color:#e7f2ff;background:#101c30;border:1px solid #536a89;border-radius:15px;width:min(580px,86vw);max-height:76vh;overflow:auto;padding:22px'
 box.innerHTML=`<form method="dialog"><button style="float:right">닫기</button></form>
 <h2>별 실험실</h2>
 <p id="target"></p>
 <fieldset><legend>우수사례</legend>
 <input aria-label="우수사례 별 ID" placeholder="우수사례 별 ID" id="ref">
 <button id="attach">연결</button> <button id="detach">분리</button></fieldset>
 <fieldset><legend>외부 도구</legend><input aria-label="도구 검색어" placeholder="검색어" id="query">
 <button id="searchTools">온라인 검색</button></fieldset>
 <fieldset><legend>실시간 규칙</legend><input id="grow" type="number" min="0" step="0.01" aria-label="GROW" placeholder="GROW">
 <button id="readRules">조회</button> <button id="tune">적용</button> <button id="undoRules">규칙 되돌리기</button></fieldset>
 <pre role="status" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:28vh;overflow:auto"></pre>`
 document.body.append(box)
 const el=id=>box.querySelector('#'+id),log=box.querySelector('pre')
 const ui=(ko,en)=>window.nolI18n.locale==='en'?en:ko
 let target,busy=false
 open.onclick=()=>{
  target=getPrimaryNode()
  el('target').textContent=target?ui('대상 · ','Target · ')+target.name+' / '+target.id:ui('우수사례를 연결하려면 대상 별을 먼저 선택하세요.','Select a target node before attaching a reference.')
  log.textContent='';box.showModal()
 }
 function bind(id,fn){
  el(id).onclick=async()=>{
   if(busy)return
   busy=true;log.textContent=ui('실행 중…','Running…')
   try{const data=await fn();log.textContent=JSON.stringify(data,null,2)?.slice(0,6000)||ui('완료','Done')}
   catch(e){log.textContent=e.message}finally{busy=false}
  }
 }
 for(const op of ['attach','detach'])bind(op,async()=>{
  const refNodeId=el('ref').value.trim()
  if(!target||!refNodeId)throw Error('대상과 우수사례 ID를 확인하세요.')
  const r=await api('/api/references/'+op,'POST',{refNodeId,targetNodeId:target.id})
  await refreshUniverse();return r
 })
 bind('searchTools',()=>{
  const query=el('query').value.trim()
  if(!query)throw Error('검색어를 입력하세요.')
  return api('/api/tools/discover','POST',{query,searchOnly:true})
 })
 bind('readRules',async()=>{const r=await api('/api/bridge/rules');el('grow').value=r.rules.grow;return r})
 bind('tune',()=>{
  const grow=el('grow').valueAsNumber
  if(!Number.isFinite(grow)||grow<0)throw Error('0 이상의 GROW를 입력하세요.')
  return api('/api/bridge/rules/tune','POST',{patch:{grow}})
 })
 bind('undoRules',()=>api('/api/bridge/rules/undo','POST',{}))
})()
