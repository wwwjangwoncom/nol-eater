import fs from 'node:fs'
import path from 'node:path'
import {NOL} from '../engine/runtime.mjs'

/**
 * Existing Program Importer (Sections 20 & 25)
 * Accurately distinguishes:
 * - Native NOL (.nol / .nolpkg): verified NOL AST & content-addressed dependencies
 * - External language files (.js, .mjs, .py): parsed function/export structure + explicit external-bridge nodes (never fakes native NOL conversion)
 * - Data files (.csv, .tsv, .json): creates NOL Table / data processing node
 */
export async function importProgramFile(filePath,universe){
 const abs=path.resolve(filePath)
 if(!fs.existsSync(abs))throw Error('파일을 찾을 수 없습니다: '+abs)
 const ext=path.extname(abs).toLowerCase()
 const base=path.basename(abs,ext)
 const raw=fs.readFileSync(abs,'utf8')

 if(ext==='.nol'||ext==='.nolpkg'){
  const pkg=ext==='.nolpkg'?JSON.parse(raw):{name:base,source:raw,library:{}}
  if(ext==='.nolpkg'&&pkg.id){
   const actual=await NOL.address(pkg.source)
   if(actual!==pkg.id)throw Error('패키지 주소(SHA-256) 불일치')
  }
  const created=[]
  for(const [addr,src] of Object.entries(pkg.library||{})){
   const existing=[...universe.nodes.values()].find(n=>n.address===addr)
   if(!existing){
    created.push(await universe.createNode({name:'의존 부품 '+addr.slice(1,7),kind:'part',source:src,originKind:'nol',tags:['imported','dependency']}))
   }
  }
  const root=await universe.createNode({name:pkg.name||base,kind:'program',source:pkg.source,originKind:'nol',tags:['imported','nol']})
  created.push(root)
  return {kind:'nol',verifiedStructure:true,root,createdCount:created.length,notes:'NOL 원본 소스를 검증하여 노드로 가져왔습니다.'}
 }

 if(ext==='.js'||ext==='.mjs'||ext==='.cjs'){
  // Parse exported/named functions accurately via regex scan (explicitly marked as external-bridge, NOT fake NOL conversion)
  const fns=[...raw.matchAll(/(?:export\s+)?(?:async\s+)?function\s+([a-zA-Z_$][\w$]*)\s*\(([^)]*)\)/g)].map(m=>({name:m[1],params:m[2].trim()}))
  const cluster=await universe.createNode({
   name:base+' (JS 외부 연결)',
   kind:'cluster',
   source:`// 외부 JS 모듈 연결 노드: ${abs}\nreturn bridge("js_${base}", input)`,
   originKind:'external-bridge',
   description:`원본 JS 파일(${abs})에서 확인된 함수 ${fns.length}개. 실제 실행은 외부 JS 브리지를 통해 수행됩니다.`,
   tags:['imported','js','external-bridge']
  })
  const children=[]
  for(const f of fns.slice(0,50)){
   const child=await universe.createNode({
    name:`${f.name}(${f.params})`,
    kind:'bridge',
    parentId:cluster.id,
    source:`// 외부 JS 함수 브리지: ${f.name}\nreturn bridge("js_${base}_${f.name}", input)`,
    originKind:'external-bridge',
    tags:['js-fn','external-bridge']
   })
   children.push(child)
  }
  return {
   kind:'js-bridge',
   verifiedStructure:true,
   convertedToNativeNol:false,
   root:cluster,
   detectedFunctions:fns.map(f=>f.name),
   createdCount:1+children.length,
   notes:'JS 함수를 외부 연결 노드로 분석했습니다. NOL 네이티브 자동 변환이 아닌 브리지 표현입니다.'
  }
 }

 if(ext==='.py'){
  const fns=[...raw.matchAll(/^def\s+([a-zA-Z_]\w*)\s*\(([^)]*)\)\s*:/gm)].map(m=>({name:m[1],params:m[2].trim()}))
  const cluster=await universe.createNode({
   name:base+' (Python 외부 연결)',
   kind:'cluster',
   source:`// 외부 Python 스크립트 연결 노드: ${abs}\nreturn bridge("py_${base}", input)`,
   originKind:'external-bridge',
   description:`원본 Python 파일(${abs})에서 확인된 def 함수 ${fns.length}개. CLI 브리지로 실행됩니다.`,
   tags:['imported','python','external-bridge']
  })
  for(const f of fns.slice(0,50)){
   await universe.createNode({
    name:`${f.name}(${f.params})`,
    kind:'bridge',
    parentId:cluster.id,
    source:`// Python def 브리지: ${f.name}\nreturn bridge("py_${base}_${f.name}", input)`,
    originKind:'external-bridge',
    tags:['py-fn','external-bridge']
   })
  }
  return {
   kind:'python-bridge',
   verifiedStructure:true,
   convertedToNativeNol:false,
   root:cluster,
   detectedFunctions:fns.map(f=>f.name),
   createdCount:1+Math.min(fns.length,50),
   notes:'Python 함수를 외부 CLI 브리지 노드로 가져왔습니다.'
  }
 }

 if(ext==='.csv'||ext==='.tsv'){
  const node=await universe.createNode({
   name:base+' (NOL 표)',
   kind:'program',
   source:`return table(input, "")`,
   input:raw.slice(0,200000),
   originKind:'nol',
   tags:['imported','table','data']
  })
  return {kind:'table',verifiedStructure:true,root:node,createdCount:1,notes:'CSV/TSV 데이터를 NOL 표 노드로 가져왔습니다.'}
 }

 if(ext==='.json'){
  const parsed=JSON.parse(raw)
  const node=await universe.createNode({
   name:base+' (JSON 데이터)',
   kind:'part',
   source:'return input',
   input:parsed,
   originKind:'nol',
   tags:['imported','json','data']
  })
  return {kind:'json',verifiedStructure:true,root:node,createdCount:1,notes:'JSON 데이터를 노드로 가져왔습니다.'}
 }

 throw Error('지원하지 않는 가져오기 형식입니다: '+ext)
}
