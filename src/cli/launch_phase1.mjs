// Release phase 1; supplied read-only evidence only, no network, state, or posting.
import {createHash} from 'node:crypto';
import {pyCanonical,pyHash} from './automation_js_canonical.mjs';
const ASSET='release.asset_pack.v1',FACTS='release.facts_verify.v1',TEXT='social.text_weight_check.v1',LIVE='social.verify_live.v1';
export const IDS={[ASSET]:'Check supplied asset manifest and media evidence',[FACTS]:'Check supplied release facts and receipts',[TEXT]:'Conservative social text preflight',[LIVE]:'Check supplied read-only publication receipts'};
const POLICY='da2fec7663039fba7841823707057dcc7af8eefb62e47d8b932653778773ee7d',HEX=/^[a-f0-9]{64}$/,COMMIT=/^[a-f0-9]{40}$/,IDENT=/^[A-Za-z0-9_.-]{1,80}$/;
const MIN=946684800000,MAX=253402300799999;
const URL=String.raw`https?://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?`;
const req=v=>{if(!v)throw Error('Invalid launch phase-1 input')};
const ex=(o,ks)=>req(o!==null&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===ks.length&&ks.every(k=>Object.hasOwn(o,k)));
function text(x,limit=32768,empty=false){req(typeof x==='string'&&[...x].length<=limit&&(empty||x.length>0)&&!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]|\x00/u.test(x));return x}
function pat(x,p){req(typeof x==='string'&&p.exec(x)?.[0]===x);return x}
function num(x,l,h){req(Number.isSafeInteger(x)&&x>=l&&x<=h);return x===0?0:x}
function bool(x){req(typeof x==='boolean');return x}
function seq(x,n){req(Array.isArray(x)&&x.length<=n);return x}
const sha=x=>createHash('sha256').update(x,'utf8').digest('hex');
function done(x){x={...x,scope:'supplied_evidence_only',advisory_only:true,external_actions:0,extra_llm_calls:0};return {...x,result_sha256:pyHash(x)}}
const status=rs=>rs.some(r=>r.startsWith('fail:'))?'fail':rs.length?'hold':'pass';
function pathSafe(x){x=pat(x,/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+){0,20}$/);req(x.length<=240&&x.split('/').every(p=>!p.startsWith('.')&&!p.endsWith('.')&&!/^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/.test(p.toUpperCase().split('.')[0])));return x}
const lexical=(a,b)=>a<b?-1:a>b?1:0;
function assets(d){
 ex(d,['items']);let rows=[],seen=new Set(),all=[];
 for(const a of seq(d.items,100)){
  ex(a,['path','kind','drive_id','expected_sha256','expected_size','observed']);
  const p=pathSafe(a.path);req(!seen.has(p.toLowerCase()));seen.add(p.toLowerCase());
  const kind=a.kind;req(['file','image','video'].includes(kind));const eid=pat(a.expected_sha256,HEX),size=num(a.expected_size,1,1e12),drive=a.drive_id;req(drive===null||typeof drive==='string'&&/^[A-Za-z0-9_-]{10,128}$/.exec(drive)?.[0]===drive);
  const o=a.observed,rs=[];let probe=null,frames=[],obs=null;
  if(o===null)rs.push('hold:no_observed_bytes');
  else{
   ex(o,['sha256','size','probe','frames']);obs=pat(o.sha256,HEX);const actual=num(o.size,1,1e12);
   if(obs!==eid)rs.push('fail:sha256_mismatch');if(actual!==size)rs.push('fail:size_mismatch');
   const pr=o.probe,fr=seq(o.frames,32);
   if(kind==='file')req(pr===null&&!fr.length);
   else if(pr===null){req(!fr.length);rs.push('hold:no_media_probe')}
   else{
    ex(pr,['source_sha256','width','height','duration_ms','video_streams','audio_streams']);
    const ps=pat(pr.source_sha256,HEX),w=num(pr.width,1,32768),h=num(pr.height,1,32768),duration=num(pr.duration_ms,0,604800000),v=num(pr.video_streams,0,128),au=num(pr.audio_streams,0,128);
    probe={source_sha256:ps,width:w,height:h,duration_ms:duration,video_streams:v,audio_streams:au};
    if(ps!==obs)rs.push('fail:probe_source_mismatch');if(!v||(kind==='video'&&!duration)||(kind==='image'&&duration!==0))rs.push('fail:invalid_media');
    if(kind==='image')req(!fr.length);let last=-1;
    for(const f of fr){ex(f,['source_sha256','at_ms','sha256']);const fs=pat(f.source_sha256,HEX),at=num(f.at_ms,0,604800000),fh=pat(f.sha256,HEX);req(at>last);last=at;if(fs!==obs||at>=duration)rs.push('fail:invalid_frame_evidence');frames.push({source_sha256:fs,at_ms:at,sha256:fh})}
    if(kind==='video'&&!frames.length)rs.push('hold:no_frame_evidence')
   }
  }
  all.push(...rs);rows.push({path:p,kind,expected_sha256:eid,expected_size:size,observed_sha256:obs,probe,frames,status:status(rs),reasons:rs,next_action:o===null&&drive?'authorized_read_only_drive_download_and_local_probe':rs.some(x=>x.startsWith('hold:'))?'authorized_local_read_and_probe':null});
 }
 req(rows.length);rows.sort((a,b)=>lexical(a.path,b.path));return done({status:status(all),manifest:rows,manifest_sha256:pyHash(rows),downloads_performed:0,probes_performed:0})
}
function scalar(x){if(typeof x==='string')return text(x,256);if(typeof x==='boolean')return x;return num(x,-1e12,1e12)}
function parseJson(s){
 const result=JSON.parse(s);let i=0;
 const ws=()=>{while(i<s.length&&/[\t\n\r ]/.test(s[i]))i++};
 function string(){const start=i++;while(i<s.length){const c=s[i++];if(c==='\\'){i++;continue}if(c==='"')return JSON.parse(s.slice(start,i))}req(false)}
 function scan(depth){
  req(depth<=100);ws();
  if(s[i]==='"'){string();return}
  if(s[i]==='{'){i++;ws();const keys=new Set();if(s[i]==='}'){i++;return}while(true){ws();const k=string();req(!keys.has(k)&&!['__proto__','constructor','prototype'].includes(k));keys.add(k);ws();i++;scan(depth+1);ws();if(s[i++]==='}')return}}
  if(s[i]==='['){i++;ws();if(s[i]===']'){i++;return}while(true){scan(depth+1);ws();if(s[i++]===']')return}}
  while(i<s.length&&!/[\t\n\r ,}\]]/.test(s[i]))i++;
 }
 scan(0);return result
}
function facts(d){
 ex(d,['tag','expected_commit','observed_commit','documents','facts']);const tag=pat(d.tag,/^v[0-9]+(?:\.[0-9]+){1,2}$/),expected=pat(d.expected_commit,COMMIT),actual=d.observed_commit;
 if(actual!==null)pat(actual,COMMIT);const rs=[];
 if(actual===null)rs.push('hold:no_tag_readback');else if(actual!==expected)rs.push('fail:tag_commit_mismatch');
 const docs=d.documents;ex(docs,['readme','status']);const hashes={};
 for(const name of ['readme','status']){const x=docs[name];ex(x,['text','sha256']);const txt=text(x.text),h=pat(x.sha256,HEX);hashes[name]=sha(txt);if(h!==hashes[name])rs.push('fail:'+name+'_sha256_mismatch')}
 let rows=[],seen=new Set();
 for(const f of seq(d.facts,100)){
  ex(f,['id','document','statement','state','value','receipt']);const i=pat(f.id,IDENT);req(!seen.has(i));seen.add(i);const name=f.document;req(typeof name==='string'&&Object.hasOwn(docs,name));const statement=text(f.statement,500);req(!/[\r\n]/.test(statement));
  const state=f.state;req(['verified','hold','unverified'].includes(state));const v=scalar(f.value),receipt=f.receipt,rr=[];
  if(!docs[name].text.includes(statement))rr.push('fail:statement_not_in_document');
  if(state!=='verified'){if(!/\b(?:hold|unverified|not verified|not independently verified|reported only)\b/i.test(statement))rr.push('fail:missing_unverified_wording');req(receipt===null);rr.push('hold:unverified_fact')}
  else{
   if(receipt===null)rr.push('hold:no_fact_receipt');
   else{ex(receipt,['body','sha256']);const body=text(receipt.body,8192),rh=pat(receipt.sha256,HEX);if(sha(body)!==rh)rr.push('fail:receipt_sha256_mismatch');const ev=parseJson(body);ex(ev,['fact_id','value','source_commit','measured_at_ms']);const evv=scalar(ev.value),source=pat(ev.source_commit,COMMIT);num(ev.measured_at_ms,MIN,MAX);if(ev.fact_id!==i||pyCanonical(evv)!==pyCanonical(v)||source!==expected)rr.push('fail:receipt_fact_mismatch')}
   if(!statement.includes(String(v)))rr.push('fail:value_not_in_statement')
  }
  rs.push(...rr);rows.push({id:i,document:name,state,value:v,status:status(rr),reasons:rr})
 }
 req(rows.length);rows.sort((a,b)=>lexical(a.id,b.id));return done({status:status(rs),tag,expected_commit:expected,observed_commit:actual,document_sha256:hashes,facts:rows,reasons:rs,independent_source_verified:false})
}
function isolatedURL(tok){
 const re=new RegExp('^'+URL+'$');if(re.exec(tok)?.[0]!==tok||['.',',',')',']','!','?',';',':'].includes(tok.at(-1)))return false;
 const labels=tok.split('://')[1].split('/')[0].toLowerCase().split('.');
 return labels.length>=2&&['com','org','net','io','dev','co','edu','gov','kr','me','app','ai','tv'].includes(labels.at(-1))&&labels.every(a=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.exec(a)?.[0]===a)&&!/%(?![0-9a-fA-F]{2})/.test(tok)&&!['[',']','(',')'].some(c=>tok.includes(c))
}
function xWeight(s){
 s=s.normalize('NFC');let weight=0,urls=0,amb=false;
 const tokens=s.split(/([\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+)/u),urlRE=new RegExp('^'+URL+'$');
 for(const tok of tokens){
  if(isolatedURL(tok)){weight+=23;urls++;continue}
  if(/https?:\/\/|www\.|[A-Za-z0-9-]+\.[A-Za-z]{2,}/i.test(tok))amb=true;
  for(const c of tok){const n=c.codePointAt(0);if([0x200d,0x20e3,0xfe0e,0xfe0f].includes(n)||n>=0x1f3fb&&n<=0x1f3ff||n>=0x1f1e6&&n<=0x1f1ff||n>=0xe0020&&n<=0xe007f)amb=true;weight+=n<=4351||n>=8192&&n<=8205||n>=8208&&n<=8223||n>=8242&&n<=8247?1:2}
 }
 return [weight,urls,amb]
}
export function draftResidue(value){
 value=value.replace(/&(nbsp|ensp|emsp);/gi,' ').replace(/&#([xX][0-9a-fA-F]{1,6}|[0-9]{1,7});/g,(m,v)=>{const n=/^[xX]/.test(v)?parseInt(v.slice(1),16):parseInt(v,10);return (n>=32&&n<=126)||[9,10,13,160,8194,8195,12288].includes(n)?String.fromCodePoint(n):m});
 let out='';
 for(const ch of value.normalize('NFKC')){const n=ch.codePointAt(0);
  if([0xad,0x34f,0x61c,0xfeff].includes(n)||(n>=0x200b&&n<=0x200f)||(n>=0x202a&&n<=0x202e)||(n>=0x2060&&n<=0x206f)||(n>=0xfe00&&n<=0xfe0f)||ch==='*'||ch==='`')continue;
  if(/[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/u.test(ch))out+=' ';
  else if(ch>='A'&&ch<='Z')out+=ch.toLowerCase();
  else if((n>=0xc0&&n<=0x52f)||(n>=0x1e00&&n<=0x1eff))out+='a';
  else out+=ch;
 }
 out=out.replace(/https?:\/\/[^\s<>"'()[\]]+/gu,' ').replace(/_/g,' ');
 return /(?:^|[^a-z0-9])(?:pending +owner +review|owner +review +required|private +human +writing +brief|do +not +post|todo|tbd)(?:$|[^a-z0-9])|\[ *placeholder *\]/.test(out);
}

function socialText(d){
 ex(d,['platform','title','body','policy_sha256','ai_assisted','self_promotional']);const platform=d.platform;req(['x','peerlist','hashnode','dev','youtube'].includes(platform));
 const title=text(d.title,1000,true),body=text(d.body,32768,true),ai=bool(d.ai_assisted),promo=bool(d.self_promotional),p=pat(d.policy_sha256,HEX),rs=[];let m={};
 if(draftResidue(title)||draftResidue(body))rs.push("hold:forbidden_draft_residue");
 if(p!==POLICY)rs.push('hold:policy_snapshot_unrecognized');if(platform!=='youtube'&&!body.trim())rs.push('fail:empty_body');
 if(platform==='x'){const [w,n,amb]=xWeight(body);m={weighted_length:w,url_count:n,limit:280,weight_exact:!amb};if(amb)rs.push('hold:official_twitter_text_required');else if(w>280)rs.push('fail:x_weighted_length')}
 else if(platform==='peerlist'){const n=body.length;m={utf16_units:n,limit:480};if(n>480)rs.push('fail:peerlist_length')}
 else if(platform==='hashnode'){const stripped=body.replace(new RegExp('\\[[^\\]\\n]{1,500}\\]\\('+URL+'\\)','g'),'');const n=(stripped.match(/https?:\/\//gi)||[]).length;m={raw_url_count:n};if(n)rs.push('fail:hashnode_raw_url')}
 else if(platform==='dev'){
  const lines=body.replace(/\r\n/g,'\n').split('\n');let front=false,disclosed=false,badge=false;
  if(lines[0]==='---'&&lines.indexOf('---',1)>=1){const e=lines.indexOf('---',1);let fields=Object.create(null);
   for(const line of lines.slice(1,e)){const mt=/^([a-z_]+): (.{1,1000})$/.exec(line);if(!mt||mt[0]!==line||Object.hasOwn(fields,mt[1])){fields={};break}fields[mt[1]]=mt[2]}
   front=!!(fields.title&&fields.published==='false'&&fields.description&&/^[a-z0-9]+(?:, ?[a-z0-9]+){0,3}$/.exec(fields.tags||'')?.[0]===fields.tags&&Object.keys(fields).every(k=>['title','published','description','tags','canonical_url'].includes(k)));
   const content=lines.slice(e+1).join('\n');badge=/^\[AI-assisted\](?:\s|$)|^!\[AI-assisted\]\(/im.test(content);disclosed=badge&&!/\b(?:not|never|no)\s+AI[- ]assisted\b/i.test(content)
  }
  m={valid_frontmatter:front,ai_assisted_disclosed:disclosed,ai_assisted_badge:badge};if(!front)rs.push('fail:dev_frontmatter');if(ai&&!disclosed)rs.push('fail:dev_disclosure');if(ai&&promo)rs.push('hold:dev_ai_self_promotion_prohibited')
 }
 else{const t=title.length,n=Buffer.byteLength(body,'utf8');m={title_utf16_units:t,title_limit:100,description_utf8_bytes:n,description_limit:5000};if(!t||t>100)rs.push('fail:youtube_title_length');if(n>5000)rs.push('fail:youtube_description_length');if(/[<>]/.test(title+body))rs.push('fail:youtube_angle_brackets')}
 return done({platform,status:status(rs),metrics:m,reasons:rs,policy_sha256:p,publication_authorized:false})
}
function endpoint(p,url,target){
 url=text(url,2048);const t=text(target,128,true);
 if(p==='youtube'){pat(t,/^[A-Za-z0-9_-]{11}$/);req(url==='https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D'+t+'&format=json')}
 else if(p==='x_status'||p==='x_bio'){pat(t,/^[0-9]{1,25}$/);req(url==='https://api.x.com/2/'+(p==='x_status'?'tweets/':'users/')+t+(p==='x_status'?'?expansions=attachments.media_keys&media.fields=duration_ms,type':'?user.fields=description'))}
 else if(p==='dev')pat(url,/^https:\/\/dev\.to\/[A-Za-z0-9_-]+\/[A-Za-z0-9_-]+$/);
 else if(p==='hashnode')pat(url,/^https:\/\/[A-Za-z0-9-]+\.hashnode\.dev\/[A-Za-z0-9_-]+$/);
 else if(p==='github')pat(url,/^https:\/\/(?:github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/releases\/tag\/[A-Za-z0-9_.-]+|raw\.githubusercontent\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)+)$/);
 else req(false);
 req(!url.includes('/../')&&!url.includes('/./')&&!url.endsWith('/..')&&!url.endsWith('/.'));return url
}
function live(d){
 ex(d,['platform','url','target_id','expected_marker','expected_duration_ms','now_ms','max_age_ms','receipt']);const p=d.platform;req(['youtube','x_status','x_bio','dev','hashnode','github'].includes(p));const url=endpoint(p,d.url,d.target_id),marker=text(d.expected_marker,1000);let duration=d.expected_duration_ms;req(duration===null||p==='x_status');if(duration!==null)duration=num(duration,1,604800000);
 const now=num(d.now_ms,MIN,MAX),maxAge=num(d.max_age_ms,1,86400000),r=d.receipt,rs=[];let http=null,bodyHash=null,measured=null;
 if(r===null)rs.push('hold:no_readback');
 else{
  ex(r,['method','request_url','final_url','http_status','content_type','body','body_sha256','checked_at_ms','complete']);req(r.method==='GET');http=num(r.http_status,100,599);const body=text(r.body,32768,true);bodyHash=sha(body);
  if(r.request_url!==url||r.final_url!==url)rs.push('fail:request_or_redirect_mismatch');if(http!==200)rs.push('fail:http_not_200');if(!bool(r.complete))rs.push('hold:incomplete_body');if(bodyHash!==pat(r.body_sha256,HEX))rs.push('fail:body_sha256_mismatch');
  const age=now-num(r.checked_at_ms,MIN,MAX);if(age<0||age>maxAge)rs.push('hold:stale_or_future_receipt');const ct=text(r.content_type,128).split(';')[0].trim().toLowerCase();
  if(['youtube','x_status','x_bio'].includes(p)){
   if(ct!=='application/json')rs.push('fail:content_type');
   else if(http===200&&r.complete){
    const ev=parseJson(body);req(ev!==null&&typeof ev==='object'&&!Array.isArray(ev));
    if(p==='youtube'){if(ev.provider_name!=='YouTube'||ev.type!=='video'||ev.title!==marker||typeof ev.html!=='string'||!new RegExp('\\bsrc="https://www\\.youtube\\.com/embed/'+d.target_id+'(?=["?])').test(ev.html))rs.push('fail:youtube_identity')}
    else{
     const v=ev.data;if(Object.hasOwn(ev,'errors')&&(!Array.isArray(ev.errors)||ev.errors.length)||!v||typeof v!=='object'||Array.isArray(v)||v.id!==d.target_id||v[p==='x_status'?'text':'description']!==marker)rs.push('fail:x_identity');
     else if(duration!==null){const keys=v.attachments?.media_keys,media=ev.includes?.media;if(Array.isArray(keys)&&Array.isArray(media)){const videos=media.filter(x=>x&&typeof x==='object'&&!Array.isArray(x)&&keys.includes(x.media_key)&&x.type==='video');if(videos.length===1&&Number.isSafeInteger(videos[0].duration_ms)&&videos[0].duration_ms>=1&&videos[0].duration_ms<=604800000)measured=videos[0].duration_ms}
      if(measured!==duration)rs.push('fail:x_video_duration_mismatch')
     }
    }
   }
  }else{if(!['text/html','text/plain','text/markdown','application/octet-stream'].includes(ct))rs.push('fail:content_type');if(r.complete&&!body.includes(marker))rs.push('fail:expected_marker_missing')}
 }
 return done({platform:p,status:status(rs),http_status:http,body_sha256:bodyHash,observed_duration_ms:measured,reasons:rs,live_fetch_performed:false,independent_live_verified:false,publication_authorized:false})
}
export function run(id,d){req(Object.hasOwn(IDS,id));return ({[ASSET]:assets,[FACTS]:facts,[TEXT]:socialText,[LIVE]:live})[id](d)}
export function describe(id){return {id,name:id,description:IDS[id],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded supplied evidence',output:'advisory preflight decision and deterministic hash'},capabilities:{file:false,network:false,env:false,time:false,random:false,state:false},backend:'javascript',extra_llm_calls:0}}

