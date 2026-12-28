"""Bounded notification extraction + public-reply observation validation; no network/scraping."""
import hashlib,json,re
from datetime import datetime
EXTRACT="mail.reply_extract.v1"
FETCH="community.reply_fetch.v1"
IDS={EXTRACT:"Extract conservative direct reply candidates from supplied notification",FETCH:"Validate supplied public reply observation and parent context"}
DOMAINS={"itch":("itch.io","updates.itch.io"),"dev":("dev.to",),"hashnode":("hashnode.com","mail.hashnode.com"),"github":("github.com",),"peerlist":("peerlist.io",),"x":("x.com","twitter.com"),"youtube":("youtube.com",),"reddit":("reddit.com","redditmail.com"),"discord":("discord.com","discordapp.com")}
PLATFORMS=tuple(DOMAINS)
def require(x):
    if not x:raise ValueError("Invalid bounded reply observation")
def fields(v,keys):require(type(v) is dict and set(v)==set(keys))
def text(v,n,empty=False):
    require(type(v) is str and len(v)<=n and (empty or bool(v.strip())) and "\0" not in v and not any(0xd800<=ord(c)<=0xdfff for c in v));return v.replace("\r\n","\n").replace("\r","\n")
def arr(v,n):require(type(v) is list and len(v)<=n);return v
def flag(v):require(type(v) is bool);return v
def nullable(v):require(v is None or type(v) is bool);return v
def digest(v):require(type(v) is str and re.fullmatch("[a-f0-9]{64}",v));return v
def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def seal(v):v.update(advisory_only=True,publication_authorized=False,external_actions=0,extra_llm_calls=0);return {**v,"result_sha256":sha(v)}
def sender(v):
    x=text(v,512).strip();require("\n" not in x)
    if "<" in x or ">" in x:
        m=re.fullmatch(r"[^<>]*<([^<>]+)>",x)
        if not m:return None,None
        x=m[1]
    m=re.fullmatch(r"([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+)@([A-Za-z0-9.-]+)",x)
    if not m:return None,None
    domain=m[2].lower();return domain,next((p for p,ds in DOMAINS.items() if domain in ds),None)
def spliturl(v):
    # No URL percent decoding, userinfo, non-HTTPS, redirects, alternate ports, or arbitrary domains.
    if type(v) is not str or len(v)>2048 or "%" in v or "\\" in v:return None
    m=re.fullmatch(r"https://([A-Za-z0-9.-]+)(/[A-Za-z0-9_./~-]*)?(?:\?([A-Za-z0-9_.=&-]+))?(?:#([A-Za-z0-9_.:-]+))?",v)
    if not m:return None
    host=m[1].lower();path=m[2] or "/";q=m[3] or "";frag=m[4] or ""
    if "//" in path or any(s in (".","..") for s in path.split("/")):return None
    pairs={}
    for item in q.split("&") if q else []:
        if "=" not in item:return None
        k,val=item.split("=",1)
        if not k or k in pairs:return None
        pairs[k]=val
    return host,path.rstrip("/") or "/",pairs,frag
