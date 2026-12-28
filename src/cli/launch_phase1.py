"""Release phase-1 decision nodes. Supplied evidence only; no I/O or publishing."""
import hashlib
import json
import re
import unicodedata

ASSET="release.asset_pack.v1";FACTS="release.facts_verify.v1"
TEXT="social.text_weight_check.v1";LIVE="social.verify_live.v1"
IDS={ASSET:"Check supplied asset manifest and media evidence",FACTS:"Check supplied release facts and receipts",TEXT:"Conservative social text preflight",LIVE:"Check supplied read-only publication receipts"}
POLICY="da2fec7663039fba7841823707057dcc7af8eefb62e47d8b932653778773ee7d"
HEX=r"[a-f0-9]{64}";COMMIT=r"[a-f0-9]{40}";IDENT=r"[A-Za-z0-9_.-]{1,80}"
MIN_MS=946684800000;MAX_MS=253402300799999
URL=r"https?://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?"
def req(ok):
    if not ok:raise ValueError("Invalid launch phase-1 input")
def ex(x,ks):req(type(x) is dict and set(x)==set(ks))
def text(x,limit=32768,empty=False):
    req(isinstance(x,str) and len(x)<=limit and (empty or bool(x)) and not any(ord(c)==0 or 0xD800<=ord(c)<=0xDFFF for c in x));return x
def pat(x,p):req(isinstance(x,str) and re.fullmatch(p,x) is not None);return x
def num(x,lo,hi):req(type(x) in (int,float) and lo<=x<=hi and int(x)==x);return int(x)
def boolean(x):req(type(x) is bool);return x
def seq(x,n):req(type(x) is list and len(x)<=n);return x
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def sha(x):return hashlib.sha256(x.encode() if isinstance(x,str) else x).hexdigest()
def dig(x):return sha(canon(x))
def done(out):
    out={**out,"scope":"supplied_evidence_only","advisory_only":True,"external_actions":0,"extra_llm_calls":0}
    return {**out,"result_sha256":dig(out)}
def status(reasons):return "fail" if any(r.startswith("fail:") for r in reasons) else "hold" if reasons else "pass"
def path_safe(x):
    x=pat(x,r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+){0,20}")
    req(len(x)<=240 and all(not p.startswith(".") and not p.endswith(".") and p.upper().split(".")[0] not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))} for p in x.split("/")))
    return x
def assets(d):
    ex(d,("items",));rows=[];seen=set();all_reasons=[]
    for a in seq(d["items"],100):
        ex(a,("path","kind","drive_id","expected_sha256","expected_size","observed"))
        p=path_safe(a["path"]);req(p.lower() not in seen);seen.add(p.lower())
        kind=a["kind"];req(kind in ("file","image","video"));eid=pat(a["expected_sha256"],HEX);size=num(a["expected_size"],1,10**12)
        drive=a["drive_id"];req(drive is None or (isinstance(drive,str) and re.fullmatch(r"[A-Za-z0-9_-]{10,128}",drive)))
        o=a["observed"];reasons=[];probe=None;frames=[];obs=None
        if o is None:reasons.append("hold:no_observed_bytes")
        else:
            ex(o,("sha256","size","probe","frames"));obs=pat(o["sha256"],HEX);actual=num(o["size"],1,10**12)
            if obs!=eid:reasons.append("fail:sha256_mismatch")
            if actual!=size:reasons.append("fail:size_mismatch")
            pr=o["probe"];fr=seq(o["frames"],32)
            if kind=="file":
                req(pr is None and not fr)
            elif pr is None:
                req(not fr);reasons.append("hold:no_media_probe")
            else:
                ex(pr,("source_sha256","width","height","duration_ms","video_streams","audio_streams"))
                ps=pat(pr["source_sha256"],HEX);w=num(pr["width"],1,32768);h=num(pr["height"],1,32768);duration=num(pr["duration_ms"],0,604800000)
                v=num(pr["video_streams"],0,128);au=num(pr["audio_streams"],0,128)
                probe={"source_sha256":ps,"width":w,"height":h,"duration_ms":duration,"video_streams":v,"audio_streams":au}
                if ps!=obs:reasons.append("fail:probe_source_mismatch")
                if not v or (kind=="video" and not duration) or (kind=="image" and duration!=0):reasons.append("fail:invalid_media")
                if kind=="image":req(not fr)
                last=-1
                for f in fr:
                    ex(f,("source_sha256","at_ms","sha256"));fs=pat(f["source_sha256"],HEX);at=num(f["at_ms"],0,604800000);fh=pat(f["sha256"],HEX)
                    req(at>last);last=at
                    if fs!=obs or at>=duration:reasons.append("fail:invalid_frame_evidence")
                    frames.append({"source_sha256":fs,"at_ms":at,"sha256":fh})
                if kind=="video" and not frames:reasons.append("hold:no_frame_evidence")
        all_reasons.extend(reasons)
        rows.append({"path":p,"kind":kind,"expected_sha256":eid,"expected_size":size,"observed_sha256":obs,"probe":probe,"frames":frames,"status":status(reasons),"reasons":reasons,"next_action":"authorized_read_only_drive_download_and_local_probe" if o is None and drive else "authorized_local_read_and_probe" if any(x.startswith("hold:") for x in reasons) else None})
    req(rows);rows.sort(key=lambda x:x["path"])
    return done({"status":status(all_reasons),"manifest":rows,"manifest_sha256":dig(rows),"downloads_performed":0,"probes_performed":0})
