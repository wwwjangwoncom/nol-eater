// NOL-G: AI-Only Geometric Graph Intermediate Representation ("Algebra -> Geometry")
// Zero human-readability boilerplate. Compiles compact geometric graph notation (@G)
// directly into executable NOL-EATER UniverseStore geometry nodes, gates, ports, and edges.
import {NOL,localHost,nolVM} from './runtime.mjs'
import {normTag,parseWitnesses,sameValue} from '../universe/reuse_engine.mjs'

/**
 * Strip optional markdown code fences if a model still wraps output in ```...```.
 */
export function stripCodeFences(raw){
 const s=String(raw||'').trim()
 const m=/```(?:nol-g|nolg|nol|js|javascript|txt)?\s*\n([\s\S]*?)\n?```/i.exec(s)
 return (m?m[1]:s.replace(/^```(?:nol-g|nolg|nol|js|javascript|txt)?\s*\n?/i,'').replace(/\n?```$/,'')).trim()
}

export function isNolGeometryIR(raw){
 const s=stripCodeFences(raw)
 return /^@G(?:\s|$)/m.test(s)
}

/**
 * Split a string by delimiter `sep` ONLY at top-level (outside quotes, (), [], {}).
 */
function splitTopLevel(str,sep){
 const out=[]
 let cur='',quote=null,esc=false,depth=0
 for(let i=0;i<str.length;i++){
  const ch=str[i]
  if(quote){
   cur+=ch
   if(esc){esc=false;continue}
   if(ch==='\\'){esc=true;continue}
   if(ch===quote)quote=null
   continue
  }
  if(ch==='"'||ch==="'"){quote=ch;cur+=ch;continue}
  if(ch==='('||ch==='['||ch==='{'){depth++;cur+=ch;continue}
  if(ch===')'||ch===']'||ch==='}'){if(depth>0)depth--;cur+=ch;continue}
  if(ch===sep&&depth===0){out.push(cur);cur='';continue}
  cur+=ch
 }
 out.push(cur)
 return out
}

/**
 * AST-exact check: does the parsed NOL AST contain a free reference to identifier `targetName`?
 */
function hasFreeIdent(ast,targetName='x'){
 let found=false
 const walk=(node,bound)=>{
  if(!node||typeof node!=='object'||found)return
  if(Array.isArray(node)){for(const item of node)walk(item,bound);return}
  if(node.grammarVersion&&Array.isArray(node.main)){
   const topScope=new Set(bound)
   for(const fn of node.fns||[]){
    if(fn.name)topScope.add(fn.name)
   }
   for(const fn of node.fns||[]){
    const fnScope=new Set(topScope)
    for(const p of fn.params||[])fnScope.add(p)
    walk(fn.body,fnScope)
   }
   for(const st of node.main||[]){
    if(st.type==='Let'){
     walk(st.value,topScope)
     topScope.add(st.name)
    }else{
     walk(st,topScope)
    }
   }
   return
  }
  switch(node.type){
   case 'Block':{
    const scope=new Set(bound)
    for(const st of node.body||[]){
     if(st.type==='Let'){
      walk(st.value,scope)
      scope.add(st.name)
     }else{
      walk(st,scope)
     }
    }
    return
   }
   case 'For':{
    walk(node.iter,bound)
    const scope=new Set(bound)
    if(node.name)scope.add(node.name)
    walk(node.body,scope)
    return
   }
   case 'Ident':
    if(node.name===targetName&&!bound.has(targetName))found=true
    return
   case 'Member':
    walk(node.object,bound)
    if(node.computed)walk(node.index,bound)
    return
   case 'Object':
    for(const e of node.entries||[])walk(e.value,bound)
    return
   case 'Assign':
    if(node.name===targetName&&!bound.has(targetName))found=true
    walk(node.value,bound)
    return
   default:
    for(const [k,v] of Object.entries(node)){
     if(k==='type'||k==='span'||k==='name'||k==='property'||k==='callee'||k==='source')continue
     if(v&&typeof v==='object')walk(v,bound)
    }
  }
 }
 walk(ast,new Set())
 return found
}

/**
 * Compile a compact NOL-G node body (expression or block) into valid NOL 0.3 source.
 * Supports:
 * - Implicit `return` for single expressions (e.g. `x * 3`, `{sum: sum(x), n: len(x)}`)
 * - Block syntax `{ let s = 0; for v in x { s = s + v } return s }`
 * - `x` as an ultra-compact alias for `input` (AST-verified free variable only)
 */
