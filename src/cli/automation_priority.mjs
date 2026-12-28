/** Actual JavaScript algorithms corresponding to the pinned Python gate contracts. */
import {casefold,pyStrip} from './automation_js_canonical.mjs';
export const IDS={
 'notion.poll_diff.v1':'New and edited Notion rows matched to explicitly selected speakers',
 'radar.metrics_diff.v1':'Positive GitHub/HN metric changes with optional KST rest window',
 'mail.triage_filter.v1':'Exact-address and reply-aware message filtering',
 'slack.thread_diff.v1':'Exact decimal Slack timestamp cursor with self-message exclusion'
};
function req(x,msg){if(!x)throw Error(msg)}
function obj(x){return x!==null&&typeof x==='object'&&!Array.isArray(x)}
function fields(x,required,optional=[]){req(obj(x)&&required.every(k=>Object.hasOwn(x,k))&&Object.keys(x).every(k=>required.includes(k)||optional.includes(k)),'Unexpected or missing fields')}
function text(x,label,max=4096,empty=false){req(typeof x==='string'&&Array.from(x).length<=max&&(empty||!!pyStrip(x))&&!/[\x00-\x08\x0b-\x1f]/u.test(x),'Invalid '+label);return x}
function arr(x,label,max=1000){req(Array.isArray(x)&&x.length<=max,'Invalid '+label);return x}
function integer(x){req(Number.isSafeInteger(x)&&x>=0,'Invalid nonnegative metric');return x}
function flag(x){req(typeof x==='boolean','Rest and message flags must be boolean');return x}
const ISO=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/;
const floorDiv=(a,b)=>a>=0n?a/b:(a-b+1n)/b;
function timestamp(x){
 text(x,'ISO timestamp',64);const m=ISO.exec(x);req(m,'Timezone-aware ISO timestamp required');
 const [,yy,mm,dd,hh,mi,ss,fr='',tz]=m;const [y,mo,d,h,min,s]=[yy,mm,dd,hh,mi,ss].map(Number);
 req(y>=1&&y<=9999&&mo>=1&&mo<=12&&d>=1&&d<=31&&h<=23&&min<=59&&s<=59,'Invalid ISO timestamp');
 const date=new Date(0);date.setUTCFullYear(y,mo-1,d);date.setUTCHours(h,min,s,0);
 req(date.getUTCFullYear()===y&&date.getUTCMonth()===mo-1&&date.getUTCDate()===d,'Invalid ISO timestamp');
 const offset=tz==='Z'?0:(tz[0]==='-'?-1:1)*(Number(tz.slice(1,3))*60+Number(tz.slice(4,6)));
 req(Math.abs(offset)<1440,'Invalid ISO timestamp');const u=BigInt(date.getTime())*1000n+BigInt(fr.padEnd(6,'0'))-BigInt(offset)*60000000n;
 const utcDate=new Date(Number(floorDiv(u,1000n)));req(utcDate.getUTCFullYear()>=1&&utcDate.getUTCFullYear()<=9999,'Invalid ISO timestamp');return {u,offset,h}
}
function utcText(u){const ms=floorDiv(u,1000n),sec=floorDiv(u,1000000n);return new Date(Number(ms)).toISOString().slice(0,19)+'.'+String(u-sec*1000000n).padStart(6,'0')+'Z'}
function restState(data,required=false){const rest=flag(Object.hasOwn(data,'rest')?data.rest:false),now=data.now_kst;req(!(required||rest)||now!==undefined&&now!==null,'now_kst is required');if(now===undefined||now===null)return false;const d=timestamp(now);req(d.offset===540,'now_kst must use +09:00');return rest&&d.h<5}
function notion(data){
 fields(data,['rows','seen','speakers'],['now_kst','rest']);if(data.now_kst!==undefined&&data.now_kst!==null)req(typeof data.now_kst==='string'&&data.now_kst.endsWith('+09:00'),'now_kst must use +09:00');const suppressed=restState(data),speakers=arr(data.speakers,'speakers',100);for(const s of speakers)text(s,'speaker',256);req(new Set(speakers).size===speakers.length,'Duplicate speaker');
 req(obj(data.seen)&&Object.keys(data.seen).length<=10000,'Invalid seen map');const previous=new Map();for(const [key,stamp] of Object.entries(data.seen)){text(key,'seen ID',256);previous.set(key,timestamp(stamp).u)}
 const next_seen=Object.assign(Object.create(null),data.seen),changes=[],ids=new Set();
 for(const row of arr(data.rows,'rows')){
  fields(row,['id','speaker','last_edited_time','title','status','detail']);const id=text(row.id,'row ID',256);req(!ids.has(id),'Duplicate row ID');ids.add(id);
  text(row.speaker,'speaker',256);text(row.title,'title',512,true);text(row.status,'status',256,true);text(row.detail,'detail',32768,true);const updated=timestamp(row.last_edited_time).u;
  if(!speakers.includes(row.speaker))continue;if(!previous.has(id)||updated>previous.get(id)){changes.push({kind:previous.has(id)?'edited':'new',row:{...row}});if(!suppressed)next_seen[id]=utcText(updated)}
 }
 return {changes,next_seen,should_fire:!!changes.length&&!suppressed,rest_suppressed:!!changes.length&&suppressed}
}
function metrics(data){
 fields(data,['prev','curr','now_kst'],['rest']);const suppressed=restState(data,true),keys=['stars','forks','issues','watchers'];
 function count(x){fields(x,['github','hn_karma']);fields(x.github,keys);return Object.fromEntries([...keys.map(k=>[k,integer(x.github[k])]),['hn_karma',integer(x.hn_karma)]])}
 const p=count(data.prev),c=count(data.curr),deltas=Object.fromEntries([...keys,'hn_karma'].map(k=>[k,c[k]-p[k]])),increased=Object.keys(deltas).filter(k=>deltas[k]>0);
 return {deltas,increased,should_fire:!!increased.length&&!suppressed,rest_suppressed:!!increased.length&&suppressed}
}
const ADDRESS=/^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$/;
function address(x){let v=pyStrip(text(x,'sender address',512));req(!/[\r\n\t]/.test(v),'Invalid sender address');if(/[<>]/.test(v)){const m=/^[^<>]*<([^<>]+)>$/.exec(v);req(m&&!/[@,;]/.test(v.split('<',1)[0]),'Invalid sender address');v=pyStrip(m[1])}req(ADDRESS.test(v),'Invalid sender address');const [local,domain]=v.split('@');req(local.length<=64&&!local.startsWith('.')&&!local.endsWith('.')&&!local.includes('..'),'Invalid sender address');return local+'@'+domain.toLowerCase()}
const word=(s,pattern)=>new RegExp('(?<![\\p{L}\\p{N}_])(?:'+pattern+')(?![\\p{L}\\p{N}_])','u').test(casefold(s));
function triage(data){
 fields(data,['messages','important_senders','mute_keywords']);const important=new Set(arr(data.important_senders,'important senders',300).map(address)),muted=arr(data.mute_keywords,'mute keywords',300).map(k=>casefold(pyStrip(text(k,'mute keyword',256)))),passed=[],blocked=[],ids=new Set();
 for(const m of arr(data.messages,'messages')){
  fields(m,['id','sender','subject','labels','is_reply']);const id=text(m.id,'message ID',256);req(!ids.has(id),'Duplicate message ID');ids.add(id);
  const sender=address(m.sender),subject=text(m.subject,'subject',2048,true),labels=arr(m.labels,'labels',100).map(l=>casefold(pyStrip(text(l,'label',128)))),reply=flag(m.is_reply),local=sender.split('@')[0].split('+')[0].toLowerCase();let reason,keep=false;
  if(important.has(sender)){reason='important_sender';keep=true}else if(reply){reason='reply';keep=true}else if(muted.some(k=>[casefold(sender),casefold(subject),...labels].some(term=>term.includes(k))))reason='mute_keyword';else if(['noreply','no-reply','no_reply','donotreply','do-not-reply','do_not_reply'].includes(local))reason='no_reply_sender';else if(/(?:^|[._-])(?:notification|notifications|notify)(?:$|[._-])/.test(local))reason='notification_sender';else if(labels.some(l=>['newsletter','newsletters','category_updates_newsletter'].includes(l))||word(subject,'newsletter'))reason='newsletter';else if(labels.some(l=>['category_promotions','promotions','promotion','promo','promotional'].includes(l))||word(subject,'promotions?|promotional|promo'))reason='promotion';else reason='unimportant';
  (keep?passed:blocked).push({id,sender,subject,labels:[...m.labels],is_reply:reply,reason})
 }return {passed,blocked,should_fire:!!passed.length}
}
function decimalTs(x){req(typeof x==='string'&&/^[0-9]{1,20}(?:\.[0-9]{1,18})?$/.test(x),'Invalid Slack decimal timestamp');const [a,b='']=x.split('.');return BigInt(a)*1000000000000000000n+BigInt(b.padEnd(18,'0'))}
function slack(data){
 fields(data,['messages','last_ts','self_user_id']);const last=decimalTs(data.last_ts);let highest=last,next_last_ts=data.last_ts;const self=text(data.self_user_id,'self user ID',256),seen=new Map(),fresh=[];
 for(const m of arr(data.messages,'messages')){fields(m,['ts','user','text']);const ts=decimalTs(m.ts),user=text(m.user,'user ID',256);text(m.text,'message text',32768,true);if(seen.has(ts)){const old=seen.get(ts);req(old.ts===m.ts&&old.user===m.user&&old.text===m.text,'Conflicting duplicate Slack timestamp');continue}seen.set(ts,m);if(ts>highest){highest=ts;next_last_ts=m.ts}if(ts>last&&user!==self)fresh.push([ts,{...m}])}
 fresh.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);return {new_messages:fresh.map(x=>x[1]),next_last_ts,should_fire:!!fresh.length}
}
export const run=(id,data)=>({'notion.poll_diff.v1':notion,'radar.metrics_diff.v1':metrics,'mail.triage_filter.v1':triage,'slack.thread_diff.v1':slack}[id])(data);
export const describe=id=>({id,description:IDS[id],version:'1.0.0',backend:'javascript-automation',capabilities:{file:false,network:false,llm:false,state:false}});
