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
export function resolveWorkflow(meta,verifiedIds,requestedId='auto',candidate=undefined,catalog=undefined){
 const w=validateWorkflow(meta)
 // verifiedIds is supplied exclusively by the caller's integrity-checked registry, not metadata.
 if(!(verifiedIds instanceof Set)||typeof requestedId!=='string')fail('WORKFLOW_SCHEMA','Invalid trusted registry or requested node')
 let nodeId=null,resolvedBy=null
 if(requestedId!=='auto'&&verifiedIds.has(requestedId)){if(verifiedIds.has(w.signature)&&w.signature!==requestedId)fail('WORKFLOW_CONFLICT','Requested node conflicts with verified workflow signature');nodeId=requestedId;resolvedBy='explicit_verified_id'}
 else if(verifiedIds.has(w.signature)){
  if(requestedId!=='auto'&&requestedId!==w.signature)fail('WORKFLOW_CONFLICT','Requested node conflicts with verified workflow signature')
  nodeId=w.signature;resolvedBy='exact_verified_signature'
 }
 const semantic=nodeId===null&&candidate!==undefined&&candidate!==null?semanticReview(candidate,catalog,verifiedIds):null
 const blocked=semantic!==null&&semantic.status==='SEMANTIC_REVIEW_REQUIRED'
 const suggestion=nodeId===null&&!blocked&&w.completed_runs>REPEAT_THRESHOLD?(w.locale==='ko'?'놀이터에 추가할까요?':'Add this as a reusable NOL-EATER node?'):null
 const out={route:nodeId?'VERIFIED_REUSE':blocked?'SEMANTIC_REVIEW_REQUIRED':'FIRST_TIME_BUILD_REQUIRED',node_id:nodeId,resolved_by:resolvedBy,
   workflow_signature:w.signature,completed_runs:w.completed_runs,repeat_threshold:REPEAT_THRESHOLD,
   count_source:'caller_metadata_unverified',node_suggestion:suggestion,extra_llm_calls:0,
   paid_calls_authorized:false}
 if(semantic!==null)out.semantic_review=semantic
 return out
}

// ---- NOL-B19 optional semantic duplicate review: lexical, model-free, advisory; never executes or merges ----
export const METHOD='token_jaccard_bp_v1'
const WEIGHTS=[['name',45],['tags',25],['description',30]] // percent weights, sum 100
const DUPLICATE_SCORE_BP=7500,FIELD_STRONG_BP=5000,NEAR_SCORE_BP=4000,MAX_CATALOG=256,MAX_MATCHES=5,MAX_TAGS=16
const KEYS=['name','tags','description','input_signature','output_signature']
const len=s=>[...s].length
const text=(v,limit,required=false)=>{if(typeof v!=='string'||len(v)>limit||(required&&!v.trim()))fail('WORKFLOW_SCHEMA','Invalid semantic descriptor text field');return v}
const aliases=new Map([['maker','generator'],['builds','build']])
const articles=new Set(['a','an','the'])
const tokens=t=>new Set(((t.normalize('NFKC').toUpperCase().toLowerCase().normalize('NFKC').match(/[\p{L}\p{N}]+/gu))||[]).filter(t=>!articles.has(t)).map(t=>aliases.get(t)||t)) // shared normalization; not full Unicode casefold
const srt=a=>[...a].sort((x,y)=>Buffer.compare(Buffer.from(x),Buffer.from(y)))
function descriptor(d){
 if(!d||typeof d!=='object'||Array.isArray(d)||!Object.hasOwn(d,'name')||Object.keys(d).some(k=>!KEYS.includes(k)))fail('WORKFLOW_SCHEMA','Invalid semantic descriptor: name required; only name,tags,description,input_signature,output_signature allowed')
 const tags=Object.hasOwn(d,'tags')?d.tags:[]
 if(!Array.isArray(tags)||tags.length>MAX_TAGS)fail('WORKFLOW_SCHEMA','tags must be a list of at most 16 strings')
 const tagtok=new Set();for(const t of tags)for(const x of tokens(text(t,64)))tagtok.add(x)
 const out={name:tokens(text(d.name,128,true)),tags:tagtok,description:tokens(text(Object.hasOwn(d,'description')?d.description:'',1024))}
 for(const k of ['input_signature','output_signature']){
  const v=Object.hasOwn(d,k)?d[k]:null
  if(v!==null&&(typeof v!=='string'||!SIGNATURE.test(v)))fail('WORKFLOW_SCHEMA','Invalid '+k)
  out[k]=v
 }
 return out
}
export function semanticReview(candidate,catalog,verifiedIds){
 const cand=descriptor(candidate)
 if(catalog===undefined||catalog===null)catalog=[]
 if(!Array.isArray(catalog)||catalog.length>MAX_CATALOG)fail('WORKFLOW_SCHEMA','Trusted catalog must be a list of at most 256 descriptors')
 const seen=new Set(),matches=[]
 for(const entry of catalog){
  if(!entry||typeof entry!=='object'||Array.isArray(entry)||typeof entry.id!=='string'||!SIGNATURE.test(entry.id)||seen.has(entry.id)||!verifiedIds.has(entry.id))fail('WORKFLOW_SCHEMA','Catalog entries need unique verified ids')
  seen.add(entry.id)
  const rest=Object.fromEntries(Object.entries(entry).filter(([k])=>k!=='id'))
  const d=descriptor(rest),fields={},missing=[],ev=[];let total=0
  for(const [f,w] of WEIGHTS){
   const a=cand[f],b=d[f];let j
   if(!a.size||!b.size){missing.push(f);j=0}
   else{const inter=[...a].filter(x=>b.has(x));j=Math.floor(inter.length*10000/(a.size+b.size-inter.length));ev.push(`${f}_shared=${srt(inter).slice(0,8).join(',')}`)}
   fields[f]=j;total+=w*j
  }
  const score=Math.floor(total/100)
  const sigOk=['input_signature','output_signature'].every(k=>cand[k]!==null&&cand[k]===d[k])
  const strong=Object.values(fields).filter(v=>v>=FIELD_STRONG_BP).length
  const clear=sigOk&&missing.length===0&&score>=DUPLICATE_SCORE_BP&&strong>=2
  if(score<NEAR_SCORE_BP)continue
  matches.push({id:entry.id,score_bp:score,field_scores_bp:fields,signature_compatible:sigOk,missing_evidence:missing,clear_duplicate:clear,evidence:ev})
 }
 matches.sort((x,y)=>y.score_bp-x.score_bp||(x.id<y.id?-1:x.id>y.id?1:0))
 const ids=matches.filter(m=>m.clear_duplicate).map(m=>m.id)
 return {status:ids.length?'SEMANTIC_REVIEW_REQUIRED':'NO_CLEAR_DUPLICATE',method:METHOD,model_calls:0,
  claim:'lexical_overlap_not_semantic_equivalence',candidate_ids:ids,matches:matches.slice(0,MAX_MATCHES),
  action:ids.length?'reuse_explicit_verified_id_or_explicit_build_decision':null}
}
