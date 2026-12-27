const ops=['num','add','sub','mul','div','square','pct','out','abs','round','vat','off'],names=['숫자','더하기','빼기','곱하기','나누기','제곱','백분율','출력','절댓값','반올림','부가세 +10%','할인 −10%'],arity=[0,2,2,2,2,1,1,1,1,1,1,1]
function compileCommand(raw){
 const fail=()=>{throw Error('지원하는 계산식인지 확인하세요. 예: 12 × 5, 3만원에서 10% 할인, 압하율 2.5 → 1.8')}
 if(typeof raw!=='string'||!raw.trim()||raw.length>600)fail()
 let items=raw.trim().split(/\s+/),code=items[0],nodes=[],stack=[]
 const reg={
 D:['할인 계산기',2,'a b % * a SWAP -'],
 R:['압하율 (%)',2,'a b - a / 100 *'],
 W:['판재 질량 (kg)',4,'a b * c d * * 1000000 /'],
 Q:['수출 견적 (원)',4,'a b + DUP c % * + d *'],
 S:['3D 거리 제곱',6,'a d - sq b e - sq + c f - sq +']
 }
 const num=x=>/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(x)&&Number.isFinite(+x)
 const push=(...a)=>{if(nodes.length>=47)fail();return nodes.push(a)-1}
 const template=Object.hasOwn(reg,code)?reg[code]:null
 if(template){
 const args=items.slice(1)
 if(args.length!==template[1]||!args.every(num))fail()
 if(code!=='S'&&args.some(x=>+x<0)||code==='D'&&+args[1]>100||code==='R'&&+args[0]===0)fail()
 args.forEach(x=>push('num',+x));items=template[2].split(' ')
 }
 const op={'+':'add','-':'sub','*':'mul','/':'div','%':'pct',sq:'square',abs:'abs'}
 for(let x of items){
 if(num(x)){stack.push(push('num',+x));continue}
 if(template&&/^[a-f]$/.test(x)){stack.push(x.charCodeAt(0)-97);continue}
 if(x==='DUP'&&stack.length){stack.push(stack.at(-1));continue}
 if(x==='SWAP'&&stack.length>=2){stack.push(...stack.splice(-2).reverse());continue}
 if(!Object.hasOwn(op,x))fail()
 const size=['sq','abs','%'].includes(x)?1:2
 if(stack.length<size)fail()
 stack.push(push(op[x],...stack.splice(-size)))
 }
 if(stack.length!==1)fail()
 nodes.push(['out',stack[0]])
 return {title:template?.[0]||'계산 결과',nodes,command:raw.trim()}
}
function preview(p){
 for(let i=0;i<p.layout.length;i++){
   const [op,a,b]=p.layout[i]
   engine.set(i,op,a,b,op?0:p.nodes[i][1])
 }
 const v=engine.run(p.layout.length-1)
 if(!Number.isFinite(v))throw Error('0으로 나누기 또는 숫자 범위를 확인하세요.')
 return v
}

const engine=new WebAssembly.Instance(new WebAssembly.Module(require('node:fs').readFileSync(require('node:path').join(__dirname,'engine.wasm')))).exports
module.exports={compileCommand,preview,ops}
