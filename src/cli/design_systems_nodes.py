"""Offline design-system nodes for NOL-EATER (1 node = 1 role, detachable).

Six role nodes plus one reference-only suite node operate on a SHA-256 pinned
bundle (design_systems_data/, built from official public sources retrieved
2027-01-01). No network, no caller paths, no state, no LLM calls.
"""
import copy
import hashlib
import json
import math
import re
from pathlib import Path

NODE_SOURCE = "design.source_search.v1"
NODE_RULE = "design.rule_lookup.v1"
NODE_TOKEN = "design.token_lookup.v1"
NODE_COMPONENT = "design.component_select.v1"
NODE_A11Y = "design.a11y_audit.v1"
NODE_RESPONSIVE = "design.responsive_audit.v1"
NODE_SUITE = "design.system_suite.v1"

IDS = {
    NODE_SOURCE: "공식 디자인 시스템 출처 검색 (시스템·주제·키워드 → 공식 URL·초록)",
    NODE_RULE: "프로젝트 목적별 단일 기준 체계 선택 규칙 조회 (혼용 금지·접근성 하한 포함)",
    NODE_TOKEN: "디자인 토큰 조회 (색상·타이포·간격·모양·모션·그리드·브레이크포인트)",
    NODE_COMPONENT: "용도·플랫폼별 컴포넌트 선택과 안티패턴 조회",
    NODE_A11Y: "접근성 검수 (WCAG AA/AAA 명암비 계산·포커스·키보드·ARIA·터치 타깃)",
    NODE_RESPONSIVE: "반응형 검수 (브레이크포인트·그리드 열·거터·마진·터치 타깃)",
    NODE_SUITE: "개별 design.* 노드를 참조만 하는 탈착 가능 그래프(로직 없음)",
}

ROLES = {
    NODE_SOURCE: "source_search",
    NODE_RULE: "rule_lookup",
    NODE_TOKEN: "token_lookup",
    NODE_COMPONENT: "component_select",
    NODE_A11Y: "a11y_audit",
    NODE_RESPONSIVE: "responsive_audit",
    NODE_SUITE: "suite_reference",
}

DATA_DIR = Path(__file__).resolve().with_name("design_systems_data")
MANIFEST_SHA256 = "4eaa96fb1b3b91deda118f77fcaeef79aaca55979697e525bcf7f6a3371369bb"
MANIFEST_BYTES = 6353
SYSTEMS = ("apple-hig", "material-3", "fluent-2", "ibm-carbon", "atlassian", "ant-design")
KINDS = ("all", "color", "typography", "spacing", "shape", "radius", "grid", "breakpoints", "motion", "elevation", "state")
PLATFORMS = ("ios", "ipados", "macos", "visionos", "watchos", "tvos", "android", "web", "windows", "cross-platform")
TEXT_SIZES = ("normal", "large", "ui")
A11Y_PLATFORMS = ("apple", "android", "wcag-aa", "wcag-aaa", "fluent", "carbon")
CACHE = {}

HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\Z")
NODE_ID_RE = re.compile(r"[a-z][a-z0-9_.-]{1,120}\.v1\Z")
MAX_TEXT = 400


def require(cond, message="Invalid bounded design-system input"):
    if not cond:
        raise ValueError(message)


def text(value, limit=200, empty=False):
    require(type(value) is str and len(value) <= limit, "Invalid text field")
    require(empty or bool(value.strip()), "Empty text field")
    require(not any(ord(ch) < 32 and ch not in "\n\t" for ch in value), "Control character in text")
    return value


def integer(value, lo, hi):
    # nol.py parses JSON numbers as floats; accept finite integral values only.
    require(type(value) in (int, float) and not isinstance(value, bool) and math.isfinite(value)
            and value == int(value) and lo <= value <= hi, "Integer out of range")
    return int(value)


def number(value, lo, hi):
    require(type(value) in (int, float) and not isinstance(value, bool) and math.isfinite(value) and lo <= value <= hi, "Number out of range")
    return float(value)


def exact(obj, required=(), optional=()):
    require(type(obj) is dict, "Object required")
    keys = set(obj)
    require(set(required) <= keys <= set(required) | set(optional), "Unexpected or missing fields")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _read_pinned_bytes(path, expected_bytes):
    # Read at most the pinned length + one byte; reject oversized files before
    # allocating arbitrarily large buffers. Only fixed manifest paths are used.
    with path.open("rb") as handle:
        raw = handle.read(expected_bytes + 1)
    require(len(raw) == expected_bytes, "Design bundle file size mismatch")
    return raw


def _manifest_snapshot():
    manifest = CACHE.get("manifest")
    if manifest is None:
        require(DATA_DIR.is_dir(), "Design data bundle missing")
        manifest_path = DATA_DIR / "manifest.json"
        require(manifest_path.is_file() and not manifest_path.is_symlink(), "Bundle manifest missing")
        raw = _read_pinned_bytes(manifest_path, MANIFEST_BYTES)
        require(hashlib.sha256(raw).hexdigest() == MANIFEST_SHA256, "Design bundle manifest SHA-256 mismatch")
        manifest = json.loads(raw.decode("utf-8"))
        require(manifest.get("schema") == "design-node-bundle/1" and isinstance(manifest.get("files"), dict), "Invalid bundle manifest")
        CACHE["manifest"] = manifest
    return manifest


