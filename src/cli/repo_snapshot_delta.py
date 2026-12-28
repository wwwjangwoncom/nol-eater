"""Pure bounded snapshot delta; caller assertion is not filesystem proof."""
import json,hashlib,re
ID="repo.snapshot_delta.v1"
IDS={ID:"Apply explicit snapshot delta against verified prior content hash"}
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")
def sha(x):return hashlib.sha256(canonical(x)).hexdigest()
def describe(n):return {"id":n,"description":IDS[n],"advisory_only":True,"runtime_llm_calls":0}
def path(p):return type(p) is str and len(p)<=240 and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",p) and all(v not in (".","..") and not v.endswith(".") for v in p.split("/"))
def records(rows):
    if type(rows) is not list or len(rows)>4096:raise ValueError("invalid inventory")
    out={};fold=set();total=0
    for r in rows:
        if type(r) is not dict or set(r)!={"path","source"} or not path(r["path"]) or type(r["source"]) is not str:raise ValueError("bad record")
        p=r["path"];s=r["source"];n=len(s.encode("utf8"));total+=n
        if p.lower() in fold or n>16384 or total>2097152:raise ValueError("inventory bound/collision")
        fold.add(p.lower());out[p]=s
    return out
def ordered(rows):return [{"path":p,"source":rows[p]} for p in sorted(rows)]
def seal(x):return {**x,"result_sha256":sha(x)}
def run(n,d):
    if n!=ID or type(d) is not dict or set(d)!={"prior","prior_sha256","event_status","events"}:raise ValueError("invalid delta input")
    old=records(d["prior"]);prior=ordered(old)
    if type(d["prior_sha256"]) is not str or sha(prior)!=d["prior_sha256"]:raise ValueError("prior hash mismatch")
    if d["event_status"] not in ("controlled_transaction","unknown","overflow","untrusted","ambiguous"):raise ValueError("invalid event status")
    base={"prior_sha256":d["prior_sha256"],"runtime_llm_calls":0,"external_actions":0,"advisory_only":True}
    if d["event_status"]!="controlled_transaction":
        return seal({**base,"status":"HOLD","reason":"full_rescan_required","snapshot":None,"snapshot_sha256":None})
    if type(d["events"]) is not list or len(d["events"])>4096:raise ValueError("invalid events")
    new=old.copy();used=set()
    for e in d["events"]:
        if type(e) is not dict or e.get("op") not in ("upsert","delete","rename"):raise ValueError("bad event")
        op=e["op"];keys={"upsert":{"op","path","source"},"delete":{"op","path"},"rename":{"op","path","to","source"}}[op]
        if set(e)!=keys or not path(e["path"]):raise ValueError("bad event shape")
        p=e["path"];ps=[p]
        if op=="rename":
            if not path(e["to"]) or e["to"].lower()==p.lower():raise ValueError("ambiguous rename")
            ps.append(e["to"])
        if any(x.lower() in used for x in ps):raise ValueError("overlapping events")
        used.update(x.lower() for x in ps)
        if op in ("delete","rename"):
            if p not in new:raise ValueError("missing old path")
            del new[p]
        if op in ("upsert","rename"):
            q=e["to"] if op=="rename" else p
            if op=="rename" and q in new:raise ValueError("destination exists")
            new[q]=e["source"]
    after=ordered(new);records(after)
    return seal({**base,"status":"READY","reason":None,"snapshot":after,"snapshot_sha256":sha(after),"reused_paths":sorted(p for p in old if p in new and p.lower() not in used),"event_count":len(d["events"])})
