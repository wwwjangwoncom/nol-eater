"""Pure gates on caller-supplied records. No API, files, persistent state or LLM."""
import re
import math
from datetime import datetime, timezone, timedelta
from decimal import Decimal

IDS = {
    "notion.poll_diff.v1": "New and edited Notion rows matched to explicitly selected speakers",
    "radar.metrics_diff.v1": "Positive GitHub/HN metric changes with optional KST rest window",
    "mail.triage_filter.v1": "Exact-address and reply-aware message filtering",
    "slack.thread_diff.v1": "Exact decimal Slack timestamp cursor with self-message exclusion",
}

def require(condition, msg):
    if not condition:
        raise ValueError(msg)

def fields(value, required, optional=()):
    require(type(value) is dict and set(required) <= value.keys() <= set(required) | set(optional), "Unexpected or missing fields")

def text(value, label, maxlen=4096, empty=False):
    require(type(value) is str and len(value) <= maxlen and (empty or bool(value.strip())) and not any(ord(c)<32 and c not in '\n\t' for c in value), "Invalid "+label)
    return value

def array(value, label, limit=1000):
    require(type(value) is list and len(value)<=limit, "Invalid "+label)
    return value

def integer(value):
    require(type(value) in (int,float) and math.isfinite(value) and value>=0 and value<=2**53-1 and value==int(value), "Invalid nonnegative metric")
    return int(value)

def flag(value):
    require(type(value) is bool, "Rest and message flags must be boolean")
    return value

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})")
def timestamp(value):
    text(value,"ISO timestamp",64)
    require(bool(_ISO.fullmatch(value)),"Timezone-aware ISO timestamp required")
    try:
        d=datetime.fromisoformat(value.replace("Z","+00:00"))
        require(d.tzinfo is not None,"Timezone required")
        return d
    except (ValueError,OverflowError):
        raise ValueError("Invalid ISO timestamp")
def utc(value):
    return timestamp(value).astimezone(timezone.utc)
