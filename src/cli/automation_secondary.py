"""Five offline advisory automation nodes. Data supplied by caller; no connectors or I/O."""
import hashlib
import html
import json
import math
import re
import unicodedata
from datetime import date
from urllib.parse import urlsplit, urlunsplit

IDS = {
    "daily.midnight_stats.v1": "Validate date/counters and create a deterministic daily journal",
    "deals.board_html.v1": "Filter supplied deals by eligibility, radius and date; return escaped HTML",
    "briefing.rank_pack.v1": "Deduplicate exact source/ID and rank by due date and priority",
    "customs.shipment_verify.v1": "Compare hashed shipment evidence and document readiness",
    "patec.outro_contact_check.v1": "Check supplied contact strings in outro and description; no OCR or external contact verification",
}

def check(c, message="Invalid bounded input"):
    if not c:
        raise ValueError(message)

def exact(d, required, optional=()):
    check(isinstance(d, dict) and set(required) <= d.keys() <= set(required) | set(optional), "Unexpected or missing fields")

def txt(v, maxlen=256):
    check(isinstance(v, str) and v.strip() and len(v)<=maxlen and not re.search(r"[\x00-\x1f\x7f]",v), "Invalid text")
    return v.strip()

def arr(v, maxlen=500):
    check(isinstance(v,list) and len(v)<=maxlen,"Invalid bounded array")
    return v

def num(v):
    return type(v) in (int,float) and math.isfinite(v)

def count(v):
    check(num(v) and v>=0 and v<=2**53-1 and int(v)==v,"Invalid count")
    return int(v)

def boolean(v):
    check(type(v)==bool,"Invalid boolean")
    return v

