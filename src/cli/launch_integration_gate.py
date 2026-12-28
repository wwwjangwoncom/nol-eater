"""Deterministic gate for repeated registration/backup of verified source pairs."""
import re
IDS={"dev.source_pin_manifest.v1":"Validate reviewed source pairs and immutable registry pins"}
def describe(i): return {"id":i,"description":IDS[i],"version":"1.0.0","capabilities":{"file":False,"network":False,"llm":False,"state":False}}
def run(i,x):
    if i not in IDS or type(x) is not dict or set(x)!={"pairs","existing"}: raise ValueError("SCHEMA")
    p,e=x["pairs"],x["existing"]
    if type(p) is not list or not 1<=len(p)<=128 or type(e) is not dict or len(e)>512: raise ValueError("SCHEMA")
    ishash=lambda h:type(h) is str and re.fullmatch("[0-9a-f]{64}",h) is not None
    isname=lambda n:type(n) is str and re.fullmatch("[a-z][a-z0-9_]{0,63}\\.(py|mjs)",n) is not None
    if not all(isname(k) and ishash(v) for k,v in e.items()): raise ValueError("SCHEMA")
    proposed={};seen=set();holds=[]
    for item in p:
        if type(item) is not dict or set(item)!={"stem","python_sha256","javascript_sha256","reviewed"}: raise ValueError("SCHEMA")
        stem=item["stem"]
        if type(stem) is not str or not re.fullmatch("[a-z][a-z0-9_]{0,63}",stem) or stem in seen or not ishash(item["python_sha256"]) or not ishash(item["javascript_sha256"]) or type(item["reviewed"]) is not bool: raise ValueError("SCHEMA")
        seen.add(stem)
        if not item["reviewed"]: holds.append(stem+":REVIEW_REQUIRED");continue
        ps={stem+".py":item["python_sha256"],stem+".mjs":item["javascript_sha256"]}
        if any(k in e and e[k]!=v for k,v in ps.items()): holds.append(stem+":PIN_MISMATCH");continue
        proposed.update(ps)
    return {"state":"HOLD" if holds else "PASS","proposed_pins":{} if holds else proposed,"holds":sorted(holds),"external_actions":0,"extra_llm_calls":0}

