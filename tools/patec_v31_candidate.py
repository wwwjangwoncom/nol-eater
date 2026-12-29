import re

_KEY_RE = re.compile(r"^[a-zA-Z_]+$")
_VAL_RE = re.compile(r"^[a-zA-Z0-9_]+$")


def candidate(task, text, contract):
    if (
        not isinstance(contract, dict)
        or not isinstance(task, str)
        or not isinstance(text, str)
        or task not in contract
    ):
        return None

    spec = contract[task]
    if not isinstance(spec, dict) or not spec:
        return None

    if not text or len(text) > 4096 or not text.isascii():
        return None

    norm_spec = {}
    key_order = []
    for raw_k, allowed in spec.items():
        if not isinstance(raw_k, str) or not _KEY_RE.match(raw_k):
            return None
        nk = raw_k.lower()
        if nk in norm_spec or not isinstance(allowed, tuple) or not allowed:
            return None
        if not all(isinstance(v, str) and _VAL_RE.match(v) for v in allowed):
            return None
        norm_spec[nk] = set(allowed)
        key_order.append(nk)

    if "\r" in text:
        return None

    has_semi = ";" in text
    has_nl = "\n" in text
    if has_semi and has_nl:
        return None

    if has_nl:
        parts = text.split("\n")
        used_newline = True
    elif has_semi:
        parts = text.split(";")
        used_newline = False
    else:
        parts = [text]
        used_newline = False

    fields = {}
    collapsed_dup = False
    case_normalized = False

    for part in parts:
        if not part or part.count("=") != 1:
            return None
        raw_k, val = part.split("=", 1)
        if not _KEY_RE.match(raw_k) or not _VAL_RE.match(val):
            return None
        nk = raw_k.lower()
        if nk != raw_k:
            case_normalized = True
        if nk not in norm_spec or val not in norm_spec[nk]:
            return None
        if nk in fields:
            if fields[nk] != val:
                return None
            collapsed_dup = True
        else:
            fields[nk] = val

    if len(fields) != len(norm_spec):
        return None

    ordered_fields = {k: fields[k] for k in key_order}
    canonical = ";".join(f"{k}={ordered_fields[k]}" for k in key_order)

    if not used_newline and not collapsed_dup and not case_normalized and text == canonical:
        kind = "exact"
    else:
        transforms = []
        if used_newline:
            transforms.append("newline_to_semicolon")
        if collapsed_dup:
            transforms.append("collapse_identical_duplicates")
        if case_normalized:
            transforms.append("key_case_normalized")
        if not transforms and text != canonical:
            transforms.append("reordered")
        kind = "recovered:" + "+".join(transforms) if transforms else "recovered"

    return {
        "kind": kind,
        "canonical": canonical,
        "fields": ordered_fields,
    }