def utc_text(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00","Z")
def rest_state(data, required_now=False):
    rest=flag(data.get("rest",False))
    now=data.get("now_kst")
    require(not (required_now or rest) or now is not None,"now_kst is required")
    if now is None:
        return False
    d=timestamp(now)
    require(d.utcoffset()==timedelta(hours=9),"now_kst must use +09:00")
    return rest and 0<=d.hour<5

def notion(data):
    fields(data,("rows","seen","speakers"),("now_kst","rest"))
    now_kst=data.get("now_kst")
    if now_kst is not None:
        require(type(now_kst) is str and now_kst.endswith("+09:00"),"now_kst must use +09:00")
    suppressed=rest_state(data)
    speakers=array(data["speakers"],"speakers",100)
    for s in speakers: text(s,"speaker",256)
    require(len(set(speakers))==len(speakers),"Duplicate speaker")
    seen=data["seen"];require(type(seen) is dict and len(seen)<=10000,"Invalid seen map")
    previous={}
    for key,stamp in seen.items():
        text(key,"seen ID",256);previous[key]=utc(stamp)
    next_seen=dict(seen);changes=[];ids=set()
    for row in array(data["rows"],"rows"):
        fields(row,("id","speaker","last_edited_time","title","status","detail"))
        ident=text(row["id"],"row ID",256);require(ident not in ids,"Duplicate row ID");ids.add(ident)
        speaker=text(row["speaker"],"speaker",256)
        text(row["title"],"title",512,True);text(row["status"],"status",256,True);text(row["detail"],"detail",32768,True)
        updated=utc(row["last_edited_time"])
        if speaker not in speakers: continue
        if ident not in previous or updated>previous[ident]:
            changes.append({"kind":"new" if ident not in previous else "edited","row":dict(row)})
            if not suppressed: next_seen[ident]=utc_text(updated)
    return {"changes":changes,"next_seen":next_seen,"should_fire":bool(changes) and not suppressed,"rest_suppressed":bool(changes) and suppressed}

def metrics(data):
    fields(data,("prev","curr","now_kst"),("rest",))
    suppressed=rest_state(data,True)
    def counts(x):
        fields(x,("github","hn_karma"));fields(x["github"],("stars","forks","issues","watchers"))
        return {"github":{k:integer(x["github"][k]) for k in ("stars","forks","issues","watchers")},"hn_karma":integer(x["hn_karma"])}
    p,c=counts(data["prev"]),counts(data["curr"])
    delta={**{k:c["github"][k]-p["github"][k] for k in ("stars","forks","issues","watchers")},"hn_karma":c["hn_karma"]-p["hn_karma"]}
    increased=[k for k,v in delta.items() if v>0]
    return {"deltas":delta,"increased":increased,"should_fire":bool(increased) and not suppressed,"rest_suppressed":bool(increased) and suppressed}

_ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+")
def address(value):
    value=text(value,"sender address",512).strip()
    require(not re.search(r"[\r\n\t]",value),"Invalid sender address")
    if "<" in value or ">" in value:
        match=re.fullmatch(r"[^<>]*<([^<>]+)>",value)
        require(match is not None and not re.search(r'[@,;]',value.split('<',1)[0]),"Invalid sender address");value=match.group(1).strip()
    require(_ADDRESS.fullmatch(value) is not None,"Invalid sender address")
    local,domain=value.rsplit("@",1)
    require(len(local)<=64 and not local.startswith(".") and not local.endswith(".") and ".." not in local,"Invalid sender address")
    # Normalize domain only; preserve local-part case and plus tags to avoid conflating distinct addresses.
    return local+"@"+domain.lower()

def triage(data):
    fields(data,("messages","important_senders","mute_keywords"))
    important={address(a) for a in array(data["important_senders"],"important senders",300)}
    muted=[text(k,"mute keyword",256).strip().casefold() for k in array(data["mute_keywords"],"mute keywords",300)]
    passed=[];blocked=[];ids=set()
    for m in array(data["messages"],"messages"):
        fields(m,("id","sender","subject","labels","is_reply"))
        ident=text(m["id"],"message ID",256);require(ident not in ids,"Duplicate message ID");ids.add(ident)
        sender=address(m["sender"]);subject=text(m["subject"],"subject",2048,True)
        labels=[text(l,"label",128).strip().casefold() for l in array(m["labels"],"labels",100)]
        reply=flag(m["is_reply"])
        local=sender.split("@",1)[0].split("+",1)[0].lower()
        if sender in important: reason="important_sender";keep=True
        elif reply:reason="reply";keep=True
        elif any(k in term for k in muted for term in [sender.casefold(),subject.casefold(),*labels]):reason="mute_keyword";keep=False
        elif local in {"noreply","no-reply","no_reply","donotreply","do-not-reply","do_not_reply"}: reason="no_reply_sender";keep=False
        elif re.search(r"(?:^|[._-])(?:notification|notifications|notify)(?:$|[._-])",local):reason="notification_sender";keep=False
        elif any(l in {"newsletter","newsletters","category_updates_newsletter"} for l in labels) or re.search(r"\bnewsletter\b",subject,re.I):reason="newsletter";keep=False
        elif any(l in {"category_promotions","promotions","promotion","promo","promotional"} for l in labels) or re.search(r"\b(?:promotions?|promotional|promo)\b",subject,re.I):reason="promotion";keep=False
        else:reason="unimportant";keep=False
        record={"id":ident,"sender":sender,"subject":subject,"labels":list(m["labels"]),"is_reply":reply,"reason":reason}
        (passed if keep else blocked).append(record)
    return {"passed":passed,"blocked":blocked,"should_fire":bool(passed)}

_SLACK_TS=re.compile(r"[0-9]{1,20}(?:\.[0-9]{1,18})?")
def decimal_ts(value):
    require(type(value) is str and _SLACK_TS.fullmatch(value) is not None,"Invalid Slack decimal timestamp")
    return Decimal(value)
def slack(data):
    fields(data,("messages","last_ts","self_user_id"))
    last=decimal_ts(data["last_ts"]);highest=last;next_last=data["last_ts"]
    self_id=text(data["self_user_id"],"self user ID",256)
    seen={};new=[]
    for m in array(data["messages"],"messages"):
        fields(m,("ts","user","text"));ts=decimal_ts(m["ts"]);user=text(m["user"],"user ID",256);text(m["text"],"message text",32768,True)
        if ts in seen:
            require(seen[ts]==m,"Conflicting duplicate Slack timestamp")
            continue
        seen[ts]=dict(m)
        if ts>highest:highest=ts;next_last=m["ts"]
        if ts>last and user!=self_id:new.append((ts,dict(m)))
    new.sort(key=lambda x:x[0])
    return {"new_messages":[m for _,m in new],"next_last_ts":next_last,"should_fire":bool(new)}

def run(node_id,data):
    return {"notion.poll_diff.v1":notion,"radar.metrics_diff.v1":metrics,"mail.triage_filter.v1":triage,"slack.thread_diff.v1":slack}[node_id](data)

def describe(node_id):
    return {"id":node_id,"description":IDS[node_id],"version":"1.0.0","backend":"python-qa","capabilities":{"file":False,"network":False,"llm":False,"state":False}}
