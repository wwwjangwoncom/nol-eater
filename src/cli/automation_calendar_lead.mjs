// Independent JavaScript implementation of bounded calendar and lead contracts.
// Pure caller-supplied JSON, no network, scheduling, file access or publication.
import {isIP} from 'node:net';
import {pyHash,casefold,pyStrip,pyWhitespace} from './automation_js_canonical.mjs';
export const IDS={"calendar.event_check.v1":"Compare timezone-aware candidate with supplied calendar intervals","patec.lead_filter.v1":"Filter supplied sales leads with duplicate precedence and bounded normalization"};
function check(v,m='Invalid bounded input'){if(!v)throw Error(m)}
function exact(v,k){check(!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x)),'Unexpected or missing fields')}
function text(v,limit=4096){check(typeof v==='string'&&Array.from(v).length>0&&Array.from(v).length<=limit&&pyStrip(v)!==''&&!/[\x00-\x1f\x7f]/.test(v),'Invalid text');return v}
function array(v,max=1000){check(Array.isArray(v)&&v.length<=max,'Invalid bounded list');return v}
function norm(v){return pyStrip(casefold(v.normalize('NFKC'))).split(pyWhitespace).filter(Boolean).join(' ')}
function seal(v){return {...v,result_sha256:pyHash(v)}}
const floorDiv=(x,y)=>x>=0n?x/y:(x-y+1n)/y;
function moment(s){
 check(typeof s==='string','Expected timezone-aware ISO 8601 timestamp');const m=s.match(/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/);check(m,'Expected timezone-aware ISO 8601 timestamp');check(m[8]!=='-00:00','Unknown timezone offset');
 const y=+m[1],mo=+m[2],d=+m[3],h=+m[4],mi=+m[5],se=+m[6];check(y>=1&&y<=9999&&mo>=1&&mo<=12&&d>=1&&d<=31&&h<24&&mi<60&&se<60,'Invalid timestamp');
 const date=new Date(0);date.setUTCFullYear(y,mo-1,d);date.setUTCHours(h,mi,se,0);check(date.getUTCFullYear()===y&&date.getUTCMonth()===mo-1&&date.getUTCDate()===d,'Invalid timestamp');
 let offset=0;if(m[8]!=='Z'){const oh=+m[8].slice(1,3),om=+m[8].slice(4,6);check(oh<24&&om<60,'Invalid timezone offset');offset=(oh*60+om)*(m[8][0]==='-'?-1:1)}
 const micros=BigInt(date.getTime())*1000n+BigInt((m[7]??'').padEnd(6,'0'))-BigInt(offset)*60_000_000n; formatTime(micros);return micros;
}
function formatTime(v){const sec=floorDiv(v,1_000_000n),f=v-sec*1_000_000n;const d=new Date(Number(sec*1000n));check(Number.isFinite(d.getTime())&&d.getUTCFullYear()>=1&&d.getUTCFullYear()<=9999,'Invalid timestamp');return d.toISOString().slice(0,19)+(f?'.'+f.toString().padStart(6,'0'):'')+'Z'}
function event(v){exact(v,['title','start','end']);const title=norm(text(v.title,512)),start=moment(v.start),end=moment(v.end);check(start<end,'Event must have a positive interval');return {title,start,end}}
export function calendar(data){exact(data,['candidate','existing','prep_minutes']);const prep=data.prep_minutes;check(typeof prep==='number'&&Number.isInteger(prep)&&prep>=0&&prep<=10080,'Invalid preparation minutes');const {title,start,end}=event(data.candidate),duplicates=[],conflicts=[];for(const [i,row] of array(data.existing).entries()){const t=event(row);if(t.title===title&&t.start===start&&t.end===end)duplicates.push(i);if(start<t.end&&t.start<end)conflicts.push({index:i,overlap_start:formatTime(start>t.start?start:t.start),overlap_end:formatTime(end<t.end?end:t.end)})}return seal({has_duplicate:duplicates.length>0,duplicate_indices:duplicates,conflicts,prep_brief_at:formatTime(start-BigInt(prep)*60_000_000n),advisory_only:true})}
function percentKey(s){return s.replace(/\+/g,' ').replace(/(?:%[0-9a-fA-F]{2})+/g,m=>Buffer.from(m.replace(/%/g,''),'hex').toString('utf8'))}
function url(v){
 const value=pyStrip(text(v,2048));check(pyStrip(value)===value&&!value.split(pyWhitespace).slice(1).length&&!value.includes('\\'),'Invalid URL');
 const m=value.match(/^(https?):\/\/([^/?#]+)([^?#]*)(?:\?([^#]*))?(?:#.*)?$/i);check(m,'Invalid URL');const scheme=m[1].toLowerCase(),authority=m[2];check(!authority.includes('@'),'Invalid URL');
 const normNet=authority.replace(/[@:#?]/g,'').normalize('NFKC');if(normNet!==authority.replace(/[@:#?]/g,''))check(!/[/?#@:]/.test(normNet),'Invalid URL');
 let host,portRaw;if(authority.startsWith('[')){const b=authority.match(/^\[([^\]]+)\](?::(.*))?$/);check(b,'Invalid URL');host=b[1];check(isIP(host)===6||/^v[0-9A-Fa-f]+\..+$/.test(host),'Invalid URL');portRaw=b[2]}else{const a=authority.split(':');check(a.length<=2&&!/[\[\]]/.test(a[0]),'Invalid URL');host=a[0];portRaw=a[1]}
 check(host.length>0,'Invalid URL');const pct=host.indexOf('%');host=pct<0?host.toLowerCase():host.slice(0,pct).toLowerCase()+host.slice(pct);let port=null;if(portRaw!==undefined&&portRaw!==''){check(/^\d+$/.test(portRaw),'Invalid URL');port=Number(portRaw);check(Number.isSafeInteger(port)&&port>=0&&port<=65535,'Invalid URL')}
 if(host.includes(':'))host='['+host+']';const netloc=host+(port===null||(scheme==='https'&&port===443)||(scheme==='http'&&port===80)?'':':'+port);const query=(m[4]??'').split('&').filter(x=>x&&!casefold(percentKey(x.split('=')[0])).startsWith('utm_')).join('&');return scheme+'://'+netloc+(m[3]??'').replace(/\/+$/,'')+(query?'?'+query:'');
}
const PREFIX=/^(?:(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사)\s*)+/;
const SUFFIX=/(?:\s*(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사|股份有限公司|有限责任公司|有限公司)|(?:[\s,]+)(?:co\.?\s*,?\s*ltd\.?|limited|ltd\.?|incorporated|inc\.?|llc|plc|gmbh|ag|corp\.?|corporation|s\.a\.))$/;
const trimCompany=v=>v.replace(/^[ ,]+|[ ,]+$/g,'');
function company(v){let s=trimCompany(norm(text(v,512)).replace(PREFIX,''));for(;;){const n=trimCompany(s.replace(SUFFIX,''));if(n===s)break;s=n}check(s.length>0,'Invalid normalized company');return s}
export function leads(data){exact(data,['candidates','seen_urls','seen_companies','mute_keywords']);const seenUrl=new Set(array(data.seen_urls).map(url)),seenCompany=new Set(array(data.seen_companies).map(company)),keywords=[...new Set(array(data.mute_keywords).map(k=>norm(text(k,256))))];const fresh=[],duplicate=[],muted=[];for(const [i,row] of array(data.candidates).entries()){exact(row,['company','url','title','spec']);const cn=company(row.company),u=url(row.url),title=text(row.title),spec=row.spec;check(typeof spec==='string'&&Array.from(spec).length<=4096&&!/[\x00-\x1f\x7f]/.test(spec),'Invalid spec');const reasons=[];if(seenUrl.has(u))reasons.push('url');if(seenCompany.has(cn))reasons.push('company');seenUrl.add(u);seenCompany.add(cn);if(reasons.length){duplicate.push({index:i,reason:'duplicate',matched_on:reasons,candidate:row});continue}const fields=[norm(row.company),norm(title),norm(spec)],matches=keywords.filter(w=>fields.some(f=>f.includes(w)));if(matches.length){muted.push({index:i,reason:'mute_keyword',matched_keywords:matches,candidate:row});continue}fresh.push(row)}return seal({new_leads:fresh,skipped_duplicates:duplicate,skipped_muted:muted,advisory_only:true})}
export function run(id,data){check(Object.hasOwn(IDS,id),'Unknown node');return id==='calendar.event_check.v1'?calendar(data):leads(data)}
export function describe(id){check(Object.hasOwn(IDS,id),'Unknown node');return {id,description:IDS[id],version:'1.0.0',backend:'js-automation',capabilities:{file:false,network:false,llm:false,state:false}}}
