// Deterministic JS -> NOL 0.3 Star Compiler (0 extra AI tokens, <1ms!)
// Allows AI to write ultra-short JS (`const f=x=>x*3`, `function f(x){...}`) when shortest JS is cleaner,
// while NOL-EATER deterministically compiles it into real NOL 0.3 geometry stars (NEVER wrapping JS as a string!).
import {NOL} from './runtime.mjs'
import {transpilePureJsToNol} from '../universe/opensource_harvester.mjs'
import {stripCodeFences} from './nol_geometry_ir.mjs'

export function isShortJsFunction(raw){
 const s=stripCodeFences(raw)
 if(/^@G(?:\s|$)/m.test(s)||/^CHAT\s*:/i.test(s)||/^OP\s*:/i.test(s))return false
 return /^(?:export\s+(?:default\s+)?)?(?:(?:const|let|var)\s+[a-zA-Z_$][\w$]*\s*=\s*(?:\([^)]*\)|[a-zA-Z_$][\w$]*)\s*=>|function\s+[a-zA-Z_$][\w$]*\s*\([^)]*\)\s*\{|(?:\([^)]*\)|[a-zA-Z_$][\w$]*)\s*=>)/m.test(s)
}

/**
 * Compile a short JS function (`const f=x=>expr`, `x=>expr`, `function f(x){...}`)
 * into pure executable NOL 0.3 source code (validated by NOL.compile).
 */
export function compileShortJsToNol(raw){
 const s=stripCodeFences(raw).replace(/^\s*export\s+(?:default\s+)?/,'').trim()
 let paramName='x',body=''

 const fnM=/^function\s+[a-zA-Z_$][\w$]*\s*\(\s*([^)]*)\)\s*\{([\s\S]*)\}\s*;?$/.exec(s)
 const arrowBlockM=/^(?:(?:const|let|var)\s+[a-zA-Z_$][\w$]*\s*=\s*)?(?:\(\s*([^)]*)\)|([a-zA-Z_$][\w$]*))\s*=>\s*\{([\s\S]*)\}\s*;?$/.exec(s)
 const arrowExprM=/^(?:(?:const|let|var)\s+[a-zA-Z_$][\w$]*\s*=\s*)?(?:\(\s*([^)]*)\)|([a-zA-Z_$][\w$]*))\s*=>\s*([\s\S]+?)\s*;?$/.exec(s)

 if(fnM){
  paramName=(fnM[1]||'x').split(',')[0].trim()||'x'
  body=fnM[2].trim()
 }else if(arrowBlockM){
  paramName=(arrowBlockM[1]||arrowBlockM[2]||'x').split(',')[0].trim()||'x'
  body=arrowBlockM[3].trim()
 }else if(arrowExprM){
  paramName=(arrowExprM[1]||arrowExprM[2]||'x').split(',')[0].trim()||'x'
  let expr=arrowExprM[3].trim()
  if(expr.startsWith('(')&&expr.endsWith(')'))expr=expr.slice(1,-1).trim()
  body=`return (${expr})`
 }else{
  throw Error('짧은 JS 함수 형식이 아닙니다.')
 }

 // Transpile pure JS syntax (=== -> ==, !== -> !=, Math.*, .length, .toUpperCase(), etc.) to NOL 0.3
 let nolBody=transpilePureJsToNol(`{\n${body}\n}`)
 if(nolBody.startsWith('{')&&nolBody.endsWith('}'))nolBody=nolBody.slice(1,-1).trim()

 // Handle destructuring param `{a, b}` -> bind from input
 let headerBind=''
 if(paramName.startsWith('{')&&paramName.endsWith('}')){
  const keys=paramName.slice(1,-1).split(',').map(k=>k.trim()).filter(Boolean)
  headerBind=keys.map(k=>`let ${k} = input.${k}`).join('\n')
 }else if(paramName&&paramName!=='input'){
  headerBind=`let ${paramName} = input`
 }

 const fullSrc=[headerBind,nolBody].filter(Boolean).join('\n')
 NOL.compile(fullSrc)
 return {source:fullSrc,paramName}
}
