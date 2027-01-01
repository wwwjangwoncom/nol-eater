"""Read-only official Claude catalog discovery; catalog IDs are not entitlement or spending authority."""
import copy, hashlib, re, ssl, time, urllib.request
from dataclasses import dataclass
from urllib.error import HTTPError, URLError

OFFICIAL_SOURCE = "https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md"
_MAX_BYTES = 3 * 1024 * 1024
_TIMEOUT = 8
_HEADERS = {"User-Agent": "model-catalog-discovery/1.0", "Accept": "text/plain"}
_HEADING_RE = re.compile(r"^##\s+(\d+\.\d+\.\d+)\s*$")
_DECL_RE = re.compile(
    r"^-\s+(Added|Removed|Deprecated|Retired)\s+Claude\s+[A-Za-z][A-Za-z0-9\s.-]*?\(\s*`(claude-[a-z][a-z0-9]*-\d+(?:[.-]\d+)*)`\s*\)"
)
_CACHE = {}

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "redirect_blocked", headers, fp)

def _ver_tuple(v):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None

def _default_fetch():
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    req = urllib.request.Request(OFFICIAL_SOURCE, headers=_HEADERS, method="GET")
    with opener.open(req, timeout=_TIMEOUT) as resp:
        if getattr(resp, "status", None) != 200 or resp.geturl() != OFFICIAL_SOURCE:
            raise ValueError("invalid_response")
        data = resp.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise ValueError("payload_too_large")
        return data

def _parse_changelog(text, installed_ver):
    current_rel = None
    latest_rel = None
    states = {}
    for line in text.splitlines():
        hm = _HEADING_RE.match(line.strip())
        if hm:
            current_rel = hm.group(1)
            if latest_rel is None or _ver_tuple(current_rel) > _ver_tuple(latest_rel):
                latest_rel = current_rel
            continue
        if not current_rel:
            continue
        dm = _DECL_RE.match(line.strip())
        if not dm:
            continue
        action, model_id = dm.group(1), dm.group(2)
        rel_t = _ver_tuple(current_rel)
        prev = states.get(model_id)
        if prev is None or rel_t > prev[0] or (rel_t == prev[0] and action != "Added"):
            states[model_id] = (rel_t, current_rel, action)
    inst_t = _ver_tuple(installed_ver)
    candidates = [
        {
            "model": mid,
            "announced_cli_version": ver,
            "status": "DISCOVERED_NOT_VERIFIED",
            "installed_version_meets_announcement": bool(inst_t and inst_t >= rel_t),
        }
        for mid, (rel_t, ver, act) in sorted(states.items())
        if act == "Added"
    ]
    return latest_rel, candidates

def discover_claude_catalog(cli_version, *, now=None, fetch=None, cache=None, max_age=300):
    ts = int(time.time() if now is None else now() if callable(now) else now)
    max_age = min(300, max(0, int(max_age)))
    store = _CACHE if cache is None else cache
    key = str(cli_version or "").strip()
    entry = store.get(key)
    if isinstance(entry,dict) and type(entry.get("ts")) is int and 0 <= ts-entry["ts"] < max_age and _catalog_current(entry.get("result"),ts,key) and entry["result"]["checked_at"]==entry["ts"]:
        return copy.deepcopy(entry["result"])
    result = {
        "checked_at": ts,
        "current": False,
        "model_calls": 0,
        "paid_api_fallback": False,
        "installed_cli_version": key,
        "official_source": OFFICIAL_SOURCE,
        "source_sha256": None,
        "latest_release": None,
        "candidates": [],
        "errors": [],
    }
    if not _ver_tuple(key):
        result["errors"].append("invalid_cli_version")
        return result
    try:
        raw = (fetch or _default_fetch)()
        if not isinstance(raw, (bytes, bytearray)) or len(raw) > _MAX_BYTES:
            raise ValueError("invalid_payload")
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        latest_rel, candidates = _parse_changelog(raw.decode("utf-8", errors="strict"), key)
        if latest_rel is None: raise ValueError("catalog format unknown")
        result["latest_release"] = latest_rel
        result["current"] = True
        result["candidates"] = candidates
        store[key] = {"ts": ts, "result": copy.deepcopy(result)}
        # Keep a bounded cache, containing only public metadata.
        for other in list(store):
            if other != key: store.pop(other,None)
    except (HTTPError, URLError, ssl.SSLError, TimeoutError, OSError, UnicodeDecodeError, ValueError):
        store.pop(key, None)
        result["errors"].append("catalog_refresh_failed")
    return result

