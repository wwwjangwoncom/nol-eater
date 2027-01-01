#!/usr/bin/env python3
"""Prepare a review candidate profile; never activates or edits the trusted runner pin."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
PROFILE=Path(__file__).with_name("design_dynamic_profile.json")

def sha(x):return hashlib.sha256(x).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reviewed-commit",required=True)
    p.add_argument("--out",required=True,help="New file only; not current trusted profile.")
    args=p.parse_args()
    commit=args.reviewed_commit
    if not re.fullmatch(r"[0-9a-f]{40}",commit): raise ValueError("exact commit SHA required")
    head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if head!=commit: raise ValueError("must point to the exact candidate HEAD reviewed independently")
    existing=json.loads(PROFILE.read_bytes())
    candidate={"schema":existing["schema"],"source_commit":commit,"entrypoint":existing["entrypoint"],"files":{}}
    for rel in existing["files"]:
        raw=subprocess.check_output(["git","show",commit+":"+rel],cwd=ROOT)
        if (ROOT/rel).read_bytes()!=raw: raise ValueError("source bytes differ from reviewed commit")
        candidate["files"][rel]={"sha256":sha(raw),"bytes":len(raw)}
    out=Path(args.out).resolve()
    if out==PROFILE.resolve(): raise ValueError("cannot replace active reviewed profile")
    raw=(json.dumps(candidate,sort_keys=True,indent=2)+"\n").encode("utf-8")
    with out.open("xb") as f:f.write(raw)
    print(json.dumps({"status":"REVIEW_CANDIDATE_ONLY","candidate_sha256":sha(raw),
                      "changed_assets":[k for k,v in candidate["files"].items() if existing["files"][k]!=v],
                      "next":"independent source review, then explicit activation of candidate profile and runner constant; never automatic"}))
if __name__=="__main__":main()