def day(v):
    check(isinstance(v,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",v) and v>="1900-01-01","Invalid KST date")
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError("Invalid calendar date") from None

def digest(v):
    return isinstance(v,str) and bool(re.fullmatch(r"[a-f0-9]{64}",v))

def seal(v,key="result_sha256"):
    return {**v,key:hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()}

def https(v):
    v=txt(v,2048)
    check(not re.search(r"[\s\\]",v),"Unsafe HTTPS URL")
    try:
        u=urlsplit(v)
        check(u.scheme.lower()=="https" and u.hostname and u.username is None and u.password is None,"Unsafe HTTPS URL")
        check(u.hostname.isascii() and re.fullmatch(r"[A-Za-z0-9.-]+",u.hostname),"Unsafe HTTPS host")
        port=u.port
        return urlunsplit(("https",u.hostname.lower()+(f":{port}" if port and port!=443 else ""),u.path or "/",u.query,u.fragment))
    except (ValueError,UnicodeError):
        raise ValueError("Unsafe HTTPS URL") from None

def label(d):
    return "No due date" if d is None else "D-day" if d==0 else f"D+{-d}" if d<0 else f"D-{d}"

def midnight(v):
    exact(v,["date","github","tests","developers_responded"]);day(v["date"])
    g=v["github"];exact(g,["repo","stars","forks","issues"])
    repo=txt(g["repo"]);check(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo),"Invalid repository name")
    github={"repo":repo,**{k:count(g[k]) for k in ("stars","forks","issues")}}
    exact(v["tests"],["passed","failed"]);tests={k:count(v["tests"][k]) for k in ("passed","failed")}
    count(tests["passed"]+tests["failed"])
    developers=[]
    for x in arr(v["developers_responded"]):
        x=txt(x,128).removeprefix("@").lower()
        check(re.fullmatch(r"[a-z0-9_.-]{1,128}",x),"Invalid developer handle");developers.append(x)
    developers=sorted(set(developers))
    journal=f'## {v["date"]}\n- GitHub: {repo} | stars {github["stars"]} | forks {github["forks"]} | issues {github["issues"]}\n- Tests: {tests["passed"]} passed / {tests["failed"]} failed\n- Developers responded: {len(developers)}\n'
    return seal({"date":v["date"],"stats":{"github":github,"tests":tests,"developers_responded":developers,"developers_responded_count":len(developers)},"verified":True,"github":github,"tests":tests,"developers_responded":developers,"developers_responded_count":len(developers),"stats_verified":True,"verification_scope":"supplied fields validated; source facts not independently verified","journal_template":journal,"drip_line":""})

def deal_board(v):
    exact(v,["today","deals"],["radius_km"])
    today=day(v["today"]);radius=v.get("radius_km",5)
    check(num(radius) and 0<radius<=5,"Invalid radius")
    rows=[];seen=set();excluded=[]
    for d in arr(v["deals"]):
        exact(d,["id","title","carrier","done","distance_km","location_tag","url"],["starts","expires","due"])
        key=txt(d["id"],128);check(key not in seen,"Duplicate deal ID");seen.add(key)
        title=txt(d["title"],512);loc=txt(d["location_tag"]);url=https(d["url"])
        check(("expires" in d)!=("due" in d),"Exactly one expiry date required")
        expiry=d.get("expires",d.get("due"));end=day(expiry);start=day(d["starts"]) if "starts" in d else None
        check(start is None or start<=end,"Invalid deal interval")
        carrier=re.sub(r"\s+","",txt(d["carrier"],64)).upper()
        check(carrier in {"LGU+","ALL","NONE","SKT","KT","SKT/KT","KT/SKT"},"Unknown carrier")
        done=boolean(d["done"]);distance=d["distance_km"];check(num(distance) and distance>=0,"Invalid distance")
        reasons=[]
        if carrier in {"SKT","KT","SKT/KT","KT/SKT"}:reasons.append("carrier_ineligible")
        if distance>radius:reasons.append("outside_radius")
        if not done and end<today:reasons.append("expired")
        if not done and start is not None and start>today:reasons.append("not_started")
        if reasons:
            excluded.append({"id":key,"reason":reasons[0],"reasons":reasons});continue
        dd=(end-today).days
        rows.append({"id":key,"title":title,"carrier":carrier,"starts":d.get("starts"),"expires":expiry,"done":done,"distance_km":distance,"location_tag":loc,"url":url,"dday":dd,"d_day":dd,"day_label":label(dd)})
    rows.sort(key=lambda r:(r["done"],r["d_day"],r["id"]))
    esc=lambda x:html.escape(str(x),quote=True)
    articles="".join('<article class="item"><h2>'+esc(r["title"])+"</h2><p>"+esc(r["location_tag"])+" · "+esc(r["distance_km"])+" km · "+esc(r["carrier"])+"</p><p>"+esc("Done" if r["done"] else r["day_label"])+" · "+esc(r["expires"])+'</p><a class="detail-btn" href="'+esc(r["url"])+'">상세 보기 ↗</a></article>' for r in rows)
    page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Deals</title><style>.detail-btn{display:inline-block;background:#187b42;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none}.item{padding:12px;margin:8px 0;border:1px solid #ddd}</style><main><h1>Deals · '+esc(v["today"])+"</h1>"+articles+"</main></html>"
    return seal({"today":v["today"],"radius_km":radius,"visible_count":len(rows),"cards":rows,"excluded":excluded,"exclusions":excluded,"html":page})

def briefing(v):
    exact(v,["today","items"]);today=day(v["today"]);priorities={"high":0,"normal":1,"low":2};by={};duplicates=[]
    for d in arr(v["items"]):
        exact(d,["source","id","title","due","url","priority"])
        source=txt(d["source"],32);check(source in {"mail","calendar","notion","todo"},"Unknown source")
        key=txt(d["id"],128);priority=d["priority"]
        if isinstance(priority,str):check(priority in priorities,"Invalid priority")
        else:check(num(priority) and priority==int(priority) and 0<=priority<=100,"Invalid priority");priority=int(priority)
        dd=None if d["due"] is None else (day(d["due"])-today).days
        row={"source":source,"id":key,"title":txt(d["title"],512),"due":d["due"],"url":https(d["url"]),"priority":priority,"dday":dd,"d_day":dd,"day_label":label(dd)}
        k=(source,key)
        if k in by:
            check(by[k]==row,"Conflicting duplicate source/ID");duplicates.append({"source":source,"id":key})
        else:by[k]=row
    rows=sorted(by.values(),key=lambda r:(r["d_day"] is None,r["d_day"] or 0,priorities[r["priority"]] if isinstance(r["priority"],str) else r["priority"],r["source"],r["id"]))
    ranked=[{**r,"rank":i} for i,r in enumerate(rows,1)]
    return seal({"today":v["today"],"dedup_scope":"exact source/id only; cross-source similar titles remain distinct","input_count":len(v["items"]),"unique_count":len(rows),"deduped":[{k:v for k,v in r.items() if k not in ("dday","d_day","day_label")} for r in by.values()],"dropped_duplicates":duplicates,"dropped_duplicates_count":len(duplicates),"with_dday":list(by.values()),"ranked":ranked,"cards_json":ranked,"cards":ranked})

COUNTRIES=set("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split())
def country(v,empty=True):
    return isinstance(v,str) and (v in COUNTRIES or empty and v=="")
def events(v):
    for e in arr(v,100):
        exact(e,["source_verified","carrier_code","waybill_sha256","shipment_event_sha256","document_evidence"])
        boolean(e["source_verified"]);check(isinstance(e["carrier_code"],str) and re.fullmatch(r"[A-Z0-9_-]{1,16}",e["carrier_code"]),"Invalid carrier")
        check(all(e[k] is None or digest(e[k]) for k in ("waybill_sha256","shipment_event_sha256")),"Invalid evidence digest")
        d=e["document_evidence"]
        if d is not None:
            exact(d,["kind","origin","verified","linked_waybill_sha256"])
            check(d["kind"] in ["CI","CO"] and country(d["origin"],False) and digest(d["linked_waybill_sha256"]),"Invalid document evidence")
            boolean(d["verified"])
    return v
def tokens(e):
    if not e["source_verified"]:return set()
    return {(kind,e["carrier_code"],e[k]) for kind,k in (("w","waybill_sha256"),("e","shipment_event_sha256")) if e[k] is not None}
def customs(v):
    fields=["has_ci","has_pl","has_co","has_biz_cert","subject_has_waybill"]
    exact(v,["tracking_events_a","tracking_events_b","dispatch_country","claimed_origin",*fields])
    for k in fields:boolean(v[k])
    check(country(v["dispatch_country"]) and country(v["claimed_origin"]),"Invalid country")
    a,b=events(v["tracking_events_a"]),events(v["tracking_events_b"]);all_rows=a+b
    common=set().union(*(tokens(e) for e in a)) & set().union(*(tokens(e) for e in b))
    refs={}
    for e in all_rows:
        if e["source_verified"] and e["waybill_sha256"]:refs.setdefault(e["carrier_code"],set()).add(e["waybill_sha256"])
    same=bool(common) and all(len(x)<=1 for x in refs.values())
    origins=set()
    if same:
        for e in all_rows:
            d=e["document_evidence"]
            if d and d["verified"] and e["source_verified"] and e["waybill_sha256"] and e["waybill_sha256"]==d["linked_waybill_sha256"] and tokens(e)&common and v["has_"+d["kind"].lower()]:
                origins.add(d["origin"])
    origin="verified" if same and bool(v["claimed_origin"]) and origins=={v["claimed_origin"]} else "unconfirmed_needs_ci"
    missing=[name for k,name in zip(fields,["CI","PL","CO","BIZ_CERT","SUBJECT_WAYBILL"]) if not v[k] and k!="has_co"]
    optional_missing=["CO"] if not v["has_co"] else []
    return seal({"same_shipment":same,"origin_status":origin,"fta_applicable":False,"fta_status":"unconfirmed_missing_eligibility_evidence","missing_docs":missing,"optional_missing_docs":optional_missing,"ready_to_send":same and origin=="verified" and not missing and bool(v["dispatch_country"]),"advisory_only":True,"independent_document_verification":False,"filing_performed":False,"extra_llm_calls":0},"result_sha256")

CONTACTS=["phone","email","whatsapp","wechat","website"]
def clean(x):return unicodedata.normalize("NFKC",x).replace("\r\n","\n").replace("\r","\n").strip()
def fold(x):return " ".join(clean(x).split()).lower()
def phone(x):
    x=clean(x)
    if not re.fullmatch(r"\+?[0-9() .-]+",x):return None
    digits=re.sub(r"[^0-9]","",x)
    # Retain existing Korean domestic/intl equivalence; support international E.164 as supplied.
    if digits.startswith("82"):
        digits="82"+digits[2:].removeprefix("0")
    elif digits.startswith("0"):
        digits="82"+digits[1:]
    elif not x.startswith("+"):return None
    return digits if re.fullmatch(r"[1-9][0-9]{7,14}",digits) else None
def whatsapp(x):
    m=re.fullmatch(r"(?:https?://)?(?:www\.)?wa\.me/([0-9]+)/?",clean(x),re.I)
    return phone("+"+m[1] if m else x)
EMAIL=r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}"
def email(x):
    x=fold(x);return x if re.fullmatch(EMAIL,x,re.I) else None
def website(x):
    x=clean(x)
    if not x or re.search(r"\s|\\",x):return None
    try:
        u=urlsplit(x if re.match(r"^[A-Za-z]+://",x) else "https://"+x)
        h=(u.hostname or "").lower().removeprefix("www.")
        if u.scheme not in ("http","https") or u.username is not None or u.password is not None or u.fragment or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}",h):return None
        return h+(f":{u.port}" if u.port else "")+u.path.rstrip("/")+(("?"+u.query) if u.query else "")
    except ValueError:return None
WA=re.compile(r"\bwhats\s*app\b|왓츠앱|와츠앱",re.I);WE=re.compile(r"\bwe\s*chat\b|위챗",re.I)
def phone_tokens(x):
    out=set()
    for m in re.finditer(r"(?<![\w@.])(?:\+[1-9]|82|0)[0-9() .-]{7,30}(?!\w)",x):
        a=phone(m[0].strip().rstrip(" .-"))
        if a:out.add(a)
    return out
def contact_tokens(x):
    x=clean(x)
    em={email(m[0]) for m in re.finditer(r"(?<![A-Za-z0-9._%+-])"+EMAIL+r"(?![a-z0-9.-])",x,re.I)}
    urls={website(m[0].rstrip(".!?])")) for m in re.finditer(r"(?<![@a-z0-9.-])(?:https?://)?(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?::[0-9]+)?(?:/[^\s<>\"'|,;]*)?(?![a-z0-9.-])",x,re.I)}
    wa={phone("+"+m[1]) for m in re.finditer(r"(?<![a-z0-9.-])(?:https?://)?(?:www\.)?wa\.me/([0-9]+)(?![a-z0-9/.-])",x,re.I)}
    ph=set();lines=x.splitlines()
    def strip_wa(l):return re.sub(r"(?:https?://)?(?:www\.)?wa\.me/[0-9]+","",l,flags=re.I)
    for i,l in enumerate(lines):
        m=WA.search(l)
        if m:
            tail=l[m.end():];wa|=phone_tokens(tail)
            if not tail.strip(" :|-"):wa|=phone_tokens(lines[i+1] if i+1<len(lines) else "")
            ph|=phone_tokens(strip_wa(l[:m.start()]))
        elif not(i and WA.search(lines[i-1]) and not WA.sub("",lines[i-1]).strip(" :|-")):
            ph|=phone_tokens(strip_wa(l))
    return {"phone":ph,"email":em,"website":urls,"whatsapp":wa,"wechat":x}
def wechat_present(x,w):
    if re.fullmatch(r"we\s*chat|위챗",w,re.I):return bool(WE.search(x))
    lines=x.splitlines()
    return any(re.search(r"(?<![\w-])"+re.escape(w)+r"(?![\w-])",fold(l),re.I) and WE.search(" ".join(lines[max(0,i-1):i+2])) for i,l in enumerate(lines))
def outro(v):
    exact(v,["outro_text","description_text","required_contacts"]);exact(v["required_contacts"],CONTACTS)
    for k in ["outro_text","description_text"]:check(isinstance(v[k],str) and len(v[k])<=32768,"Invalid text")
    required={}
    for field in CONTACTS:
        items=v["required_contacts"][field];items=[items] if items is None or isinstance(items,str) else arr(items,10)
        if not items:items=[None]
        values=[]
        for item in items:
            if item is None or isinstance(item,str) and not clean(item):values.append(None);continue
            check(isinstance(item,str) and len(item)<=300,"Invalid required contact")
            norm=fold(item) if field=="wechat" else {"phone":phone,"email":email,"whatsapp":whatsapp,"website":website}[field](item)
            check(bool(norm),"Malformed required contact");values.append(norm)
        required[field]=values
    def missing(text):
        x=contact_tokens(text)
        return [f for f in CONTACTS if any(w is None or not (wechat_present(x[f],w) if f=="wechat" else w in x[f]) for w in required[f])]
    a,b=missing(v["outro_text"]),missing(v["description_text"])
    return seal({"ok":not a and not b,"missing_in_outro":a,"missing_in_description":b,"advisory_only":True,"independent_contact_verification":False,"extra_llm_calls":0},"result_sha256")

def run(node_id,data):
    return {
        "daily.midnight_stats.v1":midnight,
        "deals.board_html.v1":deal_board,
        "briefing.rank_pack.v1":briefing,
        "customs.shipment_verify.v1":customs,
        "patec.outro_contact_check.v1":outro,
    }[node_id](data)

def describe(node_id):
    return {"id":node_id,"name":node_id,"description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded supplied JSON","output":"advisory JSON"},"capabilities":{"file":False,"network":False,"env":False,"time":False,"random":False,"state":False},"backend":"python-stdlib","extra_llm_calls":0}
