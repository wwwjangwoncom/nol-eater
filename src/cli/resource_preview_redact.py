"""Redact a supplied exact resource-index result for local preview; no network."""
import json,hashlib,collections,pathlib,re,sys
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def project(raw,registry):
    if raw['result_sha256']!=sha({k:v for k,v in raw.items() if k!='result_sha256'}) or raw['external_actions']!=0 or raw['bytes_transferred']!=0 or raw['runtime_extra_llm_calls']!=0:raise ValueError('Resource receipt mismatch')
    existing={n['id'] for n in registry['nodes']};mapped={};nodes=[];metadata={};counts=collections.Counter();lookup={n['id']:n for n in raw['nodes']}
    if len(lookup)!=len(raw['nodes']) or len(lookup)>512:raise ValueError('Resource bound/duplicate')
    for gn in raw['lod_snapshot']['nodes']:
        row=lookup[gn['id']]
        if row['provider']=='nol.registry' and row['external_id'] in existing:mapped[gn['id']]=row['external_id'];continue
        provider=row['provider'];kind=row['kind']
        if not re.fullmatch('[a-z][a-z0-9_.-]{0,63}',provider) or kind not in ('file','folder','artifact','connector','node','host'):raise ValueError('Invalid metadata')
        counts[(provider,kind)]+=1;label=f"{provider} {kind} {counts[(provider,kind)]}"
        meta={'kind':'resource','provider':provider,'resource_kind':kind,'state':row['state'],'label':label,'source_verified':row['source_verified']}
        id=gn['id']
        if not re.fullmatch(r'resource\.[a-f0-9]{64}',id):raise ValueError('Resource id must be opaque')
        mapped[id]=id;metadata[id]=meta
        nodes.append({**gn,'function_name':label,'source_sha256':sha(meta),'pin_scope':'REDACTED_RESOURCE_METADATA','code_sha256':None,'result_sha256':None})
    edges=[]
    for e in raw['lod_snapshot']['edges']:
        a,b=mapped[e['from']],mapped[e['to']]
        if a==b:raise ValueError('Resource alias self edge')
        edges.append({**e,'from':a,'to':b})
    r={'lod_snapshot':{'revision':raw['lod_snapshot']['revision'],'nodes':nodes,'edges':edges},'metadata':metadata,'source_receipt_sha256':raw['result_sha256'],'aliased_registry_count':len(raw['nodes'])-len(nodes),'external_actions':0,'extra_llm_calls':0};r['result_sha256']=sha(r);return r
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: resource_preview_redact.py resource-result.json registry-fixture.json')
    raw=json.loads(pathlib.Path(sys.argv[1]).read_bytes());reg=json.loads(pathlib.Path(sys.argv[2]).read_bytes())['registry']
    print(json.dumps(project(raw,reg),sort_keys=True,separators=(',',':'),ensure_ascii=False))
