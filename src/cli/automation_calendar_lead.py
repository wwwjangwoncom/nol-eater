"""Pure caller-supplied JSON checks. No network, scheduling or publication."""
import datetime as dt
import hashlib
import json
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit, unquote_plus

IDS = {
    "calendar.event_check.v1": "Compare timezone-aware candidate with supplied calendar intervals",
    "patec.lead_filter.v1": "Filter supplied sales leads with duplicate precedence and bounded normalization",
}

def check(ok, message):
    if not ok:
        raise ValueError(message)

def exact(value, keys):
    check(type(value) is dict and set(value) == set(keys), "Unexpected or missing fields")

def text(value, limit=4096):
    check(type(value) is str and 0 < len(value) <= limit and value.strip()
          and not re.search(r"[\x00-\x1f\x7f]", value), "Invalid text")
    return value

def array(value, limit=1000):
    check(type(value) is list and len(value) <= limit, "Invalid bounded list")
    return value

def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

def seal(value):
    encoded=json.dumps(value, sort_keys=True, separators=(",",":"), ensure_ascii=False, allow_nan=False)
    return dict(value, result_sha256=hashlib.sha256(encoded.encode("utf-8")).hexdigest())

def moment(s):
    # Restrict to explicit ISO date/time plus UTC or signed hh:mm offset.
    check(type(s) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)",s), "Expected timezone-aware ISO 8601 timestamp")
    check(not s.endswith("-00:00"), "Unknown timezone offset")
    if not s.endswith("Z"):
        check(int(s[-5:-3])<24 and int(s[-2:])<60,"Invalid timezone offset")
    try:
        parsed=dt.datetime.fromisoformat(s.replace("Z","+00:00"))
        return parsed.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("Invalid timestamp") from None

def format_time(s):
    return s.isoformat().replace("+00:00","Z")

def read_event(event):
    exact(event,["title","start","end"])
    title=norm(text(event["title"],512))
    start,end=moment(event["start"]),moment(event["end"])
    check(start < end, "Event must have a positive interval")
    return title,start,end

def calendar(data):
    exact(data,["candidate","existing","prep_minutes"])
    prep=data["prep_minutes"]
    check(type(prep) in (int,float) and 0 <= prep <= 10080 and prep == int(prep),"Invalid preparation minutes")
    title,start,end=read_event(data["candidate"])
    duplicates=[]; conflicts=[]
    for i,row in enumerate(array(data["existing"])):
        t,s,e=read_event(row)
        if (t,s,e)==(title,start,end): duplicates.append(i)
        if start < e and s < end:
            conflicts.append({"index":i,"overlap_start":format_time(max(start,s)),"overlap_end":format_time(min(end,e))})
    try: at=format_time(start-dt.timedelta(minutes=int(prep)))
    except OverflowError: raise ValueError("Preparation timestamp out of range") from None
    return seal({"has_duplicate":bool(duplicates),"duplicate_indices":duplicates,"conflicts":conflicts,"prep_brief_at":at,"advisory_only":True})

def canonical_url(value):
    value=text(value,2048).strip()
    check(not any(c.isspace() for c in value) and "\\" not in value,"Invalid URL")
    try:
        u=urlsplit(value)
        check(u.scheme.lower() in ("http","https") and bool(u.hostname) and u.username is None and u.password is None,"Invalid URL")
        host=u.hostname.lower()
        port=u.port
        # Preserve path and query case, parameters and order: these can have server-specific semantics.
        scheme=u.scheme.lower()
        if ":" in host: host="["+host+"]"
        netloc=host+(":"+str(port) if port is not None and (scheme,port) not in (("https",443),("http",80)) else "")
        query="&".join(x for x in u.query.split("&") if x and not unquote_plus(x.split("=",1)[0]).casefold().startswith("utm_"))
        path=u.path.rstrip("/")
        return urlunsplit((scheme,netloc,path,query,""))
    except (ValueError,UnicodeError):
        raise ValueError("Invalid URL") from None

# Only obvious bounded legal wrappers; never remove company-name infixes.
PREFIX=re.compile(r"^(?:(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사)\s*)+")
SUFFIX=re.compile(r"(?:\s*(?:\(\s*주\s*\)|주식회사|\(\s*유\s*\)|유한회사|股份有限公司|有限责任公司|有限公司)|(?:[\s,]+)(?:co\.?\s*,?\s*ltd\.?|limited|ltd\.?|incorporated|inc\.?|llc|plc|gmbh|ag|corp\.?|corporation|s\.a\.))$")
def company(value):
    s=norm(text(value,512))
    s=PREFIX.sub("",s).strip(" ,")
    while True:
        nxt=SUFFIX.sub("",s).strip(" ,")
        if nxt==s: break
        s=nxt
    check(bool(s),"Invalid normalized company")
    return s

def leads(data):
    exact(data,["candidates","seen_urls","seen_companies","mute_keywords"])
    seen_url=set(canonical_url(u) for u in array(data["seen_urls"]))
    seen_company=set(company(c) for c in array(data["seen_companies"]))
    keywords=list(dict.fromkeys(norm(text(k,256)) for k in array(data["mute_keywords"])))
    new=[]; duplicate=[]; muted=[]
    for i,row in enumerate(array(data["candidates"])):
        exact(row,["company","url","title","spec"])
        cn=company(row["company"]); url=canonical_url(row["url"])
        title=text(row["title"]); spec=row["spec"]
        check(type(spec) is str and len(spec)<=4096 and not re.search(r"[\x00-\x1f\x7f]",spec),"Invalid spec")
        reasons=[]
        if url in seen_url: reasons.append("url")
        if cn in seen_company: reasons.append("company")
        # All prior candidates are counted, even if muted; duplicate wins over mute.
        seen_url.add(url); seen_company.add(cn)
        if reasons: duplicate.append({"index":i,"reason":"duplicate","matched_on":reasons,"candidate":row}); continue
        fields=[norm(row["company"]),norm(title),norm(spec)]
        matches=[word for word in keywords if any(word in f for f in fields)]
        if matches: muted.append({"index":i,"reason":"mute_keyword","matched_keywords":matches,"candidate":row}); continue
        new.append(row)
    return seal({"new_leads":new,"skipped_duplicates":duplicate,"skipped_muted":muted,"advisory_only":True})

def run(node_id,data):
    return {"calendar.event_check.v1":calendar,"patec.lead_filter.v1":leads}[node_id](data)

def describe(ident):
    return {"id":ident,"description":IDS[ident],"version":"1.0.0","backend":"python-qa",
            "capabilities":{"file":False,"network":False,"llm":False,"state":False}}