def _read_bundle_file(rel):
    manifest = _manifest_snapshot()
    meta = manifest["files"].get(rel)
    require(isinstance(meta, dict) and isinstance(meta.get("sha256"), str), "File not pinned in bundle manifest")
    path = DATA_DIR / rel
    require(path.is_file() and not path.is_symlink(), "Bundle file missing")
    require(type(meta.get("bytes")) is int and meta["bytes"] >= 0, "Invalid pinned file size")
    raw = _read_pinned_bytes(path, meta["bytes"])
    require(hashlib.sha256(raw).hexdigest() == meta["sha256"], "Design bundle file SHA-256 mismatch")
    return json.loads(raw.decode("utf-8"))


def _bundle_json_snapshot(rel):
    key = "json:" + rel
    if key not in CACHE:
        CACHE[key] = _read_bundle_file(rel)
    return CACHE[key]


def bundle_json(rel):
    return copy.deepcopy(_bundle_json_snapshot(rel))


def bundle_manifest():
    # Metadata is a reference, not a whole-bundle verification receipt.
    return copy.deepcopy(_manifest_snapshot())


def _rules_doc():
    return _bundle_json_snapshot("common-rules.json")


def _token_doc(system):
    if system == "apple-hig":
        return _bundle_json_snapshot("rules/apple-hig.rules.json")
    return _bundle_json_snapshot("tokens/" + system + ".tokens.json")


def _component_doc(system):
    return _bundle_json_snapshot("components/" + system + ".components.json")


def _topic_doc():
    return _bundle_json_snapshot("topic-index.json")


# Public data accessors expose detached snapshots; internal handlers can read
# verified data without repeatedly copying the whole bundle.
def rules_doc():
    return copy.deepcopy(_rules_doc())


def token_doc(system):
    return copy.deepcopy(_token_doc(system))


def component_doc(system):
    return copy.deepcopy(_component_doc(system))


def topic_doc():
    return copy.deepcopy(_topic_doc())


# ------------------------------------------------------------------ source_search
def source_search(data):
    exact(data, ("query",), ("limit",))
    q = data["query"]
    exact(q, (), ("keyword", "text", "system", "topic"))
    require(not ("keyword" in q and "text" in q), "Use one of keyword or text")
    keyword = q.get("keyword", q.get("text"))
    system = q.get("system")
    topic = q.get("topic")
    limit = integer(data.get("limit", 10), 1, 50)
    if keyword is not None:
        keyword = text(keyword, 120).strip()
    if system is not None:
        require(system in SYSTEMS, "Unknown design system")
    topic_index = _topic_doc()
    topics = topic_index["topics"]
    if topic is not None:
        require(topic in topics, "Unknown topic")
    require(keyword is not None or system is not None or topic is not None, "Provide keyword, topic or system")
    tokens = [t for t in re.split(r"\s+", keyword.lower()) if t] if keyword else []
    target_systems = [system] if system else list(SYSTEMS)
    index = topic_index["systems"]
    matches = []
    for sys_name in target_systems:
        for entry in index[sys_name]["entries"]:
            if topic is not None and entry.get("topic") != topic:
                continue
            title = entry.get("title", "")
            summary = entry.get("abstract", "") or entry.get("summary", "")
            url = entry.get("url", "")
            score = 0
            if tokens:
                hay_t, hay_s, hay_u = title.lower(), summary.lower(), url.lower()
                ok = True
                for t in tokens:
                    s = 0
                    if t in hay_t:
                        s += 3
                    if t in hay_s:
                        s += 2
                    if t in hay_u:
                        s += 1
                    if s == 0:
                        ok = False
                        break
                    score += s
                if not ok:
                    continue
            else:
                score = 1
            row = {"system": sys_name, "title": title, "topic": entry.get("topic", "general"), "kind": entry.get("kind", ""),
                   "url": url, "score": score}
            if summary:
                row["abstract"] = summary[:240]
            matches.append(row)
    matches.sort(key=lambda r: (-r["score"], r["system"], r["title"], r["url"]))
    total = len(matches)
    return {"node": NODE_SOURCE, "query": {"keyword": keyword, "system": system, "topic": topic}, "systems_searched": target_systems,
            "total_matches": total, "returned": min(total, limit), "matches": matches[:limit],
            "source_archive_retrieved": topic_index.get("retrieved"), "extra_llm_calls": 0}


