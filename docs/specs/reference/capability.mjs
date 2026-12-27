import {exactKeys,canonical} from './canonical.mjs'
import {NOL} from '../../../src/engine/runtime.mjs'
const operations=['fs.read','fs.write','net.fetch','exec','payment']
const denied=reason=>{throw Object.assign(Error(reason),{code:'CAPABILITY_DENIED'})}
// This reference host authorizes *virtual* POSIX resource identifiers, not actual OS paths.
function validResource(x){return typeof x==='string'&&/^\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)*$/.test(x)&&x.split('/').every(s=>s!=='.'&&s!=='..')}
function validScope(cap,x){
 if(cap.startsWith('fs.'))return validResource(x)
 if(cap==='net.fetch'){try{const u=new URL(x);return u.protocol==='https:'&&!u.username&&!u.password&&!u.search&&!u.hash&&u.href===x}catch{return false}}
 return false
}
export function validateLabel(label){
 exactKeys(label,['format','permissions'])
 if(label.format!=='nol-capabilities/1'||!Array.isArray(label.permissions))denied('Invalid permission label')
 const seen=new Set()
 for(const p of label.permissions){
  exactKeys(p,['capability','resources'])
  if(!operations.includes(p.capability)||seen.has(p.capability)||!Array.isArray(p.resources)||p.resources.length<1||new Set(p.resources).size!==p.resources.length||p.resources.some(s=>!validScope(p.capability,s)))denied('Invalid or unsupported capability scope')
  seen.add(p.capability)
 }
 return true
}
export function authorize(label,grant,cap,resource,approvedLabel={format:'nol-capabilities/1',permissions:[]}){
 validateLabel(label);validateLabel(approvedLabel);if(!Array.isArray(grant)||!grant.includes(cap)||!operations.includes(cap)||cap==='exec'||cap==='payment')denied('Missing grant or unsupported capability')
 const entry=label.permissions.find(p=>p.capability===cap)
 if(!entry||!validScope(cap,resource))denied('Undeclared or invalid resource')
 const inScope=p=>p?.resources.some(s=>cap.startsWith('fs.')?(resource===s||resource.startsWith(s+'/')):resource===s)
 if(!inScope(entry)||!inScope(approvedLabel.permissions.find(p=>p.capability===cap)))denied('Out of scope')
 return true
}
// Actual NOL runtime, static bridge discovery across dependency closure, external operations via a guarded host.
export async function runGuarded({source,library={},input,label,grant=[],approvedLabel={format:'nol-capabilities/1',permissions:[]},adapter}){
 validateLabel(label);validateLabel(approvedLabel)
 const g=await NOL.resolve(source,library),allowed=new Set(label.permissions.map(p=>p.capability))
 for(const cap of g.caps)if(!allowed.has(cap)||!grant.includes(cap))denied('Unapproved declared bridge '+cap)
 let denial=null
 const host={bridge:async(cap,arg)=>{
  // Latch the first authorization denial outside NOL's catchable error domain.
  // No later bridge dispatch after a denial; preserve the structured code even if the VM wraps it.
  if(denial)throw denial
  try{
   if(typeof arg!=='string')denied('Unsupported resource argument')
   authorize(label,grant,cap,arg,approvedLabel)
   if(typeof adapter!=='function')denied('No trusted host adapter')
  }catch(e){denial=e;throw e}
  return adapter(cap,arg)
 }}
 // Do not supply ambient table/mail/parallel helpers. State operations are isolated and not persisted.
 try{
  const out=await NOL.execute({source,library,input,grant:[...grant],state:{}},host)
  if(denial)throw denial
  return out
 }catch(e){throw denial||e}
}
