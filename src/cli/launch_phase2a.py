"""Offline launch promotion plans. No actual writes, calls, or claims inference."""
import hashlib,json,re
IDS={
"profile.sync_manifest.v1":"Canonical six-channel profile manifest and observed diff",
"github.profile_readme_sync.v1":"Replace exactly one managed README block using supplied HTTP evidence",
"launch.report_bundle.v1":"Build report Markdown and proposed Notion row from supplied evidence",
"promo.draft_from_diff.v1":"Draft channel text only from explicitly verified facts and matched commit diff",
}
CHANNELS=("dev","github","hashnode","peerlist","x","youtube")
START="<!-- NOL-LAUNCH:START -->"
END="<!-- NOL-LAUNCH:END -->"
def require(x):
    if not x:raise ValueError("Invalid bounded launch input")
def exact(x,fields):
    require(type(x) is dict and set(x)==set(fields))
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def sha(x):return hashlib.sha256((x if isinstance(x,str) else canonical(x)).encode("utf-8")).hexdigest()
def text(x,n=2048,empty=False,multiline=False):
    require(type(x) is str and len(x)<=n and (empty or bool(x.strip())))
    require(not any(ord(c)<32 and (not multiline or c not in "\n\r\t") or ord(c)==127 or 0xD800<=ord(c)<=0xDFFF or 0x202A<=ord(c)<=0x202E or 0x2066<=ord(c)<=0x2069 for c in x))
    return x
def plain(x,n=2048,empty=False):
    x=text(x,n,empty)
    require(not re.search(r"[<>\x85\u2028\u2029]|\b(?:api[_ -]?key|password|secret|token)\s*[:=]",x,re.I))
    return x