export function compileNolGNodeBody(rawBody,{isGate=false,isData=false}={}){
 const body=String(rawBody||'').trim()
 if(!body)throw Error('NOL-G 노드 본문이 비어 있습니다.')

 if(isData){
  let val
  try{val=JSON.parse(body)}catch{throw Error(`NOL-G 데이터 노드($=)는 유효한 JSON이어야 합니다: ${body.slice(0,60)}`)}
  return {source:'return input',dataValue:val}
 }

 // Candidate forms to try parsing cleanly with NOL.parse:
 // 1. Single expression: `return (<body >)` (handles literals, object literals `{a:1}`, ternary-free exprs, calls)
 // 2. Unwrapped `{ ... }` statement block
 // 3. Raw statement list
 const candidates=[]
 if(!/^\s*(?:let|fn|for|while|if|try|return|test)\b/.test(body)){
  candidates.push(`return (${body})`)
 }
 if(body.startsWith('{')&&body.endsWith('}')){
  const inner=body.slice(1,-1).trim()
  if(inner){
   candidates.push(inner)
   if(!/\breturn\b/.test(inner))candidates.push(`return (${inner})`)
  }
 }
 candidates.push(body)

 let chosen=null,chosenAst=null,lastErr=null
 for(const cand of candidates){
  try{
   const ast=NOL.parse(cand)
   chosen=cand
   chosenAst=ast
   break
  }catch(e){
   lastErr=e
  }
 }
 if(!chosen){
  throw Error(`NOL-G 본문 컴파일 실패: ${lastErr?.message||'구문 오류'}`)
 }

 // Ensure there is a return statement (exact AST-span auto-return for single-line `;` or multi-line blocks!)
 const mainStmts=chosenAst.main||[]
 const hasReturn=mainStmts.some(s=>s.type==='Return'||s.type==='If'||s.type==='Try')||/\breturn\b/.test(chosen)
 if(!hasReturn&&mainStmts.length>=1){
  const lastStmt=mainStmts[mainStmts.length-1]
  if((lastStmt.type==='ExprStmt'||lastStmt.type==='Expr')&&lastStmt.span){
   const lines=chosen.split('\n')
   const li=(lastStmt.span.line||1)-1
   const ci=(lastStmt.span.col||1)-1
   if(li>=0&&li<lines.length&&ci>=0&&ci<=lines[li].length){
    lines[li]=lines[li].slice(0,ci)+'return ('+lines[li].slice(ci)+')'
    const patched=lines.join('\n')
    try{
     chosenAst=NOL.parse(patched)
     chosen=patched
    }catch{
     // Fallback without parens if trailing semicolon/token exists
     lines[li]=chosen.split('\n')[li].slice(0,ci)+'return '+chosen.split('\n')[li].slice(ci)
     const patched2=lines.join('\n')
     try{chosenAst=NOL.parse(patched2);chosen=patched2}catch{}
    }
   }
  }
 }

 // Inject `let x = input` ONLY when `x` is a free variable in the AST
 if(hasFreeIdent(chosenAst,'x')){
  chosen=`let x = input\n${chosen}`
 }

 // Final compile verification
 NOL.compile(chosen)
 if(!/\breturn\b/.test(chosen)){
  throw Error(`NOL-G ${isGate?'게이트':'노드'}에 return 문이 필요합니다.`)
 }
 return {source:chosen,dataValue:undefined}
}

function parseHeaderExamples(str){
 const out=[]
 for(const seg of splitTopLevel(String(str||''),';').map(s=>s.trim()).filter(Boolean)){
  const arrow=seg.indexOf('=>')
  if(arrow<0)continue
  try{
   const inVal=JSON.parse(seg.slice(0,arrow).trim())
   const outVal=JSON.parse(seg.slice(arrow+2).trim())
   out.push({in:inVal,out:outVal})
  }catch{}
 }
 return out
}

/**
 * Parse a complete NOL-G program into structured geometric IR:
 * {
 *   header: { cat, key, name, input, examples, markedConsts },
 *   nodes: [ { id, label, kind, gate, isOutput, partRef, rawBody, source, dataValue } ],
 *   edges: [ { from, to, port, optional } ]
 * }
 */