def scalar(x):
    if isinstance(x,str):return text(x,256)
    if type(x) is bool:return x
    return num(x,-10**12,10**12)
def parse_json(s):
    def pairs(ps):
        out={}
        for k,v in ps:
            req(k not in out and k not in ("__proto__","constructor","prototype"));out[k]=v
        return out
    try:return json.loads(s,object_pairs_hook=pairs,parse_constant=lambda _:req(False))
    except (ValueError,RecursionError):raise ValueError("Invalid launch phase-1 input") from None
def facts(d):
    ex(d,("tag","expected_commit","observed_commit","documents","facts"))
    tag=pat(d["tag"],r"v[0-9]+(?:\.[0-9]+){1,2}");expected=pat(d["expected_commit"],COMMIT);actual=d["observed_commit"]
    if actual is not None:pat(actual,COMMIT)
    reasons=[]
    if actual is None:reasons.append("hold:no_tag_readback")
    elif actual!=expected:reasons.append("fail:tag_commit_mismatch")
    docs=d["documents"];ex(docs,("readme","status"));hashes={}
    for name in ("readme","status"):
        x=docs[name];ex(x,("text","sha256"));txt=text(x["text"]);h=pat(x["sha256"],HEX);hashes[name]=sha(txt)
        if h!=hashes[name]:reasons.append("fail:"+name+"_sha256_mismatch")
    rows=[];seen=set()
    for f in seq(d["facts"],100):
        ex(f,("id","document","statement","state","value","receipt"));i=pat(f["id"],IDENT);req(i not in seen);seen.add(i)
        name=f["document"];req(name in docs if isinstance(name,str) else False)
        statement=text(f["statement"],500);req("\n" not in statement and "\r" not in statement)
        state=f["state"];req(state in ("verified","hold","unverified"));v=scalar(f["value"]);receipt=f["receipt"];rr=[]
        if statement not in docs[name]["text"]:rr.append("fail:statement_not_in_document")
        if state!="verified":
            if not re.search(r"\b(?:hold|unverified|not verified|not independently verified|reported only)\b",statement,re.I):rr.append("fail:missing_unverified_wording")
            req(receipt is None);rr.append("hold:unverified_fact")
        else:
            if receipt is None:rr.append("hold:no_fact_receipt")
            else:
                ex(receipt,("body","sha256"));body=text(receipt["body"],8192);rh=pat(receipt["sha256"],HEX)
                if sha(body)!=rh:rr.append("fail:receipt_sha256_mismatch")
                ev=parse_json(body);ex(ev,("fact_id","value","source_commit","measured_at_ms"))
                evv=scalar(ev["value"]);source=pat(ev["source_commit"],COMMIT);num(ev["measured_at_ms"],MIN_MS,MAX_MS)
                if ev["fact_id"]!=i or canon(evv)!=canon(v) or source!=expected:rr.append("fail:receipt_fact_mismatch")
            spelling=str(v).lower() if type(v) is bool else str(v)
            if spelling not in statement:rr.append("fail:value_not_in_statement")
        reasons.extend(rr);rows.append({"id":i,"document":name,"state":state,"value":v,"status":status(rr),"reasons":rr})
    req(rows);rows.sort(key=lambda x:x["id"])
    return done({"status":status(reasons),"tag":tag,"expected_commit":expected,"observed_commit":actual,"document_sha256":hashes,"facts":rows,"reasons":reasons,"independent_source_verified":False})
