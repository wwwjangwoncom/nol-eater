// Native JavaScript implementation of the five offline secondary contracts.
// JSON only: no filesystem, external networking, services, subprocesses or LLM.
import {pyHash,pyFloat,pyFloatText} from './automation_js_canonical.mjs';

export const IDS={
 'daily.midnight_stats.v1':'Validate date/counters and create a deterministic daily journal',
 'deals.board_html.v1':'Filter supplied deals by eligibility, radius and date; return escaped HTML',
 'briefing.rank_pack.v1':'Deduplicate exact source/ID and rank by due date and priority',
 'customs.shipment_verify.v1':'Compare hashed shipment evidence and document readiness',
 'patec.outro_contact_check.v1':'Check supplied contact strings in outro and description; no OCR or external contact verification'
};
const check=(c,m='Invalid bounded input')=>{if(!c)throw Error(m)};
const own=(o,k)=>Object.hasOwn(o,k);
const exact=(o,req,opt=[])=>check(o!==null&&typeof o==='object'&&!Array.isArray(o)&&req.every(k=>own(o,k))&&Object.keys(o).every(k=>req.includes(k)||opt.includes(k)),'Unexpected or missing fields');
const plen=x=>Array.from(x).length;
const trim=x=>x.replace(/^[\p{White_Space}\x1c-\x1f]+|[\p{White_Space}\x1c-\x1f]+$/gu,'');
const txt=(x,max=256)=>{check(typeof x==='string'&&trim(x)&&plen(x)<=max&&!/[\x00-\x1f\x7f]/.test(x),'Invalid text');return trim(x)};
const arr=(x,max=500)=>{check(Array.isArray(x)&&x.length<=max,'Invalid bounded array');return x};
const num=x=>typeof x==='number'&&Number.isFinite(x);
const count=x=>{check(Number.isSafeInteger(x)&&x>=0,'Invalid count');return x===0?0:x};
const boolean=x=>{check(typeof x==='boolean','Invalid boolean');return x};
const day=x=>{check(typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='1900-01-01','Invalid KST date');const t=Date.parse(x+'T00:00:00Z');check(Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===x,'Invalid calendar date');return t/86400000};
const digest=x=>typeof x==='string'&&x.length===64&&/^[a-f0-9]{64}$/.test(x);
const seal=(v,key='result_sha256')=>({...v,[key]:pyHash(v)});
function cpCmp(a,b){const x=Array.from(a),y=Array.from(b);for(let i=0;i<Math.min(x.length,y.length);i++){const d=x[i].codePointAt(0)-y[i].codePointAt(0);if(d)return d}return x.length-y.length}
// Match the bounded Python urlsplit contract, without browser URL normalization.
// No percent-decoding, path normalization, hostname lookup, or outbound request.
function parsedUrl(s){
 const m=/^([A-Za-z]+):\/\/([^/?#]+)([^?#]*)(?:\?([^#]*))?(?:#(.*))?$/su.exec(s);
 if(!m||m[2].includes('@'))return null;
 const authority=/^([A-Za-z0-9.-]+)(?::([0-9]*))?$/.exec(m[2]);
 if(!authority)return null;
 const port=authority[2]?Number(authority[2]):0;
 if(!Number.isInteger(port)||port<0||port>65535)return null;
 return {scheme:m[1].toLowerCase(),host:authority[1].toLowerCase(),port,path:m[3],query:m[4]||'',fragment:m[5]||''};
}
function https(v){
 v=txt(v,2048);check(!/[\p{White_Space}\x1c-\x1f\\]/u.test(v),'Unsafe HTTPS URL');const u=parsedUrl(v);
 check(u&&u.scheme==='https','Unsafe HTTPS URL');
 return 'https://'+u.host+(u.port&&u.port!==443?':'+u.port:'')+(u.path||'/')+(u.query?'?'+u.query:'')+(u.fragment?'#'+u.fragment:'');
}
const label=d=>d===null?'No due date':d===0?'D-day':d<0?'D+'+(-d):'D-'+d;
const htmlEsc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#x27;'}[c]));
function midnight(v){
 exact(v,['date','github','tests','developers_responded']);day(v.date);const g=v.github;exact(g,['repo','stars','forks','issues']);const repo=txt(g.repo);check(/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo),'Invalid repository name');
 const github={repo,stars:count(g.stars),forks:count(g.forks),issues:count(g.issues)};exact(v.tests,['passed','failed']);const tests={passed:count(v.tests.passed),failed:count(v.tests.failed)};count(tests.passed+tests.failed);
 const developers=[...new Set(arr(v.developers_responded).map(z=>{const x=txt(z,128).replace(/^@/,'').toLowerCase();check(/^[a-z0-9_.-]{1,128}$/.test(x),'Invalid developer handle');return x}))].sort(cpCmp);
 const journal='## '+v.date+'\n- GitHub: '+repo+' | stars '+github.stars+' | forks '+github.forks+' | issues '+github.issues+'\n- Tests: '+tests.passed+' passed / '+tests.failed+' failed\n- Developers responded: '+developers.length+'\n';
 return seal({date:v.date,stats:{github,tests,developers_responded:developers,developers_responded_count:developers.length},verified:true,github,tests,developers_responded:developers,developers_responded_count:developers.length,stats_verified:true,verification_scope:'supplied fields validated; source facts not independently verified',journal_template:journal,drip_line:''});
}
function dealBoard(v){
 exact(v,['today','deals'],['radius_km']);const today=day(v.today),radius=own(v,'radius_km')?v.radius_km:5;check(num(radius)&&radius>0&&radius<=5,'Invalid radius');
 const rows=[],seen=new Set(),excluded=[];
 for(const d of arr(v.deals)){
  exact(d,['id','title','carrier','done','distance_km','location_tag','url'],['starts','expires','due']);
  const id=txt(d.id,128);check(!seen.has(id),'Duplicate deal ID');seen.add(id);
  const title=txt(d.title,512),location_tag=txt(d.location_tag),url=https(d.url);
  check(own(d,'expires')!==own(d,'due'),'Exactly one expiry date required');const expiry=own(d,'expires')?d.expires:d.due,end=day(expiry),start=own(d,'starts')?day(d.starts):null;check(start===null||start<=end,'Invalid deal interval');
  const carrier=txt(d.carrier,64).replace(/[\p{White_Space}\x1c-\x1f]+/gu,'').toUpperCase();check(['LGU+','ALL','NONE','SKT','KT','SKT/KT','KT/SKT'].includes(carrier),'Unknown carrier');
  const done=boolean(d.done),distance=d.distance_km;check(num(distance)&&distance>=0,'Invalid distance');const reasons=[];
  if(['SKT','KT','SKT/KT','KT/SKT'].includes(carrier))reasons.push('carrier_ineligible');
  if(distance>radius)reasons.push('outside_radius');
  if(!done&&end<today)reasons.push('expired');if(!done&&start!==null&&start>today)reasons.push('not_started');
  if(reasons.length){excluded.push({id,reason:reasons[0],reasons});continue}
  const dd=end-today;rows.push({id,title,carrier,starts:d.starts??null,expires:expiry,done,distance_km:pyFloat(distance),location_tag,url,dday:dd,d_day:dd,day_label:label(dd)});
 }
 rows.sort((a,b)=>Number(a.done)-Number(b.done)||a.d_day-b.d_day||cpCmp(a.id,b.id));
 const articles=rows.map(r=>'<article class="item"><h2>'+htmlEsc(r.title)+'</h2><p>'+htmlEsc(r.location_tag)+' · '+htmlEsc(pyFloatText(Number(r.distance_km)))+' km · '+htmlEsc(r.carrier)+'</p><p>'+htmlEsc(r.done?'Done':r.day_label)+' · '+htmlEsc(r.expires)+'</p><a class="detail-btn" href="'+htmlEsc(r.url)+'">상세 보기 ↗</a></article>').join('');
 const page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Deals</title><style>.detail-btn{display:inline-block;background:#187b42;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none}.item{padding:12px;margin:8px 0;border:1px solid #ddd}</style><main><h1>Deals · '+htmlEsc(v.today)+'</h1>'+articles+'</main></html>';
 return seal({today:v.today,radius_km:own(v,'radius_km')?pyFloat(radius):radius,visible_count:rows.length,cards:rows,excluded,exclusions:excluded,html:page});
}
function briefing(v){
 exact(v,['today','items']);const today=day(v.today),priorities={high:0,normal:1,low:2},by=new Map(),duplicates=[];
 for(const d of arr(v.items)){
  exact(d,['source','id','title','due','url','priority']);const source=txt(d.source,32);check(['mail','calendar','notion','todo'].includes(source),'Unknown source');
  const id=txt(d.id,128);let priority=d.priority;if(typeof priority==='string')check(own(priorities,priority),'Invalid priority');else{check(Number.isSafeInteger(priority)&&priority>=0&&priority<=100,'Invalid priority');priority=priority===0?0:priority}
  const dd=d.due===null?null:day(d.due)-today,row={source,id,title:txt(d.title,512),due:d.due,url:https(d.url),priority,dday:dd,d_day:dd,day_label:label(dd)},k=JSON.stringify([source,id]);
  if(by.has(k)){check(pyHash(by.get(k))===pyHash(row),'Conflicting duplicate source/ID');duplicates.push({source,id})}else by.set(k,row);
 }
 const prior=r=>typeof r.priority==='string'?priorities[r.priority]:r.priority;
 const values=[...by.values()],rows=[...values].sort((a,b)=>Number(a.d_day===null)-Number(b.d_day===null)||(a.d_day??0)-(b.d_day??0)||prior(a)-prior(b)||cpCmp(a.source,b.source)||cpCmp(a.id,b.id));
 const ranked=rows.map((r,i)=>({...r,rank:i+1}));
 return seal({today:v.today,dedup_scope:'exact source/id only; cross-source similar titles remain distinct',input_count:v.items.length,unique_count:rows.length,deduped:values.map(({dday,d_day,day_label,...rest})=>rest),dropped_duplicates:duplicates,dropped_duplicates_count:duplicates.length,with_dday:values,ranked,cards_json:ranked,cards:ranked});
}
const COUNTRIES=new Set('AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW'.split(' '));
const country=(v,empty=true)=>typeof v==='string'&&(COUNTRIES.has(v)||empty&&v==='');
function events(v){
 for(const e of arr(v,100)){
  exact(e,['source_verified','carrier_code','waybill_sha256','shipment_event_sha256','document_evidence']);boolean(e.source_verified);check(typeof e.carrier_code==='string'&&/^[A-Z0-9_-]{1,16}$/.test(e.carrier_code)&&!/[\r\n]/.test(e.carrier_code),'Invalid carrier');
  check(['waybill_sha256','shipment_event_sha256'].every(k=>e[k]===null||digest(e[k])),'Invalid evidence digest');
  const d=e.document_evidence;if(d!==null){exact(d,['kind','origin','verified','linked_waybill_sha256']);check(['CI','CO'].includes(d.kind)&&country(d.origin,false)&&digest(d.linked_waybill_sha256),'Invalid document evidence');boolean(d.verified)}
 }
 return v;
}
function tokens(e){return e.source_verified?new Set([['w','waybill_sha256'],['e','shipment_event_sha256']].filter(([,k])=>e[k]!==null).map(([kind,k])=>[kind,e.carrier_code,e[k]].join(':'))):new Set()}
function customs(v){
 const fields=['has_ci','has_pl','has_co','has_biz_cert','subject_has_waybill'];exact(v,['tracking_events_a','tracking_events_b','dispatch_country','claimed_origin',...fields]);for(const k of fields)boolean(v[k]);check(country(v.dispatch_country)&&country(v.claimed_origin),'Invalid country');
 const a=events(v.tracking_events_a),b=events(v.tracking_events_b),all=[...a,...b],aTokens=new Set(a.flatMap(e=>[...tokens(e)])),bTokens=new Set(b.flatMap(e=>[...tokens(e)])),common=new Set([...aTokens].filter(t=>bTokens.has(t))),refs=new Map();
 for(const e of all)if(e.source_verified&&e.waybill_sha256){if(!refs.has(e.carrier_code))refs.set(e.carrier_code,new Set());refs.get(e.carrier_code).add(e.waybill_sha256)}
 const same=common.size>0&&[...refs.values()].every(x=>x.size<=1),origins=new Set();
 if(same)for(const e of all){const d=e.document_evidence;if(d&&d.verified&&e.source_verified&&e.waybill_sha256&&e.waybill_sha256===d.linked_waybill_sha256&&[...tokens(e)].some(t=>common.has(t))&&v['has_'+d.kind.toLowerCase()])origins.add(d.origin)}
 const origin=same&&v.claimed_origin&&origins.size===1&&origins.has(v.claimed_origin)?'verified':'unconfirmed_needs_ci',names=['CI','PL','CO','BIZ_CERT','SUBJECT_WAYBILL'];
 const missing_docs=fields.flatMap((k,i)=>!v[k]&&k!=='has_co'?[names[i]]:[]),optional_missing_docs=v.has_co?[]:['CO'];
 return seal({same_shipment:same,origin_status:origin,fta_applicable:false,fta_status:'unconfirmed_missing_eligibility_evidence',missing_docs,optional_missing_docs,ready_to_send:same&&origin==='verified'&&!missing_docs.length&&Boolean(v.dispatch_country),advisory_only:true,independent_document_verification:false,filing_performed:false,extra_llm_calls:0});
}
const CONTACTS=['phone','email','whatsapp','wechat','website'];
const clean=x=>trim(x.normalize('NFKC').replace(/\r\n?/g,'\n'));
const fold=x=>clean(x).split(/[\p{White_Space}\x1c-\x1f]+/u).join(' ').toLowerCase();
function phone(x){x=clean(x);if(!/^\+?[0-9() .-]+$/.test(x))return null;let digits=x.replace(/[^0-9]/g,'');if(digits.startsWith('82'))digits='82'+digits.slice(2).replace(/^0/,'');else if(digits.startsWith('0'))digits='82'+digits.slice(1);else if(!x.startsWith('+'))return null;return /^[1-9][0-9]{7,14}$/.test(digits)?digits:null}
function whatsapp(x){const m=/^(?:https?:\/\/)?(?:www\.)?wa\.me\/([0-9]+)\/?$/i.exec(clean(x));return phone(m?'+'+m[1]:x)}
const EMAIL="[a-z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\\.[a-z]{2,63}";
function email(x){x=fold(x);return new RegExp('^'+EMAIL+'$','i').test(x)?x:null}
function website(x){x=clean(x);if(!x||/[\p{White_Space}\x1c-\x1f\\]/u.test(x))return null;const u=parsedUrl(/^[A-Za-z]+:\/\//i.test(x)?x:'https://'+x);if(!u||!['http','https'].includes(u.scheme)||u.fragment)return null;const h=u.host.replace(/^www\./,'');if(!/^[a-z0-9.-]+\.[a-z]{2,63}$/.test(h))return null;return h+(u.port?':'+u.port:'')+u.path.replace(/\/+$/,'')+(u.query?'?'+u.query:'')}
const WA=/(?<![\p{L}\p{N}_])whats[\p{White_Space}\x1c-\x1f]*app(?![\p{L}\p{N}_])|왓츠앱|와츠앱/iu,WE=/(?<![\p{L}\p{N}_])we[\p{White_Space}\x1c-\x1f]*chat(?![\p{L}\p{N}_])|위챗/iu;
const splitlines=x=>x.split(/[\n\x0b\x0c\x1c-\x1e\u0085\u2028\u2029]/u);
function phoneTokens(x){const out=new Set();for(const m of x.matchAll(/(?<![\p{L}\p{N}_@.])(?:\+[1-9]|82|0)[0-9() .-]{7,30}(?![\p{L}\p{N}_])/gu)){const n=phone(trim(m[0]).replace(/[ .-]+$/,''));if(n)out.add(n)}return out}
function contactTokens(x){
 x=clean(x);
 const emailSet=new Set([...x.matchAll(new RegExp('(?<![A-Za-z0-9._%+-])'+EMAIL+'(?![a-z0-9.-])','gi'))].map(m=>email(m[0]))),
 websiteSet=new Set([...x.matchAll(/(?<![@a-z0-9.-])(?:https?:\/\/)?(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?::[0-9]+)?(?:\/[^\s<>"'|,;]*)?(?![a-z0-9.-])/gi)].map(m=>website(m[0].replace(/[.!?\])]+$/,'')))),
 wa=new Set([...x.matchAll(/(?<![a-z0-9.-])(?:https?:\/\/)?(?:www\.)?wa\.me\/([0-9]+)(?![a-z0-9/.-])/gi)].map(m=>phone('+'+m[1]))),
 ph=new Set(),lines=splitlines(x);
 const add=(dst,items)=>{for(const item of items)dst.add(item)};
 const stripWA=l=>l.replace(/(?:https?:\/\/)?(?:www\.)?wa\.me\/[0-9]+/gi,'');
 const stripped=x=>x.replace(/^[ :|-]+|[ :|-]+$/g,'');
 for(let i=0;i<lines.length;i++){
  const l=lines[i],m=l.match(WA);
  if(m){const tail=l.slice(m.index+m[0].length);add(wa,phoneTokens(tail));if(!stripped(tail))add(wa,phoneTokens(lines[i+1]||''));add(ph,phoneTokens(stripWA(l.slice(0,m.index))))}
  else if(!(i>0&&WA.test(lines[i-1])&&!stripped(lines[i-1].replace(WA,''))))add(ph,phoneTokens(stripWA(l)));
 }
 return {phone:ph,email:emailSet,website:websiteSet,whatsapp:wa,wechat:x};
}
function wechatPresent(x,w){
 if(/^(?:we[\p{White_Space}\x1c-\x1f]*chat|위챗)$/iu.test(w))return WE.test(x);
 const escaped=w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),re=new RegExp('(?<![\\p{L}\\p{N}_-])'+escaped+'(?![\\p{L}\\p{N}_-])','iu'),lines=splitlines(x);
 return lines.some((l,i)=>re.test(fold(l))&&WE.test(lines.slice(Math.max(0,i-1),i+2).join(' ')));
}
function outro(v){
 exact(v,['outro_text','description_text','required_contacts']);exact(v.required_contacts,CONTACTS);for(const k of ['outro_text','description_text'])check(typeof v[k]==='string'&&plen(v[k])<=32768,'Invalid text');
 const required={};
 for(const field of CONTACTS){
  let items=v.required_contacts[field];items=items===null||typeof items==='string'?[items]:arr(items,10);if(!items.length)items=[null];
  required[field]=items.map(item=>{if(item===null||typeof item==='string'&&!clean(item))return null;check(typeof item==='string'&&plen(item)<=300,'Invalid required contact');const norm=field==='wechat'?fold(item):({phone,email,whatsapp,website}[field])(item);check(Boolean(norm),'Malformed required contact');return norm});
 }
 const missing=text=>{const x=contactTokens(text);return CONTACTS.filter(f=>required[f].some(w=>w===null||!(f==='wechat'?wechatPresent(x[f],w):x[f].has(w))))};
 const a=missing(v.outro_text),b=missing(v.description_text);
 return seal({ok:!a.length&&!b.length,missing_in_outro:a,missing_in_description:b,advisory_only:true,independent_contact_verification:false,extra_llm_calls:0});
}
const RUN={'daily.midnight_stats.v1':midnight,'deals.board_html.v1':dealBoard,'briefing.rank_pack.v1':briefing,'customs.shipment_verify.v1':customs,'patec.outro_contact_check.v1':outro};
export function run(id,data){check(own(RUN,id),'Unknown node');return RUN[id](data)}
export function describe(id){check(own(IDS,id),'Unknown node');return {id,name:id,description:IDS[id],version:'1.0.0',universe:'NOL offline automation',ports:{input:'object',output:'object'},contracts:{input:'bounded supplied JSON',output:'advisory JSON'},capabilities:{file:false,network:false,env:false,time:false,random:false,state:false},backend:'javascript',extra_llm_calls:0}}
