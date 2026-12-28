import fs from 'node:fs'
import path from 'node:path'
import {createHash} from 'node:crypto'

const node_id = 'universe.auto_capture.v1'
const sha = data => createHash('sha256').update(data).digest('hex')
const encode = value => JSON.stringify(value) + '\n'
const check = ok => { if (!ok) throw Error('invalid capture') }

function atomic(dest, data) {
  const tmp = dest + '.tmp'
  const fd = fs.openSync(tmp, 'wx')
  try {
    try {
      fs.writeFileSync(fd, data)
      fs.fsyncSync(fd)
    } finally { fs.closeSync(fd) }
    fs.renameSync(tmp, dest)
  } catch (e) { fs.rmSync(tmp, {force:true}); throw e }
}

const order = (a,b) => Buffer.compare(Buffer.from(a),Buffer.from(b))
const unique = a => [...new Set(a)].sort(order)
function row(x,source,digest) {
  const {title,domain='other',source_sha256=digest,sources=[x.source??source],
         parents=x.parent_id===undefined?[]:[x.parent_id]} = x
  check(typeof title==='string' && title.trim())
  const slug=x.slug || title.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,64) || 'task'
  for(const s of [domain,slug]) check(typeof s==='string' && /^[a-z0-9_-]{1,64}$/.test(s))
  check(typeof source_sha256==='string' && /^[a-f0-9]{64}$/.test(source_sha256))
  for(const a of [sources,parents]) check(Array.isArray(a) && a.every(v=>typeof v==='string' && v))
  check(sources.length)
  return {domain,node_id:domain+'.'+slug+'.'+source_sha256.slice(0,12),
          parents:unique(parents),slug,source_sha256,sources:unique(sources),title}
}

const decode = b => new TextDecoder('utf8',{fatal:true,ignoreBOM:true}).decode(b)
function* scan(root,base,ledger) {
  check(fs.lstatSync(root).isDirectory())
  for(const file of fs.readdirSync(root,{withFileTypes:true})) {
    const p=path.join(root,file.name)
    if(file.isDirectory() && file.name!=='.git') yield* scan(p,base,ledger)
    if(!file.isFile() || !/\.(md|json)$/i.test(p) || path.resolve(p).toLowerCase()===path.resolve(ledger).toLowerCase()) continue
    const data=fs.readFileSync(p), text=decode(data)
    let x={}
    if(/\.md$/i.test(p)) {
      for(const line of text.split(/\r?\n/)) {
        const m=/^(status|title|domain|slug|parent_id):[ \t]*(.*)$/.exec(line)
        if(m) x[m[1]]=m[2].trim()
        else if(line.startsWith('# ')) x.title??=line.slice(2).trim()
      }
    } else x=JSON.parse(text)
    yield [x,path.relative(base,p).split(path.sep).join('/'),sha(data)]
  }
}

export function capture(args) {
  function option(flag,fallback) {
    const i=args.indexOf(flag)
    if(i<0) return fallback
    check(args[i+1])
    return args.splice(i,2)[1]
  }
  const ledger=option('--ledger','capture.json'), out=option('--out',null)
  const [cmd,arg]=args
  check(args.length<=2 && (!out || (cmd==='export-graph' &&
      path.resolve(out).toLowerCase()!==path.resolve(ledger).toLowerCase())))
  for(const p of [ledger,out]) if(p) check(!fs.lstatSync(p,{throwIfNoEntry:false})?.isSymbolicLink())
  const old=fs.existsSync(ledger)?decode(fs.readFileSync(ledger)):'{}\n'
  const rows=JSON.parse(old), byHash=new Map()
  check(rows && typeof rows==='object' && !Array.isArray(rows))
  const serialize=()=>encode(Object.fromEntries(Object.keys(rows).sort().map(k=>[k,row(rows[k],'','')])))
  check(serialize()===old)
  for(const [key,r] of Object.entries(rows)) {
    check(r.node_id===key && !byHash.has(r.source_sha256))
    byHash.set(r.source_sha256,r)
  }
  let events=[]
  if(cmd==='record' && arg==='--stdin') {
    const data=fs.readFileSync(0)
    events=[[JSON.parse(decode(data)),'stdin',sha(data)]]
  } else if(cmd==='scan-handoffs') {
    const root=arg??'handoffs'
    events=[...scan(root,root,ledger)].sort((a,b)=>order(a[1],b[1]))
  } else check(['status','export-graph'].includes(cmd) && args.length===1)
  let completed=0,added=0,updated=0,reused=0
  for(const [x,source,h] of events) {
    check(x && typeof x==='object' && !Array.isArray(x))
    if(cmd==='scan-handoffs' && !['completed','done','완료'].includes(x.status)) continue
    completed++
    const r=row(x,source,h), prev=byHash.get(r.source_sha256)
    if(prev) {
      const merged=unique([...prev.sources,...r.sources])
      if(merged.length===prev.sources.length) reused++
      else {prev.sources=merged; updated++}
    } else {
      check(!rows[r.node_id])
      rows[r.node_id]=r
      byHash.set(r.source_sha256,r)
      added++
    }
  }
  const raw=serialize(), keys=Object.keys(rows).sort()
  if(raw!==old) atomic(ledger,raw)
  const result={ok:true,node_id,added,updated,reused,scanned:events.length,completed,
                total:keys.length,ledger_sha256:sha(raw),ledger_written:raw!==old}
  if(cmd==='export-graph') {
    const nodes=[],edges=[]
    keys.forEach((id,i)=>{
      const {domain,title,parents}=rows[id]
      const angle_mdeg=Math.floor(Math.floor(i/3)*360000/Math.floor((keys.length+2-i%3)/3))
      nodes.push({angle_mdeg,domain,id,ring:i%3+1,title})
      for(const from of parents) if(Object.hasOwn(rows,from) && from!==id) edges.push({from,kind:'PARENT',to:id})
    })
    const graph={edges,nodes}
    result.graph_sha256=sha(encode(graph))
    result.orphan_edges=0
    if(out) atomic(out,encode(graph))
    else result.graph=graph
  }
  return result
}
