import hashlib
import json
import re
import time

NODE_ID = "composer.selected_count.v1"
MAX_CASES = 5000
MAX_STR_LEN = 1024
_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_ALLOWED_ROW_KEYS = frozenset({"case_id", "input_fingerprint", "changed_dependencies"})


def _canonical_sha256(obj: dict) -> str:
    raw = json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _validate_row(row: object, seen: set[str]) -> str:
    if type(row) is not dict:
        raise ValueError("row must be dict")
    if set(row)!=_ALLOWED_ROW_KEYS:
        raise ValueError("missing case_id")
    unknown = set(row.keys()) - _ALLOWED_ROW_KEYS
    if unknown:
        raise ValueError(f"unknown keys: {sorted(unknown)}")
    cid = row["case_id"]
    if type(cid) is not str or not _CASE_ID_RE.fullmatch(cid):
        raise ValueError("invalid case_id")
    if cid.casefold() in seen:
        raise ValueError(f"duplicate case_id: {cid}")
    fingerprint=row["input_fingerprint"];deps=row["changed_dependencies"]
    if type(fingerprint) is not str or not re.fullmatch(r"[a-f0-9]{64}",fingerprint):
        raise ValueError("invalid input fingerprint")
    if type(deps) is not list or not 1<=len(deps)<=256 or not all(type(p) is str and 0<len(p)<=240 and p.isascii() for p in deps) or len(set(deps))!=len(deps):
        raise ValueError("invalid changed dependencies")
    seen.add(cid.casefold())
    return cid


def _validate_payload(payload: object) -> list:
    if type(payload) is not dict or set(payload.keys()) != {"selected_cases","selection_status"} or payload["selection_status"]!="READY":
        raise ValueError("payload must be dict with exact key 'selected_cases'")
    cases = payload["selected_cases"]
    if type(cases) is not list:
        raise ValueError("selected_cases must be list")
    if len(cases) > MAX_CASES:
        raise ValueError("selected_cases exceeds max length 5000")
    seen: set[str] = set()
    for row in cases:
        _validate_row(row, seen)
    return cases


def execute(node_id: str, payload: dict) -> dict:
    if node_id != NODE_ID:
        raise ValueError(f"unsupported node_id: {node_id}")
    start=time.perf_counter()
    cases = _validate_payload(payload)
    out = {"count": len(cases)}
    return {
        "node_id": node_id,
        "result": {"type": "object", "value": out},
        "result_sha256": _canonical_sha256(out),
        "extra_llm_calls": 0,"duration_ms":(time.perf_counter()-start)*1000,
    }


def verify_fixture():
    def row(cid):return {"case_id":cid,"input_fingerprint":"0"*64,"changed_dependencies":["src.py"]}
    pos_cases=[([],0),([row("one")],1),([row("one"),row("two"),row("three")],3)]
    receipt_shas=[]
    for rows,expected in pos_cases:
        receipt=execute(NODE_ID,{"selected_cases":rows,"selection_status":"READY"})
        if receipt["result"]["value"]!={"count":expected} or receipt["result_sha256"]!=_canonical_sha256({"count":expected}):
            raise ValueError("positive fixture mismatch")
        receipt_shas.append(receipt["result_sha256"])
    negatives=[
        {"selected_cases":[{"case_id":True}],"selection_status":"READY"},
        {"selected_cases":[{**row("x"),"extra":1}],"selection_status":"READY"},
        {"selected_cases":[row("dup"),row("dup")],"selection_status":"READY"},
        {"selected_cases":[row(str(i)) for i in range(MAX_CASES+1)],"selection_status":"READY"},
        {"selected_cases":[row("held")],"selection_status":"HOLD"},
        {"selected_cases":[{**row("bad"),"input_fingerprint":"bad"}],"selection_status":"READY"},
    ]
    for payload in negatives:
        try:execute(NODE_ID,payload)
        except ValueError:continue
        raise ValueError("negative fixture incorrectly accepted")
    return {"positive":len(pos_cases),"negative":len(negatives),"receipt_shas":receipt_shas}
