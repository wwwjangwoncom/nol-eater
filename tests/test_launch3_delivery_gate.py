import copy,json,hashlib,pathlib,sys,subprocess
root=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/"src/cli"))
from launch3_delivery_gate import IDS,run
n="qa.launch3_delivery_gate.v1"
def h(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def fixture():
    receipts=[]
    for role in ('gif','mp4','payload','fact_card','lod_receipt'):
        media=role in ('gif','mp4');x=hashlib.sha256(("synthetic-"+role).encode()).hexdigest();receipts.append(dict(role=role,expected_sha256=x,actual_sha256=x,expected_bytes=1000,actual_bytes=1000,duration_ms=10000 if media else None,width=1920 if media else None,height=1080 if media else None,actual_verified=True))
    return dict(artifact_receipts=receipts,lod=dict(status='PASS',actual_ui_verified=True,synthetic_perf_verified=True,scope='standalone_preview',source_sha256='1'*64,expected_source_sha256='1'*64),fact_card=dict(status='PASS',actual_verified=True),channels=['x','peerlist','hashnode','youtube','github_discussions','github_profile_readme'],draft_flags=[],published=False)
def checked(d,e):
    try:r=run(n,d)
    except (ValueError,TypeError):
        if e=='PASS':raise
        return 'REJECT'
    assert r['status']==e,(r,e)
    assert r['result_sha256']==h({k:v for k,v in r.items() if k!='result_sha256'})
    assert r['runtime_llm_calls']==r['external_actions']==0 and r['publication_authorized'] is False
    return r
cases=[('all verified',lambda x:None,'PASS'),('missing receipt',lambda x:x['artifact_receipts'].pop(),'HOLD'),('sha mismatch',lambda x:x['artifact_receipts'][0].update(actual_sha256='0'*64),'HOLD'),('size mismatch',lambda x:x['artifact_receipts'][1].update(actual_bytes=999),'HOLD'),('duration mismatch',lambda x:x['artifact_receipts'][0].update(duration_ms=9000),'HOLD'),('mp4 dimensions',lambda x:x['artifact_receipts'][1].update(width=720),'HOLD'),('not verified',lambda x:x['artifact_receipts'][2].update(actual_verified=False),'HOLD'),('missing actual UI',lambda x:x['lod'].update(actual_ui_verified=False),'HOLD'),('missing synthetic perf',lambda x:x['lod'].update(synthetic_perf_verified=False),'HOLD'),('source mismatch',lambda x:x['lod'].update(source_sha256='0'*64),'HOLD'),('lod hold',lambda x:x['lod'].update(status='HOLD'),'HOLD'),('fact unverified',lambda x:x['fact_card'].update(actual_verified=False),'HOLD'),('draft forbidden',lambda x:x['draft_flags'].append('UNVERIFIED'),'HOLD'),('already published',lambda x:x.update(published=True),'HOLD'),('channel missing',lambda x:x['channels'].pop(),'HOLD'),('channel duplicate',lambda x:x['channels'].__setitem__(0,'peerlist'),'HOLD'),('DEV rejected',lambda x:x['channels'].__setitem__(0,'dev'),'HOLD'),('itch rejected',lambda x:x['channels'].__setitem__(0,'itch'),'HOLD'),('github generic rejected',lambda x:x['channels'].__setitem__(0,'github'),'HOLD'),('integral float accepted',lambda x:x['artifact_receipts'][0].update(actual_bytes=1000.0),'PASS'),('fraction rejected',lambda x:x['artifact_receipts'][0].update(actual_bytes=1000.5),'HOLD'),('bool size',lambda x:x['artifact_receipts'][0].update(actual_bytes=True),'HOLD'),('bad hex',lambda x:x['artifact_receipts'][0].update(actual_sha256='x'*64),'HOLD'),('extra keys',lambda x:x.update(extra=True),'HOLD')]
rows=[]
for name,mut,e in cases:
    d=fixture();mut(d);r=checked(d,e)
    p=subprocess.run([sys.executable,str(root/'nol.py'),'run',n,'--input','-'],input=json.dumps(d).encode(),capture_output=True,cwd=root,timeout=30)
    outer=json.loads(p.stdout)
    if type(r) is str:assert p.returncode!=0,outer
    else:assert p.returncode==0 and outer['result']['value']==r,(outer,r)
    rows.append({'cli_parity':True,'case':name,'status':r if type(r) is str else r['status'],'hash':None if type(r) is str else r['result_sha256']})
    if name=='already published' and type(r) is dict:assert r['published'] is True
print(json.dumps({'status':'PASS','scope':'all synthetic receipts; actual artifacts not supplied','cases':rows,'runtime_llm_calls':0},ensure_ascii=True))
