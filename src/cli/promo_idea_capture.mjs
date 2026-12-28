// Native JS; caller supplies already-approved idea and draft content. No I/O.
import {createHash} from 'node:crypto';
import {pyHash,pyCanonical,pyStrip} from './automation_js_canonical.mjs';
const NODE='promo.idea_capture.v1';
export const IDS={[NODE]:'Capture an explicitly approved slogan in supplied drafts and a versioned promo pack'};
const TEXT_KEYS=['brand_voice_md','readme_md','profile_draft_md'], ART_KEYS=[...TEXT_KEYS,'promo_pack'], MANIFEST_KEYS=[...ART_KEYS,'change_log'];
const must=v=>{if(!v)throw Error('Invalid bounded approved promo input')};
const exact=(x,keys)=>must(x!==null&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k)));
const digest=x=>typeof x==='string'?createHash('sha256').update(x,'utf8').digest('hex'):pyHash(x);
const version=x=>{must(Number.isInteger(x)&&x>=0&&x<=10000);return x===0?0:x};
function safeText(x,max,empty=false){must(typeof x==='string'&&[...x].length<=max&&(empty||pyStrip(x))&&!/[\uD800-\uDFFF\x00]/u.test(x));return x}
function slogan(x){x=pyStrip(safeText(x,240).normalize('NFC'));must(!/[\x00-\x1f\x7f\u0085\u2028\u2029\u202a-\u202e\u2066-\u2069<>\\/@`\[\]]|\b(?:https?|ftp):|\b(?:api[_ -]?key|password|token|secret)\s*[:=]|\b[A-Za-z]:/i.test(x));return x}
function idea(x){exact(x,['ko','en']);return {ko:slogan(x.ko),en:slogan(x.en)}}
function ideaRow(x){const i=idea(x);return {id:'idea-'+digest(i),...i}}
function validatePack(p){exact(p,['schema','version','ideas']);must(p.schema==='nol-promo-pack/1');const v=version(p.version);must(Array.isArray(p.ideas)&&p.ideas.length<=1000);const seen=new Set(),rows=[];for(const x of p.ideas){exact(x,['id','ko','en']);const r=ideaRow({ko:x.ko,en:x.en});must(pyCanonical(r)===pyCanonical(x)&&!seen.has(r.id));seen.add(r.id);rows.push(r)}return [{schema:p.schema,version:v,ideas:rows},seen]}
function validateLog(x,v,seen){must(Array.isArray(x)&&x.length<=10000&&x.length===v);const rows=x.map((r,i)=>{exact(r,['version','idea_id','changed']);must(version(r.version)===i+1&&typeof r.idea_id==='string'&&seen.has(r.idea_id));const c=r.changed;must(Array.isArray(c)&&c.length&&c.every(k=>typeof k==='string'&&ART_KEYS.includes(k))&&c.length===new Set(c).size&&pyCanonical(c)===pyCanonical(ART_KEYS.filter(k=>c.includes(k)))&&c.includes('promo_pack'));return {version:i+1,idea_id:r.idea_id,changed:[...c]}});must(new Set(rows.map(r=>r.idea_id)).size===seen.size);return rows}
function appendIdea(text,row){const missing=['ko','en'].filter(k=>!text.includes(row[k]));if(!missing.length)return text;const sep=!text||text.endsWith('\n\n')?'':text.endsWith('\n')?'\n':'\n\n';return safeText(text+sep+'## Approved promo slogan\n'+missing.map(k=>'- '+k.toUpperCase()+': '+row[k]).join('\n')+'\n',32768,true)}
export function run(id,data){must(id===NODE);exact(data,['approved','idea','artifacts','change_log']);must(data.approved===true);const row=ideaRow(data.idea),a=data.artifacts;exact(a,ART_KEYS);const before=Object.fromEntries(TEXT_KEYS.map(k=>[k,safeText(a[k],32768,true)])),[pack,seen]=validatePack(a.promo_pack);before.promo_pack=pack;const log=validateLog(data.change_log,pack.version,seen),after=Object.fromEntries(TEXT_KEYS.map(k=>[k,appendIdea(before[k],row)])),changed=TEXT_KEYS.filter(k=>before[k]!==after[k]),existing=seen.has(row.id);let newLog;
 if(changed.length||!existing){must(pack.version<10000&&(existing||pack.ideas.length<1000));after.promo_pack={...pack,version:pack.version+1,ideas:existing?pack.ideas:[...pack.ideas,row]};changed.push('promo_pack');newLog=[...log,{version:after.promo_pack.version,idea_id:row.id,changed}]}
 else{after.promo_pack=pack;newLog=log}
 const old={...before,change_log:log},next={...after,change_log:newLog},manifest=MANIFEST_KEYS.map(k=>({artifact:k,changed:pyCanonical(old[k])!==pyCanonical(next[k]),before_sha256:digest(old[k]),after_sha256:digest(next[k])})),out={idea_id:row.id,status:changed.length?'updated':'unchanged',version:after.promo_pack.version,artifacts:after,change_log:newLog,change_manifest:manifest,advisory_only:true,external_actions:0,written:false,published:false,extra_llm_calls:0};return {...out,result_sha256:digest(out)};
}
export function describe(id){return {id,name:'Approved promo idea capture',description:IDS[id],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'explicit approval and supplied draft artifacts',output:'versioned advisory artifact plan'},capabilities:{file:false,network:false,env:false,time:false,random:false,state:false},backend:'javascript',extra_llm_calls:0}}