export function parseNolGeometryIR(rawText){
 const text=stripCodeFences(rawText)
 const lines=text.split(/\r?\n/)
 const startIdx=lines.findIndex(l=>/^@G(?:\s|$)/.test(l.trim()))
 if(startIdx<0)throw Error('NOL-G 헤더(@G)를 찾을 수 없습니다.')

 // 1. Parse header: @G cat/key|name|inJSON|ex1=>o1;ex2=>o2|c1,c2
 const headerLine=lines[startIdx].trim().replace(/^@G\s*/,'')
 const hParts=headerLine?splitTopLevel(headerLine,'|').map(s=>s.trim()):[]
 let cat='',key='',name='',input=undefined,examples=[],markedConsts=[]
 if(hParts[0]){
  const ck=hParts[0]
  const slash=ck.indexOf('/')
  if(slash>=0){
   cat=normTag(ck.slice(0,slash),24)
   key=normTag(ck.slice(slash+1),36)
  }else{
   cat=normTag(ck,24)
  }
 }
 if(hParts[1])name=hParts[1].slice(0,32)
 if(hParts[2]){
  try{input=JSON.parse(hParts[2])}catch{}
 }
 if(hParts[3]){
  examples=parseHeaderExamples(hParts[3])
 }
 if(input===undefined&&examples.length>0){
  input=examples[0].in
 }
 if(hParts[4]){
  markedConsts=hParts[4].split(',').map(s=>Number(s.trim())).filter(n=>Number.isFinite(n))
 }

 // 2. Parse vertex definitions and edge lines (with brace-depth tracking so assignments like `u = best` inside `{ ... }` never split a node!)
 const nodeRe=/^([A-Za-z0-9_]+)(?:\[([^\]]+)\])?([?$!]?)=(.*)$/
 const edgeRe=/^e\s*:\s*(.*)$/i
 const nodes=[]
 const edgeLines=[]
 let currentNode=null
 let braceDepth=0

 const updateBraceDepth=str=>{
  let quote=null,esc=false
  for(let k=0;k<str.length;k++){
   const ch=str[k]
   if(quote){
    if(esc){esc=false;continue}
    if(ch==='\\'){esc=true;continue}
    if(ch===quote)quote=null
    continue
   }
   if(ch==='"'||ch==="'"){quote=ch;continue}
   if(ch==='/'&&str[k+1]==='/')break
   if(ch==='{')braceDepth++
   else if(ch==='}'&&braceDepth>0)braceDepth--
  }
 }

 for(let i=startIdx+1;i<lines.length;i++){
  const line=lines[i]
  const trimmed=line.trim()
  if(braceDepth>0&&currentNode){
   currentNode.rawLines.push(line)
   updateBraceDepth(line)
   continue
  }
  if(!trimmed||trimmed.startsWith('//'))continue
  const em=edgeRe.exec(trimmed)
  if(em){
   currentNode=null
   if(em[1].trim())edgeLines.push(em[1].trim())
   continue
  }
  const nm=nodeRe.exec(trimmed)
  if(nm){
   const [,id,label,sigil,rest]=nm
   currentNode={
    id,
    label:(label||'').trim(),
    gate:sigil==='?',
    isData:sigil==='$',
    isOutput:sigil==='!',
    rawLines:[rest],
   }
   nodes.push(currentNode)
   braceDepth=0
   updateBraceDepth(rest)
   continue
  }
  if(currentNode){
   currentNode.rawLines.push(line)
   updateBraceDepth(line)
  }
 }

 if(!nodes.length)throw Error('NOL-G 그래프에 노드가 없습니다.')

 // Validate unique vertex IDs & compile bodies
 const nodeMap=new Map()
 const compiledNodes=[]
 for(let idx=0;idx<nodes.length;idx++){
  const n=nodes[idx]
  if(nodeMap.has(n.id))throw Error(`중복된 NOL-G 노드 ID: ${n.id}`)
  const rawBody=n.rawLines.join('\n').trim()
  const refM=/^@(\d+)$/.exec(rawBody)
  const item={
   id:n.id,
   label:n.label||(nodes.length===1?(name||key||'노드'):`${name||key||'노드'}#${n.id}`),
   gate:n.gate,
   isData:n.isData,
   isOutput:n.isOutput,
   partRef:refM?Number(refM[1]):null,
   rawBody,
   source:null,
   dataValue:undefined,
  }
  if(!item.partRef){
   const c=compileNolGNodeBody(rawBody,{isGate:item.gate,isData:item.isData})
   item.source=c.source
   item.dataValue=c.dataValue
  }
  nodeMap.set(n.id,item)
  compiledNodes.push(item)
 }

 // 3. Parse edges: e:0>1>2,0>3:a?,1>3:b
 const edges=[]
 const seenEdge=new Set()
 if(edgeLines.length){
  for(const el of edgeLines){
   for(const chain of splitTopLevel(el,',').map(s=>s.trim()).filter(Boolean)){
    const hops=chain.split('>').map(s=>s.trim()).filter(Boolean)
    if(hops.length<2)throw Error(`잘못된 NOL-G 간선 표기: ${chain}`)
    for(let h=0;h<hops.length-1;h++){
     const fromRaw=hops[h]
     const toRaw=hops[h+1]
     // Source hop might have carried a `:port?` from the previous link in a chain like `0>1:a>2`
     const fromId=fromRaw.split(':')[0].trim()
     const colonIdx=toRaw.indexOf(':')
     const toId=(colonIdx>=0?toRaw.slice(0,colonIdx):toRaw).trim()
     let port=null,optional=false
     if(colonIdx>=0){
      let pSpec=toRaw.slice(colonIdx+1).trim()
      if(pSpec.endsWith('?')){optional=true;pSpec=pSpec.slice(0,-1).trim()}
      port=pSpec||null
     }
     if(!nodeMap.has(fromId))throw Error(`알 수 없는 NOL-G 출발 노드: ${fromId}`)
     if(!nodeMap.has(toId))throw Error(`알 수 없는 NOL-G 도착 노드: ${toId}`)
     if(fromId===toId)throw Error(`자기 순환 간선은 허용되지 않습니다: ${fromId}>${toId}`)
     const eKey=`${fromId}>${toId}:${port||''}`
     if(!seenEdge.has(eKey)){
      seenEdge.add(eKey)
      edges.push({from:fromId,to:toId,port,optional})
     }
    }
   }
  }
 }else if(compiledNodes.length>=2){
  // Default linear chain when edges are omitted for multi-node graphs
  for(let i=0;i<compiledNodes.length-1;i++){
   edges.push({from:compiledNodes[i].id,to:compiledNodes[i+1].id,port:null,optional:false})
  }
 }

 // 4. Topological order + cycle detection + layer assignment for clean 3D layout
 const indeg=new Map(compiledNodes.map(n=>[n.id,0]))
 const adj=new Map(compiledNodes.map(n=>[n.id,[]]))
 for(const e of edges){
  indeg.set(e.to,(indeg.get(e.to)||0)+1)
  adj.get(e.from).push(e.to)
 }
 const queue=[]
 const layer=new Map()
 for(const n of compiledNodes){
  if((indeg.get(n.id)||0)===0){
   queue.push(n.id)
   layer.set(n.id,0)
  }
 }
 const topo=[]
 while(queue.length){
  const u=queue.shift()
  topo.push(u)
  const lu=layer.get(u)||0
  for(const v of adj.get(u)||[]){
   layer.set(v,Math.max(layer.get(v)||0,lu+1))
   indeg.set(v,indeg.get(v)-1)
   if(indeg.get(v)===0)queue.push(v)
  }
 }
 if(topo.length!==compiledNodes.length){
  throw Error('NOL-G 그래프에 순환(Cycle)이 포함되어 있습니다.')
 }

 // Determine entry node: first non-data node with in-degree 0, else first node
 const entryNode=compiledNodes.find(n=>!n.isData&&!edges.some(e=>e.to===n.id))||compiledNodes[0]

 return {
  header:{cat,key,name:name||key||'기하 노드',does:name||key||'',input,examples,markedConsts},
  nodes:compiledNodes,
  edges,
  entryId:entryNode.id,
  topo,
  layer,
 }
}

