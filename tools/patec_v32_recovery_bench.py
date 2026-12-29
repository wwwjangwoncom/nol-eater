"""Serial paired recovery benchmarking, synthetic only. No API/LLM."""
import argparse, hashlib, json, pathlib, statistics, sys, tempfile, time, random, subprocess
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'));sys.path.insert(0,str(ROOT/'tests'))
import patec_v31_recovery as old
import patec_v32_recovery as new
from test_patec_v31_recovery import fixture

def percentile(x,p):
    a=sorted(x);i=round((len(a)-1)*p);return round(a[i],6)
def summary(x):
    return {'p50_ms':percentile(x,.5),'p95_ms':percentile(x,.95),'p99_ms':percentile(x,.99),'min_ms':min(x),'max_ms':max(x),'samples_ms':x}
def compare(n,reps,seed):
    rows=[];gold={}
    for j in range(n//200):
        r,g,_=fixture(seed+j);rows+=r;gold.update(g)
    assert len(rows)==n
    modes=('relock','reuse_locked','reuse_empty')
    raw={mode:{'v31':[],'v32':[]} for mode in modes}
    with tempfile.TemporaryDirectory() as d:
        d=pathlib.Path(d); regs={}
        for label,m in (('v31',old),('v32',new)):
            p=d/(label+'.json'); q=d/(label+'-empty.json'); plan=m.plan(rows,m.registry_read(p)); r=m.relock(rows,plan['approval_sha256'],p)
            assert {x['id']:x['label'] for x in r['rows']}==gold
            regs[label]=(p,q,m)
        for i in range(reps):
            for mode in modes:
                pair=['v31','v32'] if i%2==0 else ['v32','v31']; vectors={}
                for label in pair:
                    p,q,m=regs[label]
                    approve=m.plan(rows,m.registry_read(p))['approval_sha256'] if mode=='relock' else None
                    t=time.perf_counter_ns()
                    r=m.relock(rows,approve,p) if mode=='relock' else m.execute_locked(rows,p if mode=='reuse_locked' else q)
                    raw[mode][label].append((time.perf_counter_ns()-t)/1e6)
                    vectors[label]=r['rows']
                    assert r['remaining_holds']==(n*9//10 if mode=='reuse_empty' else n*6//10)
                assert vectors['v31']==vectors['v32']
                if mode!='reuse_empty':assert {x['id']:x['label'] for x in vectors['v32']}==gold
        return {'n':n,'seed_sequence':list(range(seed,seed+n//200)),'repeat_each':reps,'input_sha256':old.digest(rows),'gold_sha256':old.digest(gold),'same_rows_sha256':old.digest(vectors['v32']),'corruption':0,'runtime_llm_calls':0,'timings':{mode:{label:summary(vals) for label,vals in dct.items()} for mode,dct in raw.items()}}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--reps',type=int,default=5);a=p.parse_args()
    out={'boundary':'actual Python warm recovery API; relock includes plan rebuild and local registry fsync/atomic replace; separate prior approval preparation untimed. Locked reuse includes source verification/classify/authorized candidate replay; serial alternating order, other system processes may run. No persistent cache claim.','source_pin_v31':old.source_pin(),'source_pin_v32':new.source_pin(),'catalogue':'synthetic blind vectors only','data':[compare(1000,a.reps,72000),compare(10000,a.reps,73000)]}
    pathlib.Path(a.output).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n',encoding='utf8')
    print(json.dumps(out,sort_keys=True))

