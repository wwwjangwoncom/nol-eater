"""Deterministic QA over caller-supplied JSON only. No files, network or LLM."""
import hashlib
import json
import math
import re

IDS = {
    "qa.verify.manifest.v1": "Compare expected and observed metadata; never reads files",
    "notion.ticket.validate.v1": "Validate a supplied work ticket and evidence references; never contacts Notion",
    "qa.validate.contract.v1": "Validate object fields against a simple supplied type contract",
    "qa.dedup.ids.v1": "Identify duplicate data-record IDs without modifying records",
}

def check(condition, message):
    if not condition:
        raise ValueError(message)

def exact(obj, keys):
    check(isinstance(obj, dict) and set(obj) == set(keys), "Unexpected or missing fields")
def text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 4096
def identifier(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value))
def number(value):
    return type(value) in (int, float) and math.isfinite(value)
def digest(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))
def finite_tree(value):
    if type(value) in (int, float):
        check(number(value), "Non-finite number")
    elif isinstance(value, list):
        for item in value: finite_tree(item)
    elif isinstance(value, dict):
        for k,v in value.items():
            check(isinstance(k, str), "Invalid object key")
            finite_tree(v)

def manifest(data):
    exact(data, ["expected", "observed"])
    def index(entries):
        check(isinstance(entries, list), "Manifest must be an array")
        out = {}
        for e in entries:
            exact(e, ["name","size","sha256"])
            name=e["name"]
            check(text(name) and not name.startswith(("/", "\\")) and
                  not re.search(r"[:\\\x00-\x1f]", name) and
                  all(x not in ("", ".", "..") for x in name.split("/")), "Invalid logical name")
            size=e["size"]
            check(number(size) and size>=0 and size<=2**53-1 and size==int(size), "Invalid size")
            check(digest(e["sha256"]), "Invalid SHA-256")
            check(name not in out, "Duplicate manifest name")
            out[name]=(int(size),e["sha256"])
        return out
    expected, observed = index(data["expected"]), index(data["observed"])
    missing=sorted(expected.keys()-observed.keys())
    unexpected=sorted(observed.keys()-expected.keys())
    mismatch=[k for k in sorted(expected.keys()&observed.keys()) if expected[k]!=observed[k]]
    return {"valid": not (missing or unexpected or mismatch), "missing":missing,
            "unexpected":unexpected,"mismatch":mismatch,"matched":len(expected)-len(missing)-len(mismatch)}

def ticket(data):
    exact(data, ["id","speaker","type","status","message","evidence","claims"])
    check(identifier(data["id"]), "Invalid ticket ID")
    check(data["speaker"] in ("김장원","닷짱아","피클짱아"), "Invalid speaker")
    check(data["type"] in ("보고","지시","대화","결정","기억"), "Invalid type")
    check(data["status"] in ("대기","진행","완료","참고"), "Invalid status")
    check(text(data["message"]), "Missing message")
    check(isinstance(data["evidence"],list) and isinstance(data["claims"],list), "Invalid claims/evidence")
    evidence={}
    for e in data["evidence"]:
        exact(e,["id","reference","sha256"])
        check(identifier(e["id"]) and text(e["reference"]) and digest(e["sha256"]), "Invalid evidence metadata")
        check(e["id"] not in evidence,"Duplicate evidence ID")
        evidence[e["id"]]=e
    claim_ids=set()
    for c in data["claims"]:
        exact(c,["id","value","evidence_id"])
        check(identifier(c["id"]) and c["id"] not in claim_ids,"Invalid or duplicate claim ID")
        check(text(c["value"]) or number(c["value"]), "Invalid claim value")
        check(isinstance(c["evidence_id"],str) and c["evidence_id"] in evidence,"Claim lacks evidence reference")
        claim_ids.add(c["id"])
    if data["status"]=="완료":
        check(bool(data["claims"]) and bool(evidence),"Completion requires evidence-backed claims")
    return {"valid":True,"ticket_id":data["id"],"evidence_count":len(evidence),
            "claims_count":len(claim_ids),"evidence_authenticity":"UNVERIFIED",
            "scope":"structure-only; references and free-text claims require independent factual verification"}

def contract(data):
    exact(data,["schema","value"])
    check(isinstance(data["schema"],dict) and isinstance(data["value"],dict),"Expected two objects")
    schema,value=data["schema"],data["value"]
    types={"string":lambda x:isinstance(x,str),"number":number,"boolean":lambda x:type(x)==bool,
           "object":lambda x:isinstance(x,dict),"array":lambda x:isinstance(x,list),"null":lambda x:x is None}
    for k,t in schema.items():
        check(isinstance(t,str) and t in types,"Unsupported type")
    missing=sorted(schema.keys()-value.keys())
    unexpected=sorted(value.keys()-schema.keys())
    mismatch=[k for k in sorted(schema.keys()&value.keys()) if not types[schema[k]](value[k])]
    return {"valid":not(missing or unexpected or mismatch),"missing":missing,"unexpected":unexpected,"type_mismatch":mismatch}

def dedup(data):
    exact(data,["records"])
    check(isinstance(data["records"],list),"Records must be an array")
    seen=set(); repeated=set()
    for record in data["records"]:
        check(isinstance(record,dict) and identifier(record.get("id")),"Invalid record ID")
        ident=record["id"]
        if ident in seen: repeated.add(ident)
        seen.add(ident)
    return {"valid":not repeated,"duplicates":sorted(repeated),"total":len(data["records"]),"unique":len(seen)}

def run(node_id,data):
    finite_tree(data)
    return {"qa.verify.manifest.v1":manifest,"notion.ticket.validate.v1":ticket,
            "qa.validate.contract.v1":contract,"qa.dedup.ids.v1":dedup}[node_id](data)

def describe(ident):
    return {"id":ident,"description":IDS[ident],"version":"1.0.0","backend":"python-qa",
            "capabilities":{"file":False,"network":False,"llm":False,"state":False}}