# ------------------------------------------------------------------ rule_lookup
def rule_lookup(data):
    exact(data, ("purpose",), ("platform", "constraints"))
    purpose_raw = text(data["purpose"], 120).strip()
    platform = data.get("platform")
    if platform is not None:
        platform = text(platform, 32).strip().lower()
        require(platform in PLATFORMS, "Unknown platform")
    constraints = data.get("constraints", [])
    require(type(constraints) is list and len(constraints) <= 8, "Invalid constraints")
    constraints = [text(c, 120).strip() for c in constraints]
    rules = _rules_doc()
    p_low = purpose_raw.lower()

    def find(purposes):
        for p in purposes:
            if p_low == p["id"].lower() or p_low == p["label"].lower():
                return p
        for p in purposes:
            if p_low in [a.lower() for a in p.get("aliases", [])]:
                return p
        for p in purposes:
            if any(p_low in a.lower() or a.lower() in p_low for a in p.get("aliases", [])):
                return p
        for p in purposes:
            if p_low in p["label"].lower() or p["id"].lower() in p_low:
                return p
        return None

    purpose = find(rules["purposes"])
    if purpose is None and platform is not None:
        by_platform = [p for p in rules["purposes"] if platform in p.get("platforms", [])]
        if len(by_platform) == 1:
            purpose = by_platform[0]
        elif by_platform:
            purpose = next((p for p in by_platform if p["id"].endswith("native-app") and platform in ("ios", "macos")), None)
    if purpose is None:
        return {"node": NODE_RULE, "matched": False, "reason": "no_purpose_match", "query": {"purpose": purpose_raw, "platform": platform},
                "availablePurposes": [{"id": p["id"], "label": p["label"], "platforms": p["platforms"]} for p in rules["purposes"]],
                "extra_llm_calls": 0}
    primary = purpose["primary"]
    manifest = _manifest_snapshot()
    sys_meta = rules["systems"][primary]
    out = {
        "node": NODE_RULE, "matched": True, "query": {"purpose": purpose_raw, "platform": platform, "constraints": constraints},
        "purpose": {"id": purpose["id"], "label": purpose["label"], "platforms": purpose["platforms"]},
        "baseSystem": primary, "systemName": sys_meta["name"], "company": sys_meta["company"],
        "fallback": purpose.get("fallback"),
        "rationale": purpose["rationale"],
        "mustFollow": purpose["mustFollow"], "doNotMix": purpose["doNotMix"],
        "mixingPolicy": rules["mixingPolicy"], "ambiguityRules": rules["ambiguityRules"],
        "accessibilityFloor": {"textContrastAA": "4.5:1", "largeTextContrastAA": "3:1", "nonTextContrastAA": "3:1",
                               "keyboardFocusVisible": True, "touchTargets": {s: rules["systems"][s].get("keyFacts", {}).get("touchTarget") for s in SYSTEMS}},
        "systemFacts": sys_meta.get("keyFacts", {}), "systemTokenStatus": sys_meta.get("tokenStatus"),
        "systemLicense": sys_meta.get("license"), "systemVersion": manifest["systems"][primary]["version"],
        "systemStatus": manifest["systems"][primary]["status"],
        "decisionOrder": rules["decisionOrder"], "extra_llm_calls": 0,
    }
    if platform is not None and platform not in purpose["platforms"]:
        out["platformWarning"] = "요청 플랫폼(%s)은 이 목적의 기본 플랫폼(%s)과 다르다. 플랫폼 네이티브 앱이면 해당 OS 체계를 우선 검토하라." % (platform, "/".join(purpose["platforms"]))
    if constraints:
        out["constraintsApplied"] = constraints
    out["result_sha256"] = digest({k: v for k, v in out.items() if k != "result_sha256"})
    return out


# ------------------------------------------------------------------ token_lookup
def _flatten(value, prefix=""):
    out = {}
    if isinstance(value, dict):
        for k, v in value.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten(v, key))
            else:
                out[key] = v
    else:
        out[prefix] = value
    return out


def _kind_tokens(system, kind, theme):
    note = None
    if system == "apple-hig":
        r = _token_doc(system)
        if kind == "color":
            return {"summary": r["color"]["summary"], "source": r["color"]["source"]}, None, "Apple HIG는 수치 색상 토큰을 배포하지 않는다(규칙 요약 반환)."
        if kind == "typography":
            return r["typography"]["iosDefaultSizes"], None, "iOS Dynamic Type 기본(Large) 크기 표."
        if kind == "breakpoints":
            return [], None, "Apple HIG 공개 데이터에 수치 브레이크포인트가 없다(size class 사용)."
        return {}, None, "Apple HIG는 수치 디자인 토큰을 배포하지 않는다. 규칙 JSON(터치 44pt, 대비 4.5:1 등)을 참고하라."
    doc = _token_doc(system)
    if system == "material-3":
        if kind == "color":
            t = (theme or "light").lower()
            require(t in ("light", "dark", "palette"), "Unknown theme for material-3")
            if t == "palette":
                return doc["color"]["palette"], t, None
            return doc["color"]["themes"][t], t, None
        if kind == "typography":
            return doc["typography"]["scale"], None, None
        if kind == "spacing":
            return {}, None, "M3 v0.192 공개 토큰에는 독립 스페이싱 스케일이 없다(윈도 사이즈 클래스·컴포넌트 패딩 토큰 사용)."
        if kind in ("shape", "radius"):
            return doc["shape"], None, None
        if kind == "motion":
            return {"durations": doc["motion"]["durations"], "easings": doc["motion"]["easings"]}, None, None
        if kind == "elevation":
            return doc["elevation"], None, None
        if kind == "state":
            return doc["state"], None, None
        if kind == "grid":
            return doc["breakpoints"], None, None
        if kind == "breakpoints":
            return doc["breakpoints"], None, None
    if system == "fluent-2":
        if kind == "color":
            t = theme or "webLight"
            t = {"light": "webLight", "dark": "webDark", "weblight": "webLight", "webdark": "webDark"}.get(t, t)
            require(t in ("webLight", "webDark"), "Unknown theme for fluent-2 (webLight|webDark)")
            return doc["color"]["themes"][t], t, None
        if kind == "typography":
            return {"styles": doc["typography"]["styles"], "fontSizes": doc["typography"]["fontSizes"],
                    "lineHeights": doc["typography"]["lineHeights"], "fontFamilies": doc["typography"]["fontFamilies"],
                    "fontWeights": doc["typography"]["fontWeights"]}, None, None
        if kind == "spacing":
            return doc["spacing"], None, None
        if kind in ("shape", "radius"):
            return doc["shape"], None, None
        if kind == "motion":
            return {"durations": doc["motion"]["durations"], "curves": doc["motion"]["curves"]}, None, None
        if kind == "grid":
            return doc["grid"]["spacingRamp"], None, None
        if kind == "breakpoints":
            return doc["breakpoints"], None, None
    if system == "ibm-carbon":
        if kind == "color":
            t = theme or "white"
            t = {"next-light": "light", "next-dark": "dark", "nextlight": "light", "nextdark": "dark"}.get(t.lower(), t)
            if t in ("light", "dark"):
                return doc["color"]["nextPreview"][t], "nextPreview." + t, "v12 next 프리뷰 테마."
            require(t in ("white", "g10", "g90", "g100"), "Unknown theme for ibm-carbon (white|g10|g90|g100)")
            return doc["color"]["themes"][t], t, None
        if kind == "typography":
            return {"styles": doc["typography"]["styles"], "scalePx": doc["typography"]["scalePx"]}, None, None
        if kind == "spacing":
            return doc["spacing"], None, None
        if kind in ("shape", "radius"):
            return {k: v for k, v in doc["spacing"].items() if k.startswith("border-radius")}, None, None
        if kind == "motion":
            return {"durations": doc["motion"]["durations"], "easings": doc["motion"]["easings"]}, None, None
        if kind in ("grid", "breakpoints"):
            return doc["breakpoints"], None, None
        return {}, None, "Carbon 공개 토큰 번들에 이 종류가 없다."
    if system == "atlassian":
        if kind == "color":
            t = (theme or "light").lower()
            require(t in ("light", "dark"), "Unknown theme for atlassian (light|dark)")
            return doc["color"]["themes"][t], t, None
        if kind == "typography":
            return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in doc["typography"].items()}, None, None
        if kind == "spacing":
            return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in doc["spacing"].items()}, None, None
        if kind in ("shape", "radius"):
            return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in doc["shape"].items()}, None, None
        if kind == "motion":
            return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in doc["motion"].items()}, None, None
        if kind == "elevation":
            return doc["docTables"].get("Elevation", []), None, None
        if kind == "state":
            return {"interactionStates": doc["docTables"].get("Interaction States", []), "opacity": doc["docTables"].get("Opacity", [])}, None, None
        if kind in ("grid", "breakpoints"):
            return doc["breakpoints"], None, None
    if system == "ant-design":
        if kind == "color":
            t = (theme or "light").lower()
            require(t == "light", "ant-design design.md in this bundle documents the default light theme only")
            return doc["color"]["themes"]["light"], "light", None
        if kind == "typography":
            return doc["typography"]["scale"], None, None
        if kind == "spacing":
            return doc["spacing"], None, None
        if kind in ("shape", "radius"):
            return doc["shape"], None, None
        if kind == "motion":
            return doc["motion"]["durations"], None, doc["motion"]["note"]
        if kind == "grid":
            return doc["grid"], None, None
        if kind == "breakpoints":
            return doc["breakpoints"], None, None
        return {}, None, "Ant design.md 번들에 이 종류가 없다."
    raise ValueError("Unsupported design system")


