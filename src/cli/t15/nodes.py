"""T15 offline gates and payload builders. Never call a publishing endpoint."""
import base64
import json
import re
import sys
from pathlib import Path

POLICY = json.loads(Path(__file__).with_name("policy.json").read_bytes())
IDS = POLICY["nodes"]
LANGS = ("python", "js", "rust", "cpp")


def fail(reason):
    return dict(ok=False, error=reason, status="HOLD")


def parity(x):
    rows = x.get("languages")
    missing = fail("MISSING_LANGUAGE_PARITY")
    if not isinstance(rows, dict):
        return missing
    hashes = []
    for lang in LANGS:
        r = rows.get(lang)
        if not isinstance(r, dict) or type(r.get("exit_code")) is not int or r["exit_code"] != 0:
            return missing
        h = r.get("output_sha256")
        if not isinstance(h, str) or not h:
            return missing
        hashes.append(h)
    if len(set(hashes)) != 1 or not re.fullmatch("[a-f0-9]{64}", hashes[0]):
        return fail("HASH_MISMATCH")
    return dict(ok=True, status="PASS", verified=4, output_sha256=hashes[0])


def offer(x):
    flags = ("repeated_action", "manual_rule", "new_gate", "already_nol", "small_talk", "has_nol_offer_button")
    if any(type(x.get(k, False)) is not bool for k in flags):
        return fail("INVALID_INPUT")
    need = any(x.get(k) for k in flags[:3]) and not (x.get("already_nol") or x.get("small_talk"))
    if need and not x.get("has_nol_offer_button"):
        return fail("MISSING_NOL_OFFER")
    return dict(ok=True, status="PASS")


def raw_urls(body):
    clean = re.sub(r"\[([^\]\n]+)\]\(https?://[^()\s]+\)", r"\1", body, flags=re.I)
    return len(re.findall("https?://", clean, re.I))


def weight(body):
    text = re.sub(r"https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[A-Za-z0-9_./~%?&=+#-]*)?", "x"*23, body)
    if re.search(r"https?://|www\.|[\u200d\ufe0e\ufe0f\u20e3\U0001f3fb-\U0001f3ff\U0001f1e6-\U0001f1ff]", text):
        return -1
    return sum(1 if n <= 4351 or 8192 <= n <= 8205 or 8208 <= n <= 8223 or 8242 <= n <= 8247
               else 2 for n in map(ord, text))


def media(x, pack):
    c, body, fmt = x["channel"], x.get("body", ""), x["format"]
    w, h, cap, limit, formats = POLICY["channels"][c]
    if fmt not in ("mp4", "png", "gif"):
        return fail("UNSUPPORTED_FORMAT")
    target = "png" if c == "peerlist" and fmt == "mp4" else fmt
    if target not in formats:
        return fail("UNSUPPORTED_FORMAT")
    if c == "hashnode" and raw_urls(body):
        return fail("RAW_URL")
    warn = c == "youtube" and x.get("phone_verified") is not True
    out = dict(ok=True, status="PASS", channel=c, format=target,
               action="PNG_CARD" if target != fmt else "KEEP",
               warnings=["PHONE_UNVERIFIED_LINKS_NOT_CLICKABLE"] if warn else [],
               thumbnail="AUTO" if warn else "DEFAULT", raw_url_count=raw_urls(body))
    if not pack:
        return out
    if not body.strip() or not x.get("alt", "").strip():
        return fail("MISSING_TEXT")
    width, height, size = (x[k] for k in ("width", "height", "bytes"))
    if any(type(v) is not int or not 0 < v <= 9007199254740991 for v in (width, height, size)):
        return fail("INVALID_INPUT")
    count = weight(body) if c == "x" else len(body.encode("utf-16-le"))//2
    if count < 0:
        return fail("WEIGHT_REVIEW")
    if limit and count > limit:
        return fail("TEXT_LIMIT")
    if target == fmt and size > cap:
        return fail("SIZE_LIMIT")
    if target == fmt and (width > w or height > h):
        out["action"] = "RESIZE"
    out.update(body=body, alt=x["alt"], count=count, limit=limit, max_width=w, max_height=h,
               max_bytes=cap, status="READY" if out["action"] == "KEEP" else "CONVERT")
    return out


def publish(x):
    c = x["channel"]
    if c == "x" or x.get("metered") is not False:
        return fail("METERED_OR_UNKNOWN")
    if c not in ("github_discussions", "github_profile_readme", "hashnode"):
        return fail("NO_API")
    if not all(x.get(k) is True for k in ("api_available", "authenticated", "token_available", "write_scope")):
        return fail("UNVERIFIED_ACCESS")
    if c == "hashnode" and x.get("pro") is not True:
        return fail("PRO_REQUIRED")
    body, title = x["body"], x["title"]
    if not body.strip() or not title.strip():
        return fail("MISSING_TEXT")
    if c == "github_profile_readme":
        owner, sha = x["owner"], x["sha"]
        if not re.fullmatch("[a-zA-Z0-9-]{1,39}", owner) or not re.fullmatch("[a-f0-9]{40}", sha):
            return fail("INVALID_INPUT")
        url = f"https://api.github.com/repos/{owner}/{owner}/contents/README.md"
        payload = dict(message=title, content=base64.b64encode(body.encode()).decode(), sha=sha)
    else:
        if c == "hashnode":
            if raw_urls(body):
                return fail("RAW_URL")
            data = dict(publicationId=x["publication_id"], title=title, contentMarkdown=body)
            url, key = "https://gql.hashnode.com", "hashnode"
        else:
            data = dict(repositoryId=x["repository_id"], categoryId=x["category_id"], body=body, title=title)
            url, key = "https://api.github.com/graphql", "github"
        if not all(isinstance(v, str) and v.strip() for v in data.values()):
            return fail("INVALID_INPUT")
        payload = dict(query=POLICY[key], variables={"input":data})
    return dict(ok=True, status="READY", method="PUT" if c == "github_profile_readme" else "POST",
                url=url, payload=payload, published=False)


def run(node, x):
    if not isinstance(x, dict):
        return fail("INVALID_INPUT")
    return (parity, offer, lambda v: media(v, False), lambda v: media(v, True), publish)[IDS.index(node)](x)


def cli(args):
    try:
        if args == ["list", "--t15"]:
            result = dict(ok=True, nodes=IDS)
        elif len(args)==2 and args[0]=="inspect" and args[1] in IDS:
            result = dict(ok=True, id=args[1])
        else:
            if len(args)!=4 or args[0]!="run" or args[2]!="--input":
                raise ValueError()
            raw = sys.stdin.buffer.read(2000001) if args[3]=="-" else args[3].encode()
            if len(raw)>2000000:
                raise ValueError()
            result = run(args[1], json.loads(raw.decode()))
        line = json.dumps(result, ensure_ascii=False, separators=(",",":"), sort_keys=True).encode()
    except (TypeError, AttributeError, ValueError, KeyError, RecursionError):
        result = fail("INVALID_INPUT")
        line = json.dumps(result, separators=(",",":"), sort_keys=True).encode()
    sys.stdout.buffer.write(line+b"\n")
    return 0 if result["ok"] else 2
