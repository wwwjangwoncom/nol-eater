// Sparse nearest-neighbour classifier over Korean character unigrams and bigrams.
function features(text){
 const x=text.toLowerCase().replace(/[\s.!?。]+/g,'')
 return new Set([...x,...Array.from({length:Math.max(0,x.length-1)},(_,i)=>x.slice(i,i+2))])
}
function learn(samples){
 const groups=[]
 for(const [intent,examples] of Object.entries(samples))
  for(const phrase of examples.split('|'))groups.push([intent,features(phrase)])
 return text=>{
  if(!text||text.length>65||/말고|하지마|하지 마|하지 않|하지말|금지|아니|대신|말아|말자|않아|빼지|하지 말|제외하지|안 붙|안 넣|안 해|하지는|취소하지/.test(text))return
  const v=features(text.replace(/해\s*주세요[.!?]*$/,"해줘")),scores=new Map()
  for(const [intent,f] of groups){
   let common=0
   for(const k of f)if(v.has(k))common++
   const score=common/Math.sqrt(f.size*v.size)
   if(score>(scores.get(intent)||0))scores.set(intent,score)
  }
  const top=[...scores].sort((a,b)=>b[1]-a[1])
  if(top[0]?.[1]>=.77&&top[0][1]-(top[1]?.[1]||0)>=.09)return top[0][0]
 }
}
const training={pop:'마지막 스킬 떼줘|마지막 기능 제거해줘|마지막 기능 빼줘|마지막 노드 빼줘|마지막 스킬 삭제'}
for(const [k,terms] of Object.entries({V:'부가세|부가가치세|부가세 10%',D:'할인 10%|10% 할인|10퍼센트 할인',A:'절댓값|절대값',R:'반올림',S:'제곱',P:'백분율'})){
 for(const [sign,tails] of [['+','붙여줘|추가|추가해줘|적용해줘|해줘|넣어줘|적용|붙여 주세요'],['-','빼줘|제거해줘|삭제|떼줘|없애줘|제거|취소해줘']]){
  training[sign+k]=terms.split('|').flatMap(t=>tails.split('|').map(s=>t+s)).join('|')
 }
}
const predictSkill=learn(training)
function localSkill(s,top){
 if(!top||/[^가-힣\s0-9%.!?]/.test(s)||/\d/.test(s)&&s.match(/\d+/g).join(',')!=='10')return
 let code=predictSkill(s)
 if(code==='pop')return top==='base'?undefined:'-'+top
 if(!code||code[0]==='-'&&code[1]!==top)return
 if(code[1]==='D'&&!/10\s*(%|퍼센트)/.test(s))return
 if(/\d/.test(s)&&(!['D','V'].includes(code[1])||!/10\s*(%|퍼센트)/.test(s)))return
 return code
}
function rootsOf(id){
 if(!find(id))return []
 const seen=new Set([id]),roots=[]
 for(const k of seen){
  const up=users.get(k)
  if(!up?.size)roots.push(k)
  else for(const next of up)seen.add(next)
 }
 return roots
}
// Delivery goes to the root pane by source ID. No intermediate model messages.
function directRead(source,epoch=++tick){
 const value=bindNode(source).read(epoch)
 if(!Number.isFinite(value))throw Error('직송할 값을 계산할 수 없어요.')
 return {source,value}
}
function directPanel(n){
 const ids=rootsOf(n.id).filter(id=>id!==n.id)
 if(!ids.length){
  if([...parents(n.id)].some(k=>k!==n.id&&find(k).report)){
   btn(stage,'직송값만 보기',()=>showResults(n.id,true))
  }
  return
 }
 const row=el('div',stage);row.className='row'
 btn(row,n.report?'직송 해제':'최상위 직송',()=>{
  change();n.report=!n.report;select(n.id);save(false)
  if(n.report)run()
 })
 if(n.report)for(const id of ids)btn(row,'↑ #'+id,()=>{select(id);showResults(id,true)})
}
function showResults(id,only=false){
 const epoch=++tick,n=find(id),dest=$('#reports')
 dest.replaceChildren()
 const write=(source,prefix)=>{
  try{const r=directRead(source,epoch);el('small',dest,prefix+'  '+Number(r.value.toPrecision(12)))}
  catch(e){el('small',dest,prefix+'  '+e.message)}
 }
 if(!users.get(id)?.size){
  for(const k of parents(id))if(k!==id&&find(k).report)write(k,'#'+k+' → 최상위 #'+id)
 }else if(n.report)write(id,'#'+id+' → '+rootsOf(id).map(k=>'#'+k).join(', '))
 if(only){$('#res').textContent='하위 결과 직송';return}
 const result=bindNode(id).read(epoch)
 if(!Number.isFinite(result))throw Error('0으로 나누기 또는 숫자 범위를 확인하세요.')
 return result
}
const filterNames={U:'안 읽음',S:'별표',Q:'제목 검색',L:'최신순',T:'최대 3통'}
const sampleMail=['Quote A','Re: QUOTE','Hello','quote B','Quote C','Quote D','공지','Quote E'].map((title,i)=>({id:i+1,t:[2,7,4,8,3,6,1,5][i],title,read:i===3,star:i!==5}))
let mailState='',mailQuery='quote'
try{mailState=compileNol('',localStorage.getItem('nol.mail.v1')||'@00')}catch{}
function mailLab(){
 popup('NOL · 메일함 조립')
 dlg.classList.add('nollab')
 dlg.addEventListener('close',()=>dlg.classList.remove('nollab'),{once:true})
 el('small',dlg,'샘플 8통 · 실제 메일과 연결되지 않습니다.')
 const form=el('form',dlg),input=el('input',form)
 input.placeholder='안 읽은 것만 남기고 별표도 적용해';input.maxLength=500
 const send=el('button',form,'↑');send.className='go';send.title='편집 제안'
 const status=el('div',dlg);status.className='proposal'
 const trace=el('div',dlg);trace.className='trace'
 const line=el('div',dlg);line.className='row'
 const search=el('input',dlg);search.placeholder='검색할 제목';search.value=mailQuery
 const tools=el('div',dlg);tools.className='row'
 const undo=[],back=btn(tools,'↶ 되돌리기',()=>{if(undo.length)commit(undo.pop(),'되돌리기',false)})
 btn(tools,'전체 보기',()=>commit('','='))
 const details=el('details',dlg);el('summary',details,'명령어 보기')
 el('p',details,'+U 안 읽음 · +S 별표 · +Q 제목 검색 · +L 최신순 · +T 3통 제한. − 대신 키보드의 - 로 해제하세요. =SL 로 조합 전체를 교체하고 @0A 로 같은 조합을 불러옵니다.')
 const list=el('div',dlg)
 const label=code=>[...code].map(k=>filterNames[k]).join(' → ')||'전체 메일'
 let revision=0,last='저장된 구성'
 function commit(next,source,record=true){
  if(record&&mailState!==next)undo.push(mailState)
  revision++;mailState=next;last=source;status.replaceChildren()
  try{localStorage.setItem('nol.mail.v1',hex(next))}catch{status.textContent='이 브라우저에 저장할 수 없습니다.'}
  renderMail()
 }
 function renderMail(){
  line.replaceChildren();list.replaceChildren();trace.replaceChildren()
  back.disabled=!undo.length
  search.hidden=!mailState.includes('Q')
  el('small',trace,'Rust / WASM  ·  1 byte')
  el('strong',trace,hex(mailState))
  el('div',trace,last+'  →  '+label(mailState))
  for(const k of alphabet){
   const active=mailState.includes(k),cmd=(active?'-':'+')+k
   const b=btn(line,(active?'✓ ':'＋ ')+filterNames[k],()=>commit(compileNol(mailState,cmd),cmd))
   if(active)b.className='go'
   b.setAttribute('aria-pressed',String(active))
  }
  const rows=mailRows(mailState,mailQuery)
  el('p',list,'결과 '+rows.length+'통')
  for(const r of rows){
   const row=el('div',list);row.className='mailrow'
   el('b',row,r.star?'★':'☆');el('span',row,r.title);el('small',row,r.read?'읽음':'안 읽음')
  }
 }
 search.oninput=()=>{mailQuery=search.value;renderMail()}
 form.onsubmit=async e=>{
  e.preventDefault()
  const s=input.value.trim(),current=mailState,rev=revision
  if(!s||send.disabled)return
  send.disabled=true;status.textContent='해석 중…'
  try{
   const direct=/^[@=+-]/.test(s)
   let cmd=direct?s:inferMail(s),via=direct?'ISA':'NOL Model'
   if(!cmd){
    if(!allowed.size)throw Error('판단을 보류했어요. 아래 버튼을 쓰거나 ⚙에서 AI를 연결하세요.')
    for(const p of allowed){
     try{
      const r=await api(p,'View='+(current||'ALL')+'\n'+s,keys[p],'mail')
      if(!/^(ALL|(?=.)U?S?Q?L?T?)$/.test(r.command))throw Error('지원하지 않는 편집입니다.')
      cmd='='+(r.command==='ALL'?'':r.command);via=p+' · '+(r.tokens??'—')+' tokens';break
     }catch(error){if(error.status!==429||p===[...allowed].at(-1))throw error}
    }
   }else via+=' · 외부 호출 0회'
   if(rev!==revision||!status.isConnected)return
   const next=compileNol(current,cmd)
   status.replaceChildren()
   el('small',status,via)
   el('div',status,cmd+' → '+hex(next)+' · '+label(next))
   if(next!==current)btn(status,'적용',()=>{if(revision===rev){commit(next,cmd);input.value=''}}).className='go'
   else el('small',status,'이미 적용된 구성입니다.')
  }catch(error){status.textContent=error.message}finally{send.disabled=false}
 }
 renderMail()
}
const formulaType=learn({
 D:'0원에서 0% 할인|0만원짜리 0% 깎아줘|0원에 0% 할인',
 R:'압하율 0mm → 0mm|압연 전 0mm, 후 0mm. 압하율을 %로 계산|0mm를 0mm로 압연한 압하율',
 W:'0mm 두께, 폭 0mm, 길이 0m인 강판의 질량 kg 계산. 밀도 0kg/m³|두께 0mm 폭 0mm 길이 0m 강판 무게 밀도 0kg/m3',
 Q:'설비 0만 달러에 운임 0달러를 더하고 합계의 0%를 수수료로 추가. 달러당 0원으로 환산',
 S:'게임에서 (0,0,0)와 (0,0,0) 사이 3D 거리의 제곱'
})
function knownFormula(s){
 const type=formulaType(s.replace(/\d+(?:\.\d+)?/g,'0'))
 if(!type)return
 try{const plan=local(s);if(plan.command.startsWith(type+' '))return plan}catch{}
}
