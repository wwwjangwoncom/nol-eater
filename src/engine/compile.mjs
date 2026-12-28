import fs from 'node:fs'
import {join,resolve} from 'node:path'
import os from 'node:os'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {portable,NOL} from './runtime.mjs'

/**
 * Direct NOL-to-Rust Multi-Function Native Compiler (B18, B19)
 * Compiles parsed NOL AST directly to native x86-64 machine code WITHOUT any VM dispatch loop.
 * - Uses canonical NOL.parse() AST (never line-splitting).
 * - Preserves exact NOL numeric semantics across JS, Rust VM, WASM, and Direct Native:
 *   round half toward +infinity (`round(-1.5) == -1`), -0 normalized to 0, div/rem by 0 and NaN/Inf fail explicitly.
 * - Rejects unsupported direct constructs with explicit diagnostic (`UNSUPPORTED_DIRECT_CONSTRUCT`), NEVER silent VM fallback.
 */

const DIRECT_BUILTINS=new Map([
 ['abs',{fn:'nol_abs',argc:1}],
 ['round',{fn:'nol_round',argc:1}],
 ['floor',{fn:'nol_floor',argc:1}],
 ['sqrt',{fn:'nol_sqrt',argc:1}],
 ['min',{fn:'nol_min',argc:2}],
 ['max',{fn:'nol_max',argc:2}]
])

function directDiag(construct,detail,span){
 const loc=span?`${span.line}:${span.col}`:'1:1'
 const err=Error(`직접 네이티브 컴파일 미지원 구문(${construct}) @ ${loc}: ${detail}. VM 번들 대상(native/wasm)을 명시적으로 선택하세요.`)
 err.code='UNSUPPORTED_DIRECT_CONSTRUCT'
 err.construct=construct
 err.line=span?.line||1
 err.col=span?.col||1
 return err
}

function mangleIdent(name){
 if(/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(name))return `nol_v_${name}`
 return `nol_u_${Buffer.from(name,'utf8').toString('hex')}`
}

function formatF64Literal(n){
 if(!Number.isFinite(n))throw directDiag('NumericLiteral','유한하지 않은 숫자 리터럴')
 const v=n===0?0:n
 const s=String(v)
 if(/[eE.]/.test(s))return `${s}_f64`
 return `${s}.0_f64`
}

