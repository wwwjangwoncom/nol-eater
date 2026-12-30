"""Synthetic contract recovery: deterministic proposal, review routing, atomic relock."""
from __future__ import annotations
import argparse, collections, hashlib, json, os, pathlib, tempfile, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from src.cli.patec_3way import CONTRACT, extract

VERSION='patec.v3.recovery.v1'
def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def diagnose(task,text):
    if not isinstance(task,str) or task not in CONTRACT:return ['unknown_task'],None
    if not isinstance(text,str) or len(text)>4096:return ['invalid_text'],None
    fields={}; reasons=set(); schema=CONTRACT[task]
    for part in text.split(';'):
        if part.count('=')!=1: reasons.add('malformed_pair'); continue
        key,val=(x.strip() for x in part.split('=')); key=key.lower()
        if key not in schema: reasons.add('unknown_key'); continue
        if key in fields: reasons.add('duplicate:'+key);continue
        fields[key]=val
        if val not in schema[key]: reasons.add('invalid_enum:'+key)
    reasons.update('missing:'+k for k in schema.keys()-fields.keys())
    if reasons:return sorted(reasons),None
    return [],';'.join(k+'='+fields[k] for k in sorted(fields))

def analyze(records):
    if not isinstance(records,list) or len(records)>100000: raise ValueError('invalid batch')
    if any(not isinstance(x,dict) or not isinstance(x.get('id'),str) or not x['id'] for x in records):raise ValueError('invalid row ID')
    ids=[x['id'] for x in records]
    if len(set(ids))!=len(ids):raise ValueError('duplicate row ID')
    rows=[]; groups=collections.defaultdict(list); patches=collections.defaultdict(list)
    for x in records:
        task,text=x.get('task'),x.get('text'); inp={'task':task,'text':text}; ih=digest(inp); label=extract(task,text)
        reasons,canonical=diagnose(task,text)
        if bool(reasons)!=(label=='HOLD'): raise ValueError('contract disagreement')
        r={'id':x['id'],'label':label,'input_sha256':ih,'result_sha256':digest({'label':label}),'route':'HOLD_LLM_REVIEW_ONLY' if reasons else 'VERIFIED','reasons':reasons}
        if reasons:
            group=digest({'task':task,'reasons':reasons});r['group_sha256']=group;groups[group].append({'id':x['id'],'input_sha256':ih,'task':task,'reasons':reasons})
        elif canonical!=text:
            if extract(task,canonical)!=label:raise ValueError('normalization changed result')
            rawkeys=[part.split('=')[0].strip() for part in text.split(';')]
            profile={'task':task,'kind':'canonical_key_order_case_spacing','schema_keys':sorted(CONTRACT[task]),'profile_keys':rawkeys}; key=digest(profile)
            patches[key].append({'id':x['id'],'input_sha256':ih,'normalized_sha256':digest(canonical),'result_sha256':r['result_sha256'],'profile':profile})
            r['normalization_candidate_sha256']=key
        rows.append(r)
    g=[{'group_sha256':k,'count':len(v),'task':v[0]['task'],'reasons':v[0]['reasons'],'members':sorted(v,key=lambda x:x['id']),'resolution':'HOLD','review_route':'LLM_ADVISORY_OR_SOURCE_CORRECTION'} for k,v in sorted(groups.items())]
    p=[{'patch_sha256':k,'profile':v[0]['profile'],'count':len(v),'members':sorted(v,key=lambda x:x['id']),'safety':'same pinned extractor result; no new semantics','action':'register normalization policy only'} for k,v in sorted(patches.items())]
    payload={'version':VERSION,'n':len(rows),'rows':rows,'hold_groups':g,'normalization_proposals':p,'held':sum(x['count'] for x in g),'group_count':len(g),'conditional_review_touches':len(g),'individual_review_touches':sum(x['count'] for x in g),'runtime_llm_calls':0,'automatic_semantic_repairs':0,'actual_human_seconds':None,'contract_sha256':digest(CONTRACT),'input_batch_sha256':digest([{'id':x['id'],'task':x.get('task'),'text':x.get('text')} for x in records])}
    return {**payload,'approval_sha256':digest(payload)}

def relock(records,approval_sha256,registry_path):
    """Only exact current trusted proposals; no unverified new labels or changes to pinned extractor."""
    result=analyze(records)
    if result['approval_sha256']!=approval_sha256:raise ValueError('approval mismatch or stale inputs')
    p=pathlib.Path(registry_path)
    if p.exists():
        prior=json.loads(p.read_text(encoding='utf8'))
        if prior.get('version')!=VERSION or prior.get('contract_sha256')!=result['contract_sha256']:raise ValueError('registry pin mismatch')
    else: prior={'version':VERSION,'contract_sha256':result['contract_sha256'],'policies':{}}
    policies=dict(prior['policies'])
    for item in result['normalization_proposals']:
        key=item['patch_sha256']; policy=item['profile']
        if digest(policy)!=key or (key in policies and policies[key]!=policy): raise ValueError('registry collision')
        policies[key]=policy
    updated={**prior,'policies':policies}
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.relock-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf8') as fh:json.dump(updated,fh,sort_keys=True,separators=(',',':'));fh.flush();os.fsync(fh.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return {'status':'COMMITTED','registry_sha256':digest(updated),'policy_count':len(policies),'holds_still_unresolved':result['held']}

def apply_locked_normalization(task,text,registry_path):
    """Execute a known pinned normalization policy; no changes on unknown pattern."""
    reg=json.loads(pathlib.Path(registry_path).read_text(encoding='utf8'))
    if reg.get('version')!=VERSION or reg.get('contract_sha256')!=digest(CONTRACT):raise ValueError('registry pin mismatch')
    reasons,canonical=diagnose(task,text); label=extract(task,text)
    if reasons:return {'label':'HOLD','state':'HOLD','runtime_llm_calls':0}
    rawkeys=[part.split('=')[0].strip() for part in text.split(';')]
    profile={'task':task,'kind':'canonical_key_order_case_spacing','schema_keys':sorted(CONTRACT[task]),'profile_keys':rawkeys}; key=digest(profile)
    if reg.get('policies',{}).get(key)!=profile:return {'label':label,'state':'NO_LOCKED_POLICY','runtime_llm_calls':0}
    if extract(task,canonical)!=label:raise ValueError('normalization changed result')
    return {'label':label,'state':'LOCKED_NORMALIZATION','canonical_text':canonical,'policy_sha256':key,'runtime_llm_calls':0}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',required=True);ap.add_argument('--output');ap.add_argument('--approve-sha256');ap.add_argument('--registry');a=ap.parse_args()
    if bool(a.approve_sha256)!=bool(a.registry):ap.error('approval and registry required together')
    rows=[json.loads(x) for x in pathlib.Path(a.input).read_text(encoding='utf-8-sig').splitlines() if x.strip()];res=analyze(rows)
    if a.registry:res={'analysis':res,'relock':relock(rows,a.approve_sha256,a.registry)}
    body=json.dumps(res,ensure_ascii=True,sort_keys=True,indent=2)
    if a.output:pathlib.Path(a.output).write_text(body+'\n',encoding='utf8')
    else:print(body)
if __name__=='__main__':
    import sys
    main()