def _kind_count(system, kind):
    if kind == "all":
        return None
    tokens, _, note = _kind_tokens(system, kind, None)
    if isinstance(tokens, dict):
        return len(_flatten(tokens))
    if isinstance(tokens, list):
        return len(tokens)
    return 0


def token_lookup(data):
    exact(data, ("system",), ("kind", "theme", "name", "limit"))
    system = data["system"]
    require(system in SYSTEMS, "Unknown design system")
    kind = data.get("kind", "all")
    require(kind in KINDS, "Unknown token kind")
    theme = data.get("theme")
    if theme is not None:
        theme = text(theme, 32).strip()
    name = data.get("name")
    if name is not None:
        name = text(name, 80).strip()
    limit = integer(data.get("limit", 50), 1, 200)
    manifest = _manifest_snapshot()
    base = {"node": NODE_TOKEN, "system": system, "kind": kind, "name": name,
            "systemStatus": manifest["systems"][system]["status"], "license": manifest["systems"][system]["license"]}
    if kind == "all":
        base.update({"availableKinds": [k for k in KINDS if k != "all"],
                     "counts": {k: _kind_count(system, k) for k in KINDS if k != "all"},
                     "version": manifest["systems"][system]["version"], "officialSources": manifest["systems"][system]["official_sources"],
                     "extra_llm_calls": 0})
        return base
    tokens, used_theme, note = _kind_tokens(system, kind, theme)
    if isinstance(tokens, dict):
        flat = _flatten(tokens)
        if name is not None:
            flat = {k: v for k, v in flat.items() if name.lower() in k.lower()}
        keys = sorted(flat)
        out_tokens = {k: flat[k] for k in keys[:limit]}
        total = len(keys)
    elif isinstance(tokens, list):
        rows = tokens
        if name is not None:
            rows = [r for r in rows if name.lower() in json.dumps(r, ensure_ascii=False).lower()]
        out_tokens = rows[:limit]
        total = len(rows)
    else:
        out_tokens, total = tokens, 0
    base.update({"theme": used_theme, "count": total, "returned": len(out_tokens) if hasattr(out_tokens, "__len__") else 0,
                 "tokens": out_tokens, "extra_llm_calls": 0})
    if note:
        base["note"] = note
    return base


