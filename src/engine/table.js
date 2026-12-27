// NOL Table v1. No eval. Compile names to column indices and numeric opcodes.
const NolTable=(()=>{
 const fail=m=>{throw Error(m)}
 const num=/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i
 function number(x){
  const s=String(x).trim()
  if(!num.test(s)||!Number.isFinite(+s)||Math.abs(+s)>Number.MAX_SAFE_INTEGER)fail('숫자 범위를 확인하세요. 값 '+s.slice(0,32))
  return +s
 }
 function parse(text){
  if(text.length>2000000)fail('한 번에 200만 자까지 읽을 수 있어요.')
  const s=text.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n')
  const sep=s.split('\n',1)[0].includes('\t')?'\t':','
  let list=[],row=[],word='',quote=false,closed=false
  for(let i=0;i<=s.length;i++){
   const c=s[i]??'\n'
   if(quote){
    if(c==='"'){if(s[i+1]==='"'){word+='"';i++}else{quote=false;closed=true}}
    else word+=c
   }else if(c===sep||c==='\n'){
    row.push(word);word='';closed=false
    if(row.length>100)fail('최대 100열입니다.')
    if(c==='\n'){
     if(row.length>1||row[0]!=='')list.push(row)
     row=[]
     if(list.length>10001)fail('최대 10,000행입니다.')
    }
   }else if(c==='"'&&!word&&!closed)quote=true
   else if(closed||c==='"')fail('따옴표를 확인하세요.')
   else word+=c
  }
  if(quote)fail('따옴표가 닫히지 않았어요.')
  if(!list.length)fail('열 이름을 포함한 표를 넣어 주세요.')
  const names=list.shift().map(x=>x.trim())
  if(names.some(x=>!x)||new Set(names).size!==names.length)fail('첫 줄에 중복 없이 열 이름을 적어 주세요.')
  list.forEach((r,i)=>{if(r.length!==names.length)fail((i+2)+'행의 열 개수가 달라요.')})
  return {names,rows:list}
 }
 function split(src){
  let q=false,b='',steps=[]
  for(const c of src){
   if(c==='"')q=!q
   if(!q&&(c==='|'||c==='\n')){
    if(!b.trim()&&c==='|')fail('빈 단계를 확인하세요.')
    if(b.trim())steps.push(b.trim())
    b=''
   }else b+=c
  }
  if(q||src.trim().endsWith('|'))fail('닫는 따옴표나 마지막 단계를 확인하세요.')
  if(b.trim())steps.push(b.trim())
  if(steps.length>40||src.length>4000)fail('명령은 40단계, 4,000자 이내로 입력하세요.')
  return steps
 }
 const ops=['','+','-','*','/','>','>=','<','<=','=','!=','~']
 function compile(src,headers){
  const names=headers.slice()
  const col=x=>{const i=names.indexOf(x.trim());if(i<0)fail('열을 찾지 못했어요. '+x.trim());return i}
  const arg=x=>num.test(x.trim())?{value:number(x)}:{index:col(x)}
  return split(src).map((text,idx)=>{
   try{
    let m,ins
    if((m=text.match(/^#\s*(\d+)$/))){
     if(+m[1]>10000)fail('행 수는 0~10000 사이로 지정하세요.')
     ins={op:14,count:+m[1]}
    }else if((m=text.match(/^([↑↓])(.+)$/)))ins={op:m[1]==='↑'?12:13,index:col(m[2])}
    else if((m=text.match(/^([^:=<>!~"]+):=\s*(.+?)\s*([+*/-])\s*(.+)$/))){
     const name=m[1].trim()
     if(!name||names.includes(name))fail('새 열 이름을 지정하세요.')
     ins={op:ops.indexOf(m[3]),a:arg(m[2]),b:arg(m[4]),name}
     names.push(name)
    }else if((m=text.match(/^([^:=<>!~"]+?)\s*(>=|<=|!=|>|<|=|~)\s*(.+)$/))){
     const op=ops.indexOf(m[2]),v=m[3].trim()
     if(v.includes('"')&&!/^"(?:[^"]|"")*"$/.test(v))fail('문자열의 따옴표를 확인하세요.')
     ins={op,index:col(m[1]),value:op<9?number(v):v.startsWith('"')?v.slice(1,-1).replaceAll('""','"'):v}
    }else fail('예시  금액:=단가*수량 | ↓금액 | #3')
    return {...ins,text}
   }catch(e){fail((idx+1)+'단계 · '+e.message)}
  })
 }
 function execute(data,program){
  let {rows,names}=data
  const stages=[{rows,names,text:'원본'}]
  program.forEach(({op,a,b,name,index,value,count,text},i)=>{
   try{
    if(op<=4){
     names=[...names,name]
     rows=rows.map((r,j)=>{
      const read=x=>x.value??number(r[x.index])
      const result=nolVM.scalar(op,read(a),read(b))
      if(!Number.isFinite(result)||Math.abs(result)>Number.MAX_SAFE_INTEGER)fail((j+1)+'번째 값의 나눗수 또는 범위를 확인하세요.')
      return [...r,result]
     })
    }else if(op<9)rows=rows.filter(r=>nolVM.scalar(op,number(r[index]),value))
    else if(op<=11)rows=rows.filter(r=>{
     const x=String(r[index])
     return op===9?x===value:op===10?x!==value:x.toLowerCase().includes(value.toLowerCase())
    })
    else if(op<=13){
     const numeric=rows.every(r=>num.test(String(r[index]).trim())&&Number.isFinite(+r[index])&&Math.abs(+r[index])<=Number.MAX_SAFE_INTEGER)
     const sign=op===12?1:-1
     rows=rows.slice().sort((x,y)=>sign*(numeric?+x[index]-y[index]:String(x[index]).localeCompare(String(y[index]),'ko',{numeric:true})))
    }else rows=rows.slice(0,count)
    stages.push({rows,names,text})
   }catch(e){fail((i+1)+'단계 · '+e.message)}
  })
  return stages
 }
 function csv({names,rows}){
  return '\uFEFF'+[names,...rows].map(r=>r.map(x=>{
   const s=String(x),safe=/^\s*[=+@-]/.test(s)&&!num.test(s)?"'"+s:s
   return '"'+safe.replaceAll('"','""')+'"'
  }).join(',')).join('\r\n')
 }
 return {parse,compile,execute,csv,split}
})()
function tableLab(){
 popup('NOL · 표 조립')
 dlg.classList.add('tables')
 dlg.addEventListener('close',()=>dlg.classList.remove('tables'),{once:true})
 const slot='nol.table.recipes.v1'
 let presets=[],current,latest,revision=0
 try{const raw=JSON.parse(localStorage.getItem(slot)||'[]');if(Array.isArray(raw))presets=raw.filter(p=>p&&typeof p.name==='string'&&typeof p.src==='string')}catch{}
 el('small',dlg,'이 창은 기기 안에서 실행됩니다. 원본 표는 저장하거나 전송하지 않아요.')
 const grid=el('div',dlg);grid.className='workbench'
 const left=el('div',grid),right=el('div',grid)
 const row=p=>{const d=el('div',p);d.className='row';return d}
 const label=(p,t)=>{const d=el('b',p,t);d.className='subhead';return d}
 const bar=row(left);label(bar,'01  데이터')
 const file=el('input',left);file.type='file';file.accept='.csv,.tsv,.txt';file.hidden=true
 btn(bar,'CSV 열기',()=>file.click())
 const input=el('textarea',left);input.id='tableInput';input.rows=7;input.spellcheck=false;input.setAttribute('aria-label','표 데이터')
 input.value='품목,상태,단가,수량\n압연기,판매중,750000,1\n권취기,판매중,63000,2\n슬리터,예약,430000,1\n레벨러,판매중,190000,1\n프레스,판매중,120000,3\n베어링,판매중,850,40'
 const codebar=row(left);label(codebar,'02  NOL 명령')
 const runButton=btn(codebar,'▶ 실행',()=>runTable());runButton.className='go'
 const src=el('textarea',left);src.rows=4;src.id='tableCode';src.spellcheck=false;src.setAttribute('aria-label','NOL 코드')
 src.value='상태="판매중" | 금액:=단가*수량 | ↓금액 | #3'
 const build=el('details',left);el('summary',build,'＋ 버튼으로 단계 만들기')
 const fields=row(build)
 function selector(title){
  const s=el('select',fields);s.setAttribute('aria-label',title);return s
 }
 function option(s,name,value){
  const o=el('option',s,name);o.value=value
 }
 const op=selector('작업')
 for(const [k,v] of Object.entries({'=':'일치','~':'포함','>=':'이상','<=':'이하','↓':'내림차순','↑':'오름차순','#':'앞에서 N행','*':'곱하기','/':'나누기','+':'더하기','-':'빼기'}))option(op,v,k)
 const first=selector('기준 열'),second=selector('계산할 열')
 const value=el('input',fields);value.placeholder='비교할 값'
 const newName=el('input',fields);newName.placeholder='새 열 이름'
 function layout(){
  const math='*/+-'.includes(op.value)
  first.hidden=op.value==='#'
  second.hidden=newName.hidden=!math
  value.hidden=math||'↑↓'.includes(op.value)
  value.placeholder=op.value==='#'?'행 수':'비교할 값'
 }
 function refresh(){
  try{
   const d=NolTable.parse(input.value)
   const cols=NolTable.execute(d,NolTable.compile(src.value,d.names)).at(-1).names
   for(const s of [first,second]){
    const old=s.value;s.replaceChildren()
    for(const name of cols)option(s,name,name)
    if(cols.includes(old))s.value=old
   }
   layout()
  }catch(e){note.textContent=e.message}
 }
 op.onchange=layout
 build.ontoggle=()=>{if(build.open)refresh()}
 btn(fields,'단계 추가',()=>{
  const k=op.value,a=first.value,b=second.value,v=value.value.trim()
  let text
  if(k==='#')text='#'+v
  else if('↑↓'.includes(k))text=k+a
  else if('*/+-'.includes(k))text=newName.value.trim()+':='+a+k+b
  else text=a+k+(['=','~'].includes(k)?'"'+v.replaceAll('"','""')+'"':v)
  try{
   if(!value.hidden&&!v)throw Error('값을 입력하세요.')
   const test=[src.value.trim(),text].filter(Boolean).join(' | ')
   const d=NolTable.parse(input.value),plan=NolTable.compile(test,d.names)
   if(plan.length!==NolTable.split(src.value).length+1)throw Error('한 단계씩 추가하세요.')
   NolTable.execute(d,plan)
   src.value=test;runTable();refresh()
  }catch(e){note.textContent=e.message}
 })
 btn(fields,'끝 단계 떼기',()=>{
  try{src.value=NolTable.split(src.value).slice(0,-1).join(' | ');runTable();refresh()}catch(e){note.textContent=e.message}
 })
 layout()
 const info=el('details',left);el('summary',info,'사용법과 명령 예시')
 el('p',info,'엑셀에서 열 이름까지 복사해 위쪽 칸에 붙여 넣으세요. UTF-8 CSV도 지원합니다. 최대 10,000행, 100열까지 읽습니다.')
 el('p',info,'한 줄에 한 단계씩 적거나 | 로 연결합니다. Ctrl+Enter로 실행하고 오른쪽 단계를 눌러 중간 결과를 확인하세요.')
 for(const t of ['상태="예약"  ·  일치','품목~"기"  ·  포함','단가>=100000  ·  숫자 비교','합계:=단가*수량  ·  새 열 (+ − * / 중 한 연산, 뺄셈은 -)','↓합계  ·  내림차순 / ↑합계  ·  오름차순','#3  ·  앞에서 3행'])el('div',info,t)
 const savebar=row(left),title=el('input',savebar);title.placeholder='부품 이름';title.maxLength=48;title.setAttribute('aria-label','부품 이름')
 const saveButton=btn(savebar,'부품 저장',()=>{
  if(!current)return
  const name=title.value.trim()
  if(!name){note.textContent='저장할 이름을 입력하세요.';title.focus();return}
  if(presets.some(p=>p.name===name)){note.textContent='이미 쓰는 이름이에요. 다른 이름을 입력하세요.';return}
  try{
   const next=[...presets,{name,src:src.value}]
   localStorage.setItem(slot,JSON.stringify(next));presets=next
   renderPresets();note.textContent='저장 완료 · 표를 바꿔도 이 명령을 다시 쓸 수 있어요.'
  }catch{note.textContent='브라우저 저장 공간을 확인하세요.'}
 })
 const saved=row(left),note=el('small',left);note.setAttribute('role','status')
 function renderPresets(){
  saved.replaceChildren()
  for(const p of presets)btn(saved,p.name,()=>{src.value=p.src;title.value=p.name;runTable()})
 }
 const head=row(right);label(head,'03  실행 결과')
 const download=btn(head,'CSV 저장',()=>{
  if(!latest)return
  const url=URL.createObjectURL(new Blob([NolTable.csv(latest)],{type:'text/csv;charset=utf-8'}))
  const a=el('a',dlg);a.href=url;a.download='NOL-result.csv';a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(url),3000)
 })
 const nodes=row(right);nodes.classList.add('steps')
 const summary=el('p',right);summary.setAttribute('role','status')
 const view=el('div',right);view.className='sheet'
 function clear(){
  revision++;current=latest=null;saveButton.disabled=download.disabled=true
  nodes.replaceChildren();view.replaceChildren();note.textContent='';summary.textContent='변경됨 · 실행을 누르세요.'
 }
 function show(i){
  latest=current[i]
  Array.from(nodes.children).forEach((x,k)=>{x.className=i===k?'go':''})
  view.replaceChildren()
  summary.textContent=latest.text+'  ·  '+latest.rows.length.toLocaleString('ko')+'행'+(latest.rows.length>100?'  ·  첫 100행 미리보기':'')
  const table=el('table',view)
  for(const [i,r] of [latest.names,...latest.rows.slice(0,100)].entries()){
   const tr=el('tr',table);for(const x of r)el(i?'td':'th',tr,String(x))
  }
 }
 function runTable(){
  clear()
  try{
   const data=NolTable.parse(input.value),plan=NolTable.compile(src.value,data.names)
   current=NolTable.execute(data,plan)
   current.forEach((s,i)=>btn(nodes,(i?i+'  ':'')+s.text,()=>show(i)))
   show(current.length-1);if(build.open)refresh()
   saveButton.disabled=!plan.length;download.disabled=false
   note.textContent=plan.length+'단계 · 외부 호출 0회 · 선택한 단계 전체를 CSV로 저장합니다.'
  }catch(e){summary.textContent=e.message}
 }
 file.onchange=async()=>{
  const chosen=file.files[0];if(!chosen)return
  file.value='';const rev=++revision
  try{
   if(chosen.size>6000000)throw Error('파일은 6MB까지 열 수 있습니다.')
   const value=new TextDecoder('utf-8',{fatal:true}).decode(await chosen.arrayBuffer())
   if(rev===revision){input.value=value;runTable()}
  }catch(e){if(rev===revision)note.textContent=e instanceof TypeError?'UTF-8 CSV로 저장해 주세요.':e.message}
 }
 input.oninput=src.oninput=()=>{clear();build.open=false}
 dlg.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();runTable()}}
 dlg.addEventListener('close',()=>{dlg.onkeydown=null},{once:true})
 renderPresets();runTable()
}
