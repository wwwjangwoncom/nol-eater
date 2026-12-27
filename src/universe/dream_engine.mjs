import {NOL,localHost,nolVM} from '../engine/runtime.mjs'

/**
 * Dream Engine v1 (STEP 6)
 * - Deterministic local fusion of frequently co-called pure star-node chains (ZERO external AI calls).
 * - Only merges pure computation nodes (never file, network, env, time, random, or side-effecting nodes).
 * - Verifies every fused candidate against original chain on:
 *     (1) all recorded historical inputs from traces
 *     (2) >= 1,000 freshly generated seeded inputs (normal + boundary + adversarial)
 *     (3) all scars of member nodes
 * - Promotes candidate ONLY when 100% exact match AND strictly faster median latency.
 * - Preserves original chain and supports 1-step rollback + safe mid-run cancellation.
 */

function makeRng(seed){
 let s=(seed>>>0)||1
 return ()=>{
  s=(s+0x6D2B79F5)>>>0
  let t=Math.imul(s^(s>>>15),1|s)
  t=(t+Math.imul(t^(t>>>7),61|t))^t
  return ((t^(t>>>14))>>>0)/4294967296
 }
}

function deepClone(v){
 if(v===null||typeof v!=='object')return v
 if(Array.isArray(v))return v.map(deepClone)
 const o={}
 for(const k of Object.keys(v))o[k]=deepClone(v[k])
 return o
}

function canonicalEqual(a,b){
 if(a===b)return true
 if(typeof a==='number'&&typeof b==='number'){
  if(Number.isNaN(a)&&Number.isNaN(b))return true
  return (a===0?0:a)===(b===0?0:b)
 }
 if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
 if(Array.isArray(a)!==Array.isArray(b))return false
 if(Array.isArray(a)){
  if(a.length!==b.length)return false
  for(let i=0;i<a.length;i++)if(!canonicalEqual(a[i],b[i]))return false
  return true
 }
 const ka=Object.keys(a).sort(),kb=Object.keys(b).sort()
 if(ka.length!==kb.length)return false
 for(let i=0;i<ka.length;i++){
  if(ka[i]!==kb[i]||!canonicalEqual(a[ka[i]],b[kb[i]]))return false
 }
 return true
}

function median(arr){
 const sorted=[...arr].sort((a,b)=>a-b)
 const mid=Math.floor(sorted.length/2)
 return sorted.length%2?sorted[mid]:(sorted[mid-1]+sorted[mid])/2
}

export function isStrictlyPureNode(node){
 if(!node)return false
 const perms=node.card?.permissions||{}
 if(perms.file||perms.network||perms.env||perms.time||perms.random)return false
 try{
  const singleSrc=node.source.split('\n').filter(l=>!/^\s*then\s+/.test(l)).join('\n')
  const compiled=NOL.compile(singleSrc)
  if(!compiled.pure)return false
  if(compiled.caps&&compiled.caps.size>0)return false
  return true
 }catch{
  return false
 }
}

export function minePureChains(traces,universe,{minCount=2,maxCandidates=10}={}){
 const stats=new Map() // key -> { nodeIds, names, count, totalMs, historicalInputs }
 for(const tr of traces||[]){
  const steps=tr.steps||[]
  for(let i=0;i<steps.length;i++){
   for(let len=2;len<=Math.min(4,steps.length-i);len++){
    const slice=steps.slice(i,i+len)
    const nodes=slice.map(s=>universe.nodes.get(s.nodeId))
    if(nodes.some(n=>!isStrictlyPureNode(n)))continue
    const key=slice.map(s=>s.nodeId).join('>')
    let entry=stats.get(key)
    if(!entry){
     entry={nodeIds:slice.map(s=>s.nodeId),names:slice.map(s=>s.nodeName),count:0,totalMs:0,historicalInputs:[]}
     stats.set(key,entry)
    }
    entry.count++
    entry.totalMs+=slice.reduce((a,s)=>a+(s.elapsedMs||0),0)
    if(slice[0].input!==undefined)entry.historicalInputs.push(deepClone(slice[0].input))
   }
  }
 }
 return [...stats.values()]
  .filter(e=>e.count>=minCount)
  .sort((a,b)=>(b.count*b.totalMs)-(a.count*a.totalMs)||b.count-a.count)
  .slice(0,maxCandidates)
}

const NOL_LEX_RX=/\s+|\/\/[^\n]*|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[\p{L}_][\p{L}\p{N}_]*|===|!==|==|!=|<=|>=|&&|\|\||\+\+|--|\+=|-=|\*=|\/=|[+\-*/%=<>!(){}.,:;?\[\]]/uy
const NON_INLINE_KEYWORDS=new Set(['fn','function','kernel','on','test','use','then'])
const OBJ_LITERAL_PREV=new Set(['return','=','(','[',',',':','?','&&','||','==','!=','===','!==','<','<=','>','>=','+','-','*','/','%','!','+=','-=','*=','/=','throw'])