function compileAstToDirectRust(source,fnName=null){
 // Validate with both canonical compiler & AST parser
 NOL.compile(source)
 const ast=NOL.parse(source)
 const fnByName=new Map(ast.fns.map(f=>[f.name,f]))

 // Determine entry target
 let entryMode='fn'
 let entryFnNode=null
 if(fnName){
  entryFnNode=fnByName.get(fnName)
  if(!entryFnNode){
   const err=Error('진입 함수를 찾을 수 없습니다: '+fnName)
   err.code='ENTRY_NOT_FOUND'
   throw err
  }
 }else if(ast.main.length>0){
  if(ast.chain.length>0){
   throw directDiag('ThenChain',`then ${ast.chain[0].target} 파이프라인은 직접 컴파일 대상이 아닙니다`,ast.chain[0].span)
  }
  entryMode='main'
 }else if(ast.fns.length>0){
  entryFnNode=ast.fns[ast.fns.length-1]
 }else{
  throw directDiag('EmptyProgram','직접 네이티브 컴파일 가능한 함수 또는 최상위 식이 없습니다',null)
 }

 // Collect transitively reachable functions from entry
 const reachable=new Set()
 const collectCalls=node=>{
  if(!node||typeof node!=='object')return
  if(node.type==='Call'){
   if(fnByName.has(node.callee)&&!reachable.has(node.callee)){
    reachable.add(node.callee)
    collectCalls(fnByName.get(node.callee).body)
   }
   for(const a of node.args)collectCalls(a)
   return
  }
  for(const v of Object.values(node)){
   if(Array.isArray(v))v.forEach(collectCalls)
   else if(v&&typeof v==='object'&&v.type)collectCalls(v)
  }
 }
 if(entryMode==='fn'){
  reachable.add(entryFnNode.name)
  collectCalls(entryFnNode.body)
 }else{
  for(const st of ast.main)collectCalls(st)
 }

 const emitExpr=(node,declared)=>{
  switch(node.type){
   case 'Group':return emitExpr(node.expr,declared)
   case 'Literal':{
    if(typeof node.value==='number')return {code:formatF64Literal(node.value),ty:'f64'}
    if(typeof node.value==='boolean')return {code:node.value?'true':'false',ty:'bool'}
    throw directDiag('Literal',`${node.value===null?'null':'문자열'} 리터럴은 직접 숫자 컴파일에서 지원하지 않습니다`,node.span)
   }
   case 'Ident':{
    if(!declared.has(node.name)){
     if(node.name==='input')throw directDiag('InputInFunction','함수 내부에서의 전역 input 참조는 직접 컴파일에서 지원하지 않습니다',node.span)
     throw directDiag('UndefinedVar',`선언되지 않은 변수(${node.name})`,node.span)
    }
    return {code:mangleIdent(node.name),ty:'f64'}
   }
   case 'Unary':{
    const arg=emitExpr(node.arg,declared)
    if(node.op==='-'){
     if(arg.ty!=='f64')throw directDiag('UnaryOp','단항 - 연산에는 숫자가 필요합니다',node.span)
     return {code:`nol_num(-(${arg.code}))`,ty:'f64'}
    }
    if(node.op==='!'){
     const b=arg.ty==='bool'?arg.code:`nol_truthy(${arg.code})`
     return {code:`(!(${b}))`,ty:'bool'}
    }
    throw directDiag('UnaryOp',`지원하지 않는 단항 연산자 ${node.op}`,node.span)
   }
   case 'Binary':{
    const left=emitExpr(node.left,declared)
    const right=emitExpr(node.right,declared)
    const op=node.op
    if(op==='&&'||op==='||'){
     const lb=left.ty==='bool'?left.code:`nol_truthy(${left.code})`
     const rb=right.ty==='bool'?right.code:`nol_truthy(${right.code})`
     return {code:`((${lb}) ${op} (${rb}))`,ty:'bool'}
    }
    if(op==='=='||op==='!='){
     if(left.ty===right.ty){
      return {code:`((${left.code}) ${op} (${right.code}))`,ty:'bool'}
     }
     return {code:op==='=='?'false':'true',ty:'bool'}
    }
    if(left.ty!=='f64'||right.ty!=='f64'){
     throw directDiag('BinaryOp',`연산자 ${op}에는 숫자 피연산자가 필요합니다`,node.span)
    }
    if(op==='<'||op==='<='||op==='>'||op==='>='){
     return {code:`((${left.code}) ${op} (${right.code}))`,ty:'bool'}
    }
    if(op==='+'||op==='-'||op==='*'){
     return {code:`nol_num((${left.code}) ${op} (${right.code}))`,ty:'f64'}
    }
    if(op==='/')return {code:`nol_div(${left.code}, ${right.code})`,ty:'f64'}
    if(op==='%')return {code:`nol_rem(${left.code}, ${right.code})`,ty:'f64'}
    throw directDiag('BinaryOp',`지원하지 않는 이항 연산자 ${op}`,node.span)
   }
   case 'Call':{
    const args=node.args.map(a=>{
     const r=emitExpr(a,declared)
     if(r.ty!=='f64')throw directDiag('CallArg',`함수 ${node.callee} 인수는 숫자여야 합니다`,a.span)
     return r.code
    })
    if(DIRECT_BUILTINS.has(node.callee)){
     const b=DIRECT_BUILTINS.get(node.callee)
     return {code:`${b.fn}(${args.join(', ')})`,ty:'f64'}
    }
    if(fnByName.has(node.callee)){
     return {code:`${mangleIdent(node.callee)}(${args.join(', ')})`,ty:'f64'}
    }
    throw directDiag('Call',`내장/외부 호출 '${node.callee}'은(는) 직접 네이티브 컴파일 대상이 아닙니다`,node.span)
   }
   case 'Array':
   case 'Object':
   case 'Member':
    throw directDiag(node.type,`${node.type} 구문은 직접 숫자 컴파일에서 지원하지 않습니다`,node.span)
   default:
    throw directDiag(node.type||'UnknownExpr','알 수 없는 표현식입니다',node.span)
  }
 }

 const emitStmt=(st,declared,indent)=>{
  const pad=' '.repeat(indent)
  switch(st.type){
   case 'Let':{
    const val=emitExpr(st.value,declared)
    if(val.ty!=='f64')throw directDiag('Let','직접 컴파일 변수는 숫자 타입만 지원합니다',st.span)
    declared.add(st.name)
    return `${pad}let mut ${mangleIdent(st.name)}: f64 = ${val.code};`
   }
   case 'Assign':{
    if(!declared.has(st.name))throw directDiag('Assign',`선언되지 않은 변수 대입(${st.name})`,st.span)
    const val=emitExpr(st.value,declared)
    if(val.ty!=='f64')throw directDiag('Assign','직접 컴파일 변수 대입은 숫자 타입만 지원합니다',st.span)
    return `${pad}${mangleIdent(st.name)} = ${val.code};`
   }
   case 'Return':{
    const val=emitExpr(st.value,declared)
    if(val.ty==='bool')return `${pad}return if ${val.code} { 1.0_f64 } else { 0.0_f64 };`
    return `${pad}return ${val.code};`
   }
   case 'If':{
    const cond=emitExpr(st.cond,declared)
    const cCode=cond.ty==='bool'?cond.code:`nol_truthy(${cond.code})`
    const thenLines=emitBlockStmts(st.thenBlock.body,new Set(declared),indent+2)
    let out=`${pad}if ${cCode} {\n${thenLines}\n${pad}}`
    if(st.elseBlock){
     const elseLines=emitBlockStmts(st.elseBlock.body,new Set(declared),indent+2)
     out+=` else {\n${elseLines}\n${pad}}`
    }
    return out
   }
   case 'While':{
    const cond=emitExpr(st.cond,declared)
    const cCode=cond.ty==='bool'?cond.code:`nol_truthy(${cond.code})`
    const bodyLines=emitBlockStmts(st.body.body,new Set(declared),indent+2)
    return `${pad}while ${cCode} {\n${pad}  nol_tick();\n${bodyLines}\n${pad}}`
   }
   case 'ExprStmt':{
    const ex=emitExpr(st.expr,declared)
    return `${pad}let _ = ${ex.code};`
   }
   case 'For':
   case 'Try':
   case 'Throw':
    throw directDiag(st.type,`${st.type} 문은 직접 네이티브 컴파일에서 지원하지 않습니다`,st.span)
   default:
    throw directDiag(st.type||'UnknownStmt','알 수 없는 문장입니다',st.span)
  }
 }

 const emitBlockStmts=(stmts,declared,indent)=>{
  const lines=[]
  for(const s of stmts)lines.push(emitStmt(s,declared,indent))
  return lines.join('\n')
 }

 const rustFns=[]
 for(const fnNode of ast.fns){
  if(!reachable.has(fnNode.name))continue
  const declared=new Set(fnNode.params)
  const sig=fnNode.params.map(p=>`mut ${mangleIdent(p)}: f64`).join(', ')
  const bodyCode=emitBlockStmts(fnNode.body.body,declared,2)
  rustFns.push(`pub fn ${mangleIdent(fnNode.name)}(${sig}) -> f64 {\n${bodyCode}\n  0.0_f64\n}`)
 }

 let entryRustName,entryDisplayName,argc
 if(entryMode==='fn'){
  entryRustName=mangleIdent(entryFnNode.name)
  entryDisplayName=entryFnNode.name
  argc=entryFnNode.params.length
 }else{
  const declared=new Set(['input'])
  const bodyCode=emitBlockStmts(ast.main,declared,2)
  entryRustName='nol_entry_main'
  entryDisplayName='__main__'
  argc=1
  rustFns.push(`pub fn nol_entry_main(mut ${mangleIdent('input')}: f64) -> f64 {\n${bodyCode}\n  0.0_f64\n}`)
 }

 const helpers=`#![allow(unused_parens, unused_mut, unused_variables, dead_code, unreachable_code)]
use std::sync::atomic::{AtomicU64, Ordering};
static NOL_FUEL: AtomicU64 = AtomicU64::new(300000);
fn nol_fail(msg: &str) -> ! {
 eprintln!("{}", msg);
 std::process::exit(1);
}
fn nol_tick() {
 let prev = NOL_FUEL.fetch_sub(1, Ordering::Relaxed);
 if prev == 0 { nol_fail("명령 예산 초과"); }
}
fn nol_num(x: f64) -> f64 {
 if !x.is_finite() { nol_fail("숫자 범위 초과"); }
 if x == 0.0 { 0.0 } else { x }
}
fn nol_truthy(x: f64) -> bool { x != 0.0 }
fn nol_div(a: f64, b: f64) -> f64 {
 if b == 0.0 { nol_fail("0으로 나누기"); }
 nol_num(a / b)
}
fn nol_rem(a: f64, b: f64) -> f64 {
 if b == 0.0 { nol_fail("0으로 나누기"); }
 nol_num(a % b)
}
fn nol_abs(x: f64) -> f64 { nol_num(x.abs()) }
fn nol_round(x: f64) -> f64 {
 let f = x.floor();
 let r = if (x - f) >= 0.5 { f + 1.0 } else { f };
 nol_num(r)
}
fn nol_floor(x: f64) -> f64 { nol_num(x.floor()) }
fn nol_sqrt(x: f64) -> f64 { nol_num(x.sqrt()) }
fn nol_min(a: f64, b: f64) -> f64 { nol_num(a.min(b)) }
fn nol_max(a: f64, b: f64) -> f64 { nol_num(a.max(b)) }`

 return {
  rustCode:`${helpers}\n${rustFns.join('\n')}`,
  entryRustName,
  entryFn:entryDisplayName,
  argc,
  fnCount:reachable.size
 }
}

