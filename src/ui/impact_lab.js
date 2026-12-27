// Isolated trial. Never persist an edited source from this panel.
function createImpactLab(container){
 const pane=document.createElement('details')
 const ui=(ko,en)=>window.nolI18n.locale==='en'?en:ko
 pane.innerHTML=`<summary>공유 별 변경 시험</summary>
 <p>원본과 분리된 메모리에서 실행합니다. 외부 작업은 지원하지 않습니다.</p>
 <details><summary>Version contracts · 연결 규칙</summary>
 <pre>// @nol-out mass.kg@1.4.0
// @nol-in mass.kg@^1.2.0</pre>
 <p>출력은 정확한 버전만 선언합니다. 입력의 ^1.2.0은 1.2.0 이상 2.0.0 미만, ^0.3.1은 0.3.1 이상 0.4.0 미만입니다. ^0.0.2는 0.0.2만 받습니다. 버전 없는 단위는 같은 이름의 무버전 단위와만 연결됩니다. 데이터 내용은 별도 시험하세요.</p></details>
 <select id="impactPart" aria-label="시험할 공유 별" style="max-width:100%"></select>
 <textarea id="impactCode" spellcheck="false" aria-label="시험용 NOL" rows="5" style="width:100%;box-sizing:border-box;font:12px monospace"></textarea>
 <button id="impactRun">변경 검증</button>
 <button id="impactReset">원본 비교</button>
 <label><input id="impactAuto" type="checkbox">편집 후 자동 검증</label>
 <p id="impactStatus" role="status"></p><div id="impactRows"></div>`
 container.append(pane)
 const el=id=>pane.querySelector('#'+id)
 const part=el('impactPart'),code=el('impactCode'),auto=el('impactAuto'),status=el('impactStatus'),rows=el('impactRows')
 let packet,info,seq=0,timer,primed=false,busy=false,pending=false
 function invalidate(){
  ++seq;clearTimeout(timer);pending=false
  rows.replaceChildren()
  status.textContent='아직 검증하지 않은 내용입니다.'
 }
 function reset(){
  invalidate()
  code.value=packet?.sources[part.value]||''
 }
 function load(next,meta){
  packet=next;info=meta;primed=false;auto.checked=false
  part.replaceChildren()
  for(const x of info?.shared||[])part.add(new Option(x.name+ui(' · '+x.files.length+'개 앱 / '+x.count+'개 별',' · '+x.files.length+' apps / '+x.count+' nodes'),x.address))
  pane.hidden=!info
  code.disabled=!part.value
  reset()
 }
 async function run(){
  clearTimeout(timer)
  if(!info)return
  if(busy){pending=true;return}
  const ticket=seq,address=part.value
  const change=address&&code.value!==packet.sources[address]?{address,source:code.value}:null
  const send=change=>api('/api/bundle/verify','POST',{packet,digest:info.digest,change})
  busy=true
  status.textContent='별자리 검증 중…'
  try{
   if(!primed&&change){
    await send(null)
    if(ticket!==seq)return
    primed=true
   }
   const r=await send(change)
   if(ticket!==seq)return
   primed=true
   status.textContent=ui('실행 '+r.runs+' · 재사용 '+(r.rows.length-r.runs)+' · 시험 변경 '+r.touched+'별 · '+r.ms.toFixed(1)+' ms','Executed '+r.runs+' · reused '+(r.rows.length-r.runs)+' · changed '+r.touched+' nodes · '+r.ms.toFixed(1)+' ms')
   rows.replaceChildren()
   for(const x of r.rows){
    const row=document.createElement('div')
    row.textContent=x.file.replace(/\.nolproj$/,'')+' · '+(x.reused?ui('재사용','Reused'):ui('실행','Executed'))+(x.changed===null?'':x.changed?ui(' · 이전 결과와 다름 · 미디어 '+x.mediaChanges+'개 변경',' · result changed · '+x.mediaChanges+' media changes'):ui(' · 이전 결과와 동일',' · result unchanged'))
    rows.append(row)
   }
  }catch(e){if(ticket===seq){status.textContent=e.message;rows.replaceChildren()}}
  finally{busy=false;if(pending){pending=false;void run()}}
 }
 part.onchange=reset
 el('impactRun').onclick=run
 el('impactReset').onclick=()=>{reset();return run()}
 code.oninput=()=>{invalidate();if(auto.checked)timer=setTimeout(run,700)}
 auto.onchange=()=>{if(!auto.checked)clearTimeout(timer)}
 container.closest('dialog').addEventListener('close',()=>{clearTimeout(timer);pending=false;auto.checked=false})
 load(null,null)
 return load
}
