import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {IDS,run,describe} from '../cli/automation_secondary.mjs';
import {pyHash} from '../cli/automation_js_canonical.mjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const load=id=>JSON.parse(fs.readFileSync(path.join(root,'fixtures/automation_secondary',id+'.json'),'utf8'));
const python=process.env.PYTHON||(process.platform==='win32'?'python':'python3');
let calls=0,checks=0,negatives=0;const hashes={};
const clone=structuredClone;
function oracle(id,v){
 const p=spawnSync(python,[path.join(root,'nol.py'),'run',id,'--input',JSON.stringify(v)],{cwd:root,encoding:'utf8',timeout:10000});calls++;
 assert(!p.error,p.error?.message);return {exit:p.status,x:JSON.parse(p.stdout)};
}
function positive(id,v){
 const result=run(id,v),a=JSON.parse(JSON.stringify(result)),o=oracle(id,v);
 assert.equal(o.exit,0,JSON.stringify(o.x));assert.deepEqual(a,o.x.result.value,id);
 const h=pyHash(result);assert.equal(h,o.x.result_sha256,id+' canonical mismatch');
 assert.equal(pyHash(run(id,v)),h);checks++;
 return h;
}
function negative(id,v){
 const o=oracle(id,v);assert.equal(o.exit,1,id);assert.throws(()=>run(id,v));negatives++;
}
for(const id of Object.keys(IDS)){assert.equal(describe(id).id,id);hashes[id]=positive(id,load(id));negative(id,[])}
const daily='daily.midnight_stats.v1',d=load(daily);
for(const date of ['2028-03-01','2100-03-01','9999-12-31'])positive(daily,{...d,date});
for(const patch of [{date:'2027-02-29'},{github:{...d.github,stars:-1}},{tests:{passed:9007199254740991,failed:1}},{developers_responded:['bad space']}])negative(daily,{...d,...patch});
positive(daily,{...d,developers_responded:[]});
const board='deals.board_html.v1',b=load(board);
for(const distance of [0,1,2.5,5,Number.MIN_VALUE,0.00001,0.0000001,4.999999999999999]){
 const x=clone(b);x.deals[0].distance_km=distance;x.deals[0].title="Test <script>alert(1)</script> & apostrophe's";x.deals[0].url='https://Example.test:443/a/../b?x=1&y=2#hash';positive(board,x)
}
{const x=clone(b);delete x.radius_km;x.deals[0].done=true;x.deals[0].expires='2028-02-28';x.deals[1].carrier='KT';positive(board,x)}
{const x=clone(b);x.deals[0].due=x.deals[0].expires;delete x.deals[0].expires;positive(board,x)}
{const x=clone(b);x.deals[0].distance_km=5.1;x.deals[0].carrier='SKT';x.deals[1].starts='2028-02-28';positive(board,x)}
for(const patch of [{radius_km:6},{radius_km:0},{radius_km:null},{deals:[{...b.deals[0],url:'javascript:alert(1)'}]},{deals:[{...b.deals[0],url:'https://person@example.test'}]},{deals:[{...b.deals[0],expires:'2028-02-30'}]},{deals:[{...b.deals[0],done:1}]}])negative(board,{...b,...patch});
const brief='briefing.rank_pack.v1',f=load(brief);
{const x=clone(f);x.items[0].priority='high';x.items[1].priority='high';x.items[2].priority=0;x.items[2].due='2028-02-28';positive(brief,x)}
{const x=clone(f);x.items=[...x.items,{...x.items[2],id:'😀'},{...x.items[2],id:'\uE000'}];positive(brief,x)}
for(const patch of [{items:[{...f.items[0],priority:-1}]},{items:[{...f.items[0],priority:'urgent'}]},{items:[{...f.items[0],source:'unknown'}]},{items:[f.items[0],{...f.items[0],title:'Conflict'}]}])negative(brief,{...f,...patch});
const cus='customs.shipment_verify.v1',c=load(cus);
for(const patch of [{has_co:true},{has_ci:false},{has_pl:false},{claimed_origin:'US'},{dispatch_country:''},{tracking_events_b:[]},{tracking_events_b:[{...c.tracking_events_b[0],source_verified:false}]},{tracking_events_b:[{...c.tracking_events_b[0],waybill_sha256:'f'.repeat(64)}]},{tracking_events_b:[{...c.tracking_events_b[0],carrier_code:'OTHER'}]}])positive(cus,{...c,...patch});
for(const patch of [{has_ci:'true'},{claimed_origin:'ZZ'},{tracking_events_a:[{...c.tracking_events_a[0],raw:'test'}]},{tracking_events_a:[{...c.tracking_events_a[0],waybill_sha256:'bad'}]},{tracking_events_a:[{...c.tracking_events_a[0],waybill_sha256:c.tracking_events_a[0].waybill_sha256+'\n'}]},{tracking_events_a:[{...c.tracking_events_a[0],carrier_code:'TEST_CARRIER\n'}]}])negative(cus,{...c,...patch});
const outro='patec.outro_contact_check.v1',o=load(outro);
for(const patch of [{required_contacts:{...o.required_contacts,phone:null,website:''}},{required_contacts:{...o.required_contacts,phone:[]}},{outro_text:'Tel: +1 202 555 0100'},{outro_text:o.outro_text.replace('ExampleTeam','OtherTeam')},{outro_text:o.outro_text.replace('sales@example.test','not-sales@example.invalid')},{outro_text:o.outro_text.replace('https://example.test','https://notexample.test')},{description_text:''},{required_contacts:{...o.required_contacts,wechat:'WeChat'}},{outro_text:o.outro_text.replace('WeChat: ExampleTeam','연락WeChat: ExampleTeam')},{outro_text:o.outro_text.replace('WhatsApp: https://wa.me/12025550101','연락WhatsApp: +1 202 555 0101')}])positive(outro,{...o,...patch});
for(const patch of [{required_contacts:{...o.required_contacts,phone:'not a phone'}},{required_contacts:{...o.required_contacts,email:'bad'}},{required_contacts:{...o.required_contacts,website:'javascript:bad'}},{outro_text:12}])negative(outro,{...o,...patch});
console.log(JSON.stringify({status:'PASS',positive_cross_backend:checks,negative_cross_backend:negatives,oracle_calls:calls,hashes,js_runtime_llm_calls:0,synthetic_only:true},null,2));
