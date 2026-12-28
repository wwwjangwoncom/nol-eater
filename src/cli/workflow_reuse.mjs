// Deterministic explicit-metadata workflow resolution. No storage, inference, or model calls.
export const REPEAT_THRESHOLD=2
const SIGNATURE=/^[a-z0-9][a-z0-9._:-]{0,127}$/
const fail=(code,message)=>{throw Object.assign(new Error(message),{code})}
export function validateWorkflow(meta){
 if(!meta||typeof meta!=='object'||Array.isArray(meta)||Object.keys(meta).some(k=>!['signature','completed_runs','locale'].includes(k))||
    !Object.hasOwn(meta,'signature')||!Object.hasOwn(meta,'completed_runs'))fail('WORKFLOW_SCHEMA','Workflow requires signature and completed_runs; locale optional')
 if(typeof meta.signature!=='string'||!SIGNATURE.test(meta.signature))fail('WORKFLOW_SCHEMA','Explicit stable signature must be a bounded lowercase identifier')
 if(!Number.isSafeInteger(meta.completed_runs)||meta.completed_runs<0||meta.completed_runs>1000000)fail('WORKFLOW_SCHEMA','completed_runs must be an integer from 0 to 1000000')
 if(Object.hasOwn(meta,'locale')&&(typeof meta.locale!=='string'||!/^[a-z]{2,8}(?:-[A-Za-z0-9]{2,8}){0,3}$/.test(meta.locale)))fail('WORKFLOW_SCHEMA','Invalid locale')
 return {signature:meta.signature,completed_runs:meta.completed_runs,locale:meta.locale?.toLowerCase().split('-')[0]==='ko'?'ko':'en'}
}
export function resolveWorkflow(meta,verifiedIds,requestedId='auto'){
 const w=validateWorkflow(meta)
 // verifiedIds is supplied exclusively by the caller's integrity-checked registry, not metadata.
 if(!(verifiedIds instanceof Set)||typeof requestedId!=='string')fail('WORKFLOW_SCHEMA','Invalid trusted registry or requested node')
 let nodeId=null,resolvedBy=null
 if(requestedId!=='auto'&&verifiedIds.has(requestedId)){if(verifiedIds.has(w.signature)&&w.signature!==requestedId)fail('WORKFLOW_CONFLICT','Requested node conflicts with verified workflow signature');nodeId=requestedId;resolvedBy='explicit_verified_id'}
 else if(verifiedIds.has(w.signature)){
  if(requestedId!=='auto'&&requestedId!==w.signature)fail('WORKFLOW_CONFLICT','Requested node conflicts with verified workflow signature')
  nodeId=w.signature;resolvedBy='exact_verified_signature'
 }
 const suggestion=nodeId===null&&w.completed_runs>REPEAT_THRESHOLD?(w.locale==='ko'?'놀이터에 추가할까요?':'Add this as a reusable NOL-EATER node?'):null
 return {route:nodeId?'VERIFIED_REUSE':'FIRST_TIME_BUILD_REQUIRED',node_id:nodeId,resolved_by:resolvedBy,
   workflow_signature:w.signature,completed_runs:w.completed_runs,repeat_threshold:REPEAT_THRESHOLD,
   count_source:'caller_metadata_unverified',node_suggestion:suggestion,extra_llm_calls:0,
   paid_calls_authorized:false}
}