import re
import time

_CLAUDE_ID_RE = re.compile(r"^claude-[a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d+$")
_SUB_TYPES = frozenset({"pro", "max", "team", "enterprise"})
_FORBIDDEN = {"apikey","anthropicapikey","anthropicauthtoken","anthropicbaseurl","baseurl","apikeyhelper",
              "oauthtoken","env override","envoverride","override","claudecodeusebedrock","claudecodeusevertex",
              "claudecodeusefoundry","extrausage","overageenabled","allowoverage","paidapifallback"}
_MAX_AGE_SEC = 300
_PROBE_TOKEN = "NOL_MODEL_PROBE_OK"

def is_valid_claude_model_id(model_id):
    return type(model_id) is str and len(model_id)<=120 and bool(_CLAUDE_ID_RE.fullmatch(model_id))

def _sha(v):
    return type(v) is str and re.fullmatch(r"[0-9a-f]{64}",v) is not None

def _is_fresh(ts, now_ts):
    return type(ts) is int and type(now_ts) is int and 0 <= now_ts-ts <= _MAX_AGE_SEC

def _catalog_current(catalog,now,version=None):
    return (type(catalog) is dict and catalog.get("current") is True
            and _ver_tuple(catalog.get("installed_cli_version")) is not None
            and (version is None or catalog.get("installed_cli_version")==version)
            and _is_fresh(catalog.get("checked_at"),now)
            and catalog.get("official_source")==OFFICIAL_SOURCE
            and _sha(catalog.get("source_sha256")) and _ver_tuple(catalog.get("latest_release")) is not None
            and catalog.get("errors")==[] and type(catalog.get("model_calls")) is int
            and catalog["model_calls"]==0 and catalog.get("paid_api_fallback") is False
            and type(catalog.get("candidates")) is list
            and all(type(c) is dict and is_valid_claude_model_id(c.get("model"))
                    and c.get("status")=="DISCOVERED_NOT_VERIFIED" for c in catalog["candidates"])
            and len({c["model"] for c in catalog["candidates"]})==len(catalog["candidates"]))

def validate_claude_auth(raw):
    if type(raw) is not dict:return False
    if not (raw.get("loggedIn") is True and raw.get("authMethod")=="claude.ai"
            and raw.get("apiProvider")=="firstParty" and type(raw.get("subscriptionType")) is str and raw.get("subscriptionType") in _SUB_TYPES): return False
    # Inspect key names only for blocked credential/provider/overage overrides, never emit raw account info.
    pending=[raw]; seen=0
    while pending:
        v=pending.pop();seen+=1
        if seen>1024:return False
        if type(v) is dict:
            for k,val in v.items():
                if type(k) is not str:return False
                key=re.sub(r"[^a-z0-9]","",k.lower())
                if key in _FORBIDDEN and bool(val):return False
                if type(val) in (dict,list):pending.append(val)
        elif type(v) is list:
            pending.extend(x for x in v if type(x) in (dict,list))
    return True

@dataclass(frozen=True)
class VerifiedClaudeProbe:
    """Host-attested exact probe result. Never import this from user JSON or grant dispatch authority."""
    model: str
    cli_version: str
    observed_at: int
    account_binding_sha256: str
    executable_sha256: str
    source_sha256: str
    approval_nonce: str
    auto_fallback: bool=False

@dataclass(frozen=True)
class RejectedClaudeProbe:
    """Host-observed terminal unrecognized-model response, not global unavailability."""
    model: str
    cli_version: str
    observed_at: int
    account_binding_sha256: str
    executable_sha256: str
    source_sha256: str
    approval_nonce: str
    reason: str="unrecognized_model"

