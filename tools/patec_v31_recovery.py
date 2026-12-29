"""V3.1 synthetic blind drift recovery, plan/approval/atomic replay.
The existing strict extractor is unchanged. New adapters are explicitly approved.
"""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, re, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'tools'))
from src.cli import patec_3way as strict
from patec_v3_recovery import digest
from patec_v31_candidate import candidate as model_candidate
VERSION='patec.v31.recovery.v1'

def source_pin():
    return digest({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (pathlib.Path(__file__),pathlib.Path(strict.__file__),ROOT/'tools'/'patec_v31_candidate.py')})

def classify(records):
    if not isinstance(records,list) or len(records)>100000:raise ValueError('invalid batch')
    out=[]; seen=set()
    for r in records:
        if not isinstance(r,dict) or not isinstance(r.get('id'),str) or not r['id'] or r['id'] in seen:raise ValueError('invalid or duplicate id')
        seen.add(r['id']); task,text=r.get('task'),r.get('text')
        out.append({'id':r['id'],'task':task,'text':text,'input_sha256':digest({'task':task,'text':text}),'old_label':strict.extract(task,text)})
    return out

def independent_candidate(task,text,contract):
    """Conservative parser, exact values; no semantics inferred from frequencies."""
    if not isinstance(task,str) or task not in contract or not isinstance(text,str) or not text.isascii() or len(text)>4096:return None
    if '\n' in text or '\r' in text:
        if ';' in text or '\r' in text.replace('\r\n',''):return None
        parts=text.replace('\r\n','\n').split('\n'); newline=True
    else: parts=text.split(';'); newline=False
    if not parts or any(not p.strip() for p in parts):return None
    pairs={}; duplicate=False
    for p in parts:
        m=re.fullmatch(r'[ \t]*([A-Za-z_]+)[ \t]*=[ \t]*([A-Za-z0-9_]+)[ \t]*',p)
        if not m:return None
        k,v=m.groups();k=k.lower()
        if k not in contract[task] or v not in contract[task][k]:return None
        if k in pairs:
            if pairs[k]!=v:return None
            duplicate=True
        pairs[k]=v
    if set(pairs)!=set(contract[task]) or not (duplicate or newline):return None
    kind='newline_equal_duplicate' if newline and duplicate else 'newline_pairs' if newline else 'equal_duplicate'
    return {'kind':kind,'canonical':';'.join(k+'='+pairs[k] for k in sorted(pairs)),'fields':pairs}

def candidate(task,text,contract):
    """Model-generated parser and separately written parser must agree on all values."""
    a=model_candidate(task,text,contract); b=independent_candidate(task,text,contract)
    if a is None or b is None or a['fields']!=b['fields']:return None
    if dict(x.split('=',1) for x in a['canonical'].split(';'))!=b['fields']:return None
    return b

def propose(classified):
    rows=[]
    for row in classified:
        if row['old_label']!='HOLD':continue
        c=candidate(row['task'],row['text'],strict.CONTRACT)
        if c is None:continue
        profile={'task':row['task'],'kind':c['kind']}
        rows.append({'id':row['id'],'input_sha256':row['input_sha256'],'profile':profile,'policy_sha256':digest(profile),'canonical':c['canonical'],'fields':c['fields']})
    return rows

def dry_run(classified,proposals):
    by_id={x['id']:x for x in classified}; seen=set(); accepted=[]
    for p in proposals:
        r=by_id.get(p['id']); expected=candidate(r['task'],r['text'],strict.CONTRACT) if r else None
        if not r or r['old_label']!='HOLD' or p['id'] in seen or r['input_sha256']!=p['input_sha256'] or expected is None:raise ValueError('invalid candidate linkage')
        seen.add(p['id']); profile={'task':r['task'],'kind':expected['kind']}
        if p['canonical']!=expected['canonical'] or p['fields']!=expected['fields'] or p['profile']!=profile or p['policy_sha256']!=digest(profile):raise ValueError('mutated candidate')
        # Independent strict contract gate; canonical value vector must match the exact parsed vector.
        vals=dict(x.split('=',1) for x in p['canonical'].split(';'))
        if vals!=expected['fields'] or set(vals)!=set(strict.CONTRACT[r['task']]):raise ValueError('value conservation gate')
        label=strict.extract(r['task'],p['canonical'])
        if label=='HOLD':raise ValueError('strict contract rejected normalized candidate')
        accepted.append({**p,'new_label':label,'result_sha256':digest({'label':label})})
    return accepted