# ------------------------------------------------------------------ component_select
ROLE_KEYWORDS = {
    "action": ("button", "fab", "link", "action", "pressable", "버튼", "동작", "실행"),
    "input": ("text-field", "textfield", "text field", "input", "checkbox", "radio", "switch", "toggle", "slider", "select",
              "picker", "date", "upload", "autocomplete", "form", "field", "stepper", "range", "입력", "폼", "선택", "체크", "라디오", "토글", "슬라이더", "날짜", "검색창"),
    "navigation": ("nav", "menu", "tab", "breadcrumb", "sidebar", "drawer", "pagination", "stepper", "toolbar", "app-bar", "appbar",
                   "top-app-bar", "navigation", "탭", "메뉴", "내비", "네비", "브레드크럼", "페이지네이션", "사이드바"),
    "feedback": ("alert", "banner", "snackbar", "toast", "notification", "flag", "progress", "spinner", "skeleton", "loading",
                 "empty", "message", "result", "section-message", "inline-message", "알림", "경고", "로딩", "빈 상태", "오류", "진행"),
    "overlay": ("dialog", "modal", "popover", "tooltip", "sheet", "popup", "spotlight", "dropdown", "다이얼로그", "모달", "팝오버", "툴팁", "시트"),
    "data-display": ("table", "list", "tree", "card", "chip", "tag", "badge", "avatar", "lozenge", "tile", "carousel", "accordion",
                     "collapsible", "comment", "code", "테이블", "표", "목록", "리스트", "카드", "태그", "배지", "아코디언"),
    "layout": ("grid", "stack", "inline", "box", "layout", "divider", "flex", "bleed", "page-header", "split", "레이아웃", "그리드", "구분선"),
    "icon": ("icon", "logo", "symbol", "아이콘"),
    "chart": ("chart", "graph", "차트", "그래프"),
}

SYNONYMS = {
    "버튼": ("button",), "모달": ("modal", "dialog"), "다이얼로그": ("dialog"), "탭": ("tabs", "tab"), "차트": ("chart",),
    "알림": ("alert", "banner", "toast"), "입력": ("input", "textfield", "field"), "폼": ("form", "field"), "테이블": ("table",),
    "카드": ("card",), "메뉴": ("menu",), "아이콘": ("icon",), "검색": ("search",), "날짜": ("date", "calendar"),
    "선택": ("select", "picker"), "체크박스": ("checkbox",), "라디오": ("radio",), "토글": ("toggle", "switch"),
    "슬라이더": ("slider",), "진행": ("progress",), "로딩": ("spinner", "loading"), "툴팁": ("tooltip",), "팝오버": ("popover",),
    "배지": ("badge",), "태그": ("tag",), "아바타": ("avatar",), "드롭다운": ("dropdown",),
    "form": ("field",), "input": ("textfield", "field"), "picker": ("date", "select"),
}


def _role_of(text_value):
    low = text_value.lower()
    for role, kws in ROLE_KEYWORDS.items():
        if any(kw in low for kw in kws):
            return role
    return "other"


