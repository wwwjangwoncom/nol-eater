// Address book lives inside the existing star lab. File input is local only.
;(()=>{
 const lab=document.querySelector('dialog:has(#target)')
 const section=document.createElement('fieldset')
 section.innerHTML=`<legend>주소 번들</legend>
 <p>신뢰하는 .nolbundle 파일을 선택하세요. 열기 전에 현재 우주를 로컬에 백업합니다.</p>
 <input type="file" id="bundleFile" accept=".nolbundle" aria-label="주소 번들 선택">
 <button id="bundleExport">현재 우주 내보내기</button>
 <div style="margin-top:10px"><select id="bundleChoice" aria-label="프로젝트 선택" style="max-width:65%"></select>
 <button id="bundleOpen" disabled>선택한 우주 열기</button></div>
 <details><summary>공유 부품과 영향 범위</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details>
 <p role="status" style="overflow-wrap:anywhere"></p>`
 lab.querySelector('#target').after(section)
 const el=id=>section.querySelector('#'+id)
 const ui=(ko,en)=>window.nolI18n.locale==='en'?en:ko
 const choice=el('bundleChoice'),open=el('bundleOpen'),file=el('bundleFile'),status=section.querySelector('[role=status]')
 const impact=createImpactLab(section)
 let packet,info
 async function preview(){
  impact(null,null)
  open.disabled=true
  choice.replaceChildren()
  section.querySelector('pre').textContent=''
  if(!file.files.length)return
  file.disabled=true
  try{
   if(file.files[0].size>14000000)throw Error('파일 크기 제한 14 MB')
   packet=JSON.parse(await file.files[0].text())
   info=await api('/api/bundle/preview','POST',{packet})
   for(const item of info.items)choice.add(new Option(item.file+' · '+item.nodes+ui('별',' nodes'),item.file))
   status.textContent=ui(info.items.length+'개 프로젝트 · 고유 소스 '+info.unique+'개 · 같은 ID에 다른 주소 '+info.variants+'개',info.items.length+' projects · '+info.unique+' unique sources · '+info.variants+' conflicting IDs')
   section.querySelector('pre').textContent=info.shared.map(x=>x.name+' × '+x.count+'\n'+x.files.join(', ')).join('\n\n')||ui('공유 부품 없음','No shared parts')
   impact(packet,info)
   open.disabled=false
  }catch(e){status.textContent=e.message}finally{file.disabled=false}
 }
 file.onclick=()=>{file.value=""}
 file.onchange=preview
 open.onclick=async()=>{
  open.disabled=file.disabled=true
  try{
   const result=await api('/api/bundle/open','POST',{packet,file:choice.value,stamp:info.stamp,digest:info.digest})
   state.selected=[]
   await refreshUniverse(false,true)
   lab.close()
   toast(result.file+ui(' 열림 · 이전 우주 백업 ',' opened · previous universe backed up at ')+result.backup)
   status.textContent=ui('이전 우주 백업 ','Previous universe backup: ')+result.backup
  }catch(e){status.textContent=e.message+ui(' 파일을 다시 선택하세요.',' Select the file again.')}
  finally{file.disabled=false;file.value=''}
 }
 el('bundleExport').onclick=async()=>{
  try{
   const data=await api('/api/bundle/export','POST',{})
   const link=document.createElement('a')
   link.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}))
   link.download='universe.nolbundle'
   link.click()
   setTimeout(()=>URL.revokeObjectURL(link.href),60000)
   status.textContent=ui('다운로드 요청 완료 · 입력값과 이전 버전도 포함됩니다.','Download requested. Inputs and previous versions are included.')
  }catch(e){status.textContent=e.message}
 }
})()