function buildRustEnv(extra={}){
 const env={...process.env,...extra}
 if(process.platform==='win32'&&!env.LIB){
  try{
   const vsBase='C:\\Program Files\\Microsoft Visual Studio\\2022'
   const editions=['BuildTools','Community','Professional','Enterprise']
   let msvcDir=null
   for(const ed of editions){
    const root=join(vsBase,ed,'VC','Tools','MSVC')
    if(fs.existsSync(root)){
     const vers=fs.readdirSync(root).sort().reverse()
     if(vers.length){msvcDir=join(root,vers[0]);break}
    }
   }
   const sdkBase='C:\\Program Files (x86)\\Windows Kits\\10\\Lib'
   let sdkDir=null
   if(fs.existsSync(sdkBase)){
    const vers=fs.readdirSync(sdkBase).filter(v=>/^\d+\./.test(v)).sort().reverse()
    if(vers.length)sdkDir=join(sdkBase,vers[0])
   }
   if(msvcDir&&sdkDir){
    const binDir=join(msvcDir,'bin','Hostx64','x64')
    if(fs.existsSync(join(binDir,'link.exe'))){
     const pathKeys=Object.keys(env).filter(k=>k.toLowerCase()==='path')
     const inheritedPath=pathKeys.map(k=>env[k]).filter(Boolean).join(';')
     for(const k of pathKeys)delete env[k]
     env.PATH=[binDir,inheritedPath].filter(Boolean).join(';')
     env.LIB=`${join(msvcDir,'lib','x64')};${join(sdkDir,'ucrt','x64')};${join(sdkDir,'um','x64')}`
    }
   }
  }catch{}
 }
 return env
}

