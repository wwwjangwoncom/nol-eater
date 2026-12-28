"""Gate for native source pin updates; caller supplies reviewed exact canonical hashes."""
import re
IDS={"dev.native_pin_manifest.v1":"Validate approved native source pin changes"}
def describe(i):return {"id":i,"description":IDS[i],"version":"1.0.0","capabilities":{"file":False,"network":False,"llm":False,"state":False}}
def run(i,x):
    if i not in IDS or type(x) is not dict or set(x)!={"backend","existing","sources"}:raise ValueError("SCHEMA")
    b,e,rows=x["backend"],x["existing"],x["sources"]
    if b not in ("rust","cpp") or type(e) is not dict or len(e)>128 or type(rows) is not list or not 1<=len(rows)<=128:raise ValueError("SCHEMA")
    allowed=lambda n:type(n)is str and (re.fullmatch(r"(Cargo\.(toml|lock)|src/[a-z][a-z0-9_]{0,63}\.rs)",n) if b=="rust" else re.fullmatch(r"[a-z][a-z0-9_]{0,63}\.(cpp|hpp|inc)",n)) is not None
    digest=lambda v:type(v)is str and re.fullmatch("[0-9a-f]{64}",v)is not None
    if not all(allowed(k) and digest(v) for k,v in e.items()):raise ValueError("SCHEMA")
    out=dict(e);seen=set();holds=[]
    for row in rows:
        if type(row)is not dict or set(row)!={"path","previous","observed","approved"}:raise ValueError("SCHEMA")
        n,prev,obs,approval=(row[k] for k in ("path","previous","observed","approved"))
        if not allowed(n) or n in seen or (prev is not None and not digest(prev)) or not digest(obs) or (approval is not None and not digest(approval)):raise ValueError("SCHEMA")
        seen.add(n)
        if e.get(n)!=prev:holds.append(n+":PREVIOUS_PIN_MISMATCH")
        elif approval!=obs:holds.append(n+":APPROVAL_HASH_MISSING_OR_MISMATCH")
        else:out[n]=obs
    return {"state":"HOLD" if holds else "PASS","proposed_pins":None if holds else out,"holds":sorted(holds),"external_actions":0,"extra_llm_calls":0}