def direct(platform,url):
    parts=spliturl(url)
    if parts is None:return None
    h,p,q,f=parts;rid=tid=canonical=None
    def match(r):return re.fullmatch(r,p)
    if platform=="itch" and h=="itch.io":
        m=match(r"/post/([0-9]{1,20})")
        if m and not f:rid=m[1];canonical="https://itch.io"+p
    elif platform=="dev" and h=="dev.to":
        m=match(r"/([A-Za-z0-9_-]{1,64})/comment/([A-Za-z0-9]{1,32})")
        if m and not f:rid=m[2];canonical="https://dev.to"+p
    elif platform=="github" and h=="github.com":
        m=match(r"/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})/(issues|pull|discussions)/([0-9]{1,20})");a=re.fullmatch(r"(?:issuecomment-|discussion_r|discussioncomment-)([0-9]{1,20})",f)
        if m and a:rid=a[1];tid=f"{m[1].lower()}/{m[2].lower()}/{m[3]}/{m[4]}";canonical="https://github.com/"+tid+"#"+f
    elif platform=="hashnode" and re.fullmatch(r"[A-Za-z0-9-]+\.hashnode\.dev",h):
        m=match(r"/[A-Za-z0-9_-]{1,200}");a=re.fullmatch(r"comment-([A-Za-z0-9_-]{1,100})",f)
        if m and a:rid=a[1];tid=h+p;canonical="https://"+h+p+"#"+f
    elif platform=="peerlist" and h=="peerlist.io":
        m=match(r"/[A-Za-z0-9_-]{1,80}/project/[A-Za-z0-9_-]{1,200}");a=re.fullmatch(r"comment-([A-Za-z0-9_-]{1,100})",f)
        if m and a:rid=a[1];tid=p;canonical="https://peerlist.io"+p+"#"+f
    elif platform=="x" and h in ("x.com","twitter.com"):
        m=match(r"/([A-Za-z0-9_]{1,64})/status/([0-9]{1,20})")
        if m and not f:rid=m[2];canonical="https://x.com"+p
    elif platform=="youtube" and h in ("youtube.com","www.youtube.com"):
        if p=="/watch" and re.fullmatch("[A-Za-z0-9_-]{11}",q.get("v","")) and re.fullmatch("[A-Za-z0-9_.-]{1,160}",q.get("lc","")) and not f:rid=q["lc"];tid=q["v"];canonical="https://www.youtube.com/watch?v="+tid+"&lc="+rid
    elif platform=="reddit" and h in ("reddit.com","www.reddit.com","old.reddit.com"):
        m=match(r"/r/([A-Za-z0-9_]{1,50})/comments/([A-Za-z0-9]{1,20})/([A-Za-z0-9_-]{1,200})/([A-Za-z0-9]{1,20})")
        if m and not f:rid=m[4];tid=m[2];canonical="https://www.reddit.com"+p+"/"
    elif platform=="discord" and h in ("discord.com","discordapp.com"):
        m=match(r"/channels/([0-9]{1,20})/([0-9]{1,20})/([0-9]{1,20})")
        if m and not f:rid=m[3];tid=m[1]+"/"+m[2];canonical="https://discord.com"+p
    return {"reply_url":canonical,"thread_id":tid,"reply_id":rid} if canonical else None
def extract(v):
    fields(v,("mailbox","sender","subject","text","html","sender_authenticated","prior_dedup_sha256"))
    require(v["mailbox"] in ("gmail","naver"));domain,platform=sender(v["sender"]);title=text(v["subject"],512).strip();require("\n" not in title);a=text(v["text"],65536,True);b=text(v["html"],131072,True);auth=nullable(v["sender_authenticated"]);prior=set()
    for x in arr(v["prior_dedup_sha256"],1000):digest(x);require(x not in prior);prior.add(x)
    found={};threads=set();tracking=False
    for m in re.finditer(r"https://[^\s<>\"'()]+",a+"\n"+b):
        u=m[0].replace("&amp;","&").replace("&#38;","&").rstrip(".,;!?")
        if len(found)>100:require(False)
        if platform=="dev" and re.match(r"https://(?:url[0-9]+\.dev\.to|cio\.dev\.to)/",u):tracking=True
        if platform=="itch":
            t=re.fullmatch(r"https://itch\.io/t/([0-9]{1,20})/[A-Za-z0-9_-]{1,200}/?",u)
            if t:threads.add(t[1])
        x=direct(platform,u)
        if x:found[x["reply_url"]]=x;require(len(found)<=100)
    explicit=set()
    if platform=="itch":
        for anchor in re.finditer(r'''<a\b[^>]{0,2048}href\s*=\s*["'](https://itch\.io/post/[0-9]{1,20})["'][^>]{0,2048}>([\s\S]{0,1024}?)</a>''',b,re.I):
            label=re.sub(r"<[^>]*>","",anchor[2]).strip()
            if re.match(r"Reply by\s+\S",label,re.I):explicit.add(anchor[1])
    grouped=platform=="itch" and len(found)>1 and set(found)==explicit and len(threads)==1
    candidates=[found[k].copy() for k in sorted(found)] if len(found)==1 or grouped else []
    for x in candidates:
        if platform=="itch" and len(threads)==1:x["thread_id"]=next(iter(threads))
        x["dedup_sha256"]=sha({"platform":platform,"reply_url":x["reply_url"]})
        x["duplicate"]=x["dedup_sha256"] in prior
    candidate=candidates[0].copy() if len(candidates)==1 else None
    if candidate:
        candidate.pop("dedup_sha256");candidate.pop("duplicate")
    key=sha({"platform":platform,"reply_url":candidate["reply_url"]}) if candidate else sha({"platform":platform,"reply_urls":[x["reply_url"] for x in candidates]}) if grouped else sha({"platform":platform,"sender_domain":domain,"title":title,"content_sha256":sha([a,b])})
    reasons=[]
    if platform is None:reasons.append("unknown_sender_domain")
    if auth is not True:reasons.append("sender_authentication_unconfirmed")
    if len(found)>1 and not grouped:reasons.append("ambiguous_direct_reply_links")
    elif not candidates:reasons.append("opaque_tracking_link" if tracking else "no_direct_reply_url")
    if len(threads)>1 and platform=="itch":reasons.append("ambiguous_thread_links")
    if key in prior or candidates and all(x["duplicate"] for x in candidates):reasons.append("duplicate_notification")
    return seal({"mailbox":v["mailbox"],"sender_domain":domain,"platform":platform,"title":title,"candidate":candidate,"candidates":candidates,"candidate_count":len(found),"dedup_sha256":key,"status":"HOLD" if reasons else "LINK_CANDIDATE","reasons":reasons,"reply_identity_verified":False})

