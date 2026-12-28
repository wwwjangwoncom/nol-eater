'use strict'
const $=id=>document.getElementById(id)
let ids=[]
function addStep(id='demo.double.v1',input='{"version":"1.0.0","value":7}',linked=false){
 const el=document.createElement('div');el.className='step'
 const h=document.createElement('h3');h.textContent='Node '+($('steps').children.length+1);el.append(h)
 const label=document.createElement('label');label.textContent='검증 노드';const select=document.createElement('select')
 for(const name of ids){const option=document.createElement('option');option.value=name;option.textContent=name;select.append(option)}
 select.value=id;label.append(select);el.append(label)
 const checkLabel=document.createElement('label');const check=document.createElement('input');check.type='checkbox';check.checked=linked;checkLabel.append(check,document.createTextNode('이전 숫자 결과 연결 (demo 전용)'));el.append(checkLabel)
 const inputLabel=document.createElement('label');inputLabel.textContent='입력 JSON';const textarea=document.createElement('textarea');textarea.value=input;inputLabel.append(textarea);el.append(inputLabel)
 const update=()=>textarea.disabled=check.checked;check.addEventListener('change',update);update()
 $('steps').append(el)
}
$('add').addEventListener('click',()=>{if($('steps').children.length<16)addStep()})
$('run').addEventListener('click',async()=>{
 $('run').disabled=true;$('status').textContent='실행 중';$('suggestion').hidden=true;$('output').textContent=''
 try{
  const steps=Array.from($('steps').children).map(el=>{
   const node_id=el.querySelector('select').value
   return el.querySelector('input').checked?{node_id,from_previous:true}:{node_id,input:JSON.parse(el.querySelector('textarea').value)}
  })
  const r=await fetch('/api/workflow/run',{method:'POST',headers:{'content-type':'application/json','x-nol-csrf':document.querySelector('meta[name="nol-csrf"]').content},body:JSON.stringify({locale:'ko',steps})})
  const data=await r.json()
  if(!r.ok)throw Error(data.error?.code||'실행 실패')
  $('status').textContent='성공 · 동일 작업 '+data.completed_runs+'회 · LLM '+data.extra_llm_calls+'회'
  $('output').textContent=JSON.stringify(data,null,2)
  if(data.node_suggestion==='놀이터에 추가할까요?'){$('suggestion').textContent=data.node_suggestion;$('suggestion').hidden=false}
 }catch(e){$('status').textContent='실패 · '+e.message}
 finally{$('run').disabled=false}
})
fetch('/api/workflow/nodes').then(r=>r.json()).then(data=>{
 ids=data.nodes.map(x=>x.id)
 addStep();addStep('demo.double.v1','',true)
 $('status').textContent='준비 완료'
}).catch(()=>{$('status').textContent='노드 목록을 읽지 못했습니다';$('run').disabled=true})
