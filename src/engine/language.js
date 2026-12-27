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
const [classes,vocab,bias,weights]=modelData
const wordIndex=new Map(vocab.map((k,i)=>[k,i]))
function classifyMail(text){
 const t=text.replace(/[\s.!?。]/g,'')
 const bag=features(t),cols=[]
 for(const k of bag)if(wordIndex.has(k))cols.push(wordIndex.get(k))
 if(cols.length<3||cols.length/bag.size<.53)return
 const scores=classes.map((c,i)=>[c,bias[i]+cols.reduce((s,j)=>s+weights[i][j],0)/Math.sqrt(cols.length)]).sort((a,b)=>b[1]-a[1])
 if(scores[0][0]!=='?'&&scores[0][1]>.05&&scores[0][1]-scores[1][1]>.42)return scores[0][0]
}
function inferMail(s){
 if(s.length>120||/말고|하지|지마|지 마|취소|번역|삭제|보내|전송|제외|않게|오래된|별표 없|지 말|[네다섯두한] 통|다섯|%/.test(s)||s.match(/\d+/g)?.some(x=>x!=='3'))return
 const steps=s.replace(/그리고/g,',').replace(/(켜|끄|빼|남기|하|주|보여주|풀|추가하|정렬하)고\s+/g,'$1,').split(/[,;\n]/).map(x=>x.trim()).filter(Boolean)
 const edits=steps.map(step=>{
  const code=classifyMail(step)
  if(code?.[0]==='+'&&/꺼|끄기|해제|풀어|없애|빼|제거/.test(step))return
  return code
 })
 if(edits.length&&edits.every(Boolean)&&new Set(edits.map(x=>x[1])).size===steps.length)return edits.join(' ')
}
function mailRows(code,q,rows=sampleMail){
 if(rows.length>256)throw Error('최대 256통')
 const needle=q.toLowerCase()
 rows.forEach((r,i)=>nolVM.put(i,(!r.read?1:0)|(r.star?2:0)|(code.includes('Q')&&r.title.toLowerCase().includes(needle)?4:0),r.t))
 const n=nolVM.run(address(code),rows.length)
 return Array.from({length:n},(_,i)=>rows[nolVM.at(i)])
}