export async function compileProgram({target,source,library={},input=null,out,fnName=null,overwrite=false}){
 if(!['wasm','native','kernel-native'].includes(target))throw Error('지원하지 않는 빌드 대상: '+target)
 if(!out)throw Error('출력 경로를 지정하세요.')
 const resolvedOut=resolve(out)
 if(!overwrite&&fs.existsSync(resolvedOut))throw Error('이미 존재하는 파일입니다: '+resolvedOut)
 const dir=fs.mkdtempSync(join(os.tmpdir(),'nol-compiler-'))
 try{
  if(target==='kernel-native'){
   const {rustCode,entryRustName,entryFn,argc,fnCount=1}=compileAstToDirectRust(source,fnName)
   const argsRead=Array.from({length:argc},(_,i)=>`args.get(${i+1}).and_then(|s|s.parse::<f64>().ok()).map(nol_num).unwrap_or(0.0)`).join(', ')
   const rs=`${rustCode}\nfn main(){\n let args:Vec<String>=std::env::args().collect();\n let r=nol_num(${entryRustName}(${argsRead}));\n println!("{r}");\n}\n`
   const srcPath=join(dir,'kernel_main.rs')
   fs.writeFileSync(srcPath,rs,'utf8')
   execFileSync('rustc',['--edition','2021','-C','strip=symbols','-C','panic=abort','-O',srcPath,'-o',resolvedOut],{env:buildRustEnv(),windowsHide:true})
   return {mode:'direct-native-kernel',vmDispatchLoop:false,fn:entryFn,fnCount,argc,out:resolvedOut}
  }
  const {data}=await portable({source,library,input})
  const packet=join(dir,'program.bin')
  fs.writeFileSync(packet,data)
  const flags=target==='wasm'
   ?['--crate-type','cdylib','--target','wasm32-unknown-unknown','-C','link-arg=--allow-undefined',...(process.env.LINKER?['-C','linker='+process.env.LINKER]:[])]
   :[]
  execFileSync('rustc',['--edition','2021','--cfg','bundle','-C','strip=symbols','-C','panic=abort','-O',...flags,fileURLToPath(new URL('machine.rs',import.meta.url)),'-o',resolvedOut],{env:buildRustEnv({NOL_PACKET:packet}),windowsHide:true})
  return {mode:target==='wasm'?'vm-bundled-wasm':'vm-bundled-native',vmDispatchLoop:true,out:resolvedOut}
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}

if(process.argv[1]&&resolve(process.argv[1])===resolve(fileURLToPath(import.meta.url))){
 const [target,file,out,input='null',fnName]=process.argv.slice(2)
 if(!['wasm','native','kernel-native'].includes(target)||!file||!out){
  console.error('Usage: compile.mjs native|wasm|kernel-native file.nol NEW_PATH [default JSON] [fnName]')
  process.exit(1)
 }
 const raw=fs.readFileSync(file,'utf8')
 const {source,library={},id}=file.endsWith('.nolpkg')?JSON.parse(raw):{source:raw}
 if(file.endsWith('.nolpkg')&&id!==await NOL.address(source))throw Error('package id mismatch')
 const res=await compileProgram({target,source,library,input:JSON.parse(input),out,fnName})
 console.log(JSON.stringify(res))
}
