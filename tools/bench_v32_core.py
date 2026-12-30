"""Same-process fixed-input V3.1 vs candidate graph benchmark, with actual source reference."""
import hashlib
import json
import os
import pathlib
import statistics
import subprocess
import sys
import time
import tracemalloc
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from v3.engine import Graph
from v3.bench import dataset
from v2.host import call, raw

BASE="efe37be186e6010648e173c7a1cedf0db937c4aa"
def frozen(name,path):
    obj=types.ModuleType(name)
    source=subprocess.check_output(["git","show",f"{BASE}:{path}"],cwd=ROOT)
    exec(compile(source,path,"exec"),obj.__dict__)
    return obj
old=frozen("old_engine","v3/engine.py")
old_core=frozen("old_core","v2/core.py")
old.call=lambda op,**kw: old_core.core(dict(op=op,**kw)) if op=="plan" else call(op,**kw)

def timing(fn):
    s=time.perf_counter_ns();r=fn();return (time.perf_counter_ns()-s)/1e6,r
def percentile(xs,p):
    return sorted(xs)[max(0,(__import__("math").ceil(len(xs)*p))-1)]
def sha(value):return hashlib.sha256(raw(value)).hexdigest()

def run():
    if os.getenv("NOL_BACKEND","python")!="python":raise ValueError("Python same-boundary benchmark only")
    result={"base":BASE,"seed":20261229,"rows":[],"summaries":{}}
    star=dataset(10000)
    chain={"nodes":[dict(id=str(i),op="sha",value=str(i),deps=[str(i-1)] if i else []) for i in range(5000)]}
    for layout,doc,reps in (("star",star,7),("chain",chain,5)):
        oldg,newg=old.Graph(doc,ROOT),Graph(doc,ROOT)
        for i in range(reps):
            gs={}
            for cls in ([old.Graph,Graph] if i%2==0 else [Graph,old.Graph]):
                lab="before" if cls is old.Graph else "after"
                ms,g=timing(lambda:cls(doc,ROOT))
                result["rows"].append(dict(layout=layout,n=len(doc["nodes"]),operation="plan_init",arm=lab,run=i,ms=ms,sha256=sha(g.layers)))
                gs[lab]=g
            assert gs["before"].layers==gs["after"].layers
        oldg.execute();newg.execute();assert oldg.values==newg.values
        # First dirty request includes lazy reverse-index construction.
        cold_dirty=["100" if layout=="star" else "4999"]
        for i in range(5):
            out={}
            for cls in ([old.Graph,Graph] if i%2==0 else [Graph,old.Graph]):
                lab="before" if cls is old.Graph else "after"
                g=cls(doc,ROOT);g.execute()
                ms,done=timing(lambda:g.execute(cold_dirty))
                result["rows"].append(dict(layout=layout,n=len(doc["nodes"]),operation="first_dirty",arm=lab,run=i,ms=ms,sha256=sha(done),executed=len(done)))
                out[lab]=(done,g.values)
            assert out["before"]==out["after"]
        oldg.execute(cold_dirty);newg.execute(cold_dirty)
        for op,dirty in (("full",None),("fanout",["0"]),("leaf",cold_dirty),("no_change",[])):
            reps2=25 if op!="full" else 9
            for i in range(reps2):
                out={}
                for lab,g in ([("before",oldg),("after",newg)] if i%2==0 else [("after",newg),("before",oldg)]):
                    ms,done=timing(lambda:g.execute(dirty))
                    result["rows"].append(dict(layout=layout,n=len(doc["nodes"]),operation=op,arm=lab,run=i,ms=ms,sha256=sha(done),executed=len(done)))
                    out[lab]=done
                assert out["before"]==out["after"] and oldg.values==newg.values
        result["summaries"][layout]={"result_sha256":sha(oldg.values),"n":len(doc["nodes"])}
    # Memory is a separate snapshot (not mixed into timing).
    for cls in (old.Graph,Graph):
        tracemalloc.start()
        g=cls(star,ROOT)
        current,peak=tracemalloc.get_traced_memory()
        g.execute();g.execute(["100"])
        dirty_current,dirty_peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        result["summaries"]["star"]["before" if cls is old.Graph else "after"]={"construction_current_bytes":current,"construction_peak_bytes":peak,"post_dirty_current_bytes":dirty_current,"post_dirty_peak_bytes":dirty_peak}
        del g
    for layout in ("star","chain"):
        for operation in ("plan_init","first_dirty","full","fanout","leaf","no_change"):
            stats={}
            for arm in ("before","after"):
                values=[r["ms"] for r in result["rows"] if r["layout"]==layout and r["operation"]==operation and r["arm"]==arm]
                stats[arm]={"p50_ms":statistics.median(values),"p95_ms":percentile(values,.95),"p99_ms":percentile(values,.99),"spread_ms":max(values)-min(values),"repeats":len(values)}
            stats["p50_speedup"]=stats["before"]["p50_ms"]/stats["after"]["p50_ms"]
            result["summaries"][layout][operation]=stats
    return result

if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,sort_keys=True,indent=2))
