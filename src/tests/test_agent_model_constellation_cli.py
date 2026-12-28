"""Actual upstream receipt -> constellation CLI regression, no model invocation."""
import copy,hashlib,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(R/'src/cli'))
from agent_model_constellation import NODE,run
calls=[]
def cli(id,d,ok=True):
 p=subprocess.run([sys.executable,'nol.py','run',id,'--input','-'],input=json.dumps(d,ensure_ascii=False).encode(),capture_output=True,cwd=R,timeout=45)
 out=json.loads(p.stdout);assert (p.returncode==0)==ok,(id,out)
 calls.append({'node_id':id,'expected_accept':ok,'result_sha256':out.get('result_sha256'),'error':out.get('error',{}).get('code')})
 if not ok:assert out['error']['code']=='SCHEMA';return None
 assert out['extra_llm_calls']==0
 return out['result']['value']
v=json.loads((R/'fixtures/catalog_refresh/vectors.json').read_text())[0]['data'];now=v['as_of']
# Add known synthetic model matching the existing dispatch receipt fixture.
c=copy.deepcopy(v['current'][0]);c.update(provider='codex',source='codex_app_server')
c['models'][0].update(id='synthetic-codex',route_id='synthetic-codex');v['current'].append(c)
catalog=cli('agent.catalog_refresh_diff.v1',v)
dispatch_data=next(x['data']for x in json.loads((R/'fixtures/agent_dispatch_status/vectors.json').read_text())if x['name']=='state_running')
dispatch=cli('agent.dispatch_status.v1',dispatch_data)
assert dispatch['jobs'][0]['state']=='running' and dispatch['jobs'][0]['reason']=='verified_supplied_receipt'
data={'as_of':now,'catalog':catalog,'additional_catalogs':[{'provider':'synthetic_local','source_id':'synthetic_test','observed_at':now,'source_sha256':'a'*64,'catalog_verified':True,'models':[{'id':'test-local-model','name':'test-local-model','capabilities':['test']}]}],'dispatch':dispatch}
actual=cli(NODE,data);assert actual==run(NODE,data)
assert [x['status']for p in actual['providers']if p['id']=='synthetic_local'for x in p['models']]==['HOLD']
assert len(actual['assignments'])==1 and actual['assignments'][0]['model_id']=='synthetic-codex' and actual['assignments'][0]['state']=='running'
# Explicit float-lexical integral roundtrip must produce identical seal.
float_data=json.loads(json.dumps(data),parse_int=float,parse_float=float);assert cli(NODE,float_data)==actual
for mut in [lambda x:x['catalog'].update(result_sha256='0'*64),lambda x:x['catalog'].update(as_of=now-1),lambda x:x['dispatch'].update(result_sha256='0'*64),lambda x:x['dispatch']['jobs'][0].update(observed_at=1.5),lambda x:x['catalog'].update(as_of=2**53)]:
 bad=copy.deepcopy(data);mut(bad);assert cli(NODE,bad,False) is None
# Actual registry metadata -> geometry, unique positions, only verified assignment edge.
js="""import fs from 'node:fs';import assert from 'node:assert/strict';import {mergeModelStars} from './src/universe/preview/model_geometric_projection.mjs';const m=JSON.parse(fs.readFileSync(0,'utf8')),a=mergeModelStars({nodes:[],edges:[]},m),b=mergeModelStars({nodes:[],edges:[]},m);assert.deepEqual(a,b);assert.equal(a.modelIds.length,m.providers.reduce((s,p)=>s+p.models.length,0));assert.equal(a.snapshot.edges.filter(e=>e.kind==='verified_assignment').length,1);assert.equal(new Set(a.snapshot.nodes.map(n=>n.x+','+n.y+','+n.z)).size,a.snapshot.nodes.length);console.log(JSON.stringify({nodes:a.snapshot.nodes.length,model_count:a.modelIds.length,edges:a.snapshot.edges.length,verified_assignment_edges:1}))"""
p=subprocess.run(['node','--input-type=module','-e',js],input=json.dumps(actual).encode(),capture_output=True,cwd=R);assert p.returncode==0,p.stderr
out={'status':'PASS','actual_cli_calls':len(calls),'calls':calls,'catalog_sha256':catalog['result_sha256'],'dispatch_sha256':dispatch['result_sha256'],'constellation_sha256':actual['result_sha256'],'geometry':json.loads(p.stdout),'runtime_llm_calls':0}
print(json.dumps(out));q=R/'docs/benchmarks/model-constellation';q.mkdir(parents=True,exist_ok=True);(q/'cli-chain-regression.json').write_bytes(json.dumps(out,indent=2).encode()+b'\n')
