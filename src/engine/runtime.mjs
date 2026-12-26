const nolVM=new WebAssembly.Instance(new WebAssembly.Module(Uint8Array.from(atob('AGFzbQEAAAABQgpgA39/fwF/YAJ/fwF/YAF/AGADf398AGABfwF/YAN/fHwBfGAGf39/f39/AX9gBX9/f39/AX9gAn9/AGADf39/AAMODQIAAwEEBQEBAAYHCAkEBQFwAQICBQMBABEGGQN/AUGAgMAAC38AQdiqwAALfwBB4KrAAAsHSQgGbWVtb3J5AgAHY29tcGlsZQABA3B1dAACA3J1bgADAmF0AAQGc2NhbGFyAAUKX19kYXRhX2VuZAMBC19faGVhcF9iYXNlAwIJBwEAQQELAQcK4BgNAwAACyIAQX8gASAAciIAIAJBf3NxIAIgAXEbQX8gACACckEgSRsLLgACQCAAQYACTw0AIABBBHQiAEHggsCAAGogATYCACAAQdiCwIAAaiACOQMACwujAwMIfwF8AX9BfyECAkAgAEEfSw0AIAFBgAJLDQAgAEEIcSEDIABBB3EhBEEAIQUgAEEPSyEGQQAhAgNAIAUgASAFIAFLGyEHIAVBBHRB4ILAgABqIQADQCAHIAVGDQIgBUEBaiEFIAAoAgAhCCAAQRBqIgkhACAIIARxIARHDQALIAIhBwJAAkAgA0UNACACIQcgAkUNACAJQWhqKwMAIQogAkECdEHUosCAAGohACACQYACSyEJIAJB/wFLIQsgAiEHAkACQANAIAkNAgJAAkAgACgCACIIQYACTw0AIAhBBHRB2ILAgABqKwMAIApjDQEMBQsgCEGAAkGYgMCAABCMgICAAAALIAsNASAAQQRqIAg2AgAgAEF8aiEAIAdBf2oiBw0AC0EAIQcMAwtBgAJBgAJBuIDAgAAQjICAgAAACyAHQX9qQYACQYiAwIAAEIyAgIAAAAsgB0GAAkkNACAHQYACQaiAwIAAEIyAgIAAAAsgB0ECdEHYosCAAGogBUF/ajYCACACQQFqIgBBAyAAQQNJGyAAIAYbIQIMAAsLIAILJwEBf0GAAiEBAkAgAEGAAk8NACAAQQJ0QdiiwIAAaigCACEBCyABC4MCAQF8RAAAAAAAAPh/IQMCQCABvUL///////////8Ag0L/////////9/8AVQ0AIAK9Qv///////////wCDQoCAgICAgID4/wBZDQACQAJAAkACQAJAAkACQAJAIABBf2oOCAABAgcDBAUGCAsgASACoA8LIAEgAqEPCyABIAKiDwtEAAAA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'),c=>c.charCodeAt(0)))).exports;
// NOL mail ISA v1: SET (=), PATCH (+/-), RUN (@).
const alphabet='USQLT'
const address=code=>[...code].reduce((v,k)=>v|(1<<alphabet.indexOf(k)),0)
const decode=v=>[...alphabet].filter((_,i)=>v&(1<<i)).join('')
const hex=code=>'@'+address(code).toString(16).padStart(2,'0').toUpperCase()
function compileNol(base,src){
 const x=src.trim().toUpperCase()
 if(/^@[01][0-9A-F]$/.test(x))return decode(parseInt(x.slice(1),16))
 if(!/^(?:=[USQLT]*|[+-][USQLT]+(?:\s*[+-][USQLT]+)*)$/.test(x))throw Error('명령 예시  +U +S +L')
 let bits=0,add=0,del=0
 for(const [,sign,keys] of x.matchAll(/([=+-])([USQLT]*)/g))for(const k of keys){
  const bit=address(k)
  if(bits&bit)throw Error('같은 기능을 중복 지정했어요.')
  bits|=bit
  if(sign==='-')del|=bit
  else add|=bit
 }
 const result=nolVM.compile(x[0]==='='?0:address(base),add,del)
 if(result<0)throw Error('명령 충돌')
 return decode(result)
}
function mailRows(code,q,rows=sampleMail){
 if(rows.length>256)throw Error('최대 256통')
 const needle=q.toLowerCase()
 rows.forEach((r,i)=>nolVM.put(i,(!r.read?1:0)|(r.star?2:0)|(code.includes('Q')&&r.title.toLowerCase().includes(needle)?4:0),r.t))
 const n=nolVM.run(address(code),rows.length)
 return Array.from({length:n},(_,i)=>rows[nolVM.at(i)])
}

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

// Lower numeric straight-line kernels to a small WebAssembly module, or offline Rust.
function lowerKernel(args,code){
 const types=[0x60,args.length,...args.map(()=>124),1,124]
 if(args.length>12||code.length>256||code.at(-1)?.[0]!=='RETURN')throw Error('kernel은 단일 숫자식만 반환합니다.')
 let body=[0],stack=[]
 for(const [op,k] of code.slice(0,-1)){
  if(op==='LOAD'&&args.includes(k)){const i=args.indexOf(k);body.push(32,i);stack.push('a'+i)}
  else if(op==='CONST'&&typeof k==='number'){
   const b=new DataView(new ArrayBuffer(8));b.setFloat64(0,k,true)
   body.push(68,...new Uint8Array(b.buffer));stack.push(Number(k).toExponential()+'f64')
  }else if(op==='UNARY'&&k==='-'){body.push(154);stack.push('(-'+stack.pop()+')')}
  else if(op==='BIN'&&['+','-','*'].includes(k)){
   const y=stack.pop(),x=stack.pop();body.push({'+':160,'-':161,'*':162}[k]);stack.push('('+x+k+y+')')
  }else throw Error('kernel에서 지원하지 않는 연산입니다. fn으로 바꾸세요.')
 }
 if(stack.length!==1)throw Error('숫자식 필요')
 body.push(11)
 const size=n=>n<128?[n]:[(n&127)|128,n>>7]
 const section=(id,x)=>[id,...size(x.length),...x]
 const bytes=Uint8Array.from([0,97,115,109,1,0,0,0,...section(1,[1,...types]),3,2,1,0,7,5,1,1,102,0,0,...section(10,[1,...size(body.length),...body])])
 const f=new WebAssembly.Instance(new WebAssembly.Module(bytes)).exports.f
 return {f,bytes,rust:'pub fn kernel('+args.map((_,i)=>'a'+i+':f64').join(',')+')->f64{'+stack[0]+'}'}
}