def fetch(v):
    fields(v,("platform","reply_url","source_url","source_kind","http_status","public_observation","reply"));platform=v["platform"];require(platform in PLATFORMS)
    req=direct(platform,text(v["reply_url"],2048));src=text(v["source_url"],2048);kind=v["source_kind"];require(kind in ("public_api","public_html"))
    status=v["http_status"];require(status is None or type(status) in (int,float) and int(status)==status and 100<=status<=599)
    public=nullable(v["public_observation"]);reasons=[]
    if platform not in ("github","dev"):reasons.append("unverified_public_read_path")
    if not req:reasons.append("invalid_direct_reply_url")
    if public is not True:reasons.append("public_observation_unconfirmed")
    if status!=200:reasons.append("http_read_unconfirmed")
    verified_source=False
    if req:
        if kind=="public_html":
            x=direct(platform,src);verified_source=bool(x and x["reply_url"]==req["reply_url"])
        elif platform=="github":
            m=re.fullmatch(r"https://api\.github\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/comments/([0-9]{1,20})",src)
            verified_source=bool(m and req["thread_id"] and req["thread_id"].startswith(m[1].lower()+"/"+m[2].lower()+"/") and m[3]==req["reply_id"] and "/discussions/" not in req["thread_id"])
            collection=re.fullmatch(r"https://api\.github\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([0-9]{1,20})/comments",src)
            verified_source=verified_source or bool(collection and req["thread_id"]==collection[1].lower()+"/"+collection[2].lower()+"/issues/"+collection[3])
        elif platform=="dev":verified_source=src=="https://dev.to/api/comments/"+req["reply_id"]
    if not verified_source:reasons.append("source_reply_link_mismatch")
    out=None
    if v["reply"] is None:reasons.append("reply_content_unavailable")
    else:
        r=v["reply"];fields(r,("reply_id","author","content","created_at","parent_title","parent_url"))
        rid=text(r["reply_id"],160);author=text(r["author"],128);content=text(r["content"],32768);parent_title=text(r["parent_title"],512);parent_url=text(r["parent_url"],2048)
        if not req or rid!=req["reply_id"]:reasons.append("reply_id_mismatch")
        parent=spliturl(parent_url)
        parent_ok=bool(parent and not parent[2] and not parent[3] and ((platform=="github" and req and parent[0]=="github.com" and parent[1].lower()=="/"+req["thread_id"]) or (platform=="dev" and parent[0]=="dev.to" and re.fullmatch(r"/[A-Za-z0-9_-]{1,64}/[A-Za-z0-9_-]{1,200}",parent[1]))))
        if not parent_ok:reasons.append("parent_context_unconfirmed")
        at=r["created_at"]
        if at is not None:
            require(type(at) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,3})?Z",at) and at>="1900-01-01")
            try:datetime.fromisoformat(at.replace("Z","+00:00"))
            except ValueError:raise ValueError("Invalid timestamp") from None
        else:reasons.append("exact_timestamp_unavailable")
        if not [x for x in reasons if x not in ("exact_timestamp_unavailable","http_read_unconfirmed")] and status in (None,200):out={"reply_id":rid,"author":author,"content":content,"created_at":at,"parent_title":parent_title,"parent_url":parent_url}
    return seal({"platform":platform,"status":"HOLD" if reasons else "OBSERVATION_READY","reasons":reasons,"reply":out,"reply_url":req["reply_url"] if req else None,"source_scope":"caller_supplied_public_observation_only","network_fetch_performed":False})
def run(node_id,v):
    require(node_id in IDS);return {EXTRACT:extract,FETCH:fetch}[node_id](v)
def describe(node_id):
    require(node_id in IDS);return {"id":node_id,"name":IDS[node_id],"description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded notification or public observation","output":"advisory direct-link candidate or canonical reply"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
