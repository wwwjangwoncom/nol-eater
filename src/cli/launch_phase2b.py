"""Pure launch preflight, capability and 2-hour monitor plans; supplied observations only."""
import hashlib,json,re
PREFLIGHT="launch.preflight_check.v1"
CAPABILITY="launch.channel_capability_check.v1"
MONITOR="launch.post_monitor.v1"
IDS={PREFLIGHT:"Check draft/account and exact duplicate before owner review",CAPABILITY:"Evaluate supplied platform capabilities without guessing",MONITOR:"Diff bounded supplied 2-hour launch observations"}
CHANNELS=("github","youtube","x","peerlist","dev","hashnode","show_hn","reddit_openai","reddit_claudecode","reddit_localllama")
COMMENT_CHANNELS=("peerlist","dev","hashnode")
MAX=2**53-1
def require(ok):
    if not ok:raise ValueError("Invalid bounded launch phase2 input")
def fields(v,keys):require(type(v) is dict and set(v)==set(keys))
def arr(v,n):require(type(v) is list and len(v)<=n);return v
def text(v,n):require(type(v) is str and 0<len(v)<=n and "\0" not in v);return v
def integer(v,n=0):require(type(v) in (int,float) and n<=v<=MAX and int(v)==v);return int(v)
def boolean(v):require(type(v) is bool);return v
def nullable(v):require(v is None or type(v) is bool);return v
def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def digest(v):require(type(v) is str and re.fullmatch("[a-f0-9]{64}",v));return v
def channel(v):require(v in CHANNELS);return v
def sealed(v):v.update(advisory_only=True,publication_authorized=False,external_actions=0,extra_llm_calls=0);return {**v,"result_sha256":sha(v)}
def preflight(v):
    fields(v,("channel","draft","logged_in","account_verified","prior_posts"))
    ch=channel(v["channel"]);draft=text(v["draft"],32768).replace("\r\n","\n").replace("\r","\n")
    require(draft.strip() and not any(0xd800<=ord(c)<=0xdfff for c in draft));login=nullable(v["logged_in"]);verified=nullable(v["account_verified"])
    h=hashlib.sha256(draft.encode()).hexdigest();seen=set()
    for p in arr(v["prior_posts"],1000):
        fields(p,("channel","post_sha256"));key=(channel(p["channel"]),digest(p["post_sha256"]));require(key not in seen);seen.add(key)
    reasons=[]
    if ch=="show_hn":reasons.append("show_hn_forbidden")
    if re.search(r"(?<![A-Za-z0-9_])patec[ \t\n]+co(?:\.|(?![A-Za-z0-9_]))",draft,re.I):reasons.append("forbidden_company_reference")
    if login is not True:reasons.append("login_not_confirmed")
    if verified is not True:reasons.append("account_not_confirmed")
    if (ch,h) in seen:reasons.append("duplicate_post_hash")
    return sealed({"channel":ch,"post_sha256":h,"status":"HOLD" if reasons else "REVIEW_ONLY","reasons":reasons})
def capability(v):
    fields(v,("channel","http_status","phone_verified","clickable_links","custom_thumbnail","account_age_days","required_age_days","link_count","max_links"))
    ch=channel(v["channel"]);http=None if v["http_status"] is None else integer(v["http_status"],100);require(http is None or http<=599)
    observations={k:nullable(v[k]) for k in ("phone_verified","clickable_links","custom_thumbnail")}
    nums={k:None if v[k] is None else integer(v[k]) for k in ("account_age_days","required_age_days","link_count","max_links")}
    checks=[]
    def add(name,value):checks.append({"check":name,"status":"PASS" if value is True else "HOLD","reason":"confirmed" if value is True else "unconfirmed_or_unavailable"})
    add("http_access",None if http is None else 200<=http<300)
    if http==403:checks[-1]["reason"]="http_403_access_blocked"
    if ch=="youtube":
        for k,val in observations.items():add(k,val)
    if ch=="hashnode":
        a,b,c,d=(nums[k] for k in ("account_age_days","required_age_days","link_count","max_links"))
        add("account_age_limit",None if a is None or b is None else a>=b)
        add("link_limit",None if c is None or d is None else c<=d)
    if ch=="show_hn":add("channel_allowed",False);checks[-1]["reason"]="show_hn_forbidden"
    return sealed({"channel":ch,"status":"HOLD" if any(x["status"]=="HOLD" for x in checks) else "REVIEW_ONLY","checks":checks,"observation_scope":"caller_supplied_only"})
def snapshot(v):
    fields(v,("observed_at_ms","github","youtube_oembed","comments"));t=integer(v["observed_at_ms"])
    g=v["github"]
    if g is not None:fields(g,("stars","forks","issues"));g={k:integer(g[k]) for k in ("stars","forks","issues")}
    y=nullable(v["youtube_oembed"]);comments=None if v["comments"] is None else {}
    for c in arr(v["comments"] if comments is not None else [],1000):
        fields(c,("channel","comment_id","content_sha256"));ch=c["channel"];require(ch in COMMENT_CHANNELS)
        cid=text(c["comment_id"],128);require(re.fullmatch("[A-Za-z0-9_.:-]+",cid));key=(ch,cid);require(key not in comments);comments[key]=digest(c["content_sha256"])
    return t,g,y,comments
def monitor(v):
    fields(v,("previous","current"));pt,pg,py,pc=snapshot(v["previous"]);ct,cg,cy,cc=snapshot(v["current"]);require(ct>=pt)
    elapsed=ct-pt;ready=elapsed>=7200000
    deltas={k:cg[k]-pg[k] for k in ("stars","forks","issues")} if pg is not None and cg is not None else None
    changes=[{"channel":ch,"comment_id":cid,"kind":"new" if (ch,cid) not in pc else "edited","content_sha256":cc[ch,cid]} for ch,cid in sorted(cc) if pc.get((ch,cid))!=cc[ch,cid]] if pc is not None and cc is not None else None
    ychanged=py is not None and cy is not None and py!=cy
    return sealed({"status":"READY" if ready else "HOLD","elapsed_ms":elapsed,"interval_ms":7200000,"github_deltas":deltas,"youtube_oembed":{"previous":py,"current":cy,"changed":ychanged},"comment_changes":changes,"should_report":ready and ((deltas is not None and any(deltas.values())) or ychanged or bool(changes)),"observations_incomplete":pg is None or cg is None or py is None or cy is None or pc is None or cc is None,"scheduled":False})
def run(node_id,data):
    require(node_id in IDS);return {PREFLIGHT:preflight,CAPABILITY:capability,MONITOR:monitor}[node_id](data)
def describe(node_id):
    require(node_id in IDS);return {"id":node_id,"name":IDS[node_id],"description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded supplied observations","output":"deterministic advisory plan"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