/**
 * Materialize a parsed NOL-G graph directly into UniverseStore (geometry mode),
 * execute it end-to-end to verify, and rollback atomically on ANY error.
 */
export async function materializeNolGeometry(parsed,universe,{partCards=[],provider='AI',model='',runNode=null}={}){
 const created=[]
 const idMap=new Map() // local IR vertex id -> universe node id
 const undo=()=>{
  for(const c of created.slice().reverse()){
   try{universe.deleteNode(c.id,{actor:'ai',recordUndo:false})}catch{}
  }
 }

 const baseCount=[...universe.nodes.values()].filter(n=>!(n.tags||[]).includes('example')).length
 const baseY=-80+Math.floor(baseCount/3)*180
 const layerRow=new Map()

 try{
  for(const v of parsed.nodes){
   const l=parsed.layer.get(v.id)||0
   const row=layerRow.get(l)||0
   layerRow.set(l,row+1)
   const x=-220+l*180
   const y=baseY+row*120

   let node
   if(v.partRef){
    const card=partCards[v.partRef-1]
    if(!card||!universe.nodes.has(card.node.id)){
     throw Error(`[${v.id}=@${v.partRef}] 가리킨 부품 번호가 목록에 없습니다.`)
    }
    node=await universe.copyOrTransplant(card.node.id,{mode:'independent',name:v.label||card.node.name,actor:'ai'})
   }else{
    const isEntry=v.id===parsed.entryId
    const hasIncoming=parsed.edges.some(e=>e.to===v.id)
    // A `$=` node with incoming edges (e.g. after a gate `1?=x>=60 -> 2$="합격"`) must be a constant-returning part node,
    // NOT a root `data` node (which ignores incoming edges in UniverseStore geometry mode).
    const asDataNode=v.isData&&!hasIncoming
    const kind=asDataNode?'data':(isEntry?'program':'part')
    const nodeSource=(v.isData&&hasIncoming)?`return ${JSON.stringify(v.dataValue)}`:v.source
    const nodeInput=asDataNode?v.dataValue:(isEntry&&parsed.header.input!==undefined?parsed.header.input:null)
    node=await universe.createNode({
     name:v.label.slice(0,32),
     kind,
     source:nodeSource,
     input:nodeInput,
     gate:v.gate===true,
     ...(v.isOutput?{outputOf:['main']}:{}),
     tags:['ai-generated','nol-g',String(provider||'ai').toLowerCase()],
     card:{
      role:v.label,
      provenance:{creatorAi:{provider,model}},
     },
     x,y,z:0,
    },{actor:'ai'})
   }
   idMap.set(v.id,node.id)
   created.push(node)
  }

  for(const e of parsed.edges){
   const fromId=idMap.get(e.from)
   const toId=idMap.get(e.to)
   await universe.connectNodes(fromId,toId,'pipe',{
    refMode:'live',
    port:e.port||null,
    optional:e.optional===true,
    actor:'ai',
   })
  }

  const entryUniverseId=idMap.get(parsed.entryId)
  const execFn=runNode||(async(id,inp)=>{
   if(universe.graphMode==='geometry')return await universe.runGeometry(id,{input:inp,host:localHost(nolVM)})
   const n=universe.nodes.get(id)
   return await NOL.execute({source:n.source,library:universe.buildLibraryMap(),input:inp!==undefined?inp:n.input},localHost(nolVM))
  })

  // Execute entry node (and verify header examples if any)
  let execOut
  const entryNode=universe.nodes.get(entryUniverseId)
  const hasConcreteInput=entryNode.input!==undefined&&entryNode.input!==null
  try{
   execOut=await execFn(entryUniverseId,undefined)
  }catch(execErr){
   if(!hasConcreteInput&&/목록 필요|객체|숫자|문자열|인덱스/.test(execErr.message)){
    execOut={result:null,logs:[],steps:[],skippedNoInput:true}
   }else{
    throw execErr
   }
  }

  // Verify declared examples if present (non-fatal filter for good examples, fail if entry execution failed)
  const goodExamples=[]
  for(const ex of parsed.header.examples||[]){
   try{
    const o=await execFn(entryUniverseId,ex.in)
    if(sameValue(o?.result,ex.out))goodExamples.push(ex)
   }catch{}
  }

  const freshEntry=universe.nodes.get(entryUniverseId)
  const stepsCount=Array.isArray(execOut?.steps)?execOut.steps.length:(execOut?.steps||0)
  freshEntry.lastResult={result:execOut?.result,logs:execOut?.logs||[],steps:stepsCount,backend:'js',elapsedMs:0}

  // Record sub-part identities for future @k reuse
  for(const c of created){
   if(c.id===entryUniverseId)continue
   const cn=universe.nodes.get(c.id)
   if(cn&&universe.reuse)universe.reuse.recordIdentity(universe,cn,{does:cn.card?.role||cn.name})
  }

  return {
   entryNode:freshEntry,
   nodes:created.map(c=>universe.nodes.get(c.id)),
   edgesCount:parsed.edges.length,
   execResult:{result:execOut?.result,logs:execOut?.logs||[],steps:stepsCount,skippedNoInput:!!execOut?.skippedNoInput},
   goodExamples,
  }
 }catch(err){
  undo()
  throw err
 }
}
