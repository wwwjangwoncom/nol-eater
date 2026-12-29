"""Pinned, pure V3.2 recovery planning and policy preview.
No filesystem writes, registry approval, registry authority, or durable relock.
Caller-supplied policy objects are simulation inputs, not proof of approval.
"""
from __future__ import annotations
import ast
import hashlib
import hmac
import json
import pathlib
import re
import types
from typing import Any

ROOT=pathlib.Path(__file__).resolve().parents[2]
FILES={
    "tools/patec_v32_recovery.py":"a836798b56bf4e0db05f1d77f8113398c68798a052d867030cffd884c73b61b8",
    "tools/patec_v31_recovery.py":"6b790dd4f2035fda149d448fba60967833f5fa4bc9057e0cd0fc8862405bf74c",
    "tools/patec_v31_candidate.py":"18d4d6961452b8ad9f671fda97d1d3d5de362dc4c5728260ca40ee24f7ce4465",
    "tools/patec_v3_recovery.py":"219405416129125c7dd43349de077cdcea2a1dc005fff61a95c30c6d80fb80c2",
    "src/cli/patec_3way.py":"5a638c36604613adc308e227c36959fde89db05f6a0de0858a469588b809b6ca",
}
VERSION="patec.v32.recovery.v1"
IDS=["p_bench.recovery_plan_v32.v1","p_bench.recovery_policy_preview_v32.v1"]

def _snapshot():
    raw={}
    for name,pin in FILES.items():
        p=ROOT/name
        if p.is_symlink() or not p.is_file():raise ValueError("recovery dependency missing or symlink")
        blob=p.read_bytes()
        if hashlib.sha256(blob).hexdigest()!=pin:raise ValueError("recovery dependency source pin mismatch")
        raw[name]=blob
    return raw

def _define(raw,name,ns,functions,constants=()):
    tree=ast.parse(raw[name].decode("utf-8-sig"))
    selected=[]
    for n in tree.body:
        if isinstance(n,ast.FunctionDef) and n.name in functions:selected.append(n)
        elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in constants:selected.append(n)
    if {n.name for n in selected if isinstance(n,ast.FunctionDef)}!=set(functions):raise ValueError("recovery function mismatch")
    exec(compile(ast.Module(body=selected,type_ignores=[]),name,"exec"),ns)

def _load_pure():
    # Compile exact pinned bytes; never import the workflow module with its
    # persistence functions as a side effect. No sys.path or module mutation.
    raw=_snapshot()
    strict=types.ModuleType("nol_patec_v32_pure_strict")
    exec(compile(raw["src/cli/patec_3way.py"],"patec_3way.py","exec"),strict.__dict__)
    old={"strict":strict,"re":re,"json":json,"hashlib":hashlib}
    _define(raw,"tools/patec_v3_recovery.py",old,{"digest"})
    _define(raw,"tools/patec_v31_candidate.py",old,{"candidate"},{"_KEY_RE","_VAL_RE"})
    old["model_candidate"]=old.pop("candidate")
    _define(raw,"tools/patec_v31_recovery.py",old,{"classify","candidate","independent_candidate","propose","selective_reexecute"})
    v31=types.SimpleNamespace(**old)
    old_pin=v31.digest({"patec_v31_recovery.py":FILES["tools/patec_v31_recovery.py"],"patec_3way.py":FILES["src/cli/patec_3way.py"],"patec_v31_candidate.py":FILES["tools/patec_v31_candidate.py"]})
    pin=v31.digest({"version":VERSION,"self_sha256":FILES["tools/patec_v32_recovery.py"],"v31_source_pin":old_pin,"v3_sha256":FILES["tools/patec_v3_recovery.py"]})
    ns={"v31":v31,"hmac":hmac,"Any":Any,"VERSION":VERSION,"_ALLOWED_POLICY_KINDS":frozenset({"newline_pairs","equal_duplicate","newline_equal_duplicate"}),"_REGISTRY_KEYS":frozenset({"version","source_sha256","policies"}),"source_pin":lambda:pin}
    _define(raw,"tools/patec_v32_recovery.py",ns,{"_validate_records","_validate_policy","_validate_registry","_verified_candidates","_build_plan","plan"})
    return ns,pin

def describe(node_id):
    if node_id not in IDS:raise ValueError("unknown recovery node")
    plan=node_id==IDS[0]
    return {"role":"build exact V3.2 dry-run approval plan" if plan else "evaluate supplied V3.2 policy object as a pure preview","version":1,"input":{"records":"JSON","registry":"JSON or null" if plan else "JSON"},"graph_refs":[],"side_effects":False,"policy":"No persistent relock; approval is explicit workflow CLI. Caller-supplied registry is not authority."}

def run(node_id,data):
    if node_id not in IDS or not isinstance(data,dict) or set(data)!={"records","registry"}:raise ValueError("recovery node schema")
    ns,pin=_load_pure();v31=ns["v31"]
    if node_id==IDS[0]:
        value=ns["plan"](data["records"],data["registry"])
    else:
        registry=ns["_validate_registry"](data["registry"],pin)
        classified=v31.classify(ns["_validate_records"](data["records"]))
        checked=ns["_verified_candidates"](classified,registry["policies"])
        rows,count=v31.selective_reexecute(classified,checked,registry["policies"])
        value={"status":"PURE_POLICY_PREVIEW","approval_authority":False,"registry_persisted":False,"rows":rows,"reexecuted":count,"cached_unchanged":len(rows)-count,"remaining_holds":sum(x["label"]=="HOLD" for x in rows),"runtime_llm_calls":0}
    _snapshot() # Fail closed if any pinned dependency changed during computation.
    return value

