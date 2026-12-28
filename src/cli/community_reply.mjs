import {pyHash,pyStrip} from './automation_js_canonical.mjs';
const EXTRACT='mail.reply_extract.v1',FETCH='community.reply_fetch.v1';
export const IDS={[EXTRACT]:'Extract conservative direct reply candidates from supplied notification',[FETCH]:'Validate supplied public reply observation and parent context'};
const DOMAINS={itch:['itch.io','updates.itch.io'],dev:['dev.to'],hashnode:['hashnode.com','mail.hashnode.com'],github:['github.com'],peerlist:['peerlist.io'],x:['x.com','twitter.com'],youtube:['youtube.com'],reddit:['reddit.com','redditmail.com'],discord:['discord.com','discordapp.com']};
const PLATFORMS=Object.keys(DOMAINS);
function require(x){if(!x)throw Error('Invalid bounded reply observation')}
function fields(v,k){require(v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x)))}
function text(v,n,empty=false){require(typeof v==='string'&&Array.from(v).length<=n&&(empty||pyStrip(v))&&!v.includes('\0')&&!/[\uD800-\uDFFF]/u.test(v));return v.replace(/\r\n/g,'\n').replace(/\r/g,'\n')}
function arr(v,n){require(Array.isArray(v)&&v.length<=n);return v}
function nullable(v){require(v===null||typeof v==='boolean');return v}
function digest(v){require(typeof v==='string'&&/^[a-f0-9]{64}$(?![\s\S])/.test(v));return v}
function seal(v){Object.assign(v,{advisory_only:true,publication_authorized:false,external_actions:0,extra_llm_calls:0});return {...v,result_sha256:pyHash(v)}}
function sender(v){let x=pyStrip(text(v,512));require(!x.includes('\n'));if(x.includes("<")||x.includes(">")){let a=x.match(/^[^<>]*<([^<>]+)>$(?![\s\S])/);if(!a)return [null,null];x=a[1]}let m=x.match(/^([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+)@([A-Za-z0-9.-]+)$(?![\s\S])/);if(!m)return [null,null];let domain=m[2].toLowerCase();return[domain,PLATFORMS.find(p=>DOMAINS[p].includes(domain))??null]}
function spliturl(v){
 if(typeof v!=='string'||v.length>2048||v.includes('%')||v.includes('\\'))return null;
 let m=v.match(/^https:\/\/([A-Za-z0-9.-]+)(\/[A-Za-z0-9_./~-]*)?(?:\?([A-Za-z0-9_.=&-]+))?(?:#([A-Za-z0-9_.:-]+))?$(?![\s\S])/);if(!m)return null;
 let h=m[1].toLowerCase(),p=m[2]||'/',q=m[3]||'',f=m[4]||'';
 if(p.includes('//')||p.split('/').some(s=>s==='.'||s==='..'))return null;
 let pairs=Object.create(null);for(const item of q?q.split('&'):[]){let i=item.indexOf('=');if(i<1)return null;let k=item.slice(0,i),val=item.slice(i+1);if(Object.hasOwn(pairs,k))return null;pairs[k]=val}
 return [h,p.replace(/\/+$/,'')||'/',pairs,f]
}
function direct(platform,url){
 let parts=spliturl(url);if(!parts)return null;let[h,p,q,f]=parts,rid=null,tid=null,canonical=null,m,a;
 if(platform==='itch'&&h==='itch.io'){m=p.match(/^\/post\/([0-9]{1,20})$/);if(m&&!f){rid=m[1];canonical='https://itch.io'+p}}
 else if(platform==='dev'&&h==='dev.to'){m=p.match(/^\/([A-Za-z0-9_-]{1,64})\/comment\/([A-Za-z0-9]{1,32})$/);if(m&&!f){rid=m[2];canonical='https://dev.to'+p}}
 else if(platform==='github'&&h==='github.com'){
 m=p.match(/^\/([A-Za-z0-9_.-]{1,100})\/([A-Za-z0-9_.-]{1,100})\/(issues|pull|discussions)\/([0-9]{1,20})$/);a=f.match(/^(?:issuecomment-|discussion_r|discussioncomment-)([0-9]{1,20})$/);
 if(m&&a){rid=a[1];tid=m[1].toLowerCase()+'/'+m[2].toLowerCase()+'/'+m[3]+'/'+m[4];canonical='https://github.com/'+tid+'#'+f}}
 else if(platform==='hashnode'&&/^[A-Za-z0-9-]+\.hashnode\.dev$/.test(h)){m=p.match(/^\/[A-Za-z0-9_-]{1,200}$/);a=f.match(/^comment-([A-Za-z0-9_-]{1,100})$/);if(m&&a){rid=a[1];tid=h+p;canonical='https://'+h+p+'#'+f}}
 else if(platform==='peerlist'&&h==='peerlist.io'){m=p.match(/^\/[A-Za-z0-9_-]{1,80}\/project\/[A-Za-z0-9_-]{1,200}$/);a=f.match(/^comment-([A-Za-z0-9_-]{1,100})$/);if(m&&a){rid=a[1];tid=p;canonical='https://peerlist.io'+p+'#'+f}}
 else if(platform==='x'&&['x.com','twitter.com'].includes(h)){m=p.match(/^\/([A-Za-z0-9_]{1,64})\/status\/([0-9]{1,20})$/);if(m&&!f){rid=m[2];canonical='https://x.com'+p}}
 else if(platform==='youtube'&&['youtube.com','www.youtube.com'].includes(h)){if(p==='/watch'&&/^[A-Za-z0-9_-]{11}$/.test(q.v??'')&&/^[A-Za-z0-9_.-]{1,160}$/.test(q.lc??'')&&!f){rid=q.lc;tid=q.v;canonical='https://www.youtube.com/watch?v='+tid+'&lc='+rid}}
 else if(platform==='reddit'&&['reddit.com','www.reddit.com','old.reddit.com'].includes(h)){m=p.match(/^\/r\/([A-Za-z0-9_]{1,50})\/comments\/([A-Za-z0-9]{1,20})\/([A-Za-z0-9_-]{1,200})\/([A-Za-z0-9]{1,20})$/);if(m&&!f){rid=m[4];tid=m[2];canonical='https://www.reddit.com'+p+'/'}}
 else if(platform==='discord'&&['discord.com','discordapp.com'].includes(h)){m=p.match(/^\/channels\/([0-9]{1,20})\/([0-9]{1,20})\/([0-9]{1,20})$/);if(m&&!f){rid=m[3];tid=m[1]+'/'+m[2];canonical='https://discord.com'+p}}
 return canonical?{reply_url:canonical,thread_id:tid,reply_id:rid}:null
}
function extract(v){
 fields(v,['mailbox','sender','subject','text','html','sender_authenticated','prior_dedup_sha256']);require(['gmail','naver'].includes(v.mailbox));const[domain,platform]=sender(v.sender);let title=pyStrip(text(v.subject,512));require(!title.includes('\n'));const a=text(v.text,65536,true),b=text(v.html,131072,true),auth=nullable(v.sender_authenticated),prior=new Set();
 for(const x of arr(v.prior_dedup_sha256,1000)){digest(x);require(!prior.has(x));prior.add(x)}
 let found=new Map(),threads=new Set(),tracking=false;
 for(const m of (a+'\n'+b).matchAll(/https:\/\/[^\s<>"'()]+/g)){let u=m[0].replaceAll('&amp;','&').replaceAll('&#38;','&').replace(/[.,;!?]+$/,'');require(found.size<=100);
 if(platform==='dev'&&/^https:\/\/(?:url[0-9]+\.dev\.to|cio\.dev\.to)\//.test(u))tracking=true;
 if(platform==='itch'){let t=u.match(/^https:\/\/itch\.io\/t\/([0-9]{1,20})\/[A-Za-z0-9_-]{1,200}\/?$/);if(t)threads.add(t[1])}
 let x=direct(platform,u);if(x){found.set(x.reply_url,x);require(found.size<=100)}}
 let explicit=new Set();
 if(platform==='itch')for(const m of b.matchAll(/<a\b[^>]{0,2048}href\s*=\s*["'](https:\/\/itch\.io\/post\/[0-9]{1,20})["'][^>]{0,2048}>([\s\S]{0,1024}?)<\/a>/gi)){
  let label=pyStrip(m[2].replace(/<[^>]*>/g,''));if(/^Reply by\s+\S/i.test(label))explicit.add(m[1])}
 let grouped=platform==='itch'&&found.size>1&&found.size===explicit.size&&[...found.keys()].every(x=>explicit.has(x))&&threads.size===1;
 let candidates=found.size===1||grouped?[...found.keys()].sort().map(k=>({...found.get(k)})):[];
 for(let x of candidates){if(platform==='itch'&&threads.size===1)x.thread_id=[...threads][0];x.dedup_sha256=pyHash({platform,reply_url:x.reply_url});x.duplicate=prior.has(x.dedup_sha256)}
 let candidate=candidates.length===1?{...candidates[0]}:null;if(candidate){delete candidate.dedup_sha256;delete candidate.duplicate}
 let key=candidate?pyHash({platform,reply_url:candidate.reply_url}):grouped?pyHash({platform,reply_urls:candidates.map(x=>x.reply_url)}):pyHash({platform,sender_domain:domain,title,content_sha256:pyHash([a,b])});let reasons=[];
 if(platform===null)reasons.push('unknown_sender_domain');if(auth!==true)reasons.push('sender_authentication_unconfirmed');
 if(found.size>1&&!grouped)reasons.push('ambiguous_direct_reply_links');else if(!candidates.length)reasons.push(tracking?'opaque_tracking_link':'no_direct_reply_url');
 if(threads.size>1&&platform==='itch')reasons.push('ambiguous_thread_links');if(prior.has(key)||(candidates.length>0&&candidates.every(x=>x.duplicate)))reasons.push('duplicate_notification');
 return seal({mailbox:v.mailbox,sender_domain:domain,platform,title,candidate,candidates,candidate_count:found.size,dedup_sha256:key,status:reasons.length?'HOLD':'LINK_CANDIDATE',reasons,reply_identity_verified:false})
}

function timestamp(at){
 require(typeof at==='string'&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,3})?Z$(?![\s\S])/.test(at)&&at>='1900-01-01');
 let t=new Date(at);require(Number.isFinite(t.getTime())&&t.toISOString().slice(0,19)===at.slice(0,19));return at
}
function fetch(v){
 fields(v,['platform','reply_url','source_url','source_kind','http_status','public_observation','reply']);let platform=v.platform;require(PLATFORMS.includes(platform));
 let req=direct(platform,text(v.reply_url,2048)),src=text(v.source_url,2048),kind=v.source_kind;require(['public_api','public_html'].includes(kind));let status=v.http_status;require(status===null||(Number.isInteger(status)&&status>=100&&status<=599));let pub=nullable(v.public_observation),reasons=[];
 if(!['github','dev'].includes(platform))reasons.push('unverified_public_read_path');if(!req)reasons.push('invalid_direct_reply_url');if(pub!==true)reasons.push('public_observation_unconfirmed');if(status!==200)reasons.push('http_read_unconfirmed');
 let verified=false;if(req){if(kind==='public_html'){let x=direct(platform,src);verified=!!(x&&x.reply_url===req.reply_url)}
 else if(platform==='github'){let m=src.match(/^https:\/\/api\.github\.com\/repos\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/issues\/comments\/([0-9]{1,20})$/);verified=!!(m&&req.thread_id&&req.thread_id.startsWith(m[1].toLowerCase()+'/'+m[2].toLowerCase()+'/')&&m[3]===req.reply_id&&!req.thread_id.includes('/discussions/'));let collection=src.match(/^https:\/\/api\.github\.com\/repos\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/issues\/([0-9]{1,20})\/comments$/);verified=verified||!!(collection&&req.thread_id===collection[1].toLowerCase()+'/'+collection[2].toLowerCase()+'/issues/'+collection[3])}
 else if(platform==='dev')verified=src==='https://dev.to/api/comments/'+req.reply_id}
 if(!verified)reasons.push('source_reply_link_mismatch');
 let out=null;if(v.reply===null)reasons.push('reply_content_unavailable');else{
 let r=v.reply;fields(r,['reply_id','author','content','created_at','parent_title','parent_url']);let rid=text(r.reply_id,160),author=text(r.author,128),content=text(r.content,32768),parent_title=text(r.parent_title,512),parent_url=text(r.parent_url,2048);
 if(!req||rid!==req.reply_id)reasons.push('reply_id_mismatch');let parent=spliturl(parent_url);let ok=!!(parent&&Object.keys(parent[2]).length===0&&!parent[3]&&((platform==='github'&&req&&parent[0]==='github.com'&&parent[1].toLowerCase()==='/'+req.thread_id)||(platform==='dev'&&parent[0]==='dev.to'&&/^\/[A-Za-z0-9_-]{1,64}\/[A-Za-z0-9_-]{1,200}$/.test(parent[1]))));
 if(!ok)reasons.push('parent_context_unconfirmed');let at=r.created_at;if(at!==null)timestamp(at);else reasons.push('exact_timestamp_unavailable');
 if(!reasons.some(x=>!['exact_timestamp_unavailable','http_read_unconfirmed'].includes(x))&&(status===null||status===200))out={reply_id:rid,author,content,created_at:at,parent_title,parent_url};
 }
 return seal({platform,status:reasons.length?'HOLD':'OBSERVATION_READY',reasons,reply:out,reply_url:req?req.reply_url:null,source_scope:'caller_supplied_public_observation_only',network_fetch_performed:false})
}
export function run(id,v){require(Object.hasOwn(IDS,id));return {[EXTRACT]:extract,[FETCH]:fetch}[id](v)}
export function describe(id){require(Object.hasOwn(IDS,id));return {id,name:IDS[id],description:IDS[id],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded notification or public observation',output:'advisory direct-link candidate or canonical reply'},capabilities:Object.fromEntries(['file','network','env','time','random','state'].map(k=>[k,false])),backend:'javascript',extra_llm_calls:0}}
