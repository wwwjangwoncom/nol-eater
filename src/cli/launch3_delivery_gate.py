import hashlib
import json
import re
import math

IDS = ("qa.launch3_delivery_gate.v1",)

_ROLES = ("gif", "mp4", "payload", "fact_card", "lod_receipt")
_CHANNELS = ("x", "peerlist", "hashnode", "youtube", "github_discussions", "github_profile_readme")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_ROOT = frozenset(("artifact_receipts", "lod", "fact_card", "channels", "draft_flags", "published"))
_RECEIPT = frozenset((
    "role", "expected_sha256", "actual_sha256", "expected_bytes", "actual_bytes",
    "duration_ms", "width", "height", "actual_verified",
))
_LOD = frozenset((
    "status", "actual_ui_verified", "synthetic_perf_verified", "scope",
    "source_sha256", "expected_source_sha256",
))
_FACT = frozenset(("status", "actual_verified"))


def _require(condition):
    if not condition:
        raise ValueError("invalid input")


def _object(value, fields):
    _require(type(value) is dict and len(value) == len(fields))
    _require(all(type(key) is str and key in fields for key in value))


def _list(value, limit):
    _require(type(value) is list and len(value) <= limit)


def _choice(value, choices):
    _require(type(value) is str and value in choices)


def _boolean(value):
    _require(type(value) is bool)


def _integer(value, maximum):
    _require(type(value) in (int, float) and 1 <= value <= maximum and (type(value) is int or (math.isfinite(value) and value.is_integer())))


def _sha(value):
    _require(type(value) is str and _SHA256.fullmatch(value) is not None)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def describe(id):
    _choice(id, IDS)
    return {"id": id, "scope": "receipt_consistency_only", "publication_authorized": False}


def run(id, data):
    _choice(id, IDS)
    _object(data, _ROOT)
    issues = set()
    receipts = data["artifact_receipts"]
    _list(receipts, len(_ROLES))
    seen = set()
    for receipt in receipts:
        _object(receipt, _RECEIPT)
        role = receipt["role"]
        _choice(role, _ROLES)
        _require(role not in seen)
        seen.add(role)
        for prefix in ("expected", "actual"):
            _sha(receipt[prefix + "_sha256"])
            _integer(receipt[prefix + "_bytes"], 100000000)
        for key, limit in (("duration_ms", 120000), ("width", 8192), ("height", 8192)):
            if receipt[key] is not None:
                _integer(receipt[key], limit)
        _boolean(receipt["actual_verified"])
        if receipt["expected_sha256"] != receipt["actual_sha256"]:
            issues.add(role + "_sha256_mismatch")
        if receipt["expected_bytes"] != receipt["actual_bytes"]:
            issues.add(role + "_bytes_mismatch")
        if not receipt["actual_verified"]:
            issues.add(role + "_actual_unverified")
        duration = receipt["duration_ms"]
        if role in ("gif", "mp4") and (duration is None or not 9500 <= duration <= 10500):
            issues.add(role + "_duration_invalid")
        if role == "mp4" and (receipt["width"], receipt["height"]) != (1920, 1080):
            issues.add("mp4_dimensions_invalid")
    for role in _ROLES:
        if role not in seen:
            issues.add(role + "_receipt_missing")

    lod = data["lod"]
    _object(lod, _LOD)
    _choice(lod["status"], ("PASS", "HOLD"))
    _choice(lod["scope"], ("standalone_preview",))
    _sha(lod["source_sha256"])
    _sha(lod["expected_source_sha256"])
    if lod["source_sha256"] != lod["expected_source_sha256"]:
        issues.add("lod_source_sha256_mismatch")
    if lod["status"] != "PASS":
        issues.add("lod_status_hold")
    for key in ("actual_ui_verified", "synthetic_perf_verified"):
        _boolean(lod[key])
        if not lod[key]:
            issues.add("lod_" + key.removesuffix("_verified") + "_unverified")

    fact = data["fact_card"]
    _object(fact, _FACT)
    _choice(fact["status"], ("PASS", "HOLD"))
    _boolean(fact["actual_verified"])
    if fact["status"] != "PASS":
        issues.add("fact_card_status_hold")
    if not fact["actual_verified"]:
        issues.add("fact_card_verification_missing")

    channels = data["channels"]
    _list(channels, len(_CHANNELS))
    for channel in channels:
        _choice(channel, _CHANNELS)
    _require(len(set(channels)) == len(channels))
    if len(channels) != len(_CHANNELS):
        issues.add("channels_incomplete")
    flags = data["draft_flags"]
    _list(flags, 32)
    for flag in flags:
        _require(type(flag) is str and len(flag) <= 100)
        _require(all(not 0xD800 <= ord(char) <= 0xDFFF for char in flag))
    if flags:
        issues.add("draft_flags_present")
    _boolean(data["published"])
    if data["published"]:
        issues.add("already_published")

    result = {
        "status": "HOLD" if issues else "PASS",
        "issues": sorted(issues),
        "scope": "receipt_consistency_only",
        "publication_authorized": False,
        "published": data["published"],
        "runtime_llm_calls": 0,
        "external_actions": 0,
    }
    result["result_sha256"] = _digest(result)
    return result
