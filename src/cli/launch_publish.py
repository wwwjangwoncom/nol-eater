"""Deterministic launch preparation and supplied-receipt review. No transport."""
import hashlib, json, re
from launch_phase1 import draft_residue
from datetime import date
RELEASE="release.github_publish.v1"
PACK="promo.publish_pack.v1"
IDS={RELEASE:"Review GitHub release, asset and discussion plan",PACK:"Package seven launch channel drafts for review"}
CHANNELS=("github_release","github_discussions","youtube","x","peerlist","dev","hashnode")
LIMITS={"github_release":(256,125000,20,0),"github_discussions":(256,65000,20,10),"youtube":(100,5000,5,1),"x":(0,140,1,4),"peerlist":(100,2000,3,4),"dev":(128,50000,10,4),"hashnode":(120,50000,10,4)}
RULE_HOSTS={"github_release":("docs.github.com","github.com"),"github_discussions":("docs.github.com","github.com"),"youtube":("support.google.com","www.youtube.com"),"x":("help.x.com",),"peerlist":("help.peerlist.io","peerlist.io"),"dev":("dev.to",),"hashnode":("hashnode.com",)}
MAX=2**53-1
def req(x):
    if not x: raise ValueError("Invalid launch planner input")
def exact(x,keys):req(type(x) is dict and set(x)==set(keys.split()))
def flag(x):req(type(x) is bool);return x
def num(x,lo=0,hi=MAX):req(type(x) in (int,float) and lo<=x<=hi and int(x)==x);return int(x)
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def match(x,p):req(type(x) is str and re.fullmatch(p,x) is not None);return x
def digest(x,n=64):return match(x,"[a-f0-9]{%d}"%n)
def txt(x,n=125000):
    req(type(x) is str and len(x)<=n and not any(ord(c)<32 and c not in "\n\t" or 0xD800<=ord(c)<=0xDFFF or ord(c)==127 for c in x))
    return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def text_sha(x):return hashlib.sha256(x.encode()).hexdigest()
def day(x):
    match(x,r"[0-9]{4}-[0-9]{2}-[0-9]{2}");req(x>="1900-01-01")
    try:return date.fromisoformat(x)
    except ValueError:raise ValueError("Invalid launch planner input") from None
