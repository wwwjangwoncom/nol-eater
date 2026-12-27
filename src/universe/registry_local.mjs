import fs from 'node:fs'
import path from 'node:path'
import {NOL} from '../engine/runtime.mjs'
import {STANDARD_ATOMIC_STARS} from './opensource_harvester.mjs'

/**
 * Shared Component Registry (P2 #12)
 * - Local-first & private-by-default (NEVER publishes externally without explicit user approval).
 * - Semantic versioning per component name (v1, v2, ...) + immutable SHA-256 integrity hash.
 * - Permission manifest (`caps`) recorded and verified before installation.
 * - Safe dependency resolution + reversible installation into any UniverseStore.
 */
export class LocalComponentRegistry{
 constructor(registryDir){
  this.dir=registryDir
  fs.mkdirSync(this.dir,{recursive:true})
  this.indexPath=path.join(this.dir,'index.json')
 }

 _loadIndex(){
  if(!fs.existsSync(this.indexPath))return {format:'nol-registry/0.2',components:{}}
  try{return JSON.parse(fs.readFileSync(this.indexPath,'utf8'))}
  catch{return {format:'nol-registry/0.2',components:{}}}
 }

 _saveIndex(idx){
  const tmp=this.indexPath+'.tmp'
  fs.writeFileSync(tmp,JSON.stringify(idx,null,2),'utf8')
  fs.renameSync(tmp,this.indexPath)
 }

 async publish(node,universe,{visibility='private',externalApproved=false}={}){
  if(visibility==='public'&&!externalApproved){
   throw Error('외부 공개 등록은 사용자의 명시적 승인이 필요합니다.')
  }
  const source=node.source
  const id=await NOL.address(source)
  const lib=universe.buildLibraryMap()
  const g=await NOL.resolve(source,lib)
  if(g.root!==id)throw Error('무결성 해시 불일치')

  // Collect only required transitive dependencies (never leak unrelated private nodes!)
  const deps={}
  for(const [depAddr,prog] of g.programs){
   if(depAddr!==id)deps[depAddr]=prog.source
  }

  const idx=this._loadIndex()
  const compName=node.name||'unnamed'
  const prev=idx.components[compName]||{name:compName,versions:[]}
  const existingVer=prev.versions.find(v=>v.id===id)
  if(existingVer)return {created:false,version:existingVer.version,id,caps:g.caps}

  const nextVer=`v${prev.versions.length+1}`
  const pkg={
   format:'nol-component/0.2',
   name:compName,
   version:nextVer,
   id,
   visibility,
   caps:g.caps,
   source,
   dependencies:deps,
   publishedAt:new Date().toISOString()
  }
  const pkgFile=path.join(this.dir,`${id.slice(1,17)}_${nextVer}.nolpkg`)
  fs.writeFileSync(pkgFile,JSON.stringify(pkg,null,2),'utf8')

  prev.versions.push({version:nextVer,id,caps:g.caps,file:path.basename(pkgFile),visibility,publishedAt:pkg.publishedAt})
  idx.components[compName]=prev
  this._saveIndex(idx)
  return {created:true,version:nextVer,id,caps:g.caps,file:pkgFile}
 }

 list(){
  const idx=this._loadIndex()
  return Object.values(idx.components).map(c=>({
   name:c.name,
   latest:c.versions[c.versions.length-1],
   versions:c.versions
  }))
 }

 async seedStandardAtoms(universe){
  const idx=this._loadIndex()
  const seeded=[]
  for(const spec of STANDARD_ATOMIC_STARS){
   if(idx.components[spec.name]?.versions?.length)continue
   try{
    const tempNode={name:spec.name,source:spec.source}
    const r=await this.publish(tempNode,universe,{visibility:'private'})
    seeded.push({name:spec.name,version:r.version,id:r.id})
   }catch{}
  }
  return seeded
 }

 search(query){
  const q=String(query||'').toLowerCase().trim()
  const all=this.list()
  if(!q)return all.slice(0,8)
  const terms=q.split(/\s+/).filter(Boolean)
  return all.filter(c=>{
   const hay=c.name.toLowerCase()
   return terms.some(t=>hay.includes(t))
  }).slice(0,6)
 }

 async install(name,universe,{version=null,approvedCaps=[]}={}){
  const idx=this._loadIndex()
  const comp=idx.components[name]
  if(!comp||!comp.versions.length)throw Error('저장소에서 부품을 찾을 수 없습니다: '+name)
  const entry=version?comp.versions.find(v=>v.version===version):comp.versions[comp.versions.length-1]
  if(!entry)throw Error(`버전(${version})을 찾을 수 없습니다.`)

  const pkgPath=path.join(this.dir,entry.file)
  const pkg=JSON.parse(fs.readFileSync(pkgPath,'utf8'))

  // Integrity check on root + every dependency
  const actualId=await NOL.address(pkg.source)
  if(actualId!==pkg.id||actualId!==entry.id)throw Error('부품 무결성 검증 실패 (SHA-256 불일치)')
  for(const [depAddr,depSrc] of Object.entries(pkg.dependencies||{})){
   if(await NOL.address(depSrc)!==depAddr)throw Error('의존 부품 무결성 검증 실패: '+depAddr)
  }

  // Permission check before installation
  const missingCaps=(pkg.caps||[]).filter(c=>!approvedCaps.includes(c))
  if(missingCaps.length){
   throw Object.assign(Error(`부품 설치 권한 승인 필요: ${missingCaps.join(', ')}`),{missingCaps})
  }

  // Reversible installation: store dependencies in versionStore & create node in universe
  for(const [depAddr,depSrc] of Object.entries(pkg.dependencies||{})){
   universe.versionStore[depAddr]=depSrc
  }
  const node=await universe.createNode({
   name:`${pkg.name} (${pkg.version})`,
   kind:'part',
   source:pkg.source,
   tags:['registry',pkg.version],
   description:`로컬 저장소에서 설치됨 (${pkg.id.slice(0,12)})`
  })
  return {installed:true,node,version:pkg.version,id:pkg.id,caps:pkg.caps}
 }
}