def confirm_claude_probe_result(requested,cli_version,auth,receipt,*,catalog,
                                account_binding_sha256,executable_sha256,verify_host_receipt,now=None):
    """Return a bound proof only after trusted host provenance verification; None is HOLD.
    The trusted verifier validates signature/provenance and consumed explicit single-use approval.
    It must attest quota/no-overage and sanitized environment. This function never invokes models.
    """
    n=int(time.time()) if now is None else now
    if not (is_valid_claude_model_id(requested) and _catalog_current(catalog,n,cli_version)
            and requested in {c["model"] for c in catalog["candidates"]}
            and validate_claude_auth(auth) and _sha(account_binding_sha256) and _sha(executable_sha256)
            and type(receipt) is dict and callable(verify_host_receipt)):
        return None
    nonce=receipt.get("approval_nonce"); observed=receipt.get("timestamp")
    binding={"requested_model":requested,"cli_version":cli_version,"account_binding_sha256":account_binding_sha256,
             "executable_sha256":executable_sha256,"source_sha256":catalog["source_sha256"],"approval_nonce":nonce}
    if (not _is_fresh(observed,n) or type(nonce) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{16,128}",nonce)
        or any(receipt.get(k)!=v for k,v in binding.items())
        or receipt.get("trusted_host_authorized") is not True or receipt.get("no_overage_verified") is not True
        or receipt.get("sanitized_environment_verified") is not True or receipt.get("external_override_present") is not False
        or receipt.get("auto_fallback") is not False or type(receipt.get("exit_code")) is not int or receipt["exit_code"]!=0
        or receipt.get("result_type")!="result" or receipt.get("result_subtype")!="success"
        or receipt.get("is_error") is not False or receipt.get("result")!=_PROBE_TOKEN):return None
    usage=receipt.get("modelUsage")
    if type(usage) is not dict or set(usage)!={requested}:return None
    u=usage[requested]
    if type(u) is not dict or type(u.get("outputTokens")) is not int or u["outputTokens"]<=0:return None
    if any(u.get(k) for k in ("overage","extraUsage","paidApiFallback","billedOverage")):return None
    try:
        if verify_host_receipt(receipt,binding) is not True:return None
    except Exception:return None
    return VerifiedClaudeProbe(requested,cli_version,observed,account_binding_sha256,executable_sha256,
                               catalog["source_sha256"],nonce)

def merge_claude_candidates(catalog, auth_ok, confirmed=None, now=None,*,account_binding_sha256=None,
                            executable_sha256=None,verify_proof=None):
    n=int(time.time()) if now is None else now
    if not _catalog_current(catalog,n):return {"models":[],"candidates":[]}
    entries={c["model"]:c for c in catalog["candidates"]}
    proofs={}; rejected={}
    for p in confirmed or ():
        mid=p.model if type(p) in (VerifiedClaudeProbe,RejectedClaudeProbe) else p.get("requested",p.get("requested_model",p.get("model"))) if type(p) is dict else None
        if not is_valid_claude_model_id(mid):continue
        if type(p) is RejectedClaudeProbe:
            # Only a fresh verified exact rejection can invalidate a host proof.
            if (callable(verify_proof) and p.cli_version==catalog["installed_cli_version"]
                and p.account_binding_sha256==account_binding_sha256 and _sha(account_binding_sha256)
                and p.executable_sha256==executable_sha256 and _sha(executable_sha256)
                and p.source_sha256==catalog["source_sha256"] and p.reason=="unrecognized_model"
                and type(p.approval_nonce) is str and re.fullmatch(r"[A-Za-z0-9_.-]{16,128}",p.approval_nonce)
                and _is_fresh(p.observed_at,n)):
                try:
                    if verify_proof(p) is True:rejected[mid]=max(rejected.get(mid,0),p.observed_at)
                except Exception:pass
            continue
        if mid in proofs:proofs[mid]=None
        else:proofs[mid]=p if type(p) is VerifiedClaudeProbe else None
    candidates=[];models=[]
    for mid in sorted(entries):
        p=proofs.get(mid)
        ok=(auth_ok is True and type(p) is VerifiedClaudeProbe and callable(verify_proof)
            and p.model==mid and p.cli_version==catalog["installed_cli_version"]
            and _sha(account_binding_sha256) and p.account_binding_sha256==account_binding_sha256
            and _sha(executable_sha256) and p.executable_sha256==executable_sha256
            and p.source_sha256==catalog["source_sha256"] and p.auto_fallback is False
            and _is_fresh(p.observed_at,n) and p.observed_at>rejected.get(mid,-1))
        if ok:
            try:ok=verify_proof(p) is True
            except Exception:ok=False
        candidates.append({**entries[mid],"status":"PROBE_CONFIRMED" if ok else "PROBE_REJECTED" if mid in rejected else "DISCOVERED_NOT_VERIFIED",
                           "cli_version":catalog["installed_cli_version"],"quota_windows_verified":False})
        if ok:models.append(mid)
    return {"models":models,"candidates":candidates}
