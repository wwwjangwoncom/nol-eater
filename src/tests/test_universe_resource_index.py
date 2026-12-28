"""Actual pinned resource-index CLI, QA receipt reuse, LOD-compatible snapshot tests."""
import copy,json,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src/cli'))
import universe_resource_index as n
P=[sys.executable,'-B','nol.py'];actual_calls=0;H='a'*64;K='b'*64
def call(id,data):
    global actual_calls;actual_calls+=1
    p=subprocess.run(P+['run',id,'--input','-'],cwd=ROOT,input=json.dumps(data).encode(),capture_output=True,timeout=30);return p.returncode,json.loads(p.stdout.decode('utf8'))
def res(id,kind='file',provider='drive',parent=None,sha=H,size=100_000_000_000,trust='user_pinned',avail=True,verified=True):
    return {'provider':provider,'external_id':id,'kind':kind,'parent_external_id':parent,'label':id,'sha256':sha,'size':size,'available':avail,'source_verified':verified,'trust':trust,'visibility':'owner_only'}
def rid(r):return n.stable_id(r['provider'],r['external_id'])
folder=res('folder','folder',sha=None,size=None,trust='owner_metadata')
file=res('large-video',parent='folder');copy_file=res('copy');host=res('remote-host','host','compute',sha=K,size=None);target=res('workflow','node','nol',sha=K,size=None)
base=[folder,file,copy_file,host,target];f,h,t,c=map(rid,(file,host,target,copy_file))
path='assets/video.bin'
qa_input={'expected':[{'name':path,'size':file['size'],'sha256':H}],'observed':[{'name':path,'size':file['size'],'sha256':H}]}
code,qa=call('qa.verify.manifest.v1',qa_input);assert code==0 and qa['result']['value']['valid']
receipt={'resource_id':f,'approved':True,'host_verified':True,'completed':True,'observed_sha256':H,'observed_size':file['size'],'approved_sha256':H,'logical_path':path,'qa_value':qa['result']['value'],'qa_result_sha256':qa['result_sha256'],'qa_source_sha256':n.QA_PIN}
remote={'resource_id':f,'version_sha256':H,'executor_id':h,'executor_source_sha256':K,'route_id':'remote.readonly','route_verified':True,'authorization_verified':True,'host_available':True,'operation':'inspect.media'}
def ev(id,action,k=f,target=None,approved=True,receipt=None,q=None):return {'event_id':id,'action':action,'resource_id':k,'target':target,'approved':approved,'receipt':receipt,'qa_input_sha256':q}
def mutate(o,**kw):return {**o,**kw}
m=ev('m','MATERIALIZE',receipt=receipt,q=n.sha(qa_input));a=ev('a','ATTACH_LOCAL',target=t);r=ev('r','ATTACH_REMOTE',target=t,receipt=remote);d=ev('d','DETACH',target=t);fetch=ev('fetch','FETCH_REQUEST')
def run(rows,events,status=None,reason=None,key=f,expected_edges=None):
    code,z=call(n.NODE,{'resources':rows,'events':events});assert code==0,(z,events);v=z['result']['value'];assert v['bytes_transferred']==0 and v['runtime_extra_llm_calls']==0 and not v['remote_execution_performed']
    assert v['result_sha256']==n.sha({k:x for k,x in v.items() if k!='result_sha256'})
    by={x['id']:x for x in v['nodes']};assert len(by)==len(v['lod_snapshot']['nodes']);assert all(e['from'] in by and e['to'] in by for e in v['lod_snapshot']['edges'])
    if status:assert by[key]['state']==status,(status,by[key])
    if reason:assert reason in v['events'][-1]['reasons'] or reason in by[key]['holds'],(reason,v)
    if expected_edges is not None:assert len([e for e in v['edges'] if e['kind']!='CONTAINS_REFERENCE'])==expected_edges,v['edges']
    return v
