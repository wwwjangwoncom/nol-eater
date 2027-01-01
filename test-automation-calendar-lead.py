#!/usr/bin/env python3
"""Real CLI tests. Every fixture is synthetic; no actual customer/calendar data."""
import json, subprocess, sys, hashlib, copy
COUNT=0
def sha(x): return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def cli(*args, good=True):
    global COUNT
    p=subprocess.run([sys.executable,"nol.py",*args],capture_output=True,encoding="utf-8",timeout=15)
    j=json.loads(p.stdout)
    assert (p.returncode==0)==good,j
    if not good: assert "error" in j,j
    COUNT+=1
    return j
C="calendar.event_check.v1"; L="patec.lead_filter.v1"
ids=[x["id"] for x in cli("list","--all")["nodes"]]
assert C in ids and L in ids
for n in (C,L): assert not any(cli("inspect",n)["capabilities"].values())
def run(n,data,good=True):
    r=cli("run",n,"--input",json.dumps(data,ensure_ascii=False),good=good)
    if not good:return r
    v=r["result"]["value"]; h=v["result_sha256"]
    assert sha({k:x for k,x in v.items() if k!="result_sha256"})==h
    assert sha(v)==r["result_sha256"] and r["extra_llm_calls"]==0
    return v
def ev(title,start,end):return {"title":title,"start":start,"end":end}
def event(start,end,title="Demo"):return ev(title,start,end)
cal={"candidate":event("2026-12-28T10:30:00+09:00","2026-12-28T11:30:00+09:00","Sample  Meeting"),
     "existing":[event("2026-12-28T01:30:00Z","2026-12-28T02:30:00Z"," SAMPLE MEETING "),event("2026-12-28T02:30:00Z","2026-12-28T03:00:00Z","Boundary"),event("2026-12-28T01:00:00Z","2026-12-28T01:30:00Z"),event("2026-12-28T02:00:00Z","2026-12-28T03:00:00Z","Other"),event("2026-12-28T03:30:00Z","2026-12-28T04:30:00Z","sample meeting")],"prep_minutes":30}
r=run(C,cal); assert r["has_duplicate"] and r["duplicate_indices"]==[0]
assert [x["index"] for x in r["conflicts"]]==[0,3]
assert r["conflicts"][1]["overlap_start"]=="2026-12-28T02:00:00Z"
assert r["prep_brief_at"]=="2026-12-28T01:00:00Z"
assert run(C,cal)==r
ch=copy.deepcopy(cal);ch["existing"]=[ch["existing"][-1]];assert not run(C,ch)["has_duplicate"] and not run(C,ch)["conflicts"]
for ts in ("2026-12-28T10:30:00","2026-02-30T10:30:00Z","2026-12-28T10:30:00+00:60","2026-12-28T10:30:00-00:00","2026-12-28T10:30:00+24:00","2026-12-28T25:30:00Z"):
    ch=copy.deepcopy(cal);ch["candidate"]["start"]=ts;run(C,ch,False)
for p in (True,-1,30.5,10081,"30"):
    ch=copy.deepcopy(cal);ch["prep_minutes"]=p;run(C,ch,False)
ch=copy.deepcopy(cal);ch["candidate"]["end"]=ch["candidate"]["start"];run(C,ch,False)
def lead(company,url,title="Equipment",spec="Test spec"):return dict(company=company,url=url,title=title,spec=spec)
case=dict(candidates=[
 lead("Example B","HTTPS://EXAMPLE.COM:443/Line/?utm_source=test#frag"), # URL duplicate
 lead("  Ｅxample A Co., Ltd.  ","https://test.invalid/line","mute this"), # duplicate priority
 lead("Example C","https://example.com/line","Mute this"), # lower path case different, muted
 lead("Example C LLC","https://test.invalid/other"), # duplicate previously seen even muted
 lead("Example D","https://example.com/line2?x=A"),
 lead("Example E","https://example.com/line2?x=a"), # path/query case difference preserved
 lead("Example F","https://example.com/line2?x=A&utm_medium=foo#xx"),
 lead("(주)테스트","https://other.invalid/One"),
 lead("주식회사 테스트","https://other.invalid/Two"),
 lead("Factory Corp Technologies","https://other.invalid/Three"),
 lead("Factory Technologies","https://other.invalid/Four"),
 lead("Example G","https://example.com/line2?a=1&b=2"),
 lead("Example H","https://example.com/line2?b=2&a=1") # query order preserved
 ],seen_urls=["https://example.com/Line"],seen_companies=["Example A"],mute_keywords=["MUTE"])
l=run(L,case)
assert [v["index"] for v in l["skipped_duplicates"]]==[0,1,3,6,8],l
assert [v["index"] for v in l["skipped_muted"]]==[2],l
assert [x["company"] for x in l["new_leads"]]==["Example D","Example E","(주)테스트","Factory Corp Technologies","Factory Technologies","Example G","Example H"],l
assert l["skipped_duplicates"][1]["matched_on"]==["company"]
assert run(L,case)==l
for patch in ({"seen_urls":["https://a:b@example.com/"]},{"seen_urls":["file:///tmp/example"]},{"seen_urls":["https://example.com:99x/"]},{"seen_urls":["https://exa mple.com/"]},{"seen_companies":["(주)"]},{"mute_keywords":[" "]},{"candidates":[{"company":"Test"}]}):
    ch=copy.deepcopy(case);ch.update(patch);run(L,ch,False)
print(json.dumps({"status":"PASS","asserted_cli_calls":COUNT,"calendar_result_sha256":r["result_sha256"],"lead_result_sha256":l["result_sha256"],"extra_llm_calls":0,"fixtures_synthetic":True},indent=2))