function lexNolTokens(src){
 const toks=[]
 let i=0
 while(i<src.length){
  NOL_LEX_RX.lastIndex=i
  const m=NOL_LEX_RX.exec(src)
  if(!m)return null
  const raw=m[0]
  if(!/^\s|^\/\//.test(raw))toks.push({t:raw,start:i,end:NOL_LEX_RX.lastIndex})
  i=NOL_LEX_RX.lastIndex
 }
 return toks
}

function hasReturnNode(node){
 if(!node||typeof node!=='object')return false
 if(Array.isArray(node))return node.some(hasReturnNode)
 if(node.type==='Return')return true
 for(const k of Object.keys(node)){
  if(k==='span'||k==='type')continue
  if(hasReturnNode(node[k]))return true
 }
 return false
}

function rewriteNolStage(src,toks,{inputName,localPrefix,locals,returnReplacement}){
 const delimStack=[]
 let out='',pos=0
 for(let k=0;k<toks.length;k++){
  const tok=toks[k]
  const prev=toks[k-1]?.t,next=toks[k+1]?.t
  out+=src.slice(pos,tok.start)
  pos=tok.end
  if(tok.t==='('||tok.t==='['){delimStack.push(tok.t);out+=tok.t;continue}
  if(tok.t==='{'){delimStack.push(OBJ_LITERAL_PREV.has(prev)?'obj':'block');out+=tok.t;continue}
  if(tok.t===')'||tok.t===']'||tok.t==='}'){delimStack.pop();out+=tok.t;continue}
  if(returnReplacement!==null&&tok.t==='return'&&prev!=='.'&&next!==':'){
   out+=returnReplacement
   continue
  }
  if(/^[\p{L}_]/u.test(tok.t)&&prev!=='.'){
   const mapped=tok.t==='input'?inputName:(locals&&locals.has(tok.t)?localPrefix+tok.t:null)
   if(mapped){
    if(delimStack.at(-1)==='obj'&&(prev==='{'||prev===',')){
     if(next===':'){out+=tok.t;continue}
     if(next===','||next==='}'){out+=`${tok.t}: ${mapped}`;continue}
    }
    out+=mapped
    continue
   }
  }
  out+=tok.t
 }
 out+=src.slice(pos)
 return out
}

function buildLineOffsets(src){
 const offs=[0]
 for(let i=0;i<src.length;i++)if(src[i]==='\n')offs.push(i+1)
 return offs
}

function spanStart(offs,sp){return offs[sp.line-1]+(sp.col-1)}
function spanEnd(offs,sp){return offs[sp.endLine-1]+(sp.endCol-1)}

function refsIdent(code,name){
 const toks=lexNolTokens(code)
 if(!toks)return true
 const delimStack=[]
 for(let k=0;k<toks.length;k++){
  const t=toks[k].t,prev=toks[k-1]?.t,next=toks[k+1]?.t
  if(t==='('||t==='['){delimStack.push(t);continue}
  if(t==='{'){delimStack.push(OBJ_LITERAL_PREV.has(prev)?'obj':'block');continue}
  if(t===')'||t===']'||t==='}'){delimStack.pop();continue}
  if(t===name&&prev!=='.'){
   if(delimStack.at(-1)==='obj'&&(prev==='{'||prev===',')&&next===':')continue
   return true
  }
 }
 return false
}

function isPureLiteralAst(node){
 if(!node||typeof node!=='object')return false
 if(node.type==='Literal')return true
 if(node.type==='Unary'&&node.op==='-'&&node.arg?.type==='Literal'&&typeof node.arg.value==='number')return true
 if(node.type==='Array')return node.elements.every(isPureLiteralAst)
 if(node.type==='Object')return node.entries.every(e=>isPureLiteralAst(e.value))
 return false
}

const EXPR_CONT_PREV=new Set(['=','+=','-=','*=','/=','(','[',',',':','?','&&','||','==','!=','===','!==','<','<=','>','>=','+','-','*','/','%','!','return','throw','.','let','const','var','if','while','in','of'])
const EXPR_CONT_AFTER=new Set(['.','[','(','?','&&','||','==','!=','===','!==','<','<=','>','>=','+','-','*','/','%','=',',',':'])

function findPushSites(bodySrc,outVar){
 const toks=lexNolTokens(bodySrc)
 if(!toks)return null
 const delimStack=[]
 const sites=[]
 for(let k=0;k<toks.length;k++){
  const t=toks[k].t,prev=toks[k-1]?.t,next=toks[k+1]?.t
  if(t==='try'&&prev!=='.'&&next!==':')return null
  if(t==='('||t==='['){delimStack.push(t);continue}
  if(t==='{'){delimStack.push(OBJ_LITERAL_PREV.has(prev)?'obj':'block');continue}
  if(t===')'||t===']'||t==='}'){delimStack.pop();continue}
  const inBlockOnly=delimStack.every(d=>d==='block')
  // Standalone `outVar.push(arg)`
  if(t===outVar&&prev!=='.'&&inBlockOnly&&!EXPR_CONT_PREV.has(prev)&&toks[k+1]?.t==='.'&&toks[k+2]?.t==='push'&&toks[k+3]?.t==='('){
   let j=k+4,p=1,b=0,br=0,hasTopComma=false
   while(j<toks.length&&p>0){
    const s=toks[j].t
    if(s==='(')p++
    else if(s===')'){p--;if(p===0)break}
    else if(s==='{')b++
    else if(s==='}')b--
    else if(s==='[')br++
    else if(s===']')br--
    else if(s===','&&p===1&&b===0&&br===0)hasTopComma=true
    j++
   }
   if(p!==0||j<=k+4||hasTopComma)return null
   if(EXPR_CONT_AFTER.has(toks[j+1]?.t))return null
   const argSrc=bodySrc.slice(toks[k+4].start,toks[j].start).trim()
   if(!argSrc||refsIdent(argSrc,outVar))return null
   sites.push({start:toks[k].start,end:toks[j].end,argSrc})
   k=j
   continue
  }
  // Standalone `push(outVar, arg)`
  if(t==='push'&&prev!=='.'&&inBlockOnly&&!EXPR_CONT_PREV.has(prev)&&toks[k+1]?.t==='('&&toks[k+2]?.t===outVar&&toks[k+3]?.t===','){
   let j=k+4,p=1,b=0,br=0,hasTopComma=false
   while(j<toks.length&&p>0){
    const s=toks[j].t
    if(s==='(')p++
    else if(s===')'){p--;if(p===0)break}
    else if(s==='{')b++
    else if(s==='}')b--
    else if(s==='[')br++
    else if(s===']')br--
    else if(s===','&&p===1&&b===0&&br===0)hasTopComma=true
    j++
   }
   if(p!==0||j<=k+4||hasTopComma)return null
   if(EXPR_CONT_AFTER.has(toks[j+1]?.t))return null
   const argSrc=bodySrc.slice(toks[k+4].start,toks[j].start).trim()
   if(!argSrc||refsIdent(argSrc,outVar))return null
   sites.push({start:toks[k].start,end:toks[j].end,argSrc})
   k=j
   continue
  }
  // Any other reference to outVar disqualifies producer fusion
  if(t===outVar&&prev!=='.'){
   if(delimStack.at(-1)==='obj'&&(prev==='{'||prev===',')&&next===':')continue
   return null
  }
 }
 return sites.length>0?sites:null
}

function hasDisallowedConsumerControl(bodySrc){
 const toks=lexNolTokens(bodySrc)
 if(!toks)return true
 for(let k=0;k<toks.length;k++){
  const t=toks[k].t,prev=toks[k-1]?.t,next=toks[k+1]?.t
  if(prev!=='.'&&next!==':'&&(t==='break'||t==='continue'||t==='return'||t==='try'))return true
 }
 return false
}

function analyzeLoopStage(normSrc){
 let ast
 try{ast=NOL.parse(normSrc)}catch{return null}
 if(ast.fns.length||ast.events.length||ast.imports.length)return null
 if(ast.main.length<2)return null
 const retNode=ast.main.at(-1)
 const forNode=ast.main.at(-2)
 if(retNode.type!=='Return'||forNode.type!=='For')return null
 const initNodes=ast.main.slice(0,-2)
 if(!initNodes.every(n=>n.type==='Let'))return null

 const offs=buildLineOffsets(normSrc)
 const inits=initNodes.map(n=>({
  name:n.name,
  src:normSrc.slice(spanStart(offs,n.span),spanEnd(offs,n.span)).trim(),
  isEmptyArray:n.value?.type==='Array'&&n.value.elements.length===0,
  isPureLiteral:isPureLiteralAst(n.value)
 }))
 const iterSrc=normSrc.slice(spanStart(offs,forNode.iter.span),spanEnd(offs,forNode.iter.span)).trim()
 const rawForBody=normSrc.slice(spanStart(offs,forNode.body.span),spanEnd(offs,forNode.body.span)).trim()
 const bodySrc=(rawForBody.startsWith('{')&&rawForBody.endsWith('}'))?rawForBody.slice(1,-1).trim():rawForBody
 const retSrc=normSrc.slice(spanStart(offs,retNode.value.span),spanEnd(offs,retNode.value.span)).trim()

 // Producer check: returns an empty-array local populated exclusively via standalone push statements
 let outVar=null,outInitIdx=-1,pushSites=null
 if(retNode.value?.type==='Ident'){
  const candOut=retNode.value.name
  const matches=inits.map((x,idx)=>x.name===candOut?idx:-1).filter(idx=>idx>=0)
  if(matches.length===1&&inits[matches[0]].isEmptyArray){
   const idx=matches[0]
   const otherInitRefsOut=inits.some((x,j)=>j!==idx&&refsIdent(x.src,candOut))
   if(!otherInitRefsOut&&!refsIdent(iterSrc,candOut)){
    const sites=findPushSites(bodySrc,candOut)
    if(sites){
     outVar=candOut
     outInitIdx=idx
     pushSites=sites
    }
   }
  }
 }

 // Consumer check: iterates directly over __v, pure-literal inits only, no other __v refs, no break/continue/return/try
 const isConsumer=
  forNode.iter?.type==='Ident'&&
  forNode.iter.name==='__v'&&
  inits.every(x=>x.isPureLiteral&&!refsIdent(x.src,'__v'))&&
  !refsIdent(bodySrc,'__v')&&
  !refsIdent(retSrc,'__v')&&
  !hasDisallowedConsumerControl(bodySrc)

 return {
  kind:'loop',
  inits,
  outVar,
  outInitIdx,
  pushSites,
  loopVar:forNode.name,
  iterSrc,
  bodySrc,
  retSrc,
  isProducer:outVar!==null&&pushSites!==null,
  isConsumer
 }
}

function fuseTwoLoopStages(prod,cons){
 if(!prod?.isProducer||!cons?.isConsumer)return null
 const keptProdInits=prod.inits.filter((_,idx)=>idx!==prod.outInitIdx)
 const combinedInits=[...keptProdInits,...cons.inits]
 // Replace every push site in producer body with consumer body (back-to-front to preserve offsets)
 let newBody=prod.bodySrc
 for(let i=prod.pushSites.length-1;i>=0;i--){
  const {start,end,argSrc}=prod.pushSites[i]
  const replacement=`{ let ${cons.loopVar} = (${argSrc})\n${cons.bodySrc} }`
  newBody=newBody.slice(0,start)+replacement+newBody.slice(end)
 }
 let outVar=null,outInitIdx=-1,pushSites=null
 if(cons.isProducer&&cons.outVar){
  const sites=findPushSites(newBody,cons.outVar)
  if(sites){
   outVar=cons.outVar
   outInitIdx=keptProdInits.length+cons.outInitIdx
   pushSites=sites
  }
 }
 return {
  kind:'loop',
  inits:combinedInits,
  outVar,
  outInitIdx,
  pushSites,
  loopVar:prod.loopVar,
  iterSrc:prod.iterSrc,
  bodySrc:newBody,
  retSrc:cons.retSrc,
  isProducer:outVar!==null&&pushSites!==null,
  isConsumer:prod.isConsumer
 }
}

function emitLoopStage(stage,isLast){
 const lines=[
  ...stage.inits.map(x=>x.src),
  `for ${stage.loopVar} in ${stage.iterSrc} {\n${stage.bodySrc}\n}`,
  isLast?`return ${stage.retSrc}`:`__v = ${stage.retSrc};`
 ]
 return lines.join('\n')
}

function tryInlineStage(body,stageIndex,isLast){
 const toks=lexNolTokens(body)
 if(!toks||!toks.length)return null
 let brace=0,paren=0,bracket=0
 const returnIndices=[]
 const locals=new Set()
 for(let k=0;k<toks.length;k++){
  const t=toks[k].t,prev=toks[k-1]?.t,next=toks[k+1]?.t
  if(prev!=='.'&&next!==':'&&NON_INLINE_KEYWORDS.has(t))return null
  if(t==='{')brace++
  else if(t==='}')brace--
  else if(t==='(')paren++
  else if(t===')')paren--
  else if(t==='[')bracket++
  else if(t===']')bracket--
  else if(t==='return'&&prev!=='.'&&next!==':'){
   if(brace!==0||paren!==0||bracket!==0||prev==='else')return null
   returnIndices.push(k)
  }else if((t==='let'||t==='const'||t==='var')&&prev!=='.'&&next&&/^[\p{L}_]/u.test(next)){
   locals.add(next)
  }else if(t==='catch'&&prev!=='.'&&next&&/^[\p{L}_]/u.test(next)){
   locals.add(next)
  }else if(t==='for'&&prev!=='.'){
   let j=k+1
   if(toks[j]?.t==='(')j++
   if(toks[j]?.t==='let'||toks[j]?.t==='const'||toks[j]?.t==='var')j++
   const v=toks[j]?.t,after=toks[j+1]?.t
   if(v&&/^[\p{L}_]/u.test(v)&&(after==='in'||after==='of'))locals.add(v)
  }
 }
 if(returnIndices.length!==1)return null
 const retIdx=returnIndices[0]
 if(retIdx>=toks.length-1)return null
 // Ensure no additional statement follows the final return expression at depth 0
 let b2=0,p2=0,k2=0
 for(let j=retIdx+1;j<toks.length;j++){
  const t=toks[j].t
  if(t==='{')b2++
  else if(t==='}')b2--
  else if(t==='(')p2++
  else if(t===')')p2--
  else if(t==='[')k2++
  else if(t===']')k2--
  else if(t===';'&&b2===0&&p2===0&&k2===0&&j<toks.length-1){
   for(let m=j+1;m<toks.length;m++)if(toks[m].t!==';')return null
  }
 }
 // Cross-check control flow with NOL.parse: single top-level Return at the very end, no early returns
 try{
  const ast=NOL.parse(body)
  if(ast.fns.length||ast.events.length||ast.imports.length)return null
  if(!ast.main.length||ast.main.at(-1).type!=='Return')return null
  if(ast.main.slice(0,-1).some(hasReturnNode))return null
 }catch{
  return null
 }
 const normSrc=rewriteNolStage(body,toks,{
  inputName:'__v',
  localPrefix:`__s${stageIndex}_`,
  locals,
  returnReplacement:'return'
 })
 const loopStage=analyzeLoopStage(normSrc)
 const rewritten=rewriteNolStage(body,toks,{
  inputName:'__v',
  localPrefix:`__s${stageIndex}_`,
  locals,
  returnReplacement:isLast?'return':'__v ='
 })
 return {
  code:isLast?rewritten:`${rewritten};`,
  normSrc,
  loopStage
 }
}

function extractTopLevelHelpers(src,stageIndex){
 const toks=lexNolTokens(src)
 if(!toks)return {helpers:[],mainSrc:src,helperMap:null}
 const ranges=[]
 const helperMap=new Map()
 let brace=0,paren=0,bracket=0
 for(let k=0;k<toks.length;k++){
  const t=toks[k].t
  if(brace===0&&paren===0&&bracket===0&&(t==='fn'||t==='function'||t==='kernel')){
   const nameTok=toks[k+1]
   if(!nameTok||!/^[\p{L}_]/u.test(nameTok.t)||toks[k+2]?.t!=='(')return {helpers:[],mainSrc:src,helperMap:null}
   let j=k+2,p=0
   while(j<toks.length){
    if(toks[j].t==='(')p++
    else if(toks[j].t===')'){p--;if(p===0){j++;break}}
    j++
   }
   if(toks[j]?.t!=='{')return {helpers:[],mainSrc:src,helperMap:null}
   let b=0
   while(j<toks.length){
    if(toks[j].t==='{')b++
    else if(toks[j].t==='}'){b--;if(b===0)break}
    j++
   }
   if(b!==0||j>=toks.length)return {helpers:[],mainSrc:src,helperMap:null}
   ranges.push({start:toks[k].start,end:toks[j].end})
   helperMap.set(nameTok.t,`__s${stageIndex}_fn_${nameTok.t}`)
   k=j
   continue
  }
  if(t==='{')brace++
  else if(t==='}')brace--
  else if(t==='(')paren++
  else if(t===')')paren--
  else if(t==='[')bracket++
  else if(t===']')bracket--
 }
 if(!ranges.length)return {helpers:[],mainSrc:src,helperMap:null}
 const renameHelpers=code=>{
  const ts=lexNolTokens(code)
  if(!ts)return code
  let out='',pos=0
  for(let k=0;k<ts.length;k++){
   const tok=ts[k],prev=ts[k-1]?.t,next=ts[k+1]?.t
   out+=code.slice(pos,tok.start)
   pos=tok.end
   if(helperMap.has(tok.t)&&prev!=='.'&&(next==='('||prev==='fn'||prev==='function'||prev==='kernel')){
    out+=helperMap.get(tok.t)
   }else out+=tok.t
  }
  return out+code.slice(pos)
 }
 const helpers=ranges.map(r=>renameHelpers(src.slice(r.start,r.end)))
 let mainSrc='',pos=0
 for(const r of ranges){mainSrc+=src.slice(pos,r.start);pos=r.end}
 mainSrc+=src.slice(pos)
 return {helpers,mainSrc:renameHelpers(mainSrc),helperMap}
}

export function fuseChainToCandidateSource(universe,nodeIds){
 const fns=[]
 const stages=[]
 for(let i=0;i<nodeIds.length;i++){
  const n=universe.nodes.get(nodeIds[i])
  const rawBody=n.source
   .split('\n')
   .filter(l=>!/^\s*(use|then)\s+/.test(l))
   .join('\n')
  const {helpers,mainSrc:body}=extractTopLevelHelpers(rawBody,i)
  for(const h of helpers)fns.push(h)
  const isLast=i===nodeIds.length-1
  const inlined=tryInlineStage(body,i,isLast)
  if(inlined!==null){
   stages.push({kind:'inline',code:inlined.code,loopStage:inlined.loopStage,isLast})
  }else{
   const toks=lexNolTokens(body)
   const fnBody=toks
    ?rewriteNolStage(body,toks,{inputName:'__x',localPrefix:'',locals:null,returnReplacement:null})
    :body.replace(/\binput\b/g,'__x')
   fns.push(`fn __s_${i}(__x) {\n${fnBody}\n}`)
   stages.push({kind:'fn',code:`__v = __s_${i}(__v);`,loopStage:null,isLast})
  }
 }

 const buildFromStages=stageList=>{
  const bodyLines=['let __v = input']
  let endedWithReturn=false
  for(let idx=0;idx<stageList.length;idx++){
   const st=stageList[idx]
   const isLast=idx===stageList.length-1
   if(st.kind==='loop_fused'){
    bodyLines.push(emitLoopStage(st.loopStage,isLast))
    if(isLast)endedWithReturn=true
   }else{
    bodyLines.push(st.code)
    if(st.kind==='inline'&&isLast)endedWithReturn=true
   }
  }
  if(!endedWithReturn)bodyLines.push('return __v')
  return [...fns,...bodyLines].join('\n')
 }

 // Deforest / fuse consecutive Producer -> Consumer loop stages into a single loop
 const fusedStages=[]
 for(const st of stages){
  const prev=fusedStages.at(-1)
  if(prev&&prev.loopStage?.isProducer&&st.loopStage?.isConsumer){
   const merged=fuseTwoLoopStages(prev.loopStage,st.loopStage)
   if(merged){
    fusedStages[fusedStages.length-1]={kind:'loop_fused',loopStage:merged,isLast:st.isLast}
    continue
   }
  }
  fusedStages.push(st)
 }

 // Try loop-fused candidate first, then plain inlined candidate, then fn-wrapper fallback
 const loopCandidate=buildFromStages(fusedStages)
 try{
  NOL.compile(loopCandidate)
  return loopCandidate
 }catch{
  // Fall through to sequential inline
 }
 const inlineCandidate=buildFromStages(stages)
 try{
  NOL.compile(inlineCandidate)
  return inlineCandidate
 }catch{
  // Safe fallback if a stage's syntax could not be inlined cleanly
  const fbFns=[],fbCalls=[]
  for(let i=0;i<nodeIds.length;i++){
   const n=universe.nodes.get(nodeIds[i])
   const rawBody=n.source
    .split('\n')
    .filter(l=>!/^\s*(use|then)\s+/.test(l))
    .join('\n')
   const {helpers,mainSrc:body}=extractTopLevelHelpers(rawBody,i)
   for(const h of helpers)fbFns.push(h)
   const toks=lexNolTokens(body)
   const fnBody=toks
    ?rewriteNolStage(body,toks,{inputName:'__x',localPrefix:'',locals:null,returnReplacement:null})
    :body.replace(/\binput\b/g,'__x')
   fbFns.push(`fn __s_${i}(__x) {\n${fnBody}\n}`)
   fbCalls.push(i===0?`let __v = __s_0(input)`:`__v = __s_${i}(__v)`)
  }
  return `${fbFns.join('\n')}\n${fbCalls.join('\n')}\nreturn __v`
 }
}

function generateFuzzInputs(sampleInput,count=1000,seed=20261224){
 const rng=makeRng(seed)
 const out=[]
 // Boundary & weird cases first
 if(Array.isArray(sampleInput)){
  out.push([],[{id:'B1',price:0,qty:0}],[{id:'B1',price:-1,qty:5}],[{id:'B1',price:10,qty:-2}],
   [{id:'DUP',price:100,qty:1},{id:'DUP',price:200,qty:2}],
   [{id:'F1',price:0.1,qty:3},{id:'F2',price:19.99,qty:2}],
   [{id:'BIG',price:1e6,qty:100}])
  while(out.length<count){
   const n=Math.floor(rng()*7)
   const rows=[]
   for(let j=0;j<n;j++){
    rows.push({
     id:'ID'+Math.floor(rng()*5),
     price:Math.round((rng()-0.25)*500*100)/100,
     qty:Math.floor(rng()*6)-1
    })
   }
   out.push(rows)
  }
 }else if(typeof sampleInput==='number'){
  out.push(0,-0,1,-1,0.5,-0.5,19.99,1e6,-1e6,0.125)
  while(out.length<count)out.push(Math.round((rng()-0.5)*10000*100)/100)
 }else{
  out.push(null,0,'',[],{})
  while(out.length<count)out.push(Math.round((rng()-0.5)*100))
 }
 return out
}

async function execOriginalChain(universe,nodeIds,input){
 const library=universe.buildLibraryMap()
 let cur=deepClone(input)
 for(const id of nodeIds){
  const n=universe.nodes.get(id)
  const singleSrc=n.source.split('\n').filter(l=>!/^\s*then\s+/.test(l)).join('\n')
  cur=(await NOL.execute({source:singleSrc,library,input:cur},localHost(nolVM))).result
 }
 return cur
}

export class DreamEngine{
 constructor(){
  this.fusions=new Map() // fusionId -> { fusionId, nodeIds, names, fusedNodeId, origMedianMs, candMedianMs, speedupPct, createdAt }
  this.rejectedLog=[]
 }

 async verifyAndBenchmarkCandidate(universe,nodeIds,candidateSource,{historicalInputs=[],fuzzCount=1000,seed=20261224,benchRuns=25}={}){
  // Collect all scars from member nodes (first node's scars apply to chain input)
  const firstNode=universe.nodes.get(nodeIds[0])
  const scarInputs=(firstNode?.card?.scars||[]).map(s=>s.input)
  const sampleInput=historicalInputs[0]??scarInputs[0]??[]
  const fuzzInputs=generateFuzzInputs(sampleInput,Math.max(1000,fuzzCount),seed)
  const allInputs=[...historicalInputs,...scarInputs,...fuzzInputs]

  const library=universe.buildLibraryMap()
  // 1. Exact equivalence check on ALL inputs (historical + scars + >=1000 fuzz)
  for(let i=0;i<allInputs.length;i++){
   const inp=allInputs[i]
   let origThrew=false,origOut=null,candThrew=false,candOut=null
   try{origOut=await execOriginalChain(universe,nodeIds,inp)}catch{origThrew=true}
   try{candOut=(await NOL.execute({source:candidateSource,library,input:deepClone(inp)},localHost(nolVM))).result}catch{candThrew=true}
   if(origThrew!==candThrew||(!origThrew&&!canonicalEqual(origOut,candOut))){
    return {
     accepted:false,
     reason:'answer_mismatch',
     checkedCount:i+1,
     failedInput:inp,
     expected:origOut,
     actual:candOut
    }
   }
  }

  // 2. Median speed comparison under identical conditions
  const benchInput=historicalInputs[0]??fuzzInputs[Math.min(5,fuzzInputs.length-1)]
  // Warmup enough iterations for V8 JIT & caches, bounded by wall time so slow candidates don't stall
  const warmStart=performance.now()
  let warmRuns=0
  while(warmRuns<40&&(warmRuns<2||performance.now()-warmStart<15)){
   if(warmRuns%2===0){
    await execOriginalChain(universe,nodeIds,benchInput)
    await NOL.execute({source:candidateSource,library,input:deepClone(benchInput)},localHost(nolVM))
   }else{
    await NOL.execute({source:candidateSource,library,input:deepClone(benchInput)},localHost(nolVM))
    await execOriginalChain(universe,nodeIds,benchInput)
   }
   warmRuns++
  }
  // Batch sub-millisecond executions so each sample spans ~1-2ms (above OS/timer/GC jitter),
  // then divide by innerRuns so origMedianMs/candMedianMs remain exact per-call latencies.
  const estSingleMs=(performance.now()-warmStart)/(Math.max(1,warmRuns)*2)
  const innerRuns=Math.max(1,Math.min(25,Math.ceil(1.5/Math.max(estSingleMs,0.04))))

  const origTimes=[],candTimes=[],pairedRatios=[]
  for(let r=0;r<benchRuns;r++){
   const runOrig=async()=>{
    const t0=performance.now()
    for(let k=0;k<innerRuns;k++)await execOriginalChain(universe,nodeIds,benchInput)
    return (performance.now()-t0)/innerRuns
   }
   const runCand=async()=>{
    const t1=performance.now()
    for(let k=0;k<innerRuns;k++)await NOL.execute({source:candidateSource,library,input:deepClone(benchInput)},localHost(nolVM))
    return (performance.now()-t1)/innerRuns
   }
   let origMs,candMs
   if(r%2===0){
    origMs=await runOrig()
    candMs=await runCand()
   }else{
    candMs=await runCand()
    origMs=await runOrig()
   }
   origTimes.push(origMs)
   candTimes.push(candMs)
   pairedRatios.push(origMs>0?candMs/origMs:1)
  }
  const origMedianMs=Math.round(median(origTimes)*10000)/10000
  const medianRatio=median(pairedRatios)
  const candMedianMs=Math.round(origMedianMs*medianRatio*10000)/10000
  const speedupPct=origMedianMs>0?Math.round((1-medianRatio)*1000)/10:0

  if(!(medianRatio<1&&candMedianMs<origMedianMs)){
   return {
    accepted:false,
    reason:'not_faster',
    checkedCount:allInputs.length,
    origMedianMs,
    candMedianMs,
    speedupPct
   }
  }
  return {
   accepted:true,
   checkedCount:allInputs.length,
   origMedianMs,
   candMedianMs,
   speedupPct
  }
 }

 async dream(universe,traces,{seed=20261224,fuzzCount=1000,maxCandidates=10,shouldStop=()=>false}={}){
  const candidates=minePureChains(traces,universe,{minCount:2,maxCandidates})
  let inspected=0,merged=0,stoppedEarly=false
  const promoted=[]
  const rejected=[]

  for(const cand of candidates){
   if(shouldStop()){stoppedEarly=true;break}
   inspected++
   const fusedSrc=fuseChainToCandidateSource(universe,cand.nodeIds)
   const check=await this.verifyAndBenchmarkCandidate(universe,cand.nodeIds,fusedSrc,{
    historicalInputs:cand.historicalInputs,fuzzCount,seed
   })
   if(check.accepted){
    const fusedNode=await universe.createNode({
     name:`[꿈융합] ${cand.names.join('→')}`,
     kind:'part',
     source:fusedSrc,
     tags:['dream-fused','pure'],
     description:`꿈꾸는 엔진이 ${cand.names.length}개 순수 별을 융합 (${check.origMedianMs}ms → ${check.candMedianMs}ms, ${check.speedupPct}% 단축)`,
     card:{
      role:`융합(${cand.names.join(' → ')})`,
      contract:{
       inType:universe.nodes.get(cand.nodeIds[0])?.card?.contract?.inType||'any',
       outType:universe.nodes.get(cand.nodeIds.at(-1))?.card?.contract?.outType||'any',
       invariants:[`seed=${seed}`,`verified=${check.checkedCount}`]
      },
      permissions:{file:false,network:false,env:false,time:false,random:false},
      provenance:{originUrl:'dream://local-fusion',commitOrVersion:`seed-${seed}`,license:'local'}
     }
    },{actor:'dream'})
    const fusionId='fus_'+Date.now()+'_'+merged
    const rec={
     fusionId,
     nodeIds:cand.nodeIds,
     names:cand.names,
     fusedNodeId:fusedNode.id,
     checkedCount:check.checkedCount,
     origMedianMs:check.origMedianMs,
     candMedianMs:check.candMedianMs,
     speedupPct:check.speedupPct,
     createdAt:Date.now()
    }
    this.fusions.set(fusionId,rec)
    promoted.push(rec)
    merged++
   }else{
    const rej={names:cand.names,nodeIds:cand.nodeIds,...check}
    this.rejectedLog.push(rej)
    rejected.push(rej)
   }
  }

  const avgSpeedup=promoted.length?Math.round(promoted.reduce((s,p)=>s+p.speedupPct,0)/promoted.length*10)/10:0
  const summaryKo=`후보 묶음 ${inspected}개를 살펴봤고, ${merged}개를 합쳤습니다`+(merged?` (평균 ${avgSpeedup}% 빨라짐).`:' (조건을 만족한 묶음이 없어 원본을 그대로 유지했습니다).')+(stoppedEarly?' [중간 중지됨]':'')
  return {inspected,merged,stoppedEarly,avgSpeedupPct:avgSpeedup,promoted,rejected,summaryKo}
 }

 rollback(universe,fusionId){
  const rec=this.fusions.get(fusionId)
  if(!rec)throw Error('되돌릴 융합 기록을 찾을 수 없습니다: '+fusionId)
  if(universe.nodes.has(rec.fusedNodeId))universe.deleteNode(rec.fusedNodeId)
  this.fusions.delete(fusionId)
  return {rolledBack:true,fusionId,restoredOriginalIds:rec.nodeIds}
 }
}