def url(x):return match(x,r"https://[a-z0-9]+(?:[.-][a-z0-9]+)+/[A-Za-z0-9_./~%-]*")
def norm_url(x):return url(x).rstrip("/")
def asset(x):
    exact(x,"name sha256 size_bytes")
    return {"name":match(x["name"],r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}"),"sha256":digest(x["sha256"]),"size_bytes":num(x["size_bytes"],1,2147483647)}
def result(x):
    x.update(publication_authorized=False,execution_mode="plan_only",runtime_llm_calls=0,external_calls=0)
    x["result_sha256"]=sha(x)
    return x
def release(d):
    exact(d,"repo tag commit title body discussion assets source_sha256 source_approved observed")
    repo=match(d["repo"],r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}")
    req(all(x not in (".","..") for x in repo.split("/")))
    tag=match(d["tag"],r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?")
    commit=digest(d["commit"],40); title=txt(d["title"],256);body=txt(d["body"]);discussion=txt(d["discussion"],65000)
    req(bool(title.strip()) and bool(body.strip()))
    assets=[asset(a) for a in arr(d["assets"],20)]
    req(len({a["name"].lower() for a in assets})==len(assets))
    approved=flag(d["source_approved"])
    spec={"repo":repo,"tag":tag,"commit":commit,"title":title,"body":body,"discussion":discussion,"assets":assets}
    approved=digest(d["source_sha256"])==sha(spec) and approved
    origin="https://github.com/"+repo
    targets=[("release",origin+"/releases/tag/"+tag,sha({"title":title,"body":body}),None)]
    targets += [("asset:"+a["name"],origin+"/releases/download/"+tag+"/"+a["name"],a["sha256"],a["size_bytes"]) for a in assets]
    if discussion:targets.append(("discussion",origin+"/discussions/",text_sha(discussion),None))
    obs={}
    for x in arr(d["observed"],100):
        exact(x,"target url http_status anonymous observed_sha256 observed_size_bytes observed_commit attempts rate_limited retry_after_seconds receipt_sha256")
        k=txt(x["target"],140);req(k not in obs and k in [t[0] for t in targets])
        receipt={"target":k,"url":url(x["url"]),"http_status":num(x["http_status"],100,599),"anonymous":flag(x["anonymous"]),"observed_sha256":None if x["observed_sha256"] is None else digest(x["observed_sha256"]),"observed_size_bytes":None if x["observed_size_bytes"] is None else num(x["observed_size_bytes"],0,2147483647),"observed_commit":None if x["observed_commit"] is None else digest(x["observed_commit"],40),"attempts":num(x["attempts"],1,100),"rate_limited":flag(x["rate_limited"]),"retry_after_seconds":None if x["retry_after_seconds"] is None else num(x["retry_after_seconds"],1,3600)}
        obs[k]=(receipt,digest(x["receipt_sha256"])==sha(receipt))
    items=[]
    for k,u,h,n in targets:
        st="HOLD";reason="source_not_approved_or_hash_mismatch"
        if approved:
            if k not in obs:reason="no_anonymous_readback_receipt"
            else:
                o,valid=obs[k]
                url_ok=(re.fullmatch(re.escape(u)+r"[1-9][0-9]*",o["url"]) is not None) if k=="discussion" else o["url"]==u
                if not valid or not url_ok:reason="receipt_or_target_mismatch"
                elif not o["anonymous"]:reason="anonymous_readback_required"
                elif o["http_status"]==200 and o["observed_sha256"]==h and o["observed_size_bytes"]==n and (k!="release" or o["observed_commit"]==commit):
                    st="SUPPLIED_READBACK_MATCH";reason="caller_receipt_only_not_fetched"
                elif o["http_status"]==403:
                    if o["attempts"]==1 and o["rate_limited"] and o["retry_after_seconds"] is not None:
                        st="MANUAL_RETRY_REVIEW";reason="single_rate_limit_retry_may_be_reviewed_after_wait"
                    else:reason="403_manual_review_no_automatic_retry"
                elif o["http_status"]==404:reason="not_found_check_visibility_and_permissions_manually"
                else:reason="readback_mismatch_or_http_error"
        items.append({"target":k,"expected_url":u,"expected_sha256":h,"expected_size_bytes":n,"status":st,"reason":reason,"remaining_manual_retry_budget":1 if st=="MANUAL_RETRY_REVIEW" else 0})
    return result({"node":RELEASE,"source_approved":approved,"repo":repo,"tag":tag,"commit":commit,"items":items,"all_supplied_readbacks_match":all(x["status"]=="SUPPLIED_READBACK_MATCH" for x in items),"verification_scope":"caller supplied receipt; no independent network verification"})
def pack(d):
    exact(d,"as_of drafts previous_content_sha256")
    as_of=day(d["as_of"]);seen={digest(x) for x in arr(d["previous_content_sha256"],1000)}
    drafts=arr(d["drafts"],7); by={}
    for x in drafts:
        exact(x,"channel title body links images author source_sha256 source_approved rules")
        c=x["channel"];req(type(c) is str and c in CHANNELS and c not in by)
        title=txt(x["title"]);body=txt(x["body"])
        links=[norm_url(v) for v in arr(x["links"],40)];images=[asset(v) for v in arr(x["images"],20)]
        author=match(x["author"],r"human|ai_assisted|ai_generated")
        source={"channel":c,"title":title,"body":body,"links":links,"images":images,"author":author}
        approved=flag(x["source_approved"])
        approved=digest(x["source_sha256"])==sha(source) and approved
        r=x["rules"];exact(r,"checked_on rules_sha256 source_url promotion_allowed author_allowed source_verified")
        checked=day(r["checked_on"]);digest(r["rules_sha256"]);host=url(r["source_url"]).split("/")[2];perm=flag(r["promotion_allowed"]);auth=flag(r["author_allowed"]);verified=flag(r["source_verified"]) and host in RULE_HOSTS[c]
        fresh=0<=(as_of-checked).days<=7
        content_hash=sha({"title":title,"body":body,"links":links,"images":images})
        lt,lb,ll,li=LIMITS[c]; reasons=[]
        if not approved:reasons.append("source_not_approved_or_hash_mismatch")
        if not fresh or not perm or not auth or not verified:reasons.append("rules_unknown_stale_or_not_permitted")
        if draft_residue(title) or draft_residue(body):reasons.append("forbidden_draft_residue")
        if c=="dev" and author!="human":reasons.append("dev_promotion_human_written_only")
        if not body.strip() or len(title)>lt or len(body)>lb:reasons.append("text_limit_or_empty")
        if c=="x" and len(body)*2>280:reasons.append("conservative_x_weight_limit")
        if re.search(r"[﻿]",title+" "+body) or len(links)>ll or len(set(links))!=len(links) or any(v.rstrip("/.,);]") not in links for v in re.findall(r"https?://[^\s<>\x22\x27]+",title+" "+body)) or re.search(r"(?:javascript:|data:|file:|www\.)",title+" "+body,re.I|re.ASCII):reasons.append("link_limit_or_duplicate")
        if len(images)>li or len({a["sha256"] for a in images})!=len(images) or any(a["size_bytes"]>3000000 or not re.search(r"\.(?:png|jpe?g|webp)$",a["name"],re.I|re.ASCII) for a in images):reasons.append("image_limit_type_or_duplicate")
        if content_hash in seen:reasons.append("duplicate_content")
        if not reasons:seen.add(content_hash)
        by[c]={"channel":c,"status":"HOLD" if reasons else "REVIEW_ONLY","reasons":reasons,"content_sha256":content_hash,"source_sha256":sha(source),"title_length":len(title),"body_length":len(body),"link_count":len(links),"image_count":len(images),"draft":source if not reasons else None}
    return result({"node":PACK,"as_of":d["as_of"],"channels":[by.get(c,{"channel":c,"status":"HOLD","reasons":["missing_draft"]}) for c in CHANNELS],"policy_scope":"caller supplied rules attestation; conservative planner limits, not official platform maxima"})
def describe(node_id):
    req(node_id in IDS);return {"node_id":node_id,"description":IDS[node_id],"execution_mode":"plan_only"}
def run(node_id,data):
    req(node_id in IDS);return release(data) if node_id==RELEASE else pack(data)
