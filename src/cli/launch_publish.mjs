/* Pure deterministic launch planners. No transport or publication. */
import {draftResidue} from './launch_phase1.mjs';
import crypto from 'node:crypto';
import {pyHash,pyStrip} from './automation_js_canonical.mjs';
export const RELEASE='release.github_publish.v1', PACK='promo.publish_pack.v1';
export const IDS={[RELEASE]:'Review GitHub release, asset and discussion plan',[PACK]:'Package seven launch channel drafts for review'};
const CHANNELS=['github_release','github_discussions','youtube','x','peerlist','dev','hashnode'];
const LIMITS={github_release:[256,125000,20,0],github_discussions:[256,65000,20,10],youtube:[100,5000,5,1],x:[0,140,1,4],peerlist:[100,2000,3,4],dev:[128,50000,10,4],hashnode:[120,50000,10,4]};
const RULE_HOSTS={github_release:["docs.github.com","github.com"],github_discussions:["docs.github.com","github.com"],youtube:["support.google.com","www.youtube.com"],x:["help.x.com"],peerlist:["help.peerlist.io","peerlist.io"],dev:["dev.to"],hashnode:["hashnode.com"]};
const req=x=>{if(!x)throw Error('Invalid launch planner input')};
function exact(x,k){req(x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(' ')===k.split(' ').sort().join(' '))}
function flag(x){req(typeof x==='boolean');return x}
function num(x,l=0,h=Number.MAX_SAFE_INTEGER){req(typeof x==='number'&&Number.isSafeInteger(x)&&x>=l&&x<=h);return x}
function arr(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function match(x,p){req(typeof x==='string'&&new RegExp('^(?:'+p+')$','u').test(x)&&!x.endsWith('\n'));return x}
const digest=(x,n=64)=>match(x,'[a-f0-9]{'+n+'}');
const length=x=>Array.from(x).length;
function txt(x,n=125000){req(typeof x==='string'&&length(x)<=n&&!/[\x00-\x08\x0b-\x1f\x7f\uD800-\uDFFF]/u.test(x));return x}
const sha=pyHash, textSha=x=>crypto.createHash('sha256').update(x,'utf8').digest('hex');
function day(x){match(x,'[0-9]{4}-[0-9]{2}-[0-9]{2}');req(x>='1900-01-01');const d=new Date(x+'T00:00:00Z');req(!isNaN(d)&&d.toISOString().slice(0,10)===x);return d.getTime()/86400000}
const url=x=>match(x,'https://[a-z0-9]+(?:[.-][a-z0-9]+)+/[A-Za-z0-9_./~%-]*');
const normUrl=x=>url(x).replace(/\/+$/,'');
function asset(x){exact(x,'name sha256 size_bytes');return {name:match(x.name,'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}'),sha256:digest(x.sha256),size_bytes:num(x.size_bytes,1,2147483647)}}
function result(x){Object.assign(x,{publication_authorized:false,execution_mode:'plan_only',runtime_llm_calls:0,external_calls:0});x.result_sha256=sha(x);return x}
function release(d){
 exact(d,'repo tag commit title body discussion assets source_sha256 source_approved observed');
 const repo=match(d.repo,'[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}');req(repo.split('/').every(x=>!['.','..'].includes(x)));
 const tag=match(d.tag,'v[0-9]+\\.[0-9]+\\.[0-9]+(?:-[A-Za-z0-9.-]+)?');
 const commit=digest(d.commit,40),title=txt(d.title,256),body=txt(d.body),discussion=txt(d.discussion,65000);
 req(pyStrip(title)&&pyStrip(body)); const assets=arr(d.assets,20).map(asset);req(new Set(assets.map(a=>a.name.toLowerCase())).size===assets.length);
 const spec={repo,tag,commit,title,body,discussion,assets}; const approved=Boolean(flag(d.source_approved)&(digest(d.source_sha256)===sha(spec)));
 const origin='https://github.com/'+repo;
 const targets=[['release',origin+'/releases/tag/'+tag,sha({title,body}),null],...assets.map(a=>['asset:'+a.name,origin+'/releases/download/'+tag+'/'+a.name,a.sha256,a.size_bytes])];
 if(discussion)targets.push(['discussion',origin+'/discussions/',textSha(discussion),null]);
 const obs=new Map();
 for(const x of arr(d.observed,100)){
  exact(x,'target url http_status anonymous observed_sha256 observed_size_bytes observed_commit attempts rate_limited retry_after_seconds receipt_sha256');
  const k=txt(x.target,140);req(!obs.has(k)&&targets.some(t=>t[0]===k));
  const receipt={target:k,url:url(x.url),http_status:num(x.http_status,100,599),anonymous:flag(x.anonymous),observed_sha256:x.observed_sha256===null?null:digest(x.observed_sha256),observed_size_bytes:x.observed_size_bytes===null?null:num(x.observed_size_bytes,0,2147483647),observed_commit:x.observed_commit===null?null:digest(x.observed_commit,40),attempts:num(x.attempts,1,100),rate_limited:flag(x.rate_limited),retry_after_seconds:x.retry_after_seconds===null?null:num(x.retry_after_seconds,1,3600)};
  obs.set(k,[receipt,digest(x.receipt_sha256)===sha(receipt)]);
 }
 const items=targets.map(([k,u,h,n])=>{
  let st='HOLD',reason='source_not_approved_or_hash_mismatch';
  if(approved){
   if(!obs.has(k))reason='no_anonymous_readback_receipt';
   else{
    const [o,valid]=obs.get(k); const urlOk=k==='discussion'?o.url.startsWith(u)&&/^[1-9][0-9]*$/.test(o.url.slice(u.length)):o.url===u;
    if(!valid||!urlOk)reason='receipt_or_target_mismatch';
    else if(!o.anonymous)reason='anonymous_readback_required';
    else if(o.http_status===200&&o.observed_sha256===h&&o.observed_size_bytes===n&&(k!=='release'||o.observed_commit===commit)){st='SUPPLIED_READBACK_MATCH';reason='caller_receipt_only_not_fetched'}
    else if(o.http_status===403){
     if(o.attempts===1&&o.rate_limited&&o.retry_after_seconds!==null){st='MANUAL_RETRY_REVIEW';reason='single_rate_limit_retry_may_be_reviewed_after_wait'}
     else reason='403_manual_review_no_automatic_retry';
    }else if(o.http_status===404)reason='not_found_check_visibility_and_permissions_manually';
    else reason='readback_mismatch_or_http_error';
   }
  }return {target:k,expected_url:u,expected_sha256:h,expected_size_bytes:n,status:st,reason,remaining_manual_retry_budget:st==='MANUAL_RETRY_REVIEW'?1:0}
 });
 return result({node:RELEASE,source_approved:approved,repo,tag,commit,items,all_supplied_readbacks_match:items.every(x=>x.status==='SUPPLIED_READBACK_MATCH'),verification_scope:'caller supplied receipt; no independent network verification'})
}
function pack(d){
 exact(d,'as_of drafts previous_content_sha256');const asOf=day(d.as_of),seen=new Set(arr(d.previous_content_sha256,1000).map(x=>digest(x))),by=new Map();
 for(const x of arr(d.drafts,7)){
  exact(x,'channel title body links images author source_sha256 source_approved rules');
  const c=x.channel;req(typeof c==='string'&&CHANNELS.includes(c)&&!by.has(c));
  const title=txt(x.title),body=txt(x.body),links=arr(x.links,40).map(normUrl),images=arr(x.images,20).map(asset),author=match(x.author,'human|ai_assisted|ai_generated');
  const source={channel:c,title,body,links,images,author},approved=Boolean(flag(x.source_approved)&(digest(x.source_sha256)===sha(source)));
  const r=x.rules;exact(r,'checked_on rules_sha256 source_url promotion_allowed author_allowed source_verified');
  const checked=day(r.checked_on);digest(r.rules_sha256);const host=url(r.source_url).split("/")[2],verified=flag(r.source_verified)&&RULE_HOSTS[c].includes(host);
  const perm=flag(r.promotion_allowed),auth=flag(r.author_allowed),fresh=asOf-checked>=0&&asOf-checked<=7;
  const contentHash=sha({title,body,links,images}),[lt,lb,ll,li]=LIMITS[c],reasons=[];
  if(!approved)reasons.push('source_not_approved_or_hash_mismatch');
  if(!fresh||!perm||!auth||!verified)reasons.push('rules_unknown_stale_or_not_permitted');
  if(draftResidue(title)||draftResidue(body))reasons.push('forbidden_draft_residue');
  if(c==='dev'&&author!=='human')reasons.push('dev_promotion_human_written_only');
  if(!pyStrip(body)||length(title)>lt||length(body)>lb)reasons.push('text_limit_or_empty');
  if(c==='x'&&length(body)*2>280)reasons.push('conservative_x_weight_limit');
  if(/[\u0085\ufeff]/u.test(title+" "+body)||links.length>ll||new Set(links).size!==links.length||Array.from((title+' '+body).matchAll(/https?:\/\/[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000<>"']+/gu),m=>m[0].replace(/[\/.,);\]]+$/u,'')).some(v=>!links.includes(v))||/(?:javascript:|data:|file:|www\.)/i.test(title+' '+body))reasons.push('link_limit_or_duplicate');
  if(images.length>li||new Set(images.map(a=>a.sha256)).size!==images.length||images.some(a=>a.size_bytes>3000000||!/\.(?:png|jpe?g|webp)$/i.test(a.name)))reasons.push('image_limit_type_or_duplicate');
  if(seen.has(contentHash))reasons.push('duplicate_content');
  if(!reasons.length)seen.add(contentHash);
  by.set(c,{channel:c,status:reasons.length?'HOLD':'REVIEW_ONLY',reasons,content_sha256:contentHash,source_sha256:sha(source),title_length:length(title),body_length:length(body),link_count:links.length,image_count:images.length,draft:reasons.length?null:source});
 }
 return result({node:PACK,as_of:d.as_of,channels:CHANNELS.map(c=>by.get(c)||{channel:c,status:'HOLD',reasons:['missing_draft']}),policy_scope:'caller supplied rules attestation; conservative planner limits, not official platform maxima'})
}
export function describe(nodeId){req(Object.hasOwn(IDS,nodeId));return {node_id:nodeId,description:IDS[nodeId],execution_mode:'plan_only'}}
export function run(nodeId,data){req(Object.hasOwn(IDS,nodeId));return nodeId===RELEASE?release(data):pack(data)}
