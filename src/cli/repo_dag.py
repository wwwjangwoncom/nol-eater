"""Deterministic restricted-language source graph/DAG. No host source execution."""
import hashlib,heapq,json,re
from typing import NamedTuple
INDEX="repo.graph_index.v1"
BUILD="build.incremental_dag.v1"
IDS={INDEX:"Index bounded actual source content and declared dependencies",BUILD:"Rebuild changed dependency closure in trusted in-memory session"}
SCHEMA="nol.restricted-dag/1"
MOD=1_000_000_007
CAP=4096
MAX_BYTES=16384
PATH=re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
LANGS={".py":"python",".js":"javascript",".rs":"rust",".cpp":"cpp"}
FORMATS={
"python":("def build(deps):\n    return (",( "+sum(deps)) % 1000000007\n"),"#"),
"javascript":("export function build(deps) {\n  return (", "+deps.reduce((a,b)=>a+b,0)) % 1000000007;\n}\n","//"),
"rust":("pub fn build(deps: &[i64]) -> i64 {\n    (", "+deps.iter().sum::<i64>()) % 1000000007\n}\n","//"),
"cpp":("#include <vector>\nlong long build(const std::vector<long long>& deps) {\n    long long n=", ";\n    for (long long v : deps) n+=v;\n    return n % 1000000007;\n}\n","//")}
def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")
def sha(v):return hashlib.sha256(v if isinstance(v,bytes) else canonical(v)).hexdigest()
def seal(x):return {**x,"result_sha256":sha(x)}
def desc(n):return {"id":n,"description":IDS[n],"advisory_only":True,"runtime_llm_calls":0}
def describe(n):return desc(n)
def valid_path(p):
    return type(p) is str and len(p)<=240 and PATH.fullmatch(p) is not None and all(x not in (".","..") and not x.endswith(".") for x in p.split("/"))
def language(p):return LANGS.get("."+p.rsplit(".",1)[-1]) if "." in p.rsplit("/",1)[-1] else None
def make_source(lang,base,deps):
    a,b,c=FORMATS[lang]
    return c+" NOL-DEPS: "+canonical(deps).decode()+"\n"+a+str(base)+b
def parse(p,s):
    lang=language(p)
    if lang is None:return None,"unsupported_language"
    if type(s) is not str:return None,"nontext_source"
    if "\x00" in s:return None,"invalid_source"
    a,b,c=FORMATS[lang];prefix=c+" NOL-DEPS: "
    if not s.startswith(prefix) or "\n" not in s:return None,"missing_or_unsupported_manifest"
    m,body=s.split("\n",1)
    try:deps=json.loads(m[len(prefix):])
    except ValueError:return None,"invalid_dependency_manifest"
    if type(deps) is not list or len(deps)>64 or not all(valid_path(d) for d in deps) or len(set(deps))!=len(deps) or m!=prefix+canonical(deps).decode():return None,"invalid_dependency_manifest"
    if not body.startswith(a) or not body.endswith(b):return None,"unsupported_or_hidden_dependency"
    raw=body[len(a):len(body)-len(b)]
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}",raw):return None,"invalid_or_unsupported_numeric_expression"
    n=int(raw)
    if n>=MOD:return None,"numeric_bound"
    return {"base":n,"deps":deps,"language":lang},None
def topo(rows):
    reverse={p:[] for p in rows};indeg={p:len(r["deps"]) for p,r in rows.items()}
    for p,row in rows.items():
        for d in row["deps"]:reverse[d].append(p)
    ready=[p for p,i in indeg.items() if not i];heapq.heapify(ready);order=[]
    while ready:
        p=heapq.heappop(ready);order.append(p)
        for n in sorted(reverse[p]):
            indeg[n]-=1
            if not indeg[n]:heapq.heappush(ready,n)
    if len(order)!=len(rows):return None,reverse
    return order,reverse
