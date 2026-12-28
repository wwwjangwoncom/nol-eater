"""Explicitly approved promo text drafts only; never writes files or publishes."""
import hashlib
import json
import re
import unicodedata

NODE="promo.idea_capture.v1"
IDS={NODE:"Capture an explicitly approved slogan in supplied drafts and a versioned promo pack"}
TEXT_KEYS=("brand_voice_md","readme_md","profile_draft_md")
ART_KEYS=(*TEXT_KEYS,"promo_pack")
MANIFEST_KEYS=(*ART_KEYS,"change_log")

def require(v):
    if not v:raise ValueError("Invalid bounded approved promo input")

def exact(x,keys):
    require(type(x) is dict and set(x)==set(keys))

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)

def digest(x):
    return hashlib.sha256((x if isinstance(x,str) else canonical(x)).encode("utf-8")).hexdigest()

def number(x):
    require(type(x) in (int,float) and 0<=x<=10000 and x==int(x));return int(x)

def safe_text(x,limit,empty=False):
    require(type(x) is str and len(x)<=limit and (empty or x.strip()) and not any(0xD800<=ord(c)<=0xDFFF or c=="\x00" for c in x));return x

def slogan(x):
    x=unicodedata.normalize("NFC",safe_text(x,240)).strip()
    # Single plain-text slogan only. Reject embedded links, paths, account handles,
    # markup and secret-shaped labels. Existing supplied drafts remain unchanged.
    require(not re.search(r"[\x00-\x1f\x7f\u0085\u2028\u2029\u202a-\u202e\u2066-\u2069<>\\/@`\[\]]|\b(?:https?|ftp):|\b(?:api[_ -]?key|password|token|secret)\s*[:=]|\b[A-Za-z]:",x,re.I))
    return x

def idea(x):
    exact(x,("ko","en"));return {"ko":slogan(x["ko"]),"en":slogan(x["en"])}

def idea_row(x):
    i=idea(x);return {"id":"idea-"+digest(i),**i}

def validate_pack(p):
    exact(p,("schema","version","ideas"));require(p["schema"]=="nol-promo-pack/1");v=number(p["version"])
    require(type(p["ideas"]) is list and len(p["ideas"])<=1000)
    seen=set();rows=[]
    for x in p["ideas"]:
        exact(x,("id","ko","en"));r=idea_row({"ko":x["ko"],"en":x["en"]});require(r==x and r["id"] not in seen);seen.add(r["id"]);rows.append(r)
    return {"schema":p["schema"],"version":v,"ideas":rows},seen

def validate_log(x,v,seen):
    require(type(x) is list and len(x)<=10000 and len(x)==v)
    rows=[]
    for j,r in enumerate(x,1):
        exact(r,("version","idea_id","changed"));require(number(r["version"])==j and isinstance(r["idea_id"],str) and r["idea_id"] in seen)
        c=r["changed"];require(type(c) is list and bool(c) and all(isinstance(k,str) and k in ART_KEYS for k in c) and len(c)==len(set(c)) and c==[k for k in ART_KEYS if k in c] and "promo_pack" in c)
        rows.append({"version":j,"idea_id":r["idea_id"],"changed":list(c)})
    require({r["idea_id"] for r in rows}==seen)
    return rows

def append_idea(text,row):
    missing=[(k,row[k]) for k in ("ko","en") if row[k] not in text]
    if not missing:return text
    block="## Approved promo slogan\n"+"\n".join("- "+k.upper()+": "+v for k,v in missing)+"\n"
    sep="" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
    return safe_text(text+sep+block,32768,True)

def run(node_id,data):
    require(node_id==NODE);exact(data,("approved","idea","artifacts","change_log"));require(data["approved"] is True)
    row=idea_row(data["idea"]);a=data["artifacts"];exact(a,ART_KEYS)
    before={k:safe_text(a[k],32768,True) for k in TEXT_KEYS}
    pack,seen=validate_pack(a["promo_pack"]);before["promo_pack"]=pack
    log=validate_log(data["change_log"],pack["version"],seen)
    after={k:append_idea(before[k],row) for k in TEXT_KEYS}
    changed=[k for k in TEXT_KEYS if before[k]!=after[k]]
    existing=row["id"] in seen
    if changed or not existing:
        require(pack["version"]<10000 and (existing or len(pack["ideas"])<1000))
        after_pack={**pack,"version":pack["version"]+1,"ideas":pack["ideas"] if existing else [*pack["ideas"],row]}
        after["promo_pack"]=after_pack;changed.append("promo_pack")
        new_log=[*log,{"version":after_pack["version"],"idea_id":row["id"],"changed":changed}]
    else:
        after["promo_pack"]=pack;new_log=log
    old={**before,"change_log":log};new={**after,"change_log":new_log}
    manifest=[{"artifact":k,"changed":old[k]!=new[k],"before_sha256":digest(old[k]),"after_sha256":digest(new[k])} for k in MANIFEST_KEYS]
    out={"idea_id":row["id"],"status":"updated" if changed else "unchanged","version":after["promo_pack"]["version"],"artifacts":after,"change_log":new_log,"change_manifest":manifest,"advisory_only":True,"external_actions":0,"written":False,"published":False,"extra_llm_calls":0}
    return {**out,"result_sha256":digest(out)}

def describe(node_id):
    return {"id":node_id,"name":"Approved promo idea capture","description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"explicit approval and supplied draft artifacts","output":"versioned advisory artifact plan"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