def _component_rows(system):
    doc = _component_doc(system)
    rows = []
    if system == "material-3":
        seen = set()
        for c in doc.get("documented_components", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": "documented"})
            seen.add(c["id"])
        for slug in doc.get("site_component_slugs", []):
            if slug not in seen:
                rows.append({"id": slug, "name": slug.replace("-", " ").title(), "url": f"https://m3.material.io/components/{slug}/overview", "summary": "", "category": "site"})
    elif system == "fluent-2":
        for c in doc.get("web_components", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": "web-react"})
    elif system == "ibm-carbon":
        for c in doc.get("core_components", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": "core"})
    elif system == "atlassian":
        for c in doc.get("packages", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": "package"})
    elif system == "ant-design":
        for c in doc.get("components", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": "component"})
    elif system == "apple-hig":
        for c in doc.get("components", []):
            rows.append({"id": c["id"], "name": c["name"], "url": c.get("url", ""), "summary": c.get("summary", ""), "category": c.get("category", "component")})
    for r in rows:
        r["role"] = _role_of(r["id"] + " " + r["name"])
    return rows


def component_select(data):
    exact(data, ("need",), ("platform", "system", "limit"))
    need = text(data["need"], 200).strip()
    platform = data.get("platform")
    if platform is not None:
        platform = text(platform, 32).strip().lower()
        require(platform in PLATFORMS, "Unknown platform")
    system = data.get("system")
    limit = integer(data.get("limit", 5), 1, 30)
    if system is not None:
        require(system in SYSTEMS, "Unknown design system")
        targets = [system]
    elif platform is not None:
        mapping = {"ios": ["apple-hig"], "ipados": ["apple-hig"], "macos": ["apple-hig"], "visionos": ["apple-hig"],
                   "watchos": ["apple-hig"], "tvos": ["apple-hig"], "android": ["material-3"], "windows": ["fluent-2"],
                   "web": ["material-3", "fluent-2", "ibm-carbon", "atlassian", "ant-design"],
                   "cross-platform": ["material-3", "fluent-2"]}
        targets = mapping[platform]
    else:
        raise ValueError("Provide system or platform")
    base_tokens = [t for t in re.split(r"[\s,/]+", need.lower()) if t]
    tokens = list(base_tokens)
    for t in list(base_tokens):
        for extra in SYNONYMS.get(t, ()):
            if extra not in tokens:
                tokens.append(extra)
    roles = sorted({_role_of(need)} - {"other"}) or []
    role_hits = [r for r, kws in ROLE_KEYWORDS.items() if any(kw in need.lower() for kw in kws)]
    matches = []
    for sys_name in targets:
        for row in _component_rows(sys_name):
            hay_name = (row["id"] + " " + row["name"]).lower()
            hay_summary = (row["summary"] + " " + row["category"]).lower()
            score = 0
            for t in tokens:
                if t in hay_name:
                    score += 4
                if t in hay_summary:
                    score += 2
            if row["role"] in role_hits:
                score += 3
            if score <= 0:
                continue
            matches.append({"system": sys_name, "id": row["id"], "name": row["name"], "role": row["role"], "category": row["category"],
                            "url": row["url"], "summary": row["summary"][:220], "score": score})
    matches.sort(key=lambda r: (-r["score"], r["system"], r["name"]))
    anti = []
    for sys_name in targets:
        doc = _component_doc(sys_name)
        for ap in doc.get("antiPatterns", []):
            anti.append({"system": sys_name, "rule": ap["rule"], "source": ap["source"]})
    out = {"node": NODE_COMPONENT, "need": need, "platform": platform, "resolvedSystems": targets,
           "rolesDetected": role_hits, "total_matches": len(matches), "returned": min(len(matches), limit),
           "matches": matches[:limit], "antiPatterns": anti, "extra_llm_calls": 0}
    if system is None and platform == "web":
        out["note"] = "웹 후보 5개 시스템을 함께 검색했다. 회사 기준 체계 하나를 먼저 정하려면 design.rule_lookup.v1을 써라."
    if not matches:
        out["note"] = "일치하는 컴포넌트가 없다. 더 넓은 단어로 다시 묻거나 design.source_search.v1로 공식 문서를 찾아라."
    return out


# ------------------------------------------------------------------ a11y_audit
TARGETS = {
    "apple": {"min": 44, "unit": "pt", "source": "Apple HIG Buttons: 44x44 pt hit region (visionOS 60x60 pt)"},
    "android": {"min": 48, "unit": "dp", "source": "Android accessibility: focusable area at least 48dp x 48dp"},
    "wcag-aa": {"min": 24, "unit": "css-px", "source": "WCAG 2.2 SC 2.5.8 Target Size (Minimum) 24x24"},
    "wcag-aaa": {"min": 44, "unit": "css-px", "source": "WCAG 2.2 SC 2.5.5 Target Size (Enhanced) 44x44"},
    "fluent": {"min": 44, "unit": "px", "source": "Fluent 2 Layout: iOS & Web 44x44, Android 48x48"},
    "carbon": {"min": 24, "preferred": 44, "unit": "css-px", "source": "carbon-mcp accessibility-rules.md (WCAG 2.5.8; prefer 44x44)"},
}


def _rgb(hex_color):
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]


def _luminance(hex_color):
    def channel(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(hex_color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg, bg):
    l1, l2 = _luminance(fg), _luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def a11y_audit(data):
    exact(data, ("checks",), ("ui",))
    checks = data["checks"]
    require(type(checks) is list and 1 <= len(checks) <= 200, "checks must be a list of 1..200 color pairs")
    rows = []
    for i, pair in enumerate(checks):
        exact(pair, ("foreground", "background"), ("id", "textSize"))
        fg, bg = pair["foreground"], pair["background"]
        require(type(fg) is str and HEX_RE.fullmatch(fg) is not None, "foreground must be #rgb or #rrggbb")
        require(type(bg) is str and HEX_RE.fullmatch(bg) is not None, "background must be #rgb or #rrggbb")
        size = pair.get("textSize", "normal")
        require(size in TEXT_SIZES, "textSize must be normal|large|ui")
        pid = pair.get("id", f"pair-{i + 1}")
        pid = text(pid, 80)
        ratio = contrast_ratio(fg, bg)
        if size == "normal":
            req_aa, req_aaa, basis = 4.5, 7.0, "WCAG 1.4.3 normal text AA 4.5:1 / 1.4.6 AAA 7:1"
        elif size == "large":
            req_aa, req_aaa, basis = 3.0, 4.5, "WCAG 1.4.3 large text (>=18pt or >=14pt bold) AA 3:1 / AAA 4.5:1"
        else:
            req_aa, req_aaa, basis = 3.0, None, "WCAG 1.4.11 non-text/UI component contrast AA 3:1"
        rows.append({"id": pid, "foreground": fg.lower(), "background": bg.lower(), "textSize": size,
                     "ratio": round(ratio, 2), "ratioExact": round(ratio, 6), "basis": basis,
                     "requiredAA": req_aa, "passAA": ratio >= req_aa,
                     "requiredAAA": req_aaa, "passAAA": (ratio >= req_aaa) if req_aaa is not None else None})
    ui_checks = []
    ui = data.get("ui")
    if ui is not None:
        exact(ui, (), ("focusVisible", "keyboardReachable", "ariaLabel", "touchTargetPx", "platform"))
        for key, flag in (("focusVisible", "focus_visible"), ("keyboardReachable", "keyboard_reachable"), ("ariaLabel", "aria_label")):
            if key in ui:
                require(type(ui[key]) is bool, key + " must be boolean")
                ok = ui[key]
                src = {"focusVisible": "WCAG 2.4.7 Focus Visible", "keyboardReachable": "WCAG 2.1.1 Keyboard", "ariaLabel": "WCAG 4.1.2 Name, Role, Value"}[key]
                ui_checks.append({"check": flag, "status": "PASS" if ok else "FAIL", "source": src,
                                  "detail": "ok" if ok else "미충족: 수정 필요"})
        platform = ui.get("platform", "wcag-aa")
        require(platform in A11Y_PLATFORMS, "Unknown ui.platform")
        if "touchTargetPx" in ui:
            px = number(ui["touchTargetPx"], 0, 2000)
            target = TARGETS[platform]
            ok = px >= target["min"]
            detail = f"min {target['min']}{target['unit']}" + (f", preferred {target['preferred']}{target['unit']}" if "preferred" in target else "")
            ui_checks.append({"check": "touch_target", "status": "PASS" if ok else "FAIL", "source": target["source"],
                              "platform": platform, "actualPx": px, "minPx": target["min"],
                              "preferredPx": target.get("preferred"), "detail": detail})
    fail_aa = sum(1 for r in rows if not r["passAA"])
    fail_aaa = sum(1 for r in rows if r["passAAA"] is False)
    ui_fail = sum(1 for c in ui_checks if c["status"] == "FAIL")
    overall = "PASS" if fail_aa == 0 and ui_fail == 0 else "FAIL"
    return {"node": NODE_A11Y, "standard": "WCAG 2.2 (1.4.3/1.4.6 contrast, 1.4.11 non-text contrast, 2.5.8/2.5.5 target size)",
            "colorPairs": rows,
            "summary": {"pairs": len(rows), "passAA": len(rows) - fail_aa, "failAA": fail_aa, "failAAA": fail_aaa,
                        "uiChecks": len(ui_checks), "uiFail": ui_fail},
            "uiChecks": ui_checks, "overall": overall,
            "note": "본 검수는 계산·규칙 기반이며 실제 화면 렌더링·스크린리더 수동 검증을 대체하지 않는다.",
            "extra_llm_calls": 0}


# ------------------------------------------------------------------ responsive_audit
def _bp_min(bp):
    return bp.get("minPx", bp.get("minDp", 0))


def _bp_max(bp):
    return bp.get("maxPx", bp.get("maxDp"))


def responsive_audit(data):
    exact(data, ("system", "viewportWidth"), ("layout",))
    system = data["system"]
    require(system in SYSTEMS, "Unknown design system")
    width = number(data["viewportWidth"], 1, 10000)
    layout = data.get("layout")
    if layout is not None:
        exact(layout, (), ("columns", "gutterPx", "marginPx", "touchTargetPx", "platform"))
        if "platform" in layout:
            require(layout["platform"] in A11Y_PLATFORMS, "Unknown layout.platform")
    findings = []
    active = None
    tokens = _token_doc(system)
    grid = tokens.get("grid") if isinstance(tokens, dict) else None
    if system == "apple-hig":
        findings.append({"check": "breakpoints", "status": "INFO", "detail": "Apple HIG 공개 데이터에는 수치 브레이크포인트가 없다(size class 기반 적응형 레이아웃)."})
    else:
        bps = tokens.get("breakpoints", [])
        cands = [bp for bp in bps if width >= _bp_min(bp) and (_bp_max(bp) is None or width <= _bp_max(bp))]
        if not cands:
            cands = [bp for bp in bps if width >= _bp_min(bp)]
        active = max(cands, key=_bp_min) if cands else bps[0]
        findings.append({"check": "breakpoint", "status": "PASS", "active": active.get("name"),
                         "range": [active.get("minPx", active.get("minDp")), active.get("maxPx", active.get("maxDp"))],
                         "columns": active.get("columns"), "detail": f"{width}px → {active.get('name')} 구간"})
    if layout is not None:
        if "columns" in layout:
            cols = integer(layout["columns"], 1, 64)
            expected = None
            if active is not None and active.get("columns"):
                expected = active["columns"]
            elif isinstance(grid, dict) and grid.get("columns"):
                expected = grid["columns"]
            elif isinstance(grid, dict) and grid.get("maxColumns"):
                expected = grid["maxColumns"]
            if expected is None:
                findings.append({"check": "columns", "status": "NOT_CHECKED", "actual": cols, "detail": "이 체계의 공개 데이터에는 열 수 규격이 없다."})
            else:
                findings.append({"check": "columns", "status": "PASS" if cols == expected else "FAIL", "actual": cols, "expected": expected,
                                 "detail": f"열 수 {cols} (기대 {expected})"})
        if "gutterPx" in layout:
            g = number(layout["gutterPx"], 0, 500)
            if system == "ibm-carbon":
                allowed = [0, 16, 32]
                ok = g in allowed
                findings.append({"check": "gutter", "status": "PASS" if ok else "FAIL", "actual": g, "expected": allowed,
                                 "detail": "Carbon 거터: default 32px / narrow 16px / condensed 0px", "source": "carbon-mcp grid-system.md"})
            elif system == "ant-design":
                ok = g >= 16 and (g - 16) % 8 == 0
                findings.append({"check": "gutter", "status": "PASS" if ok else "FAIL", "actual": g, "expected": "(16 + 8n)px",
                                 "detail": "Ant Design 권장 거터 (16+8n)px", "source": "https://ant.design/components/grid"})
            elif system == "fluent-2":
                ramp = list(grid.get("spacingRamp", {}).values()) if isinstance(grid, dict) else []
                ok = g in ramp
                findings.append({"check": "gutter", "status": "PASS" if ok else "FAIL", "actual": g, "expected": ramp,
                                 "detail": "Fluent 간격 램프 값 사용", "source": grid.get("source")})
            else:
                findings.append({"check": "gutter", "status": "NOT_CHECKED", "actual": g, "detail": "이 체계의 공개 데이터에는 수치 거터 규격이 없다."})
        if "marginPx" in layout:
            m = number(layout["marginPx"], 0, 500)
            if system == "ibm-carbon" and active is not None and "marginPx" in active:
                ok = m == active["marginPx"]
                findings.append({"check": "margin", "status": "PASS" if ok else "FAIL", "actual": m, "expected": active["marginPx"],
                                 "detail": f"{active.get('name')} 구간 마진 {active['marginPx']}px", "source": "https://github.com/carbon-design-system/carbon/blob/main/packages/layout/src/index.ts"})
            else:
                findings.append({"check": "margin", "status": "NOT_CHECKED", "actual": m, "detail": "이 체계의 공개 데이터에는 수치 마진 규격이 없다."})
        if "touchTargetPx" in layout:
            px = number(layout["touchTargetPx"], 0, 2000)
            platform = layout.get("platform")
            if platform is not None:
                require(platform in A11Y_PLATFORMS, "Unknown layout.platform")
            if system == "apple-hig":
                min_px, src = 44, "Apple HIG Buttons: 44x44 pt"
                preferred = None
            elif system == "material-3":
                min_px, src, preferred = 48, "Android accessibility: 48dp x 48dp", None
            elif system == "fluent-2":
                min_px = 48 if platform == "android" else 44
                src, preferred = "Fluent 2 Layout: iOS & Web 44x44, Android 48x48", None
            elif system == "ibm-carbon":
                min_px, src, preferred = 24, "carbon-mcp accessibility-rules.md (WCAG 2.5.8)", 44
            elif system == "ant-design":
                min_px, src, preferred = 24, "WCAG 2.5.8 최소 24px (Ant 기본 컨트롤 높이 32px)", 32
            else:
                min_px = src = preferred = None
            if min_px is None:
                findings.append({"check": "touch_target", "status": "NOT_CHECKED", "actualPx": px, "detail": "이 체계 문서에는 수치 터치 타깃 규격이 없다(컴포넌트별 상이)."})
            else:
                row = {"check": "touch_target", "status": "PASS" if px >= min_px else "FAIL", "actualPx": px, "minPx": min_px, "source": src,
                       "detail": f"최소 {min_px}px" + (f", 권장 {preferred}px" if preferred else "")}
                if preferred:
                    row["preferredPx"] = preferred
                findings.append(row)
    statuses = {f["status"] for f in findings}
    # A failed known constraint dominates; an uncheckable requested constraint
    # is not evidence of success. Apple size-class INFO is explanatory only.
    overall = ("FAIL" if "FAIL" in statuses else
               "HOLD" if "NOT_CHECKED" in statuses or "PASS" not in statuses else "PASS")
    return {"node": NODE_RESPONSIVE, "system": system, "viewportWidth": width,
            "breakpoint": {k: active.get(k) for k in ("name", "minPx", "maxPx", "minDp", "maxDp", "columns", "marginPx", "gutterPx") if active and active.get(k) is not None} if active else None,
            "grid": grid, "findings": findings, "overall": overall, "extra_llm_calls": 0}


# ------------------------------------------------------------------ suite reference
PIPELINE = [NODE_SOURCE, NODE_RULE, NODE_TOKEN, NODE_COMPONENT, NODE_A11Y, NODE_RESPONSIVE]


def suite(data):
    exact(data, (), ("action",))
    action = data.get("action", "list")
    require(action in ("list", "plan"), "action must be list|plan")
    manifest = _manifest_snapshot()
    nodes = [{"id": nid, "role": ROLES[nid], "description": IDS[nid], "detachable": True, "kind": "leaf-node-reference"} for nid in PIPELINE]
    out = {
        "node": NODE_SUITE, "schema": "design-node-suite/1", "suite_kind": "reference-only", "action": action,
        "detachable": True, "nodes": nodes,
        "graph": {"format": "nol-design-suite-graph/1", "edges": [{"from": a, "to": b} for a, b in zip(PIPELINE, PIPELINE[1:])]},
        "detachPolicy": "suite는 개별 노드 ID를 참조만 나열하며 검색·토큰·검수 로직을 다시 구현하지 않는다. 어떤 leaf 노드를 분리해도 나머지 노드는 독립적으로 동작한다.",
        "dataBundle": {"schema": manifest["schema"], "manifest_sha256": MANIFEST_SHA256, "retrieved": manifest["retrieved"],
                       "systems": {k: {"name": v["name"], "version": v["version"], "license": v["license"], "status": v["status"]} for k, v in manifest["systems"].items()}},
        "extra_llm_calls": 0,
    }
    if action == "plan":
        out["steps"] = [
            {"step": 1, "node": NODE_SOURCE, "exampleInput": {"query": {"keyword": "color", "system": "material-3"}, "limit": 3}},
            {"step": 2, "node": NODE_RULE, "exampleInput": {"purpose": "b2b-admin-console-react"}},
            {"step": 3, "node": NODE_TOKEN, "exampleInput": {"system": "ant-design", "kind": "color", "limit": 10}},
            {"step": 4, "node": NODE_COMPONENT, "exampleInput": {"need": "확인 버튼", "system": "ant-design", "limit": 3}},
            {"step": 5, "node": NODE_A11Y, "exampleInput": {"checks": [{"foreground": "#1677FF", "background": "#FFFFFF"}]}},
            {"step": 6, "node": NODE_RESPONSIVE, "exampleInput": {"system": "ant-design", "viewportWidth": 1440, "layout": {"columns": 24, "gutterPx": 16}}},
        ]
    out["result_sha256"] = digest({k: v for k, v in out.items() if k != "result_sha256"})
    return out


HANDLERS = {
    NODE_SOURCE: source_search,
    NODE_RULE: rule_lookup,
    NODE_TOKEN: token_lookup,
    NODE_COMPONENT: component_select,
    NODE_A11Y: a11y_audit,
    NODE_RESPONSIVE: responsive_audit,
    NODE_SUITE: suite,
}


def describe(node_id):
    require(node_id in IDS, "Unknown design node")
    return {"id": node_id, "name": ROLES[node_id].replace("_", " "), "description": IDS[node_id], "version": "1.0.0",
            "universe": "NOL offline automation", "role": ROLES[node_id],
            "ports": {"input": "object", "output": "object"},
            "contracts": {"input": "bounded object per node (see docs/design-systems-nodes.md)", "output": "deterministic object"},
            "capabilities": dict.fromkeys(("file", "network", "env", "time", "random", "state"), False),
            "bundled_data": "read-only design_systems_data/ (SHA-256 pinned; no caller paths, no network)",
            "backend": "python-stdlib", "extra_llm_calls": 0}


def run(node_id, data):
    require(node_id in HANDLERS, "Unknown design node")
    require(type(data) is dict, "Input must be an object")
    return copy.deepcopy(HANDLERS[node_id](data))