run(base,[],'REFERENCE',expected_edges=0)
run(base,[fetch],'FETCH_PENDING',expected_edges=0)
run(base,[a],'REFERENCE','LOCAL_MATERIALIZATION_UNVERIFIED',expected_edges=0)
run(base,[r],'REMOTE_EXEC_ATTACHED',expected_edges=1)
run(base,[r,d],'REFERENCE',expected_edges=0)
run(base,[m],'LOCAL_MATERIALIZED',expected_edges=0)
run(base,[m,a],'LOCAL_ATTACHED',expected_edges=1)
v=run(base,[m,a,d],'LOCAL_MATERIALIZED',expected_edges=0)
assert next(x for x in v['nodes'] if x['id']==f)['materialized_artifact_id']
run(base,[m,ev('reuse','REUSE_LOCAL',k=c,target=f)],'LOCAL_MATERIALIZED',key=c)
v=run(base,[m,ev('reuse','REUSE_LOCAL',k=c,target=f)],'LOCAL_MATERIALIZED',key=c)
assert len({x['materialized_artifact_id'] for x in v['nodes'] if x['materialized_artifact_id']})==1
run(base,[r,r],'REMOTE_EXEC_ATTACHED',expected_edges=1)
run(base+[file],[],'REFERENCE',expected_edges=0)
run(base+[mutate(file,sha256=K)],[r],'HOLD','IDENTITY_PROOF_CONFLICT',expected_edges=0)
run([folder,mutate(file,trust='owner_metadata'),copy_file,host,target],[r],'REFERENCE','REMOTE_RESOURCE_UNTRUSTED',expected_edges=0)
run(base,[mutate(r,receipt=None)],'REFERENCE','REMOTE_EXECUTOR_UNVERIFIED',expected_edges=0)
run(base,[mutate(r,receipt=mutate(remote,version_sha256=K))],'REFERENCE','REMOTE_VERSION_PIN_MISMATCH',expected_edges=0)
run(base,[mutate(r,receipt=mutate(remote,authorization_verified=False))],'REFERENCE','REMOTE_ROUTE_UNAUTHORIZED_OR_UNAVAILABLE',expected_edges=0)
run(base,[mutate(m,receipt=mutate(receipt,observed_size=1))],'REFERENCE','BYTE_OR_PIN_MISMATCH',expected_edges=0)
run(base,[mutate(m,qa_input_sha256=K)],'REFERENCE','QA_INPUT_BINDING_MISMATCH',expected_edges=0)
run(base,[mutate(m,receipt=mutate(receipt,qa_source_sha256=K))],'REFERENCE','QA_RECEIPT_INVALID',expected_edges=0)
run(base,[mutate(m,approved=False)],'REFERENCE','ACTION_NOT_APPROVED',expected_edges=0)
run([folder,file,copy_file,host,mutate(target,source_verified=False)],[r],'REFERENCE','ATTACH_TARGET_UNVERIFIED',expected_edges=0)
run(base,[mutate(r,target='unknown.target')],'REFERENCE','ATTACH_TARGET_UNVERIFIED',expected_edges=0)
run(base,[ev('unknown','FETCH_REQUEST',k='unknown.resource')],reason='RESOURCE_UNKNOWN',expected_edges=0)
for bad in ([mutate(m,receipt=mutate(receipt,logical_path='../unsafe'))],[r,mutate(r,approved=False)]):
 code,z=call(n.NODE,{'resources':base,'events':bad});assert code!=0 and z['error']['code']=='SCHEMA',z
# Same model/provider topology using new generic provider, no prior registry lookup.
new=res('new-model','connector','new.provider',sha=None,size=None,trust='unknown',avail=None,verified=False)
run(base+[new],[],'HOLD',key=rid(new))
# 100 GB is only declared size, never allocated/transferred: time direct metadata reducer,
# excluding CLI startup, network, external host runtime. Exact deterministic repeats.
payload={'resources':base,'events':[r,d]};times=[];hashes=set()
for _ in range(100):
 start=time.perf_counter_ns();v=n.run(n.NODE,payload);times.append((time.perf_counter_ns()-start)/1e6);hashes.add(v['result_sha256'])
assert len(hashes)==1 and v['bytes_transferred']==0
# Optional exact existing JS LOD module; separate preview checkout stays untouched.
lod_proof=None
if '--lod-module' in sys.argv:
    uri=pathlib.Path(sys.argv[sys.argv.index('--lod-module')+1]).resolve().as_uri()
    snapshots=[n.run(n.NODE,{'resources':base,'events':xs})['lod_snapshot'] for xs in ([],[r],[r,d])]
    js='import {RegistryLodIndex} from '+json.dumps(uri)+';let b="";for await(const c of process.stdin)b+=c;const [a,m,z]=JSON.parse(b),i=new RegistryLodIndex(a);const delta=(p,q)=>({base_revision:p.revision,revision:q.revision,changed_nodes:[],deleted_node_ids:[],changed_edges:q.edges.filter(x=>!p.edges.some(y=>y.id===x.id)),deleted_edge_ids:p.edges.filter(x=>!q.edges.some(y=>y.id===x.id)).map(x=>x.id)});const counts=[i.edges.size];i.applyDelta(delta(a,m));counts.push(i.edges.size);i.applyDelta(delta(m,z));counts.push(i.edges.size);if(counts.join(",")!=="1,2,1")throw Error("bad edge lifecycle");process.stdout.write(JSON.stringify({counts,actual_existing_lod_delta:true}))'
    p=subprocess.run(['node','--input-type=module','-e',js],input=json.dumps(snapshots).encode(),capture_output=True,timeout=30)
    assert p.returncode==0,p.stderr;lod_proof=json.loads(p.stdout)
print(json.dumps({'status':'PASS','cli_scenarios':actual_calls-1,'actual_existing_qa_cli_calls':1,'lod_delta_proof':lod_proof,'qa_manifest_reused':qa['result_sha256'],'declared_large_asset_bytes':file['size'],'actual_bytes_transferred':0,'remote_execution_performed':False,'network_ms':None,'metadata_reducer_100_runs_p50_ms':sorted(times)[49],'metadata_reducer_100_runs_p95_ms':sorted(times)[94],'metadata_result_sha256':next(iter(hashes)),'lod_graph':v['lod_snapshot'],'extra_llm_calls':0},ensure_ascii=True))
