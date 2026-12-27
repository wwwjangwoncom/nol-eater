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