def index(files):
    if type(files) is not list or not files or len(files)>CAP:raise ValueError("invalid file inventory")
    rows={};casefold=set();reasons=[];total_bytes=0
    for f in files:
        if type(f) is not dict or set(f)!={"path","source"} or not valid_path(f["path"]) or type(f["source"]) is not str:raise ValueError("invalid source record")
        p=f["path"];s=f["source"];raw=s.encode("utf8")
        total_bytes+=len(raw)
        if len(raw)>MAX_BYTES or total_bytes>2*1024*1024:raise ValueError("source bytes exceed bound")
        if p.casefold() in casefold:raise ValueError("duplicate/case collision")
        casefold.add(p.casefold())
        x,why=parse(p,s);row={"path":p,"language":language(p),"source_sha256":sha(raw),"size_bytes":len(raw),"deps":None,"base":None}
        if why:reasons.append({"path":p,"reason":why})
        else:row.update(x)
        rows[p]=row
    for p,r in sorted(rows.items()):
        if r["deps"] is not None:
            for d in r["deps"]:
                if d not in rows:reasons.append({"path":p,"reason":"missing_dependency","dependency":d})
    order=None
    if not reasons:
        order,_=topo(rows)
        if order is None:reasons.append({"path":None,"reason":"cycle"})
    ordered=[rows[p] for p in sorted(rows)]
    return {"schema":SCHEMA,"status":"HOLD" if reasons else "READY","file_count":len(rows),"files":ordered,"topological_order":order,"issues":sorted(reasons,key=canonical),"graph_sha256":sha(ordered),"graph_complete":not reasons,"runtime_llm_calls":0,"external_actions":0}
class CacheEntry(NamedTuple):
    identity: tuple
    key: str
    artifact_bytes: bytes
    artifact_sha256: str
    value: int
class Builder:
    """Private process-local immutable artifact cache; external entries never accepted."""
    def __init__(self):self._cache={};self._last=None
    def build(self,files,force_full=False):
        graph=index(files)
        if graph["status"]!="READY":return {"status":"HOLD","graph":graph,"executed":[],"cache_hits":[],"output_sha256":None,"runtime_llm_calls":0,"external_actions":0}
        rows={r["path"]:r for r in graph["files"]};out={};executed=[];hits=[]
        for p in graph["topological_order"]:
            r=rows[p];dep_ids=tuple((d,out[d].artifact_sha256) for d in r["deps"])
            identity=(SCHEMA,p,r["source_sha256"],dep_ids,MOD)
            old=self._cache.get(p) if not force_full else None
            # Trusted private immutable key/bytes, no deserialization or re-serialization on hit.
            if isinstance(old,CacheEntry) and old.identity==identity and old.artifact_sha256==sha(old.artifact_bytes):
                item=old;hits.append(p)
            else:
                deps=[{"path":d,"artifact_sha256":h} for d,h in dep_ids]
                key=sha({"domain":SCHEMA,"path":p,"source_sha256":r["source_sha256"],"deps":deps,"modulus":MOD})
                value=(r["base"]+sum(out[d].value for d in r["deps"]))%MOD
                artifact={"schema":SCHEMA,"path":p,"language":r["language"],"source_sha256":r["source_sha256"],"dependencies":deps,"value":value}
                raw=canonical(artifact)
                item=CacheEntry(identity,key,raw,sha(raw),value);executed.append(p)
            out[p]=item
        self._cache=out;self._last=graph["graph_sha256"]
        manifest=[{"path":p,"artifact_sha256":out[p].artifact_sha256,"value":out[p].value} for p in sorted(out)]
        return {"status":"PASS","graph_sha256":graph["graph_sha256"],"file_count":len(rows),"executed":executed,"cache_hits":hits,"output_manifest":manifest,"output_sha256":sha(manifest),"cache_scope":"private_process_local_only","runtime_llm_calls":0,"external_actions":0}
def run(n,d):
    if n==INDEX:
        if type(d) is not dict or set(d)!={"files"}:raise ValueError("invalid index input")
        return seal(index(d["files"]))
    if n!=BUILD or type(d) is not dict or set(d)!={"before","after"}:raise ValueError("invalid build input")
    b=Builder();base=b.build(d["before"])
    if base["status"]!="PASS":return seal({"status":"HOLD","reason":"baseline_invalid","build":base,"runtime_llm_calls":0,"external_actions":0})
    inc=b.build(d["after"]);cold=Builder().build(d["after"],force_full=True)
    ok=inc["status"]==cold["status"]=="PASS" and inc["output_sha256"]==cold["output_sha256"]
    return seal({"status":"PASS" if ok else "HOLD","incremental":inc,"fresh":cold,"parity":ok,"runtime_llm_calls":0,"external_actions":0})
