"""Pure Notion room planning: no actual read/write, no LLM."""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

NODE="notion.chat_room.v1"
IDS={NODE:"Poll ordered Notion row snapshots, construct an approved post, or summarize room status"}
TYPES=("보고","지시","대화","결정","기억")
STATUSES=("대기","진행","완료","참고")
ID_RE=re.compile(r"[A-Za-z0-9_-]{1,128}")
TIME_RE=re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?(?:Z|[+-]\d\d:\d\d)")
def must(ok):
    if not ok: raise ValueError("Invalid bounded chat-room input")
def exact(x,required,optional=()):
    must(isinstance(x,dict) and set(required)<=x.keys() and x.keys()<=set(required)|set(optional))
def string(x,n=4096,empty=False):
    must(isinstance(x,str) and len(x)<=n and (empty or bool(x.strip())) and not any(0xD800<=ord(c)<=0xDFFF for c in x))
    return x
def ident(x):
    must(isinstance(x,str) and ID_RE.fullmatch(x));return x
def stamp(x):
    must(isinstance(x,str) and TIME_RE.fullmatch(x))
    if not x.endswith("Z"):must(int(x[-2:])<60)
    dt=datetime.fromisoformat(x.replace("Z","+00:00"))
    must(dt.utcoffset() is not None and abs(dt.utcoffset().total_seconds())<=14*3600)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
def arr(x,n=10000):
    must(isinstance(x,list) and len(x)<=n);return x
def seal(x):
    return {**x,"result_sha256":digest(x)}
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def speakers(x):
    v=[string(y,128) for y in arr(x,100)];must(len(set(v))==len(v) and bool(v));return set(v)
def link(x):
    if x is None:return None
    string(x,2048);must(x.startswith("https://") and "\\" not in x);u=urlsplit(x)
    must(u.scheme=="https" and bool(u.hostname) and u.username is None and u.password is None and not any(c.isspace() for c in x))
    return x
def normalize(x,allowed,posted=False):
    fields={"speaker","type","status","timestamp","message","detail","link"}
    if not posted:fields|={"page_id","last_edited_time"}
    exact(x,fields,{"assignee"})
    must(x["speaker"] in allowed and x["type"] in TYPES and x["status"] in STATUSES)
    if x.get("assignee") is not None:must(x["assignee"] in allowed)
    r={**x,"timestamp":stamp(x["timestamp"]),"message":string(x["message"],2000),
       "detail":string(x["detail"],20000,True),"link":link(x["link"]),"assignee":x.get("assignee")}
    if not posted:
        ident(r["page_id"]);r["last_edited_time"]=stamp(r["last_edited_time"])
    return r
def key(x):return (x["last_edited_time"],x["page_id"])
def rows(x,allowed):
    v=[normalize(y,allowed) for y in arr(x)];must(len({y["page_id"] for y in v})==len(v))
    return sorted(v,key=key)
def cursor(x):
    if x is None:return None
    exact(x,{"last_edited_time","page_id"});return stamp(x["last_edited_time"]),ident(x["page_id"])
def as_cursor(k):
    return None if k is None else {"last_edited_time":k[0],"page_id":k[1]}
def poll(x):
    exact(x,{"op","rows","cursor","speakers"},{"seen"})
    records=rows(x["rows"],speakers(x["speakers"]));previous=cursor(x["cursor"])
    prior=x.get("seen",{});must(isinstance(prior,dict) and len(prior)<=10000)
    seen={ident(k):stamp(v) for k,v in prior.items()};changes=[];latest=previous
    for r in records:
        k=key(r);old=seen.get(r["page_id"])
        if (previous is None or k>previous) and (old is None or r["last_edited_time"]>old):
            changes.append({"kind":"new" if old is None else "edited","row":r})
            seen[r["page_id"]]=r["last_edited_time"]
        if latest is None or k>latest:latest=k
    return {"op":"poll","changes":changes,"count":len(changes),"cursor":as_cursor(latest),
            "seen":seen,"quiet":not changes,"should_fire":bool(changes)}
def rich(s):
    # Notion text objects individually limited to 2,000 characters; split by codepoint.
    return [{"type":"text","text":{"content":s[i:i+1000]}} for i in range(0,len(s),1000)]
def post(x):
    exact(x,{"op","speakers","data_source_id","entry","seen_hashes"})
    source=ident(x["data_source_id"]);r=normalize(x["entry"],speakers(x["speakers"]),True)
    token=digest({"data_source_id":source,"entry":r})
    hashes=arr(x["seen_hashes"]);must(all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{64}",v) for v in hashes))
    if token in hashes:return {"op":"post","duplicate":True,"dedup_sha256":token,"payload":None}
    props={"Message":{"title":rich(r["message"])},"Speaker":{"select":{"name":r["speaker"]}},
           "Type":{"select":{"name":r["type"]}},"Status":{"select":{"name":r["status"]}},
           "Timestamp":{"date":{"start":r["timestamp"]}},"Detail":{"rich_text":rich(r["detail"])},
           "Link":{"url":r["link"]},"Dedup":{"rich_text":rich(token)}}
    if r["assignee"] is not None:props["Assignee"]={"select":{"name":r["assignee"]}}
    return {"op":"post","duplicate":False,"dedup_sha256":token,
            "payload":{"parent":{"type":"data_source_id","data_source_id":source},"properties":props},
            "schema_scope":"Expected property names/types; caller must verify against authorized live schema before posting."}
def status(x):
    exact(x,{"op","speakers","rows"},{"recent_limit"})
    records=rows(x["rows"],speakers(x["speakers"]));n=x.get("recent_limit",10)
    must(type(n) in (int,float) and int(n)==n and 0<=n<=100);n=int(n)
    pending=[r for r in records if r["type"]=="지시" and r["status"] in ("대기","진행")]
    counts={}
    for r in pending:
        a=r["assignee"] or "UNASSIGNED";counts[a]=counts.get(a,0)+1
    recent=[{k:r[k] for k in ("page_id","speaker","type","status","last_edited_time","message")} for r in reversed(records[-n:])] if n else []
    return {"op":"status","pending_instructions":pending,"assignee_counts":counts,
            "recent_activity":recent,"row_count":len(records),"pending_count":len(pending)}
def run(node_id,data):
    must(node_id==NODE and isinstance(data,dict) and data.get("op") in ("poll","post","status"))
    out={"poll":poll,"post":post,"status":status}[data["op"]](data)
    return seal({**out,"advisory_only":True,"external_actions":0,"extra_llm_calls":0})
def describe(node_id):
    return {"id":node_id,"name":"Notion Chat Room","description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation",
            "ports":{"input":"object","output":"object"},"contracts":{"input":"bounded supplied room snapshot or post","output":"advisory JSON"},
            "capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
