// Pure launch phase2b. No account access, publication, runtime scheduling or network.
import {createHash} from 'node:crypto';
import {pyHash} from './automation_js_canonical.mjs';
const PREFLIGHT='launch.preflight_check.v1',CAPABILITY='launch.channel_capability_check.v1',MONITOR='launch.post_monitor.v1';
export const IDS={[PREFLIGHT]:'Check draft/account and exact duplicate before owner review',[CAPABILITY]:'Evaluate supplied platform capabilities without guessing',[MONITOR]:'Diff bounded supplied 2-hour launch observations'};
const CHANNELS=['github','youtube','x','peerlist','dev','hashnode','show_hn','reddit_openai','reddit_claudecode','reddit_localllama'],COMMENTS=['peerlist','dev','hashnode'];
function require(v){if(!v)throw Error('Invalid bounded launch phase2 input')}
function fields(v,k){require(v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x)))}
function arr(v,n){require(Array.isArray(v)&&v.length<=n);return v}
function text(v,n){require(typeof v==='string'&&Array.from(v).length>0&&Array.from(v).length<=n&&!v.includes('\0'));return v}
function integer(v,n=0){require(Number.isSafeInteger(v)&&v>=n);return v}
function nullable(v){require(v===null||typeof v==='boolean');return v}
function digest(v){require(typeof v==='string'&&/^[a-f0-9]{64}$(?![\s\S])/.test(v));return v}
function channel(v){require(CHANNELS.includes(v));return v}
function sealed(v){Object.assign(v,{advisory_only:true,publication_authorized:false,external_actions:0,extra_llm_calls:0});return {...v,result_sha256:pyHash(v)}}
function preflight(v){
 fields(v,['channel','draft','logged_in','account_verified','prior_posts']);let ch=channel(v.channel),draft=text(v.draft,32768).replace(/\r\n/g,'\n').replace(/\r/g,'\n');require(draft.trim()&&!/[\uD800-\uDFFF]/u.test(draft));const login=nullable(v.logged_in),verified=nullable(v.account_verified);
 const h=createHash('sha256').update(draft,'utf8').digest('hex'),seen=new Set();
 for(const p of arr(v.prior_posts,1000)){fields(p,['channel','post_sha256']);const key=channel(p.channel)+':'+digest(p.post_sha256);require(!seen.has(key));seen.add(key)}
 const reasons=[];if(ch==='show_hn')reasons.push('show_hn_forbidden');if(/(?<![A-Za-z0-9_])patec[ \t\n]+co(?:\.|(?![A-Za-z0-9_]))/i.test(draft))reasons.push('forbidden_company_reference');if(login!==true)reasons.push('login_not_confirmed');if(verified!==true)reasons.push('account_not_confirmed');if(seen.has(ch+':'+h))reasons.push('duplicate_post_hash');
 return sealed({channel:ch,post_sha256:h,status:reasons.length?'HOLD':'REVIEW_ONLY',reasons})
}
function capability(v){
 fields(v,['channel','http_status','phone_verified','clickable_links','custom_thumbnail','account_age_days','required_age_days','link_count','max_links']);
 const ch=channel(v.channel),http=v.http_status===null?null:integer(v.http_status,100);require(http===null||http<=599);const obs=['phone_verified','clickable_links','custom_thumbnail'].map(k=>[k,nullable(v[k])]);const nums=['account_age_days','required_age_days','link_count','max_links'].map(k=>v[k]===null?null:integer(v[k]));const checks=[];
 const add=(check,val)=>checks.push({check,status:val===true?'PASS':'HOLD',reason:val===true?'confirmed':'unconfirmed_or_unavailable'});
 add('http_access',http===null?null:http>=200&&http<300);if(http===403)checks.at(-1).reason='http_403_access_blocked';
 if(ch==='youtube')for(const [k,val] of obs)add(k,val);
 if(ch==='hashnode'){const[a,b,c,d]=nums;add('account_age_limit',a===null||b===null?null:a>=b);add('link_limit',c===null||d===null?null:c<=d)}
 if(ch==='show_hn'){add('channel_allowed',false);checks.at(-1).reason='show_hn_forbidden'}
 return sealed({channel:ch,status:checks.some(x=>x.status==='HOLD')?'HOLD':'REVIEW_ONLY',checks,observation_scope:'caller_supplied_only'})
}
function snapshot(v){fields(v,['observed_at_ms','github','youtube_oembed','comments']);const t=integer(v.observed_at_ms);let g=v.github;
 if(g!==null){fields(g,['stars','forks','issues']);g=Object.fromEntries(['stars','forks','issues'].map(k=>[k,integer(g[k])]))}
 const y=nullable(v.youtube_oembed),comments=v.comments===null?null:new Map();for(const c of arr(comments===null?[]:v.comments,1000)){fields(c,['channel','comment_id','content_sha256']);require(COMMENTS.includes(c.channel));const cid=text(c.comment_id,128);require(/^[A-Za-z0-9_.:-]+$(?![\s\S])/.test(cid));const key=c.channel+'\0'+cid;require(!comments.has(key));comments.set(key,digest(c.content_sha256))}return [t,g,y,comments]
}
function monitor(v){fields(v,['previous','current']);const[pt,pg,py,pc]=snapshot(v.previous),[ct,cg,cy,cc]=snapshot(v.current);require(ct>=pt);const elapsed=ct-pt,ready=elapsed>=7200000;
 const deltas=pg!==null&&cg!==null?Object.fromEntries(['stars','forks','issues'].map(k=>[k,cg[k]-pg[k]])):null;
 const changes=pc===null||cc===null?null:[...cc.keys()].sort().filter(k=>pc.get(k)!==cc.get(k)).map(k=>{const[channel,comment_id]=k.split('\0');return {channel,comment_id,kind:pc.has(k)?'edited':'new',content_sha256:cc.get(k)}});
 const ychanged=py!==null&&cy!==null&&py!==cy;
 return sealed({status:ready?'READY':'HOLD',elapsed_ms:elapsed,interval_ms:7200000,github_deltas:deltas,youtube_oembed:{previous:py,current:cy,changed:ychanged},comment_changes:changes,should_report:ready&&((deltas!==null&&Object.values(deltas).some(Boolean))||ychanged||Boolean(changes&&changes.length)),observations_incomplete:pg===null||cg===null||py===null||cy===null||pc===null||cc===null,scheduled:false})
}
export function run(id,data){require(Object.hasOwn(IDS,id));return {[PREFLIGHT]:preflight,[CAPABILITY]:capability,[MONITOR]:monitor}[id](data)}
export function describe(id){require(Object.hasOwn(IDS,id));return {id,name:IDS[id],description:IDS[id],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded supplied observations',output:'deterministic advisory plan'},capabilities:Object.fromEntries(['file','network','env','time','random','state'].map(k=>[k,false])),backend:'javascript',extra_llm_calls:0}}
