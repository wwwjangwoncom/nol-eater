import fs from 'node:fs'
import assert from 'node:assert/strict'
import {NOL} from './runtime.mjs'
const labels=JSON.parse(fs.readFileSync('core/examples/map.json'))
const data=Object.entries(labels).flatMap(([key,v])=>v[2].split('|').flatMap(x=>['','새로 ','놀에서 '].flatMap(pre=>['',' 만들어줘',' 프로그램'].map(post=>[pre+x+post,key]))))
const extra={share:'할인|퍼센트 깎기|할인가|가격 할인',sum:'전부 더하기|숫자 더하기',order:'견적 총액|주문 총액',parallel:'제곱|병렬 제곱',ratio:'나누기|나눗셈',table:'표 정렬|표 순위'}
for(const [k,v] of Object.entries(extra))for(const t of v.split('|'))data.push([t,k])
function feature(s){
 const x=s.toLowerCase().replace(/[^a-z가-힣]/g,'')
 return [...new Set([...x].flatMap((_,i)=>[1,2,3].map(n=>x.slice(i,i+n))))]
}
function predict(weights,s){
 const f=feature(s)
 return Object.entries(weights).map(([k,w])=>[k,f.reduce((a,x)=>a+(Object.hasOwn(w,x)?w[x]:0),0)]).sort((a,b)=>b[1]-a[1])
}
function generate(weights,s){
 const [[k,v],[,w]]=predict(weights,s)
 if(v<=0||v-w<1)return null
 const n=Number(s.match(/(\d+(?:\.\d+)?)\s*(?:%|퍼센트)/)?.[1]??10)
 if(k==='share'&&n>=0&&n<=100)return {k,source:'fn discount(x){return x * (100 - '+n+') / 100}\ntest "할인" {assert(discount(100)==100-'+n+')}\nreturn discount(input)'}
 return {k}
}
const weights=Object.fromEntries(Object.keys(labels).map(k=>[k,Object.create(null)]))
for(let epoch=0;epoch<24;epoch++)for(const [s,y] of data){
 const scores=predict(weights,s),[wrong,score]=scores.find(([k])=>k!==y)
 if(scores.find(([k])=>k===y)[1]>score+2)continue
 for(const f of feature(s))for(const [k,d] of [[y,1],[wrong,-1]])weights[k][f]=(weights[k][f]||0)+d
}
fs.writeFileSync('core/model.js','const nolWeights='+JSON.stringify(weights)+'\n'+[feature,predict,generate].join('\n')+'\n')
let hits=0
for(const [k,s] of Object.entries({order:'주문 총액 부탁해',sum:'숫자들을 더해줘',share:'가격 23% 할인해 줘',parallel:'병렬로 제곱해 줘',table:'판매 표 정렬해줘',file:'파일 줄 수 확인',async:'인사말 만들어',ratio:'안전하게 나누기 해줘',mail:'중요 메일 보여줘',event:'클릭 횟수 더해'})){
 const guess=generate(weights,s)
 if(guess?.k===k)hits++;else console.log('miss',k,guess?.k)
}
console.log('train',data.length,'intent hits',hits,'/ 10')
const job={source:generate(weights,'가격 23% 할인해 줘').source,input:12000}
assert.equal((await NOL.execute(job)).result,9240)