def registry_read(path):
    p=pathlib.Path(path)
    if not p.exists():return {'version':VERSION,'source_sha256':source_pin(),'policies':{}}
    data=json.loads(p.read_text(encoding='utf8'))
    if set(data)!={'version','source_sha256','policies'} or data['version']!=VERSION or data['source_sha256']!=source_pin() or not isinstance(data['policies'],dict):raise ValueError('registry pin mismatch')
    for k,v in data['policies'].items():
        if not isinstance(v,dict) or set(v)!={'task','kind'} or v['task'] not in strict.CONTRACT or v['kind'] not in ('newline_pairs','equal_duplicate','newline_equal_duplicate') or k!=digest(v):raise ValueError('registry policy mismatch')
    return data

def plan(records,registry):
    classified=classify(records); checked=dry_run(classified,propose(classified)); affected={x['id'] for x in checked}
    body={'version':VERSION,'source_sha256':source_pin(),'prior_registry_sha256':digest(registry),'batch_sha256':digest([{k:v for k,v in r.items() if k!='old_label'} for r in classified]),'n':len(classified),'old_holds':sum(x['old_label']=='HOLD' for x in classified),'recovery_candidates':checked,'unresolved_ids':[r['id'] for r in classified if r['old_label']=='HOLD' and r['id'] not in affected],'runtime_llm_calls':0,'actual_human_seconds':None}
    return {**body,'approval_sha256':digest(body)}

def selective_reexecute(classified,checked,policies):
    by_id={x['id']:x for x in checked}; out=[]; count=0
    for r in classified:
        p=by_id.get(r['id']); label=r['old_label']; route='CACHED_UNCHANGED'
        if p:
            if policies.get(p['policy_sha256'])!=p['profile']:raise ValueError('unlocked policy')
            label=strict.extract(r['task'],p['canonical']); count+=1; route='REEXECUTED'
            if label=='HOLD' or digest({'label':label})!=p['result_sha256']:raise ValueError('reexecution disagreement')
        out.append({'id':r['id'],'label':label,'input_sha256':r['input_sha256'],'result_sha256':digest({'label':label}),'route':route})
    return out,count

def relock(records,approval_sha256,registry_path):
    p=pathlib.Path(registry_path); p.parent.mkdir(parents=True,exist_ok=True); lock=p.with_name(p.name+'.lock')
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    tmp=None
    try:
        previous=registry_read(p); receipt=plan(records,previous)
        if receipt['approval_sha256']!=approval_sha256:raise ValueError('stale or invalid approval')
        pol=dict(previous['policies'])
        for q in receipt['recovery_candidates']:
            if q['policy_sha256'] in pol and pol[q['policy_sha256']]!=q['profile']:raise ValueError('policy collision')
            pol[q['policy_sha256']]=q['profile']
        rows,count=selective_reexecute(classify(records),receipt['recovery_candidates'],pol)
        reg={**previous,'policies':pol}
        # Check all reexecutions before any persistent change. Atomic replace is the commit point.
        fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.v31-',suffix='.tmp')
        with os.fdopen(fd,'w',encoding='utf8') as f:json.dump(reg,f,sort_keys=True,separators=(',',':'));f.flush();os.fsync(f.fileno())
        os.replace(tmp,p); tmp=None
        return {'status':'COMMITTED','plan_sha256':approval_sha256,'registry_sha256':digest(reg),'rows':rows,'reexecuted':count,'cached_unchanged':len(rows)-count,'remaining_holds':sum(x['label']=='HOLD' for x in rows),'runtime_llm_calls':0}
    finally:
        if tmp is not None and os.path.exists(tmp):os.unlink(tmp)
        lock.unlink()

def execute_locked(records,registry_path):
    registry=registry_read(registry_path); classified=classify(records)
    checked=dry_run(classified,propose(classified))
    eligible=[p for p in checked if registry['policies'].get(p['policy_sha256'])==p['profile']]
    rows,count=selective_reexecute(classified,eligible,registry['policies'])
    return {'status':'LOCKED_REUSE','rows':rows,'reexecuted':count,'cached_unchanged':len(rows)-count,'remaining_holds':sum(r['label']=='HOLD' for r in rows),'runtime_llm_calls':0}

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--registry',required=True);g=p.add_mutually_exclusive_group();g.add_argument('--approve-sha256');g.add_argument('--reuse-locked',action='store_true');a=p.parse_args()
    records=[json.loads(x) for x in pathlib.Path(a.input).read_text(encoding='utf-8-sig').splitlines() if x.strip()]
    r=relock(records,a.approve_sha256,a.registry) if a.approve_sha256 else execute_locked(records,a.registry) if a.reuse_locked else plan(records,registry_read(a.registry)); print(json.dumps(r,sort_keys=True,ensure_ascii=True))
if __name__=='__main__':main()


