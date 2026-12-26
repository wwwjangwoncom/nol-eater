// Infer only exact identity chains with one unnamed input in the same program.
const tags = source => (source||'').split(/\r?\n/).filter(s=>/^\s*\/\/\s*@nol-(in|out)\b/.test(s))
export function contract(node){
 const inputs=new Map()
 let output
 for(const line of tags(node?.source)){
  const m=line.trim().match(/^\/\/\s*@nol-(in|out)\s+([\w.-]+)(?:\s+([\w.-]+))?$/)
  if(!m)throw Error('NOL_UNIT: malformed declaration '+line)
  const [,dir,unit,port='']=m
  if(dir==='out'){
   if(port||output)throw Error('NOL_UNIT: ambiguous output')
   output=unit
  }else{
   if(inputs.has(port))throw Error('NOL_UNIT: duplicate input '+port)
   inputs.set(port,unit)
  }
 }
 return {inputs,output}
}
function producer(node,incoming,nodes){
 const seen=new Set()
 while(node&&!seen.has(node.id)){
  seen.add(node.id)
  const type=contract(node).output
  if(type)return type
  if(!/^\s*return\s+input\s*;?\s*$/.test(node.source))return
  const edges=incoming.get(node.id)
  if(edges?.length!==1||edges[0].port)return
  node=nodes.get(edges[0].from)
 }
}
function index(edges){
 const incoming=new Map()
 for(const e of edges){
  if(!incoming.has(e.to))incoming.set(e.to,[])
  incoming.get(e.to).push(e)
 }
 return incoming
}
function match(actual,expected,port){
 if(expected!==actual)throw Object.assign(Error('NOL_UNIT: '+(actual||'untyped')+' -> '+expected+' ('+(port||'input')+')'),{code:'NOL_UNIT'})
}
export function checkConnection(from,to,port,store,program){
 if(!to.source?.includes('@nol-in'))return
 const expected=contract(to).inputs.get(port||'')
 if(!expected)return
 const direct=contract(from).output
 match(direct||producer(from,index(store._geometryPipeEdges(program)),store.nodes),expected,port)
}
export function checkPlan(nodes,order,edges){
 const annotated=order.filter(id=>nodes.get(id)?.source?.includes('@nol-'))
 if(!annotated.length)return
 const incoming=index(edges)
 for(const id of annotated){
  const requirements=contract(nodes.get(id)).inputs
  for(const [port,unit] of requirements){
   const wires=(incoming.get(id)||[]).filter(e=>(e.port||'')===port)
   if(wires.length!==1)throw Error('NOL_UNIT: missing or ambiguous '+unit+' at '+id)
   match(producer(nodes.get(wires[0].from),incoming,nodes),unit,port)
  }
 }
}