def utf16(s):return len(s.encode("utf-16-le"))//2
def isolated_url(tok):
    if not re.fullmatch(URL,tok) or tok.endswith((".",",",")","]","!","?",";",":")):return False
    host=tok.split("://",1)[1].split("/",1)[0]
    labels=host.lower().split(".")
    return (len(labels)>=2 and labels[-1] in {"com","org","net","io","dev","co","edu","gov","kr","me","app","ai","tv"} and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",a) for a in labels) and not re.search(r"%(?![0-9a-fA-F]{2})|[\[\]()]",tok))

def x_weight(s):
    s=unicodedata.normalize("NFC",s);weight=0;urls=0;ambiguous=False
    # Whitespace-delimited ASCII absolute URLs are recognized; complex URL grammar
    # or emoji clusters need official twitter-text verification, not an invented count.
    tokens=re.split(r"(\s+)",s)
    for tok in tokens:
        if isolated_url(tok):
            weight+=23;urls+=1;continue
        if re.search(r"https?://|www\.|[A-Za-z0-9-]+\.[A-Za-z]{2,}",tok,re.I):ambiguous=True
        if any(ord(c) in (0x200D,0x20E3,0xFE0E,0xFE0F) or 0x1F3FB<=ord(c)<=0x1F3FF or 0x1F1E6<=ord(c)<=0x1F1FF or 0xE0020<=ord(c)<=0xE007F for c in tok):ambiguous=True
        for c in tok:
            n=ord(c);weight+=1 if 0<=n<=4351 or 8192<=n<=8205 or 8208<=n<=8223 or 8242<=n<=8247 else 2
    return weight,urls,ambiguous
def draft_residue(value):
    """Detect visible human-review leftovers; never inspect workflow metadata."""
    value=re.sub(r"&(nbsp|ensp|emsp);"," ",value,flags=re.I|re.ASCII)
    def entity(m):
        try:
            n=int(m[1][1:],16) if m[1][:1].lower()=="x" else int(m[1])
            return chr(n) if 0x20<=n<=0x7e or n in (9,10,13,0xa0,0x2002,0x2003,0x3000) else m[0]
        except ValueError:return m[0]
    value=re.sub(r"&#([xX][0-9a-fA-F]{1,6}|[0-9]{1,7});",entity,value)
    value=unicodedata.normalize("NFKC",value)
    out=[]
    for ch in value:
        n=ord(ch)
        if n in (0xad,0x34f,0x61c,0xfeff) or 0x200b<=n<=0x200f or 0x202a<=n<=0x202e or 0x2060<=n<=0x206f or 0xfe00<=n<=0xfe0f or ch in "*`":continue
        if ch.isspace():out.append(" ")
        elif "A"<=ch<="Z":out.append(ch.lower())
        elif 0xc0<=n<=0x52f or 0x1e00<=n<=0x1eff:out.append("a")
        else:out.append(ch)
    normalized="".join(out)
    normalized=re.sub(r"https?://[^\s<>\x22\x27()\[\]]+"," ",normalized).replace("_"," ")
    return bool(re.search(r"(?:^|[^a-z0-9])(?:pending +owner +review|owner +review +required|private +human +writing +brief|do +not +post|todo|tbd)(?:$|[^a-z0-9])|\[ *placeholder *\]",normalized))

def social_text(d):
    ex(d,("platform","title","body","policy_sha256","ai_assisted","self_promotional"))
    platform=d["platform"];req(platform in ("x","peerlist","hashnode","dev","youtube"))
    title=text(d["title"],1000,True);body=text(d["body"],32768,True);ai=boolean(d["ai_assisted"]);promo=boolean(d["self_promotional"])
    p=pat(d["policy_sha256"],HEX);reasons=[];m={}
    if draft_residue(title) or draft_residue(body):reasons.append("hold:forbidden_draft_residue")
    if p!=POLICY:reasons.append("hold:policy_snapshot_unrecognized")
    if platform!="youtube" and not body.strip():reasons.append("fail:empty_body")
    if platform=="x":
        w,n,amb=x_weight(body);m={"weighted_length":w,"url_count":n,"limit":280,"weight_exact":not amb}
        if amb:reasons.append("hold:official_twitter_text_required")
        elif w>280:reasons.append("fail:x_weighted_length")
    elif platform=="peerlist":
        n=utf16(body);m={"utf16_units":n,"limit":480}
        if n>480:reasons.append("fail:peerlist_length")
    elif platform=="hashnode":
        stripped=re.sub(r"\[[^\]\n]{1,500}\]\("+URL+r"\)","",body)
        n=len(re.findall(r"https?://",stripped,re.I));m={"raw_url_count":n}
        if n:reasons.append("fail:hashnode_raw_url")
    elif platform=="dev":
        lines=body.replace("\r\n","\n").split("\n");front=False;disclosed=False;badge=False
        if lines and lines[0]=="---" and "---" in lines[1:]:
            e=lines.index("---",1);fields={}
            for line in lines[1:e]:
                mt=re.fullmatch(r"([a-z_]+): (.{1,1000})",line)
                if not mt or mt[1] in fields:fields={};break
                fields[mt[1]]=mt[2]
            front=bool(fields.get("title") and fields.get("published")=="false" and fields.get("description") and re.fullmatch(r"[a-z0-9]+(?:, ?[a-z0-9]+){0,3}",fields.get("tags","")) and set(fields)<={"title","published","description","tags","canonical_url"})
            content="\n".join(lines[e+1:])
            badge=bool(re.search(r"(?m)^\[AI-assisted\](?:\s|$)|^!\[AI-assisted\]\(",content,re.I))
            disclosed=badge and not bool(re.search(r"\b(?:not|never|no)\s+AI[- ]assisted\b",content,re.I))
        m={"valid_frontmatter":front,"ai_assisted_disclosed":disclosed,"ai_assisted_badge":badge}
        if not front:reasons.append("fail:dev_frontmatter")
        if ai and not disclosed:reasons.append("fail:dev_disclosure")
        if ai and promo:reasons.append("hold:dev_ai_self_promotion_prohibited")
    else:
        t=utf16(title);n=len(body.encode());m={"title_utf16_units":t,"title_limit":100,"description_utf8_bytes":n,"description_limit":5000}
        if not t or t>100:reasons.append("fail:youtube_title_length")
        if n>5000:reasons.append("fail:youtube_description_length")
        if re.search(r"[<>]",title+body):reasons.append("fail:youtube_angle_brackets")
    return done({"platform":platform,"status":status(reasons),"metrics":m,"reasons":reasons,"policy_sha256":p,"publication_authorized":False})
def endpoint(platform,url,target):
    url=text(url,2048);t=text(target,128,True)
    if platform=="youtube":
        pat(t,r"[A-Za-z0-9_-]{11}");req(url=="https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D"+t+"&format=json")
    elif platform in ("x_status","x_bio"):
        pat(t,r"[0-9]{1,25}");req(url=="https://api.x.com/2/"+("tweets/" if platform=="x_status" else "users/")+t+("?expansions=attachments.media_keys&media.fields=duration_ms,type" if platform=="x_status" else "?user.fields=description"))
    elif platform=="dev":pat(url,r"https://dev\.to/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+")
    elif platform=="hashnode":pat(url,r"https://[A-Za-z0-9-]+\.hashnode\.dev/[A-Za-z0-9_-]+")
    elif platform=="github":pat(url,r"https://(?:github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/releases/tag/[A-Za-z0-9_.-]+|raw\.githubusercontent\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)")
    else:req(False)
    req("/../" not in url and "/./" not in url and not url.endswith(("/..","/.")));return url
def live(d):
    ex(d,("platform","url","target_id","expected_marker","expected_duration_ms","now_ms","max_age_ms","receipt"))
    p=d["platform"];req(p in ("youtube","x_status","x_bio","dev","hashnode","github"));url=endpoint(p,d["url"],d["target_id"])
    marker=text(d["expected_marker"],1000);duration=d["expected_duration_ms"];req(duration is None or p=="x_status")
    if duration is not None:duration=num(duration,1,604800000)
    now=num(d["now_ms"],MIN_MS,MAX_MS);max_age=num(d["max_age_ms"],1,86400000);r=d["receipt"];reasons=[];http=None;body_hash=None;measured=None
    if r is None:reasons.append("hold:no_readback")
    else:
        ex(r,("method","request_url","final_url","http_status","content_type","body","body_sha256","checked_at_ms","complete"))
        req(r["method"]=="GET");http=num(r["http_status"],100,599);body=text(r["body"],32768,True);body_hash=sha(body)
        if r["request_url"]!=url or r["final_url"]!=url:reasons.append("fail:request_or_redirect_mismatch")
        if http!=200:reasons.append("fail:http_not_200")
        if not boolean(r["complete"]):reasons.append("hold:incomplete_body")
        if body_hash!=pat(r["body_sha256"],HEX):reasons.append("fail:body_sha256_mismatch")
        age=now-num(r["checked_at_ms"],MIN_MS,MAX_MS)
        if not 0<=age<=max_age:reasons.append("hold:stale_or_future_receipt")
        ctype=text(r["content_type"],128).split(";")[0].strip().lower()
        if p in ("youtube","x_status","x_bio"):
            if ctype!="application/json":reasons.append("fail:content_type")
            elif http==200 and r["complete"]:
                ev=parse_json(body);req(type(ev) is dict)
                if p=="youtube":
                    if ev.get("provider_name")!="YouTube" or ev.get("type")!="video" or ev.get("title")!=marker or not isinstance(ev.get("html"),str) or not re.search(r'\bsrc="https://www\.youtube\.com/embed/'+re.escape(d["target_id"])+r'(?=["?])',ev["html"]):reasons.append("fail:youtube_identity")
                else:
                    v=ev.get("data")
                    if ("errors" in ev and ev["errors"]!=[]) or not isinstance(v,dict) or v.get("id")!=d["target_id"] or v.get("text" if p=="x_status" else "description")!=marker:reasons.append("fail:x_identity")
                    elif duration is not None:
                        att=v.get("attachments");keys=att.get("media_keys") if isinstance(att,dict) else None;inc=ev.get("includes");media=inc.get("media") if isinstance(inc,dict) else None
                        if isinstance(keys,list) and isinstance(media,list):
                            videos=[x for x in media if isinstance(x,dict) and x.get("media_key") in keys and x.get("type")=="video"]
                            if len(videos)==1:
                                n=videos[0].get("duration_ms")
                                if type(n) in (int,float) and 1<=n<=604800000 and int(n)==n:measured=int(n)
                        if measured!=duration:reasons.append("fail:x_video_duration_mismatch")
        else:
            if ctype not in ("text/html","text/plain","text/markdown","application/octet-stream"):reasons.append("fail:content_type")
            if r["complete"] and marker not in body:reasons.append("fail:expected_marker_missing")
    return done({"platform":p,"status":status(reasons),"http_status":http,"body_sha256":body_hash,"observed_duration_ms":measured,"reasons":reasons,"live_fetch_performed":False,"independent_live_verified":False,"publication_authorized":False})
def run(node_id,d):
    req(node_id in IDS);return {ASSET:assets,FACTS:facts,TEXT:social_text,LIVE:live}[node_id](d)
def describe(node_id):
    return {"id":node_id,"name":node_id,"description":IDS[node_id],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded supplied evidence","output":"advisory preflight decision and deterministic hash"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}