def arr(x,maxn=100):require(type(x) is list and len(x)<=maxn);return x
def regex(x,p):return type(x) is str and re.fullmatch(p,x) is not None
def ident(x):require(regex(x,r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"));return x
def digest(x):require(regex(x,r"[0-9a-f]{64}"));return x
def tag(x):require(regex(x,r"v[0-9]{1,6}\.[0-9]{1,6}(?:\.[0-9]{1,6})?"));return x
def url(x):
    text(x,2048)
    # Uniform strict ASCII HTTPS direct link: no credentials, port, query, fragment, or encoded/control characters.
    require(regex(x,r"https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}(?:/[A-Za-z0-9._~/-]*)?"))
    host=x.split("/")[2];require(".." not in host and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",v) for v in host.split(".")))
    require(all(v not in (".","..") for v in x.split("/")[3:]));return x
def repo(x):require(regex(x,r"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+") and all(p not in (".","..") for p in x.split("/")[3:]));return x
def profile(x):
    exact(x,("bio","tagline","link"))
    return {"bio":plain(x["bio"],2400,True),"tagline":plain(x["tagline"],240,True),"link":None if x["link"] is None else url(x["link"])}
def sync(v):
    exact(v,("desired","observed"));exact(v["desired"],CHANNELS);exact(v["observed"],CHANNELS)
    desired={k:profile(v["desired"][k]) for k in CHANNELS}
    observed={k:None if v["observed"][k] is None else profile(v["observed"][k]) for k in CHANNELS}
    diff=[]
    for k in CHANNELS:
        if observed[k] is None:diff.append({"channel":k,"status":"unobserved","changes":[]})
        else:
            changes=[{"field":f,"before":observed[k][f],"after":desired[k][f]} for f in ("bio","tagline","link") if observed[k][f]!=desired[k][f]]
            if changes:diff.append({"channel":k,"status":"different","changes":changes})
    return {"manifest":desired,"manifest_sha256":sha(desired),"diff":diff,"all_match":not diff,"observed_scope":"caller_supplied"}
def http(e):
    exact(e,("url","status","body","body_sha256"));u=url(e["url"])
    require(type(e["status"]) in (int,float) and e["status"]==200)
    body=text(e["body"],262144,False,True);require(digest(e["body_sha256"])==sha(body))
    return {"url":u,"status":200,"body_sha256":e["body_sha256"]}
def readme(v):
    exact(v,("readme_url","evidence","slogan","version","link"))
    u=url(v["readme_url"]);require(u.startswith("https://raw.githubusercontent.com/") and u.endswith("/README.md") and len(u.split("/"))>=7)
    evidence=http(v["evidence"]);require(evidence["url"]==u)
    body=v["evidence"]["body"];require(body.count(START)==1 and body.count(END)==1)
    i=body.index(START)+len(START);j=body.index(END);require(i<=j)
    slogan=plain(v["slogan"],240);require(not re.search(r"[*_`\[\]\\]",slogan))
    version=tag(v["version"]);require(version=="v1.0")
    link=repo(v["link"])
    block="\n"+slogan+"\n\nRelease: "+version+"\n\n"+link+"\n"
    out=body[:i]+block+body[j:]
    return {"proposed_readme":out,"changed":out!=body,"before_sha256":sha(body),"after_sha256":sha(out),"http_evidence":evidence,"managed_block_only":True}
def path(x):
    text(x,512);require(regex(x,r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*") and all(v not in (".","..") for v in x.split("/")) and x.lower().endswith((".png",".jpg",".jpeg",".webp")))
    return x
def md(x):return re.sub(r"([\\`*_\[\]#|])",r"\\\1",x)
def report(v):
    exact(v,("title","links","screenshots","http_evidence","notion_data_source_id"))
    title=plain(v["title"],240);source=ident(v["notion_data_source_id"])
    evidence={}
    for e in arr(v["http_evidence"],50):
        r=http(e);require(r["url"] not in evidence);evidence[r["url"]]=r
    links=[]
    for x in arr(v["links"],50):
        exact(x,("label","url"));u=url(x["url"]);require(u in evidence and all(y["url"]!=u for y in links));links.append({"label":plain(x["label"],120),"url":u})
    require(bool(links) and set(evidence)=={x["url"] for x in links})
    shots=[]
    for x in arr(v["screenshots"],50):
        exact(x,("label","path","sha256"));p=path(x["path"]);require(all(y["path"]!=p for y in shots))
        shots.append({"label":plain(x["label"],120),"path":p,"sha256":digest(x["sha256"])})
    links.sort(key=lambda x:x["url"]);shots.sort(key=lambda x:x["path"])
    lines=["# "+md(title),"","## Direct links (supplied HTTP 200 evidence)"]
    for x in links:lines.append("- "+md(x["label"])+": "+x["url"]+" (SHA-256 "+evidence[x["url"]]["body_sha256"]+")")
    lines+=["","## Screenshot references (caller-supplied, not opened)"]
    for x in shots:lines.append("- "+md(x["label"])+": "+x["path"]+" (SHA-256 "+x["sha256"]+")")
    lines+=["","Evidence integrity checked offline; live authenticity not independently verified.",""]
    body="\n".join(lines);chunks=[{"type":"text","text":{"content":body[k:k+1000]}} for k in range(0,len(body),1000)]
    return {"report_md":body,"report_sha256":sha(body),"notion_payload":{"parent":{"type":"data_source_id","data_source_id":source},"properties":{"Message":{"title":[{"type":"text","text":{"content":title}}]},"Type":{"select":{"name":"보고"}},"Status":{"select":{"name":"대기"}},"Detail":{"rich_text":chunks}}},"link_count":len(links),"screenshot_count":len(shots),"evidence_scope":"caller_supplied_http_body_hash_and_screenshot_metadata"}
def draft(v):
    exact(v,("channel","from_tag","to_tag","repository","git_log","verified_facts"))
    ch=v["channel"];require(ch in CHANNELS);a=tag(v["from_tag"]);b=tag(v["to_tag"]);require(a!=b);link=repo(v["repository"])
    commits=set()
    for r in arr(v["git_log"],200):
        exact(r,("commit","subject"));require(regex(r["commit"],r"[0-9a-f]{40}") and r["commit"] not in commits);commits.add(r["commit"]);text(r["subject"],300)
    facts=[]
    for r in arr(v["verified_facts"],100):
        exact(r,("id","commit","text","evidence_sha256","verified"));require(r["verified"] is True and r["commit"] in commits)
        facts.append({"id":ident(r["id"]),"commit":r["commit"],"text":plain(r["text"],300),"evidence_sha256":digest(r["evidence_sha256"])})
    require(bool(facts) and len({r["id"] for r in facts})==len(facts));facts.sort(key=lambda r:r["id"])
    header="NOL-EATER "+b+" update"
    body=header+"\n"+"\n".join("- "+r["text"] for r in facts)+"\n"+link
    limits={"x":280,"github":4000,"youtube":5000,"peerlist":3000,"dev":10000,"hashnode":10000}
    require(len(body)<=limits[ch])
    return {"channel":ch,"draft":body,"from_tag":a,"to_tag":b,"fact_refs":facts,"draft_sha256":sha(body),"requires_human_review":True,"evidence_scope":"caller_attested_verified_facts; commit membership checked"}
def run(node_id,data):
    require(node_id in IDS)
    o={"profile.sync_manifest.v1":sync,"github.profile_readme_sync.v1":readme,"launch.report_bundle.v1":report,"promo.draft_from_diff.v1":draft}[node_id](data)
    o.update(advisory_only=True,external_actions=0,extra_llm_calls=0)
    return {**o,"result_sha256":sha(o)}
def describe(node_id):
    return {"id":node_id,"name":node_id,"description":IDS[node_id],"version":"1.0.0","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded caller supplied JSON","output":"advisory JSON"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
