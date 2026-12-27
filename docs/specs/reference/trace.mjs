import {canonical,digest,isHash,exactKeys} from './canonical.mjs'
const genesis='0'.repeat(64), domain='NOL/verification-trace/1'
export function chain(steps){
 let prev=genesis
 return steps.map((step,i)=>{
  exactKeys(step,['node_id','node_address','input_sha256','output_sha256','status'])
  if(typeof step.node_id!=='string'||!/^@[a-f0-9]{64}$/.test(step.node_address)||!isHash(step.input_sha256)||!isHash(step.output_sha256)||!['PASS','FAIL','INCONCLUSIVE'].includes(step.status))throw Error('Invalid step')
  const row={seq:i,prev_sha256:prev,...step}
  const entry={...row,entry_sha256:digest(domain,row)}
  prev=entry.entry_sha256;return entry
 })
}
export function validChain(entries,expectedCount,trustedHead){
 if(!Number.isSafeInteger(expectedCount)||expectedCount<1||!Array.isArray(entries)||entries.length!==expectedCount||!isHash(trustedHead))return false
 try{
  const steps=entries.map(({seq,prev_sha256,entry_sha256,...step})=>step)
  const rebuilt=chain(steps)
  return canonical(rebuilt)===canonical(entries)&&rebuilt.at(-1).entry_sha256===trustedHead
 }catch{return false}
}
// Verification of an observed trace against an independently authenticated baseline.
// Inconclusive is default for missing evidence; no single-node attribution is inferred.
export function verifyTrace(evidence){
 const {expected,observed,expectedCount,expectedHead,observedHead,reproducible}=evidence&&typeof evidence==='object'?evidence:{}
 if(reproducible!==true||!validChain(expected,expectedCount,expectedHead)||!validChain(observed,expectedCount,observedHead))return {status:'INCONCLUSIVE',reason:'missing, incomplete, tampered or non-reproducible evidence',candidate_id:null}
 if(expected.some(e=>e.status!=='PASS')||observed.some(e=>e.status==='INCONCLUSIVE')||expected.some((e,i)=>e.node_id!==observed[i].node_id||e.node_address!==observed[i].node_address||e.input_sha256!==observed[i].input_sha256))return {status:'INCONCLUSIVE',reason:'unmatched plan/input or uncertain evidence',candidate_id:null}
 if(expected.some((e,i)=>e.output_sha256!==observed[i].output_sha256||observed[i].status==='FAIL'))return {status:'FAIL',reason:'verified output mismatch; no causal attribution',candidate_id:null}
 return {status:'PASS',reason:'matched authenticated complete reproducible trace',candidate_id:null}
}
