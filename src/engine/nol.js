// NOL Core 0.1. Source -> bytecode. Only JSON values cross the VM boundary.
const NOL=(()=>{
'use strict'
class Fatal extends Error{}
const fail=s=>{throw Error(s)}, stop=s=>{throw new Fatal(s)}
const arity=new Map(Object.entries({
 len:1, sum:1, abs:1, round:1, floor:1, min:2,max:2, sqrt:1, number:1,text:1,type:1,
 range:1,push:2,concat:2,join:2,split:2,keys:1,has:2,set:3,lower:1,upper:1,contains:2,
 json:1,parse:1,print:1,state:2,put:2,emit:2,wait:1,parallel:2,bridge:2,table:2,mail:3,assert:1
}))
const precedence=new Map(['||','&&','== !=','> < >= <=','+ -','* / %'].flatMap((s,i)=>s.split(' ').map(k=>[k,i+1])))
const reserved=new Set('input true false null fn kernel on test use then let while for in return if else try catch throw'.split(' '))
function lex(s){
 if(typeof s!=='string'||s.length>60000)fail('소스는 60,000자 이내입니다.')
 const rx=/\s+|\/\/[^\n]*|"(?:[^"\\\n]|\\.)*"|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[\p{L}_][\p{L}\p{N}_]*|==|!=|<=|>=|&&|\|\||[+\-*/%=<>!(){}.,:;\[\]]/uy
 const tokens=[]
 let i=0,line=1
 while(i<s.length){
  rx.lastIndex=i
  const m=rx.exec(s)
  if(!m)fail(line+'행 · 알 수 없는 기호 '+s[i])
  const t=m[0]
  if(!/^\s|^\/\//.test(t))tokens.push({t,line})
  line+=t.split('\n').length-1;i=rx.lastIndex
 }
 tokens.push({t:'',line});return tokens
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
  if(!eat(end)){do{items.push(read())}while(eat(','));expect(end)}
  return items
 }
 function expr(p=1){
  if(++depth>100)err('표현식이 너무 깊습니다.')
  const start=code.length,t=peek()
  if(eat('(')){expr();expect(')')}
  else if(eat('[')){const a=list(']',()=>expr());emit('ARRAY',a.length)}
  else if(eat('{')){
   const keys=list('}',()=>{const k=peek()[0]==='"'?JSON.parse(take()):ident(true);expect(':');expr();return k})
   if(new Set(keys).size!==keys.length)err('중복된 필드')
   emit('OBJECT',keys)
  }
  else if(eat('!')||eat('-')){expr(7);emit('UNARY',t)}
  else if(/^["0-9]/.test(t)||['true','false','null'].includes(t)){
   const v=JSON.parse(take());if(typeof v==='number'&&!Number.isFinite(v))err('숫자 범위 초과');emit('CONST',v)
  }else{
   const k=ident(true)
   if(eat('(')){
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
   if(eat('.')){emit('CONST',ident(true));emit('GET');continue}
   if(eat('[')){expr();expect(']');emit('GET');continue}
   const op=peek(),prec=precedence.get(op)
   if(!prec||prec<p)break
   take()
   if(op==='||'||op==='&&'){
    const j=emit(op==='||'?'OR':'AND');expr(prec+1);patch(j)
   }else{
    expr(prec+1)
    if(code.length===start+2&&['+','-','*'].includes(op)&&code.slice(start).every(([o,v])=>o==='CONST'&&typeof v==='number')){
     const x=code[start][1],y=code[start+1][1],v=op==='+'?x+y:op==='-'?x-y:x*y
     if(Number.isFinite(v)){code.length=start;emit('CONST',v);continue}
    }
    emit('BIN',op)
   }
  }
  depth--
 }
 function block(){expect('{');while(!eat('}'))statement()}
 function statement(){
  if(++depth>100)err('블록이 너무 깊습니다.')
  if(eat('let')){const k=ident();expect('=');expr();emit('LET',k)}
  else if(eat('return')){expr();emit('RETURN')}
  else if(eat('throw')){expr();emit('THROW')}
  else if(eat('if')){
   expr();const j=emit('IF');block()
   if(eat('else')){const end=emit('JUMP');patch(j);block();patch(end)}else patch(j)
  }else if(eat('while')){
   const start=code.length;expr();const end=emit('IF');block();emit('JUMP',start);patch(end)
  }else if(eat('for')){
   const k=ident();expect('in');expr()
   const id=++tmp;emit('ITER',id)
   const start=emit('NEXT',null,[id,k]);block();emit('JUMP',start);patch(start)
  }else if(eat('try')){
   const j=emit('TRY');block();emit('ENDTRY');const end=emit('JUMP')
   expect('catch');code[j][2]=ident();patch(j);block();patch(end)
  }else if(tokens[i+1]?.t==='='){
   const k=ident();expect('=');expr();emit('STORE',k)
  }else{expr();emit('POP')}
  eat(';');depth--
 }
 while(peek()){
  if(eat('then')){chain.push(ident());eat(';')}else if(eat('use')){
   const k=ident(),ref=JSON.parse(take())
   if(!/^@[a-f0-9]{64}$/.test(ref)||imports.has(k)||fns.has(k)||arity.has(k))err('잘못된 부품 주소 또는 이름')
   imports.set(k,ref);eat(';')
  }else if(peek()==='fn'||peek()==='kernel'){
   const kernel=take()==='kernel'
   const k=ident();expect('(');const args=list(')',()=>ident())
   if(fns.has(k)||imports.has(k)||arity.has(k)||new Set(args).size!==args.length)err('중복 함수 또는 매개변수')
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
  const count=arity.get(name)??fns.get(name)?.args.length??(imports.has(name)?1:-1)
  if(count!==n)fail(line+'행 · '+name+(count<0?' 함수 없음':' 인수 '+count+'개 필요'))
 }
 for(const k of chain)if(!imports.has(k))fail(k+" 연결 부품 없음")
 return {chain,pure:!calls.some(([k])=>["state","put","emit","print","wait","parallel","bridge"].includes(k)),main,fns,events,tests,imports,caps,source}
}
const kind=x=>x===null?'null':Array.isArray(x)?'array':typeof x
const numeric=x=>typeof x==='number'&&Number.isFinite(x)?x:fail('유한한 숫자 필요')
const string=x=>typeof x==='string'?x:fail('문자열 필요')
const array=x=>Array.isArray(x)?x:fail('목록 필요')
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
 if(op==='=='||op==='!=')return (x===y)===(op==='==')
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
  case '/':return numeric(x/y);case '%':return numeric(x%y)
  case '<':return x<y;case '>':return x>y;case '>=':return x>=y;case '<=':return x<=y
 }
}
const entries=new Map()
function cached(source){
 if(!entries.has(source)){
  if(entries.size>=128)entries.delete(entries.keys().next().value)
  entries.set(source,compile(source))
 }
 return entries.get(source)
}
async function address(source){
 const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode('NOL/0.1\n'+source))
 return '@'+Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('')
}
async function resolve(source,library={}){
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
    case 'range':if(!Number.isInteger(x)||x<0||x>20000)fail('range 범위 0~20000');return Array.from({length:x},(_,j)=>j)
    case 'keys':if(kind(x)!=='object')fail('레코드 필요');return Object.keys(x)
    case 'has':return x!=null&&Object.hasOwn(x,y)
    case 'set':if(kind(x)!=='object')fail('레코드 필요');return {...x,[string(y)]:z}
    case 'push':return [...array(x),y]
    case 'concat':return [...array(x),...array(y)]
    case 'join':if(array(x).length*string(y).length>300000)stop('연결 길이 초과');return x.map(string).join(y)
    case 'split':return string(x).split(string(y))
    case 'upper':return string(x).toUpperCase()
    case 'lower':return string(x).toLowerCase()
    case 'contains':return typeof x==='string'?x.includes(string(y)):array(x).includes(y)
    case 'sqrt':case 'abs':case 'floor':case 'round':return numeric(Math[k](numeric(x)))
    case 'min':case 'max':return Math[k](numeric(x),numeric(y))
    case 'number':if(typeof x!=='number'&&!(typeof x==='string'&&x.trim()))fail('숫자 변환 실패');return numeric(Number(x))
    case 'text':return typeof x==='string'?x:JSON.stringify(x)
    case 'type':return kind(x)
    case 'parse':return JSON.parse(string(x))
    case 'json':return JSON.stringify(x)
    case 'print':if(logs.length>=200)stop('로그 한도 초과');logs.push(x);return x
    case 'state':return data.has(key(id,x))?data.get(key(id,x)):y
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
      if(!['string','number'].includes(typeof k)||v==null||!Object.hasOwn(v,k))fail('필드 또는 인덱스 없음')
      stack.push(v[k]);break
     }
     case 'UNARY':stack.push(a==='!'?!pop():-numeric(pop()));break
     case 'BIN':{const y=pop(),x=pop(),r=binary(a,x,y,host);stack.push(typeof r==='string'?charge(r):r);break}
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
 return {result,logs,state:bounded(Object.fromEntries(data)),id:root,visited:[...trace],steps:300000-fuel,events:eventCount,checks}
}
return {compile,resolve,execute,address}
})()
