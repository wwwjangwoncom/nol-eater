#!/usr/bin/env python3
import copy, hashlib, json, os, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
NODES={"notion":"notion.poll_diff.v1","radar":"radar.metrics_diff.v1","mail":"mail.triage_filter.v1","slack":"slack.thread_diff.v1"}
tests=[];calls=0
def call(args,data=None,ok=True):
    global calls
    calls+=1
    cmd=[sys.executable,str(ROOT/"nol.py"),*args]
    if data is not None:cmd+=["--input",json.dumps(data,ensure_ascii=False)]
    p=subprocess.run(cmd,env={**os.environ,"PATH":""},capture_output=True,encoding="utf-8",cwd=ROOT,timeout=10)
    row=json.loads(p.stdout)
    if ok:
        assert p.returncode==0,row
    else:
        assert p.returncode==1 and row["error"]["code"] in ("SCHEMA","JSON"),row
    return row
def run(k,d,ok=True):
    row=call(["run",NODES[k]],d,ok)
    if not ok:return row
    assert row["backend"]=="python-automation" and row["extra_llm_calls"]==0,row
    result=row["result"]["value"]
    assert row["result_sha256"]==hashlib.sha256(json.dumps(result,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return row
def val(k,d):return run(k,d)["result"]["value"]
def mark(name):tests.append(name)
def clone(k):return copy.deepcopy(DATA[k])
DATA={k:json.loads((ROOT/"fixtures/automation_priority"/(k+".json")).read_text(encoding="utf-8")) for k in NODES}
all_nodes=call(["list","--automation"])["nodes"]
assert all(any(n["id"]==i and not any(n["capabilities"].values()) for n in all_nodes) for i in NODES.values());mark("all four registered, no capabilities")
hashes={}
for key,ident in NODES.items():
    assert call(["inspect",ident])["id"]==ident
    first=run(key,DATA[key]);second=run(key,DATA[key])
    assert first["result_sha256"]==second["result_sha256"] and first["result"]==second["result"]
    hashes[key]=first["result_sha256"];mark(key+" exact CLI replay")
n=val("notion",DATA["notion"]);assert n["should_fire"] and [x["kind"] for x in n["changes"]]==["new","edited"] and set(n["next_seen"])=={"r1","r2"};mark("notion selected row order and only relevant cursor")
d=clone("notion");d["seen"]=n["next_seen"];assert not val("notion",d)["should_fire"];mark("notion quiet after cursor")
d=clone("notion");d["seen"]["r2"]="2028-02-29T00:00:02Z";assert [x["row"]["id"] for x in val("notion",d)["changes"]]==["r1"];mark("notion equivalent UTC times not edited")
d=clone("notion");d["rest"]=True;res=val("notion",d);assert res["rest_suppressed"] and not res["should_fire"] and res["next_seen"]==d["seen"];mark("notion opt-in rest preserves unhandled cursor")
d=clone("notion");d["rows"][0]["last_edited_time"]="2028-02-29 00:00:00";run("notion",d,False);mark("notion malformed ISO rejected")
d=clone("notion");d["rows"].append(d["rows"][0]);run("notion",d,False);mark("notion duplicate row rejected")
r=val("radar",DATA["radar"]);assert r["should_fire"] and r["increased"]==["stars","hn_karma"] and r["deltas"]["issues"]==-1;mark("radar positive only, rest default off")
d=clone("radar");d["curr"]=d["prev"];assert not val("radar",d)["should_fire"];mark("radar quiet unchanged")
d=clone("radar");d["rest"]=True;assert not val("radar",d)["should_fire"];d["now_kst"]="2028-02-29T05:00:00+09:00";assert val("radar",d)["should_fire"];mark("radar strict 00-05 optional rest boundary")
d=clone("radar");d["curr"]["github"]["stars"]=-1;run("radar",d,False);mark("radar negative count rejected")
d=clone("radar");d["now_kst"]="2028-02-29T05:00:00Z";run("radar",d,False);mark("radar requires KST offset")
m=val("mail",DATA["mail"]);assert [x["id"] for x in m["passed"]]==["m1","m2"] and [x["reason"] for x in m["blocked"]]==["no_reply_sender","mute_keyword","unimportant"];mark("mail important/reply override")
d=clone("mail");d["messages"]=[dict(d["messages"][0],sender="trusted@example.org.evil.test")];assert not val("mail",d)["should_fire"];mark("mail domain lookalike blocked")
d=clone("mail");d["messages"]=[dict(d["messages"][0],sender="attacker@example.org, X <trusted@example.org>")];run("mail",d,False);mark("mail ambiguous multiple address rejected")
d=clone("mail");d["messages"]=[dict(d["messages"][0],sender="trusted+tag@example.org")];assert not val("mail",d)["should_fire"];mark("mail plus-tag not conflated")
d=clone("mail");d["messages"]=[];assert not val("mail",d)["should_fire"];mark("mail empty quiet")
d=clone("mail");d["messages"]=[dict(d["messages"][0],sender="notification@example.org",subject="ordinary",labels=[]),dict(d["messages"][0],id="m6",sender="muted-topic@example.org",subject="ordinary",labels=[]),dict(d["messages"][0],id="m7",sender="other@example.org",subject="ordinary",labels=["Muted topic"])] ;d["mute_keywords"]=["muted topic","muted-topic"];res=val("mail",d);assert not res["should_fire"] and [x["reason"] for x in res["blocked"]]==["notification_sender","mute_keyword","mute_keyword"];mark("mail notification sender and sender/label mute")
s=val("slack",DATA["slack"]);assert s["should_fire"] and len(s["new_messages"])==1 and s["new_messages"][0]["ts"]=="9007199254740993.000001" and s["next_last_ts"]=="9007199254740993.000002";mark("slack Decimal precision and self cursor included")
d=clone("slack");d["last_ts"]=s["next_last_ts"];assert not val("slack",d)["should_fire"];mark("slack quiet next cursor")
d=clone("slack");d["messages"][0]["ts"]="1e9";run("slack",d,False);mark("slack invalid timestamp rejected")
d=clone("slack");d["messages"].append(dict(d["messages"][0],text="conflict"));run("slack",d,False);mark("slack conflicting duplicate rejected")
d=clone("slack");d["messages"]=[d["messages"][0]];r=val("slack",d);assert not r["should_fire"] and r["next_last_ts"]==d["messages"][0]["ts"];mark("slack self-only cursor progresses")
print(json.dumps({"status":"PASS","tests":len(tests),"cli_calls":calls,"test_names":tests,"result_sha256":hashes,"environment":"PATH empty, sys.executable absolute; stdlib only","extra_llm_calls":0},indent=2))
