import {pyHash as sha} from './automation_js_canonical.mjs';
export const NODE='agent.catalog_refresh_diff.v1';
export const IDS={[NODE]:'Compare supplied official CLI catalog snapshots, versions and shared quota groups'};
const PROVIDERS=['antigravity','codex','claude','gemini'];
const SOURCES={antigravity:'agy_models',codex:'codex_app_server',claude:'claude_official_metadata',gemini:'gemini_official_metadata'};
const req=x=>{if(!x)throw Error('Invalid bounded catalog snapshot')};
function exact(x,k){req(x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.split(' ').length&&k.split(' ').every(y=>Object.hasOwn(x,y)))}
function arr(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function flag(x){req(typeof x==='boolean');return x}
function tri(x){req(x===null||typeof x==='boolean');return x}
function integer(x,l=0,h=Number.MAX_SAFE_INTEGER){req(Number.isSafeInteger(x)&&x>=l&&x<=h);return x}
function mat(x,p){req(typeof x==='string'&&new RegExp('^(?:'+p+')$').exec(x)?.[0]===x);return x}
const token=x=>mat(x,'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}'),dig=x=>mat(x,'[a-f0-9]{64}'),opt=(x,f)=>x===null?null:f(x);
function en(x,a){req(typeof x==='string'&&a.includes(x));return x}
function snap(x,now){
 exact(x,'provider source observed_at binary_version binary_sha256 source_sha256 catalog_complete source_verified authenticated overage_disabled models quotas');
 const p=en(x.provider,PROVIDERS);req(x.source===SOURCES[p]);const ts=integer(x.observed_at);req(ts<=now);
 const complete=flag(x.catalog_complete),verified=flag(x.source_verified),auth=tri(x.authenticated),overage=tri(x.overage_disabled);
 const version=opt(x.binary_version,token),binary=opt(x.binary_sha256,dig),src=opt(x.source_sha256,dig);
 req(!complete||(verified&&version!==null&&binary!==null&&src!==null));
 const qs=new Map(),models=new Map();
 for(const q of arr(x.quotas,64)){
  exact(q,'group_id observed_at remaining_bp evidence_sha256 verified');const k=token(q.group_id);req(!qs.has(k));const at=integer(q.observed_at);req(at<=now);
  const qv=flag(q.verified),bp=opt(q.remaining_bp,v=>integer(v,0,10000)),h=opt(q.evidence_sha256,dig);req(!qv||h!==null);
  qs.set(k,{group_id:k,observed_at:at,remaining_bp:qv&&now-at<=300000?bp:null,evidence_sha256:h,verified:qv,fresh:now-at<=300000});
 }
 for(const m of arr(x.models,256)){
  exact(m,'id route_id efforts default_effort listed route_verified quota_group_ids');const mid=token(m.id);req(!models.has(mid));const route=token(m.route_id);
  const efforts=arr(m.efforts,32).map(token);req(new Set(efforts).size===efforts.length);const def=opt(m.default_effort,token);req(def===null||efforts.includes(def));
  const groups=arr(m.quota_group_ids,32).map(token);req(new Set(groups).size===groups.length);
  const listed=flag(m.listed),rverify=flag(m.route_verified),reasons=[];
  if(!complete||!verified||now-ts>600000)reasons.push('catalog_incomplete_unverified_or_stale');
  if(!listed||!rverify)reasons.push('route_unverified');
  if(auth!==true)reasons.push('authentication_unverified');
  if(overage!==true)reasons.push('overage_not_verified_disabled');
  if(!groups.length||groups.some(g=>!qs.has(g)||qs.get(g).remaining_bp===null))reasons.push('quota_unknown_or_stale');
  else if(groups.some(g=>qs.get(g).remaining_bp===0))reasons.push('quota_exhausted');
  models.set(mid,{id:mid,route_id:route,efforts:efforts.sort(),default_effort:def,listed,route_verified:rverify,quota_group_ids:groups.sort(),status:reasons.length?'HOLD':'ELIGIBLE_REVIEW_ONLY',reasons});
 }
 req(!complete||models.size>0);
 return {provider:p,source:x.source,observed_at:ts,binary_version:version,binary_sha256:binary,source_sha256:src,catalog_complete:complete,source_verified:verified,authenticated:auth,overage_disabled:overage,models:[...models.keys()].sort().map(k=>models.get(k)),quotas:[...qs.keys()].sort().map(k=>qs.get(k))};
}
export function run(id,d){
 req(id===NODE);exact(d,'as_of prior current');const now=integer(d.as_of);
 function collection(v){const out=new Map();for(const s of arr(v,4)){const r=snap(s,now);req(!out.has(r.provider));out.set(r.provider,r)}return out}
 const old=collection(d.prior),neu=collection(d.current),rows=[];
 for(const p of [...new Set([...old.keys(),...neu.keys()])].sort()){
  const a=old.get(p),b=neu.get(p),am=new Map(a?.models.filter(m=>m.listed).map(m=>[m.id,m])||[]),bm=new Map(b?.models.filter(m=>m.listed).map(m=>[m.id,m])||[]);
  const comparable=Boolean(a&&b&&a.catalog_complete&&b.catalog_complete&&a.source_verified&&b.source_verified&&a.observed_at<=b.observed_at),changed=[];
  if(comparable)for(const k of [...am.keys()].filter(k=>bm.has(k)).sort()){
   const fields=['route_id','efforts','default_effort','quota_group_ids'].filter(f=>sha(am.get(k)[f])!==sha(bm.get(k)[f]));if(fields.length)changed.push({id:k,fields});
  }
  rows.push({provider:p,comparison_status:comparable?'COMPARABLE':'HOLD',added_ids:comparable?[...bm.keys()].filter(k=>!am.has(k)).sort():[],removed_ids:comparable?[...am.keys()].filter(k=>!bm.has(k)).sort():[],changed_models:changed,binary_changed:!a||!b||a.binary_sha256===null||b.binary_sha256===null?null:a.binary_sha256!==b.binary_sha256,version_changed:!a||!b||a.binary_version===null||b.binary_version===null?null:a.binary_version!==b.binary_version,current_catalog:b??null,current_catalog_sha256:b?sha(b):null});
 }
 const out={node:NODE,as_of:now,providers:rows,advisory_only:true,external_actions:0,extra_llm_calls:0,evidence_scope:'supplied snapshot attestations; list presence does not prove route access; no automatic installation or execution',quota_accounting:'one shared provider group gate; no multiplying model quotas'};out.result_sha256=sha(out);return out;
}
export function describe(id){req(id===NODE);return {id:NODE,description:IDS[NODE],advisory_only:true}}