// NOL Core 0.1. Source -> bytecode. Only JSON values cross the VM boundary.
const NOL=(()=>{
'use strict'
class Fatal extends Error{}
const fail=s=>{throw Error(s)}, stop=s=>{throw new Fatal(s)}
const arity=new Map(Object.entries({
 len:1, sum:1, abs:1, round:[1,2], floor:1, ceil:1, trunc:1, min:[1,2], max:[1,2], sqrt:1, pow:2, log:1, exp:1, sin:1, cos:1, clamp:3,
 number:1, text:1, type:1, range:[1,2], push:2, pop:1, concat:2, slice:[2,3], sort:1, reverse:1, indexOf:2, unique:1, flat:1,
 join:2, split:2, trim:1, replace:3, startsWith:2, endsWith:2, chars:1, lower:1, upper:1, contains:2,
 keys:1, values:1, entries:1, has:2, get:[2,3], set:3, del:2,
 json:1, parse:1, print:1, state:[1,2], put:2, emit:2, wait:1, parallel:2, bridge:2, table:2, mail:3, assert:1
}))
const arityOk=(spec,n)=>Array.isArray(spec)?(n>=spec[0]&&n<=spec[1]):spec===n
const arityLabel=spec=>Array.isArray(spec)?`${spec[0]}~${spec[1]}`:String(spec)
const precedence=new Map(['??','||','&&','== !=','> < >= <=','+ -','* / %','**'].flatMap((s,i)=>s.split(' ').map(k=>[k,i+1])))
const reserved=new Set('input true false null fn kernel on test use then let while for in return if else try catch throw break continue'.split(' '))
function lex(s){
 if(typeof s!=='string'||s.length>60000)fail('소스는 60,000자 이내입니다.')
 const rx=/\s+|\/\/[^\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[\p{L}_][\p{L}\p{N}_]*|===|!==|==|!=|<=|>=|&&|\|\||\?\?|\?\.|\*\*|\+\+|--|\+=|-=|\*=|\/=|[+\-*/%=<>!(){}.,:;?\[\]]/uy
 const tokens=[]
 let i=0,line=1,col=1
 while(i<s.length){
  rx.lastIndex=i
  const m=rx.exec(s)
  if(!m)fail(line+'행 · 알 수 없는 기호 '+s[i])
  let t=m[0]
  const startLine=line,startCol=col
  const parts=t.split('\n')
  if(parts.length>1){line+=parts.length-1;col=parts.at(-1).length+1}
  else{col+=t.length}
  if(!/^\s|^\/\/|^\/\*/.test(t)){
   if(t==='===')t='=='
   else if(t==='!==')t='!='
   else if(t[0]==="'")t=JSON.stringify(t.slice(1,-1).replace(/\\'/g,"'"))
   tokens.push({t,line:startLine,col:startCol,endLine:line,endCol:col})
  }
  i=rx.lastIndex
 }
 tokens.push({t:'',line,col,endLine:line,endCol:col});return tokens
}
function parse(source){
 const tokens=lex(source),fns=[],fnMap=new Map(),imports=[],importMap=new Map(),tests=[],events=[],eventSet=new Set(),caps=new Set(),calls=[],chain=[],main=[]
 let i=0,depth=0
 const cur=()=>tokens[i],peek=()=>tokens[i].t,err=x=>fail(tokens[i].line+'행 · '+x)
 const spanFrom=(s,e)=>({line:s.line,col:s.col,endLine:e.endLine,endCol:e.endCol})
 function take(){if(!peek())err('예상보다 일찍 끝났어요.');return tokens[i++]}
 function eat(t){if(peek()===t){take();return true}return false}
 function expect(t){if(!eat(t))err(t+' 필요')}
 function identTok(raw=false){
  const tok=cur()
  if(!/^[\p{L}_]/u.test(tok.t)||(!raw&&reserved.has(tok.t)))err('이름을 확인하세요. '+tok.t)
  return take()
 }
 function list(end,read){
  const items=[]
  if(!eat(end)){do{if(peek()===end)break;items.push(read())}while(eat(','));expect(end)}
  return items
 }
 function parseExpr(p=1){
  if(++depth>100)err('표현식이 너무 깊습니다.')
  const startTok=cur(),t=startTok.t
  let node
  if(eat('(')){
   const inner=parseExpr();expect(')')
   node={type:'Group',expr:inner,span:spanFrom(startTok,tokens[i-1])}
  }else if(eat('[')){
   const elems=list(']',()=>parseExpr())
   node={type:'Array',elements:elems,span:spanFrom(startTok,tokens[i-1])}
  }else if(eat('{')){
   const entries=list('}',()=>{
    const keyTok=peek()[0]==='"'?take():identTok(true)
    const key=keyTok.t[0]==='"'?JSON.parse(keyTok.t):keyTok.t
    const value=eat(':')?parseExpr():(keyTok.t[0]==='"'?err(': 필요'):{type:'Ident',name:key,span:spanFrom(keyTok,keyTok)})
    return {key,value,span:spanFrom(keyTok,tokens[i-1])}
   })
   if(new Set(entries.map(e=>e.key)).size!==entries.length)err('중복된 필드')
   node={type:'Object',entries,span:spanFrom(startTok,tokens[i-1])}
  }else if(eat('!')||eat('-')){
   const arg=parseExpr(9)
   node={type:'Unary',op:t,arg,span:spanFrom(startTok,tokens[i-1])}
  }else if(/^["0-9]/.test(t)||['true','false','null'].includes(t)){
   const tok=take(),v=JSON.parse(tok.t)
   if(typeof v==='number'&&!Number.isFinite(v))err('숫자 범위 초과')
   node={type:'Literal',value:v,span:spanFrom(tok,tok)}
  }else{
   const kTok=identTok(true),k=kTok.t
   if((k==='Math'||k==='Object'||k==='Number'||k==='String')&&eat('.')){
    const mTok=identTok(true)
    const map={round:'round',floor:'floor',ceil:'ceil',trunc:'trunc',abs:'abs',sqrt:'sqrt',pow:'pow',log:'log',exp:'exp',sin:'sin',cos:'cos',min:'min',max:'max',keys:'keys',values:'values',entries:'entries'}
    const fnName=map[mTok.t]
    if(!fnName)err(k+'.'+mTok.t+' 미지원')
    expect('(')
    const args=list(')',()=>parseExpr())
    calls.push([fnName,args.length,kTok.line])
    node={type:'Call',callee:fnName,args,span:spanFrom(kTok,tokens[i-1])}
   }else if(eat('(')){
    if(k==='bridge'){
     if(!peek().startsWith('"'))err('브리지 이름은 문자열 상수여야 합니다.')
     const name=JSON.parse(peek())
     if(!/^[a-z][a-z0-9._-]{0,47}$/.test(name)||tokens[i+1]?.t!==',')err('브리지 이름 오류')
     caps.add(name)
    }
    const args=list(')',()=>parseExpr())
    calls.push([k,args.length,kTok.line])
    node={type:'Call',callee:k,args,span:spanFrom(kTok,tokens[i-1])}
   }else{
    node={type:'Ident',name:k,span:spanFrom(kTok,kTok)}
   }
  }
  for(;;){
   if(eat('?.')){
    if(eat('[')){
     const idx=parseExpr();expect(']')
     node={type:'Member',object:node,index:idx,computed:true,optional:true,span:spanFrom(startTok,tokens[i-1])}
    }else{
     const prop=identTok(true)
     node={type:'Member',object:node,property:prop.t,computed:false,optional:true,span:spanFrom(startTok,prop)}
    }
    continue
   }
   if(eat('.')){
    const prop=identTok(true)
    if(prop.t==='length'&&peek()!=='('){
     calls.push(['len',1,prop.line])
     node={type:'Call',callee:'len',args:[node],span:spanFrom(startTok,prop)}
     continue
    }
    if(eat('(')){
     const mArgs=list(')',()=>parseExpr())
     const mMap={toLowerCase:['lower',0],toUpperCase:['upper',0],trim:['trim',0],includes:['contains',1],split:['split',1],join:['join',1],push:['push',1],pop:['pop',0],concat:['concat',1],slice:['slice',[1,2]],replace:['replace',2],replaceAll:['replace',2],startsWith:['startsWith',1],endsWith:['endsWith',1],indexOf:['indexOf',1],reverse:['reverse',0],sort:['sort',0]}
     const mDef=mMap[prop.t]
     if(!mDef||!arityOk(mDef[1],mArgs.length))err('.'+prop.t+'() 미지원 또는 인수 오류')
     calls.push([mDef[0],mArgs.length+1,prop.line])
     node={type:'Call',callee:mDef[0],args:[node,...mArgs],span:spanFrom(startTok,tokens[i-1])}
     continue
    }
    node={type:'Member',object:node,property:prop.t,computed:false,span:spanFrom(startTok,prop)}
    continue
   }
   if(eat('[')){
    const idx=parseExpr();expect(']')
    node={type:'Member',object:node,index:idx,computed:true,span:spanFrom(startTok,tokens[i-1])}
    continue
   }
   const op=peek(),prec=precedence.get(op)
   if(!prec||prec<p)break
   take()
   const right=parseExpr(op==='**'?prec:prec+1)
   node={type:'Binary',op,left:node,right,span:spanFrom(startTok,tokens[i-1])}
  }
  if(p===1&&eat('?')){
   const thenExpr=parseExpr(1);expect(':');const elseExpr=parseExpr(1)
   node={type:'Ternary',cond:node,thenExpr,elseExpr,span:spanFrom(startTok,tokens[i-1])}
  }
  depth--
  return node
 }
 function parseBlock(){
  const open=cur();expect('{')
  const stmts=[]
  while(!eat('}'))stmts.push(parseStmt())
  return {type:'Block',body:stmts,span:spanFrom(open,tokens[i-1])}
 }
 function parseStmt(){
  if(++depth>100)err('블록이 너무 깊습니다.')
  const startTok=cur()
  let st
  const parseBranch=()=>peek()==='{'?parseBlock():{type:'Block',body:[parseStmt()],span:spanFrom(cur(),cur())}
  if(peek()==='{'){st=parseBlock()}
  else if(eat('let')||eat('const')||eat('var')){const k=identTok();expect('=');const val=parseExpr();st={type:'Let',name:k.t,value:val,span:spanFrom(startTok,tokens[i-1])}}
  else if(eat('return')){const val=parseExpr();st={type:'Return',value:val,span:spanFrom(startTok,tokens[i-1])}}
  else if(eat('break')){st={type:'Break',span:spanFrom(startTok,tokens[i-1])}}
  else if(eat('continue')){st={type:'Continue',span:spanFrom(startTok,tokens[i-1])}}
  else if(eat('throw')){const val=parseExpr();st={type:'Throw',value:val,span:spanFrom(startTok,tokens[i-1])}}
  else if(eat('if')){
   const cond=parseExpr(),thenBlock=parseBranch()
   let elseBlock=null
   if(eat('else')){
    elseBlock=parseBranch()
   }
   st={type:'If',cond,thenBlock,elseBlock,span:spanFrom(startTok,tokens[i-1])}
  }else if(eat('while')){
   const cond=parseExpr(),body=parseBranch()
   st={type:'While',cond,body,span:spanFrom(startTok,tokens[i-1])}
  }else if(eat('for')){
   const hasParen=eat('(')
   const isCFor=hasParen&&(tokens[i+1]?.t==='='||((peek()==='let'||peek()==='const'||peek()==='var')&&tokens[i+2]?.t==='='))
   if(isCFor){
    const init=parseStmt()
    const cond=parseExpr();expect(';')
    const step=parseStmt()
    expect(')')
    const body=parseBranch()
    st={type:'CFor',init,cond,step,body,span:spanFrom(startTok,tokens[i-1])}
   }else{
    eat('let')||eat('const')||eat('var')
    const k=identTok()
    if(!eat('in')&&!eat('of'))err('in 필요')
    const iter=parseExpr()
    if(hasParen)expect(')')
    const body=parseBranch()
    st={type:'For',name:k.t,iter,body,span:spanFrom(startTok,tokens[i-1])}
   }
  }else if(eat('try')){
   const tryBlock=parseBlock();expect('catch');const errName=identTok(),catchBlock=parseBlock()
   st={type:'Try',tryBlock,errName:errName.t,catchBlock,span:spanFrom(startTok,tokens[i-1])}
  }else if(tokens[i+1]?.t==='='){
   const k=identTok();expect('=');const val=parseExpr()
   st={type:'Assign',name:k.t,value:val,span:spanFrom(startTok,tokens[i-1])}
  }else if(['+=','-=','*=','/='].includes(tokens[i+1]?.t)){
   const k=identTok(),op=take().t[0],val=parseExpr()
   const bin={type:'Binary',op,left:{type:'Ident',name:k.t,span:spanFrom(k,k)},right:val,span:spanFrom(startTok,tokens[i-1])}
   st={type:'Assign',name:k.t,value:bin,span:spanFrom(startTok,tokens[i-1])}
  }else{
   const ex=parseExpr()
   if(ex.type==='Member'&&ex.computed&&ex.object?.type==='Ident'&&eat('=')){
    const val=parseExpr()
    calls.push(['set',3,startTok.line])
    st={type:'Assign',name:ex.object.name,value:{type:'Call',callee:'set',args:[ex.object,ex.index,val],span:spanFrom(startTok,tokens[i-1])},span:spanFrom(startTok,tokens[i-1])}
   }else if(ex.type==='Call'&&(ex.callee==='set'||ex.callee==='push')&&ex.args[0]?.type==='Ident'){
    st={type:'Assign',name:ex.args[0].name,value:ex,span:spanFrom(startTok,tokens[i-1])}
   }else{
    st={type:'ExprStmt',expr:ex,span:spanFrom(startTok,tokens[i-1])}
   }
  }
  eat(';');depth--
  return st
 }
 while(peek()){
  const startTok=cur()
  if(eat('then')){
   const target=identTok();eat(';')
   chain.push({target:target.t,span:spanFrom(startTok,target)})
  }else if(eat('use')){
   const k=identTok(),refTok=take(),ref=JSON.parse(refTok.t)
   if(!/^@[a-f0-9]{64}$/.test(ref)||importMap.has(k.t)||fnMap.has(k.t)||arity.has(k.t))err('잘못된 부품 주소 또는 이름')
   importMap.set(k.t,ref);eat(';')
   imports.push({alias:k.t,address:ref,span:spanFrom(startTok,refTok)})
  }else if(peek()==='fn'||peek()==='function'||peek()==='kernel'){
   const kindTok=take(),kind=kindTok.t==='function'?'fn':kindTok.t
   const k=identTok();expect('(');const params=list(')',()=>identTok().t)
   if(fnMap.has(k.t)||importMap.has(k.t)||new Set(params).size!==params.length)err('중복 함수 또는 매개변수')
   const body=parseBlock()
   if(kind==='kernel'){
    if(params.length>12||body.body.length!==1||body.body[0].type!=='Return')err('kernel은 단일 숫자식만 반환합니다.')
    const pSet=new Set(params)
    const checkKernelExpr=ex=>{
     if(ex.type==='Group')return checkKernelExpr(ex.expr)
     if(ex.type==='Literal'&&typeof ex.value==='number')return
     if(ex.type==='Ident'&&pSet.has(ex.name))return
     if(ex.type==='Unary'&&ex.op==='-')return checkKernelExpr(ex.arg)
     if(ex.type==='Binary'&&['+','-','*'].includes(ex.op)){checkKernelExpr(ex.left);checkKernelExpr(ex.right);return}
     err('kernel에서 지원하지 않는 연산입니다. fn으로 바꾸세요.')
    }
    checkKernelExpr(body.body[0].value)
   }
   const fnNode={kind,name:k.t,params,body,span:spanFrom(startTok,tokens[i-1])}
   fnMap.set(k.t,fnNode);fns.push(fnNode)
  }else if(eat('on')){
   const name=identTok();if(eventSet.has(name.t))err('중복 이벤트')
   eventSet.add(name.t);const body=parseBlock()
   events.push({event:name.t,body,span:spanFrom(startTok,tokens[i-1])})
  }else if(eat('test')){
   const nameTok=take(),name=JSON.parse(nameTok.t)
   if(typeof name!=='string')err('검사 이름 필요')
   const body=parseBlock()
   tests.push({name,body,span:spanFrom(startTok,tokens[i-1])})
  }else main.push(parseStmt())
 }
 for(const [name,n,line] of calls){
  const spec=fnMap.get(name)?.params.length??arity.get(name)??(importMap.has(name)?1:-1)
  if(spec===-1)fail(line+'행 · '+name+' 함수 없음')
  if(!arityOk(spec,n))fail(line+'행 · '+name+' 인수 '+arityLabel(spec)+'개 필요')
 }
 for(const c of chain)if(!importMap.has(c.target))fail(c.target+' 연결 부품 없음')
 return {grammarVersion:'0.2.1',imports,chain,fns,events,tests,main,caps:[...caps],source}
}
function compile(source){
 const tokens=lex(source),fns=new Map(),imports=new Map(),tests=[],events=new Map(),caps=new Set(),calls=[]
 let i=0,code=[],tmp=0,depth=0
 const chain=[],main=code,peek=()=>tokens[i].t,err=x=>fail(tokens[i].line+'행 · '+x)
 function take(){if(!peek())err('예상보다 일찍 끝났어요.');return tokens[i++].t}
 function eat(t){if(peek()===t){take();return true}return false}
 function expect(t){if(!eat(t))err(t+' 필요')}
 function ident(raw=false){
  const id=peek()
  if(!/^[\p{L}_]/u.test(id)||(!raw&&reserved.has(id)))err('이름을 확인하세요. '+id)
  return take()
 }
 function emit(op,a,b){code.push([op,a,b,tokens[Math.max(0,i-1)].line]);return code.length-1}
 function patch(n){code[n][1]=code.length}
 function list(end,read){
  const items=[]
  if(!eat(end)){do{if(peek()===end)break;items.push(read())}while(eat(','));expect(end)}
  return items
 }
 function expr(p=1){
  if(++depth>100)err('표현식이 너무 깊습니다.')
  const start=code.length,t=peek()
  if(eat('(')){expr();expect(')')}
  else if(eat('[')){const a=list(']',()=>expr());emit('ARRAY',a.length)}
  else if(eat('{')){
   const keys=list('}',()=>{
    const raw=peek()
    const k=raw[0]==='"'?JSON.parse(take()):ident(true)
    if(eat(':')){expr()}else{if(raw[0]==='"')err(': 필요');emit('LOAD',k)}
    return k
   })
   if(new Set(keys).size!==keys.length)err('중복된 필드')
   emit('OBJECT',keys)
  }
  else if(eat('!')||eat('-')){expr(9);emit('UNARY',t)}
  else if(/^["0-9]/.test(t)||['true','false','null'].includes(t)){
   const v=JSON.parse(take());if(typeof v==='number'&&!Number.isFinite(v))err('숫자 범위 초과');emit('CONST',v)
  }else{
   const k=ident(true)
   if((k==='Math'||k==='Object'||k==='Number'||k==='String')&&eat('.')){
    const m=ident(true)
    const map={round:'round',floor:'floor',ceil:'ceil',trunc:'trunc',abs:'abs',sqrt:'sqrt',pow:'pow',log:'log',exp:'exp',sin:'sin',cos:'cos',min:'min',max:'max',keys:'keys',values:'values',entries:'entries'}
    const fnName=map[m]
    if(!fnName)err(k+'.'+m+' 미지원')
    expect('(')
    const args=list(')',()=>expr())
    calls.push([fnName,args.length,tokens[i-1].line])
    emit('CALL',fnName,args.length)
   }else if(eat('(')){
    if(k==='bridge'){
     if(!peek().startsWith('"'))err('브리지 이름은 문자열 상수여야 합니다.')
     const name=JSON.parse(peek())
     if(!/^[a-z][a-z0-9._-]{0,47}$/.test(name)||tokens[i+1]?.t!==',')err('브리지 이름 오류')
     caps.add(name)
    }
    const args=list(')',()=>expr())
    calls.push([k,args.length,tokens[i-1].line])
    emit('CALL',k,args.length)
   }else emit('LOAD',k)
  }
  for(;;){
   if(eat('?.')){
    if(eat('[')){expr();expect(']');emit('GET_OPT');continue}
    const prop=ident(true)
    emit('CONST',prop);emit('GET_OPT');continue
   }
   if(eat('.')){
    const prop=ident(true)
    if(prop==='length'&&peek()!=='('){
     calls.push(['len',1,tokens[i-1].line]);emit('CALL','len',1);continue
    }
    if(eat('(')){
     const mArgs=list(')',()=>expr())
     const mMap={toLowerCase:['lower',0],toUpperCase:['upper',0],trim:['trim',0],includes:['contains',1],split:['split',1],join:['join',1],push:['push',1],pop:['pop',0],concat:['concat',1],slice:['slice',[1,2]],replace:['replace',2],replaceAll:['replace',2],startsWith:['startsWith',1],endsWith:['endsWith',1],indexOf:['indexOf',1],reverse:['reverse',0],sort:['sort',0]}
     const mDef=mMap[prop]
     if(!mDef||!arityOk(mDef[1],mArgs.length))err('.'+prop+'() 미지원 또는 인수 오류')
     calls.push([mDef[0],mArgs.length+1,tokens[i-1].line]);emit('CALL',mDef[0],mArgs.length+1);continue
    }
    emit('CONST',prop);emit('GET');continue
   }
   if(eat('[')){expr();expect(']');emit('GET');continue}
   const op=peek(),prec=precedence.get(op)
   if(!prec||prec<p)break
   take()
   if(op==='??'){
    const j=emit('COALESCE');expr(prec+1);patch(j)
   }else if(op==='||'||op==='&&'){
    const j=emit(op==='||'?'OR':'AND');expr(prec+1);patch(j)
   }else{
    expr(op==='**'?prec:prec+1)
    if(code.length===start+2&&['+','-','*'].includes(op)&&code.slice(start).every(([o,v])=>o==='CONST'&&typeof v==='number')){
     const x=code[start][1],y=code[start+1][1],v=op==='+'?x+y:op==='-'?x-y:x*y
     if(Number.isFinite(v)){code.length=start;emit('CONST',v);continue}
    }
    emit('BIN',op)
   }
  }
  if(p===1&&eat('?')){
   const j=emit('IF');expr(1);const end=emit('JUMP');patch(j);expect(':');expr(1);patch(end)
  }
  depth--
 }
 const loops=[]
 function block(){expect('{');while(!eat('}'))statement()}
 function branch(){if(peek()==='{')block();else statement()}
 function isIndexedAssign(){
  if(!/^[\p{L}_]/u.test(peek())||reserved.has(peek())||tokens[i+1]?.t!=='[')return false
  let j=i+2,d=1
  while(j<tokens.length&&d>0){if(tokens[j].t==='[')d++;else if(tokens[j].t===']')d--;j++}
  return d===0&&tokens[j]?.t==='='
 }
 function statement(){
  if(++depth>100)err('블록이 너무 깊습니다.')
  if(peek()==='{'){block()}
  else if(eat('let')||eat('const')||eat('var')){const k=ident();expect('=');expr();emit('LET',k)}
  else if(eat('return')){expr();emit('RETURN')}
  else if(eat('break')){if(!loops.length)err('반복문 안에서만 break를 쓸 수 있습니다.');loops.at(-1).breaks.push(emit('JUMP'))}
  else if(eat('continue')){if(!loops.length)err('반복문 안에서만 continue를 쓸 수 있습니다.');emit('JUMP',loops.at(-1).cont)}
  else if(eat('throw')){expr();emit('THROW')}
  else if(eat('if')){
   expr();const j=emit('IF');branch()
   if(eat('else')){const end=emit('JUMP');patch(j);branch();patch(end)}else patch(j)
  }else if(eat('while')){
   const start=code.length;expr();const end=emit('IF')
   const lp={cont:start,breaks:[]};loops.push(lp)
   branch()
   loops.pop()
   emit('JUMP',start);patch(end)
   for(const b of lp.breaks)patch(b)
  }else if(eat('for')){
   const hasParen=eat('(')
   const isCFor=hasParen&&(tokens[i+1]?.t==='='||((peek()==='let'||peek()==='const'||peek()==='var')&&tokens[i+2]?.t==='='))
   if(isCFor){
    statement()
    const condStart=code.length
    expr();expect(';')
    const exitJ=emit('IF')
    const bodyJ=emit('JUMP')
    const stepStart=code.length
    statement()
    expect(')')
    emit('JUMP',condStart)
    patch(bodyJ)
    const lp={cont:stepStart,breaks:[]};loops.push(lp)
    branch()
    loops.pop()
    emit('JUMP',stepStart)
    patch(exitJ)
    for(const b of lp.breaks)patch(b)
   }else{
    eat('let')||eat('const')||eat('var')
    const k=ident()
    if(!eat('in')&&!eat('of'))err('in 필요')
    expr()
    if(hasParen)expect(')')
    const id=++tmp;emit('ITER',id)
    const start=emit('NEXT',null,[id,k])
    const lp={cont:start,breaks:[]};loops.push(lp)
    branch()
    loops.pop()
    emit('JUMP',start);patch(start)
    for(const b of lp.breaks)patch(b)
   }
  }else if(eat('try')){
   const j=emit('TRY');block();emit('ENDTRY');const end=emit('JUMP')
   expect('catch');code[j][2]=ident();patch(j);block();patch(end)
  }else if(eat('++')||eat('--')){
   const op=tokens[i-1].t[0],k=ident()
   emit('LOAD',k);emit('CONST',1);emit('BIN',op);emit('STORE',k)
  }else if(tokens[i+1]?.t==='++'||tokens[i+1]?.t==='--'){
   const k=ident(),op=take()[0]
   emit('LOAD',k);emit('CONST',1);emit('BIN',op);emit('STORE',k)
  }else if(tokens[i+1]?.t==='='){
   const k=ident();expect('=');expr();emit('STORE',k)
  }else if(['+=','-=','*=','/='].includes(tokens[i+1]?.t)){
   const k=ident(),op=take()[0]
   emit('LOAD',k);expr();emit('BIN',op);emit('STORE',k)
  }else if(tokens[i+1]?.t==='.'&&tokens[i+2]?.t==='push'&&tokens[i+3]?.t==='('){
   const target=tokens[i].t
   expr();emit('STORE',target)
  }else if(tokens[i+1]?.t==='.'&&tokens[i+3]?.t==='='){
   const obj=ident();take();const prop=ident(true);expect('=')
   emit('LOAD',obj);emit('CONST',prop);expr();calls.push(['set',3,tokens[i-1].line]);emit('CALL','set',3);emit('STORE',obj)
  }else if(isIndexedAssign()){
   const obj=ident();expect('[');emit('LOAD',obj);expr();expect(']');expect('=');expr()
   calls.push(['set',3,tokens[i-1].line]);emit('CALL','set',3);emit('STORE',obj)
  }else if((peek()==='set'||peek()==='push')&&tokens[i+1]?.t==='('&&/^[\p{L}_]/u.test(tokens[i+2]?.t||'')&&!reserved.has(tokens[i+2].t)&&tokens[i+3]?.t===','){
   const target=tokens[i+2].t
   expr();emit('STORE',target)
  }else{expr();emit('POP')}
  eat(';');depth--
 }
 while(peek()){
  if(eat('then')){chain.push(ident());eat(';')}else if(eat('use')){
   const k=ident(),ref=JSON.parse(take())
   if(!/^@[a-f0-9]{64}$/.test(ref)||imports.has(k)||fns.has(k)||arity.has(k))err('잘못된 부품 주소 또는 이름')
   imports.set(k,ref);eat(';')
  }else if(peek()==='fn'||peek()==='function'||peek()==='kernel'){
   const kernel=take()==='kernel'
   const k=ident();expect('(');const args=list(')',()=>ident())
   if(fns.has(k)||imports.has(k)||new Set(args).size!==args.length)err('중복 함수 또는 매개변수')
   code=[];block();fns.set(k,{args,code,kernel:kernel?lowerKernel(args,code):null});code=main
  }else if(eat('on')){
   const name=ident();if(events.has(name))err('중복 이벤트')
   code=[];block();events.set(name,code);code=main
  }else if(eat('test')){
   const name=JSON.parse(take());if(typeof name!=='string')err('검사 이름 필요')
   code=[];block();tests.push({name,code});code=main
  }else statement()
 }
 for(const [name,n,line] of calls){
  const spec=fns.get(name)?.args.length??arity.get(name)??(imports.has(name)?1:-1)
  if(spec===-1)fail(line+'행 · '+name+' 함수 없음')
  if(!arityOk(spec,n))fail(line+'행 · '+name+' 인수 '+arityLabel(spec)+'개 필요')
 }
 for(const k of chain)if(!imports.has(k))fail(k+" 연결 부품 없음")
 return {chain,pure:!calls.some(([k])=>["state","put","emit","print","wait","parallel","bridge"].includes(k)),main,fns,events,tests,imports,caps,source}
}
const kind=x=>x===null?'null':Array.isArray(x)?'array':typeof x
const numeric=x=>typeof x==='number'&&Number.isFinite(x)?(x===0?0:x):fail('유한한 숫자 필요')
const string=x=>typeof x==='string'?x:fail('문자열 필요')
const array=x=>Array.isArray(x)?x:fail('목록 필요')
function nolEqual(a,b){
 if(a===b)return true
 if(typeof a==='number'&&typeof b==='number')return (a===0?0:a)===(b===0?0:b)
 if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
 if(Array.isArray(a)!==Array.isArray(b))return false
 if(Array.isArray(a)){
  if(a.length!==b.length)return false
  for(let i=0;i<a.length;i++)if(!nolEqual(a[i],b[i]))return false
  return true
 }
 const ka=Object.keys(a),kb=Object.keys(b)
 if(ka.length!==kb.length)return false
 for(const k of ka)if(!Object.hasOwn(b,k)||!nolEqual(a[k],b[k]))return false
 return true
}
function bounded(x,limit=300000){
 let left=limit
 function visit(v,d){
  if(d>48||--left<0)stop('데이터 제한 초과')
  if(typeof v==='string')left-=v.length
  else if(typeof v==='number')numeric(v)
  else if(Array.isArray(v)){for(const item of v)visit(item,d+1)}
  else if(v!==null&&typeof v==='object')for(const k in v){left-=k.length;visit(v[k],d+1)}
  else if(v!==null&&typeof v!=='boolean')fail('JSON 값 필요')
  if(left<0)stop('데이터 제한 초과')
 }
 visit(x,0);return x
}
function binary(op,x,y,host){
 if(op==='=='||op==='!=')return nolEqual(x,y)===(op==='==')
 if(op==='+'&&typeof x==='string')return bounded(x+string(y))
 if(typeof x==='string'&&typeof y==='string'&&['<','<=','>','>='].includes(op))
  return op==='<'?x<y:op==='>'?x>y:op==='>='?x>=y:x<=y
 numeric(x);numeric(y)
 if((op==='/'||op==='%')&&y===0)fail('0으로 나누기')
 const id=['','+','-','*','/','>','>=','<','<='].indexOf(op)
 if(host.scalar&&id>0){
  const v=host.scalar(id,x,y)
  return id>=5?!!v:numeric(v)
 }
 switch(op){
  case '+':return numeric(x+y);case '-':return numeric(x-y);case '*':return numeric(x*y)
  case '/':return numeric(x/y);case '%':return numeric(x%y);case '**':return numeric(Math.pow(x,y))
  case '<':return x<y;case '>':return x>y;case '>=':return x>=y;case '<=':return x<=y
 }
}
const entries=new Map()
const addrCache=new Map()
const utf8Enc=new TextEncoder()
function cached(source){
 if(!entries.has(source)){
  if(entries.size>=256)entries.delete(entries.keys().next().value)
  entries.set(source,compile(source))
 }
 return entries.get(source)
}
async function address(source){
 const hit=addrCache.get(source)
 if(hit)return hit
 const hash=await crypto.subtle.digest('SHA-256',utf8Enc.encode('NOL/0.1\n'+source))
 const out='@'+Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('')
 if(addrCache.size>=512)addrCache.delete(addrCache.keys().next().value)
 addrCache.set(source,out)
 return out
}
async function resolve(source,library={}){
 const rootProg=cached(source)
 if(rootProg.imports.size===0){
  const root=await address(source)
  const programs=new Map([[root,rootProg]])
  return {root,programs,caps:[...rootProg.caps],edges:[]}
 }
 const programs=new Map(),caps=new Set(),active=new Set(),edges=[]
 async function visit(src,id,depth){
  if(active.has(id))fail('순환 의존성')
  if(programs.has(id))return
  if(depth>24||programs.size>=128)fail('의존성 한도 초과')
  const prog=cached(src)
  programs.set(id,prog);active.add(id)
  for(const cap of prog.caps)caps.add(cap)
  for(const [name,ref] of prog.imports){
   const child=library[ref]
   if(typeof child!=='string'||await address(child)!==ref)fail(name+' 부품 누락 또는 주소 불일치')
   edges.push([id,name,ref]);await visit(child,ref,depth+1)
  }
  active.delete(id)
 }
 const root=await address(source);await visit(source,root,0)
 return {root,programs,caps:[...caps],edges}
}
async function execute(job,host={}){
 const {source,library={},input=null,state={},grant=[],mode='run',event='',entry=''}=job
 const graph=await resolve(source,library),{root,programs}=graph
 if(mode==='inspect')return {id:root,edges:graph.edges,caps:graph.caps,tests:[...programs.values()].reduce((n,p)=>n+p.tests.length,0)}
 bounded(input);bounded(state)
 const data=new Map(Object.entries(state)),logs=[],tests=[],trace=new Set(),results=new Map()
 let fuel=300000,checks=0,eventCount=0,waited=0,allocated=0
 const key=(id,k)=>id+'/'+string(k)
 function charge(x){
  bounded(x);allocated+=JSON.stringify(x).length
  if(allocated>6000000)stop('출력·중간 데이터 한도 초과')
  return x
 }
 async function invoke(id,frame,code,env,depth,testing=false){
  if(depth>80)stop('호출 깊이 초과')
  trace.add(id)
  const prog=programs.get(id),stack=[],handlers=[],iterators=new Map()
  const pop=()=>stack.pop(),read=k=>env.has(k)?env.get(k):fail('정의되지 않은 변수 '+k)
  async function call(k,args){
   const [x,y,z]=args
   if(prog.fns.has(k)){
    const fn=prog.fns.get(k)
    if(fn.kernel)return numeric(fn.kernel.f(...args.map(numeric)))
    return invoke(id,frame,fn.code,new Map([['input',frame],...fn.args.map((p,j)=>[p,args[j]])]),depth+1,testing)
   }
   if(prog.imports.has(k)){
    const ref=prog.imports.get(k),part=programs.get(ref)
    const safe=!part.imports.size&&part.pure
    const tag=safe?ref+JSON.stringify(x):''
    if(tag&&results.has(tag))return results.get(tag)
    const v=await invoke(ref,x,part.main,new Map([['input',x]]),depth+1,testing)
    if(tag)results.set(tag,v)
    return v
   }
   switch(k){
    case 'assert':checks++;if(x!==true)stop('검증 실패');return true
    case 'len':return typeof x==='string'?Array.from(x).length:array(x).length
    case 'sum':return numeric(array(x).reduce((s,v)=>s+numeric(v),0))
    case 'range':{
     const start=args.length===2?numeric(x):0,end=args.length===2?numeric(y):numeric(x)
     if(!Number.isInteger(start)||!Number.isInteger(end)||end<start||end-start>20000)fail('range 범위 오류 (최대 20000)')
     return Array.from({length:end-start},(_,j)=>start+j)
    }
    case 'keys':if(kind(x)!=='object')fail('레코드 필요');return Object.keys(x)
    case 'values':if(kind(x)!=='object')fail('레코드 필요');return Object.values(x)
    case 'entries':if(kind(x)!=='object')fail('레코드 필요');return Object.entries(x)
    case 'has':{
     if(x==null)return false
     if(typeof x==='string')return typeof y==='number'&&Number.isInteger(y)&&y>=0&&y<Array.from(x).length
     if(Array.isArray(x))return typeof y==='number'&&Number.isInteger(y)&&y>=0&&y<x.length
     return typeof x==='object'&&typeof y==='string'&&Object.hasOwn(x,y)
    }
    case 'get':{
     const def=args.length>=3?z:null
     if(x==null)return def
     if(typeof x==='string'){const a=Array.from(x);const idx=Number.isInteger(y)?(y<0?a.length+y:y):-1;return idx>=0&&idx<a.length?a[idx]:def}
     if(Array.isArray(x)){const idx=Number.isInteger(y)?(y<0?x.length+y:y):-1;return idx>=0&&idx<x.length?x[idx]:def}
     if(typeof x==='object'&&Object.hasOwn(x,y))return x[y]
     return def
    }
    case 'set':{
     if(Array.isArray(x)){
      const idx=numeric(y)
      if(!Number.isInteger(idx)||idx<0||idx>x.length)fail('배열 인덱스 범위 초과')
      const out=x.slice();out[idx]=z;return out
     }
     if(kind(x)!=='object')fail('레코드 또는 목록 필요')
     return {...x,[string(y)]:z}
    }
    case 'del':{
     if(Array.isArray(x)){
      const idx=numeric(y)
      if(!Number.isInteger(idx)||idx<0||idx>=x.length)fail('배열 인덱스 범위 초과')
      return [...x.slice(0,idx),...x.slice(idx+1)]
     }
     if(kind(x)!=='object')fail('레코드 또는 목록 필요')
     const out={...x};delete out[string(y)];return out
    }
    case 'push':return [...array(x),y]
    case 'pop':{const a=array(x);return a.length?a.slice(0,-1):[]}
    case 'concat':return [...array(x),...array(y)]
    case 'slice':{
     const s=numeric(y),e=args.length>=3?numeric(z):undefined
     if(typeof x==='string')return Array.from(x).slice(s,e).join('')
     return array(x).slice(s,e)
    }
    case 'sort':{
     const a=array(x).slice()
     const allNum=a.every(v=>typeof v==='number')
     return a.sort((p,q)=>{
      if(allNum)return p-q
      const sp=typeof p==='string'?p:JSON.stringify(p)
      const sq=typeof q==='string'?q:JSON.stringify(q)
      return sp<sq?-1:sp>sq?1:0
     })
    }
    case 'reverse':return typeof x==='string'?Array.from(x).reverse().join(''):array(x).slice().reverse()
    case 'indexOf':{
     if(typeof x==='string'){
      const sub=string(y)
      const idx=x.indexOf(sub)
      return idx<0?-1:Array.from(x.slice(0,idx)).length
     }
     return array(x).findIndex(v=>nolEqual(v,y))
    }
    case 'unique':{
     const out=[]
     for(const v of array(x)){if(!out.some(u=>nolEqual(u,v)))out.push(v)}
     return out
    }
    case 'flat':{
     const out=[]
     for(const v of array(x)){if(Array.isArray(v))out.push(...v);else out.push(v)}
     return out
    }
    case 'join':if(array(x).length*string(y).length>300000)stop('연결 길이 초과');return x.map(string).join(y)
    case 'split':{const s=string(x),sep=string(y);return sep===''?Array.from(s):s.split(sep)}
    case 'trim':return string(x).trim()
    case 'replace':return bounded(string(x).replaceAll(string(y),string(z)))
    case 'startsWith':return string(x).startsWith(string(y))
    case 'endsWith':return string(x).endsWith(string(y))
    case 'chars':return Array.from(string(x))
    case 'upper':return string(x).toUpperCase()
    case 'lower':return string(x).toLowerCase()
    case 'contains':return typeof x==='string'?x.includes(string(y)):array(x).some(v=>nolEqual(v,y))
    case 'round':{
     const v=numeric(x)
     if(args.length===2){const d=numeric(y);if(!Number.isInteger(d)||d<0||d>12)fail('round 자릿수 0~12');const f=10**d;return numeric(Math.round(v*f)/f)}
     return numeric(Math.round(v))
    }
    case 'sqrt':case 'abs':case 'floor':case 'ceil':case 'trunc':case 'log':case 'exp':case 'sin':case 'cos':return numeric(Math[k](numeric(x)))
    case 'pow':return numeric(Math.pow(numeric(x),numeric(y)))
    case 'clamp':return numeric(Math.min(Math.max(numeric(x),numeric(y)),numeric(z)))
    case 'min':case 'max':if(args.length===1){if(!Array.isArray(x)||!x.length)fail(k+' 목록 필요');return Math[k](...x.map(numeric))}return Math[k](numeric(x),numeric(y))
    case 'number':{
     if(typeof x!=='number'&&!(typeof x==='string'&&x.trim()))fail('숫자 변환 실패')
     const v=Number(x)
     if(!Number.isFinite(v))fail('숫자 변환 실패')
     return v===0?0:v
    }
    case 'text':return typeof x==='string'?x:JSON.stringify(x)
    case 'type':return kind(x)
    case 'parse':return JSON.parse(string(x))
    case 'json':return JSON.stringify(x)
    case 'print':if(logs.length>=200)stop('로그 한도 초과');logs.push(x);return x
    case 'state':return data.has(key(id,x))?data.get(key(id,x)):(args.length>=2?y:null)
    case 'put':if(entry)stop('병렬 작업은 상태 변경 불가');data.set(key(id,x),y);return y
    case 'emit':{
     if(++eventCount>128)stop('이벤트 한도 초과')
     const handler=prog.events.get(string(x))
     if(!handler)fail('이벤트 없음 '+x)
     return invoke(id,y,handler,new Map([['input',y]]),depth+1,testing)
    }
    case 'wait':if(!Number.isInteger(x)||x<0||(waited+=x)>3000)stop('대기 한도 초과');await new Promise(r=>setTimeout(r,x));return x
    case 'bridge':{
     if(testing||entry||!grant.includes(x)||!host.bridge)stop('권한 없음 · '+x)
     return await host.bridge(x,y)
    }
    case 'parallel':{
     const fn=prog.fns.get(string(x))
     if(entry||!fn||fn.args.length!==1||array(y).length>32||!host.parallel)stop('병렬 실행 불가')
     return await host.parallel({source:prog.source,library,entry:x},y)
    }
    case 'table':if(!host.table)fail('표 연결 없음');return host.table(string(x),string(y))
    case 'mail':if(!host.mail)fail('메일 연결 없음');return host.mail(string(x),string(y),array(z))
    default:fail('지원하지 않는 함수')
   }
  }
  let pc=0,line=0
  while(pc<code.length){
   if(--fuel<0)stop('명령 예산 초과')
   const [op,a,b,ln]=code[pc++];line=ln
   try{
    switch(op){
     case 'CONST':stack.push(a);break
     case 'LOAD':stack.push(read(a));break
     case 'LET':env.set(a,pop());break
     case 'STORE':read(a);env.set(a,pop());break
     case 'POP':pop();break
     case 'ARRAY':stack.push(charge(stack.splice(stack.length-a,a)));break
     case 'OBJECT':{const vs=stack.splice(stack.length-a.length,a.length);stack.push(charge(Object.fromEntries(a.map((k,j)=>[k,vs[j]]))));break}
     case 'GET':{
      const k=pop(),v=pop()
      if(typeof v==='string'){
       if(typeof k!=='number'||!Number.isInteger(k)||k<0)fail('필드 또는 인덱스 없음')
       const cs=Array.from(v)
       if(k>=cs.length)fail('필드 또는 인덱스 없음')
       stack.push(cs[k]);break
      }
      if(!['string','number'].includes(typeof k)||v==null||!Object.hasOwn(v,k))fail('필드 또는 인덱스 없음')
      const val=v[k]
      stack.push(typeof val==='number'&&val===0?0:val);break
     }
     case 'GET_OPT':{
      const k=pop(),v=pop()
      if(typeof v==='string'){
       if(typeof k!=='number'||!Number.isInteger(k)||k<0){stack.push(null);break}
       const cs=Array.from(v)
       stack.push(k<cs.length?cs[k]:null);break
      }
      if(!['string','number'].includes(typeof k)||v==null||!Object.hasOwn(v,k)){stack.push(null);break}
      const val=v[k]
      stack.push(typeof val==='number'&&val===0?0:val);break
     }
     case 'UNARY':stack.push(a==='!'?!pop():numeric(-numeric(pop())));break
     case 'BIN':{const y=pop(),x=pop(),r=binary(a,x,y,host);stack.push(typeof r==='string'?charge(r):r);break}
     case 'COALESCE':if(stack.at(-1)!==null&&stack.at(-1)!==undefined)pc=a;else pop();break
     case 'AND':case 'OR':if(!!stack.at(-1)===(op==='OR'))pc=a;else pop();break
     case 'IF':if(!pop())pc=a;break
     case 'JUMP':pc=a;break
     case 'ITER':iterators.set(a,array(pop()).values());break
     case 'NEXT':{const it=iterators.get(b[0]).next();if(it.done)pc=a;else env.set(b[1],it.value);break}
     case 'TRY':handlers.push([a,b,stack.length]);break
     case 'ENDTRY':handlers.pop();break
     case 'THROW':throw Error(string(pop()))
     case 'CALL':stack.push(charge(await call(a,stack.splice(stack.length-b,b))));break
     case 'RETURN':{let value=pop();if(code===prog.main)for(const k of prog.chain)value=await call(k,[value]);return value}
    }
   }catch(e){
    if(e instanceof Fatal)throw e
    if(!handlers.length)fail(line+'행 · '+e.message)
    const [dest,k,n]=handlers.pop();stack.length=n;env.set(k,e.message);pc=dest
   }
  }
  return null
 }
 if(mode==='test'){
  const known=new Set(host.verified||[])
  let reused=0
  for(const [id,prog] of programs){
   if(id!==root&&known.has(id)){reused++;continue}
   for(const t of prog.tests){
   data.clear();results.clear();const before=checks
   await invoke(id,null,t.code,new Map([['input',null]]),0,true)
   if(checks===before)fail('assert가 없는 테스트 · '+t.name)
   tests.push(t.name)
   }
  }
  if(!tests.length)fail('test 블록을 추가하세요.')
  return {tests,checks,reused,id:root}
 }
 const mod=programs.get(root),env=new Map([['input',input]])
 let code=mod.main
 if(entry){const fn=mod.fns.get(entry);if(!fn||fn.args.length!==1)fail('병렬 함수 없음');code=fn.code;env.set(fn.args[0],input)}
 if(event){code=mod.events.get(event);if(!code)fail('이벤트 없음')}
 const result=await invoke(root,input,code,env,0)
 const outState=data.size?bounded(Object.fromEntries(data)):{}
 return {result,logs,state:outState,id:root,visited:[...trace],steps:300000-fuel,events:eventCount,checks}
}
return {compile,compileCached:cached,parse,resolve,execute,address}
})()

function localHost(vm){
 return {
  scalar:vm.scalar,
  table(csv,recipe){
   const d=NolTable.parse(csv),p=NolTable.compile(recipe,d.names)
   const {rows,names}=NolTable.execute(d,p).at(-1)
   return rows.map(row=>Object.fromEntries(names.map((k,j)=>[k,row[j]])))
  },
  mail(code,q,rows){
   if(!/^U?S?Q?L?T?$/.test(code))throw Error('메일 조합은 USQLT 순서입니다.')
   if(rows.some(r=>typeof r?.title!=='string'||!Number.isFinite(r.t)||typeof r.star!=='boolean'||typeof r.read!=='boolean'))throw Error('메일 필드 title, t, read, star 필요')
   return mailRows(code,q,rows)
  }
 }
}
async function pool(list,fn){
 const out=[];let cursor=0
 async function lane(){while(cursor<list.length){let i=cursor++;out[i]=await fn(list[i])}}
 await Promise.all(Array.from({length:Math.min(4,list.length)},lane))
 return out
}

function wire(value){
 const chunks=[],enc=new TextEncoder()
 function add(v){
  if(v==null||typeof v==='boolean'){chunks.push([v==null?0:v?2:1]);return}
  if(typeof v==='number'){const a=new Uint8Array(9);a[0]=3;new DataView(a.buffer).setFloat64(1,v,true);chunks.push(a);return}
  const t=typeof v==='string'?4:Array.isArray(v)?5:6
  const a=t===4?enc.encode(v):t===5?v:Object.entries(v)
  const h=new Uint8Array(5);h[0]=t;new DataView(h.buffer).setUint32(1,a.length,true);chunks.push(h)
  if(t===4)chunks.push(a);else if(t===5)a.forEach(add);else for(const [k,x] of a){add(k);add(x)}
 }
 add(value)
 const size=chunks.reduce((n,c)=>n+c.length,0)
 if(size>16000000)throw Error('packet size')
 const data=new Uint8Array(size);let i=0
 for(const c of chunks){data.set(c,i);i+=c.length}return data
}
async function portable(job){
 const {root,programs}=await NOL.resolve(job.source,job.library)
 const mods={},tests=[]
 for(const [id,p] of programs){
  const skip=id!==root&&job.known?.includes(id)
  mods[id]={main:p.main,fn:Object.fromEntries([...p.fns].map(([k,v])=>[k,[v.args,v.code]])),on:Object.fromEntries(p.events),use:Object.fromEntries(p.imports),then:p.chain,test:skip?[]:p.tests.map(t=>t.code)}
  if(!skip)tests.push(...p.tests.map(t=>t.name))
 }
 return {tests,id:root,visited:Object.keys(mods),reused:job.known?.length||0,data:wire({mods,id:root,input:job.input,state:job.state,event:job.event,mode:job.mode})}
}
function service(job,host,[k,args]){
 if(k==='bridge'){
  if(job.mode==='test'||!job.grant?.includes(args[0]))throw Error('권한 없음')
  return host.bridge(...args)
 }
 if(k==='parse')return JSON.parse(args[0])
 if(k==='wait'){
  const n=args[0];if(!Number.isInteger(n)||n<0||n>3000)throw Error('wait')
  return new Promise(resolve=>setTimeout(()=>resolve(n),n))

 }
 if(k==='table'||k==='mail')return host[k](...args)
 throw Error('unknown host request')
}
async function wasmRun(job,host,bytes){
 const {data,...meta}=await portable(job),decoder=new TextDecoder()
 const replies=[];let waited=0
 for(;;){let cursor=0,pending=null
 const str=(ptr,len)=>decoder.decode(new Uint8Array(vm.memory.buffer,ptr,len))
 const vm=new WebAssembly.Instance(new WebAssembly.Module(bytes),{env:{request(p,n,d){
  const req=JSON.parse(str(p,n))
  if(cursor===replies.length){
   if(req[0]==='wait'&&((waited+=req[1][0])>3000||cursor>128))throw Error('wait limit')
   const next=service(job,host,req)
   if(next?.then){pending=next;throw Error('suspend')}
   replies.push(next)
  }
  const result=replies[cursor++]
  const b=wire(result);if(b.length>2000000)throw Error('host size')
  new Uint8Array(vm.memory.buffer,d,b.length).set(b);return b.length
 }}}).exports
 const p=vm.alloc(data.length);new Uint8Array(vm.memory.buffer,p,data.length).set(data)
 let r;try{r=vm.run(p,data.length)}catch(e){if(!pending)throw e;replies.push(await pending);continue}
 const out=JSON.parse(str(Number(r>>32n),Number(r&0xffffffffn)))
 if(out.error)throw Error(out.error)
 return {...meta,...out}
 }
}

export {NOL,localHost,nolVM,pool,portable,service,wasmRun,wire};
