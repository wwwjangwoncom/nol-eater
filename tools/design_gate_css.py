import re

SAFE = {"auto", "transparent", "currentcolor", "inherit", "none", "solid", "unset", "initial", "normal"}
SCOPED = re.compile(r"(color|background(-[\w-]+)?|border(-[\w-]+)?|fill|stroke|"
                    r"padding(-[\w-]+)?|margin(-[\w-]+)?|gap|row-gap|column-gap|[\w-]*radius|"
                    r"font(-size|-family|-weight|-style)?|line-height|letter-spacing|word-spacing|"
                    r"((min|max)-)?(width|height|inline-size|block-size))", re.I)
TYPOGRAPHY = {"font","font-size","font-family","font-weight","font-style","line-height","letter-spacing","word-spacing"}
SIZE = re.compile(r"((min|max)-)?(width|height|inline-size|block-size)")
ZERO = re.compile(r"0+(\.0+)?(px|rem|em|%)?")
JS = re.compile(r"<\s*/?\s*script|javascript\s*:|expression\s*\(|@-moz-binding|behavior\s*:", re.I)


def _token_kind(ref, values):
    # Only one-level semantic aliases are accepted by the plan gate.
    if ref.startswith("--nol-shell-"):
        alias=re.fullmatch(r"var\((--nol-[a-z0-9-]+)\)",str(values.get(ref,"")))
        if alias: ref=alias.group(1)
    return ref.split("-")[3] if ref.startswith("--nol-") else None

def scan_css(text, token_values):
    """Return a sorted list of unique error codes. An empty list means the CSS passed."""
    errs = set()
    approved = {k for k in token_values if k.startswith("--nol-")}
    if not isinstance(text, str):
        return ["E_TYPE"]
    # Strip comments. An unterminated comment is an error.
    t = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    if "/*" in t or "*/" in t:
        errs.add("E_COMMENT")
        t = t.replace("/*", " ").replace("*/", " ")
    if chr(92) in t:
        errs.add("E_CSS_ESCAPE")
    if JS.search(t):
        errs.add("E_JS")
    if re.search(r"@import\b", t, re.I):
        errs.add("E_IMPORT")
    # Recursively permit only static @media rules; reject other at-rules and malformed nesting.
    blocks=[]
    def walk(src,level=0):
        if level>8: errs.add("E_BRACES"); return
        pos=0
        while pos<len(src):
            start=src.find("{",pos)
            if start<0:
                if src[pos:].strip():errs.add("E_MALFORMED")
                return
            selector=src[pos:start].strip(); depth=1; end=start+1
            while end<len(src) and depth:
                depth+=(src[end]=="{")-(src[end]=="}");end+=1
            if depth or not selector:errs.add("E_BRACES");return
            body=src[start+1:end-1]
            if selector.startswith("@media "):
                walk(body,level+1)
            elif selector.startswith("@") or "{" in body or "}" in body:
                errs.add("E_UNSUPPORTED_RULE")
            else:blocks.append((selector,body))
            pos=end
    walk(t)
    defs = {}
    for sel, body in blocks:
        if not sel.strip():
            errs.add("E_MALFORMED")
        seen_props=set()
        for decl in body.split(";"):
            if not decl.strip():
                continue
            m = re.fullmatch(r"\s*([-\w]+)\s*:\s*(.+?)\s*", decl, re.S)
            if not m:
                errs.add("E_SYNTAX")
                continue
            prop, val = m.group(1).lower(), m.group(2)
            if prop in seen_props:errs.add("E_DUP_DECL")
            if prop in {"background","background-color"} and ({"background","background-color"}-{prop}) & seen_props:errs.add("E_BACKGROUND_ORDER")
            seen_props.add(prop)
            if prop.startswith("--"):
                # Custom property: must be an approved --nol-* var with its exact value.
                if not prop.startswith("--nol-"):
                    errs.add("E_FOREIGN_PROP")
                elif prop not in approved:
                    errs.add("E_UNKNOWN_PROP")
                else:
                    defs[prop] = defs.get(prop, 0) + 1
                    if val != str(token_values[prop]).strip():
                        errs.add("E_DEF_VALUE")
                continue
            if prop in {"opacity","filter","backdrop-filter","mix-blend-mode","background-blend-mode","background-image","text-shadow","animation","animation-name","mask","mask-image","box-shadow","outline","outline-color","text-decoration","text-decoration-color","caret-color","accent-color"} and val.lower() not in {"none","normal","1","1.0"} and not (prop=="outline-color" and re.fullmatch(r"var\(--nol-color-[a-z0-9-]+\)",val) and val[4:-1] in approved):
                errs.add("E_UNMEASURED_VISUAL_EFFECT")
            # Every var() reference: approved name, no fallback.
            for ref in re.findall(r"var\(([^)]*)\)", val, re.I):
                if "," in ref:
                    errs.add("E_VAR_FALLBACK")
                elif ref.strip() not in approved:
                    errs.add("E_UNKNOWN_VAR")
            if prop.endswith("-width") and prop.startswith("border-"):
                continue  # border geometry is not palette, radius or spacing
            if SCOPED.fullmatch(prop):
                for tok in re.findall(r"var\([^)]*\)|\S+", val):
                    if tok.lower().startswith("var("):
                        ref=tok[4:-1].strip()
                        kind=_token_kind(ref,token_values)
                        if prop in TYPOGRAPHY and kind!="typography":
                            errs.add("E_TOKEN_ROLE")
                        if SIZE.fullmatch(prop) and kind not in {"size","spacing"}:
                            errs.add("E_TOKEN_ROLE")
                        if prop in {"font-size","line-height","letter-spacing","word-spacing"} and kind=="typography":
                            actual=token_values.get(ref)
                            if ref.startswith("--nol-shell-"):
                                a=re.fullmatch(r"var\((--nol-[a-z0-9-]+)\)",str(actual))
                                actual=token_values.get(a.group(1)) if a else None
                            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:px|rem|em|pt|%)?",str(actual)):
                                errs.add("E_TYPOGRAPHY_VALUE")
                            elif prop=="font-size" and not re.search(r"(px|rem|em|pt|%)$",str(actual)):
                                errs.add("E_TYPOGRAPHY_VALUE")
                        continue  # already checked above
                    if prop in {"border","border-top","border-right","border-bottom","border-left"} and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?px",tok):
                        continue
                    if not (ZERO.fullmatch(tok) or tok.lower() in SAFE):
                        errs.add("E_VALUE")
    for name in approved:
        n = defs.get(name, 0)
        if n == 0:
            errs.add("E_MISSING_DEF")
        elif n > 1:
            errs.add("E_DUP_DEF")
    return sorted(errs)



def derive_contrast_pairs(text, values):
    """Conservative text-pair coverage. Unknown cascade compares unpaired colors with all
    known candidate surfaces; unsupported/computed colors cannot certify static contrast."""
    t=re.sub(r"/\*.*?\*/"," ",text,flags=re.S)
    pairs=set(); fgs=set(); bgs=set(); pending_fg=set(); pending_bg=set()
    def resolve(value):
        m=re.fullmatch(r"var\((--nol-[a-z0-9-]+)\)",value.strip())
        if not m:return None
        color=values.get(m.group(1))
        if type(color)is str and re.fullmatch(r"#[a-fA-F0-9]{3}(?:[a-fA-F0-9]{3})?",color):return color.lower()
        return None
    for body in re.findall(r"\{([^{}]*)\}",t):
        decl={}
        for row in body.split(";"):
            if ":" not in row:continue
            k,v=row.split(":",1);decl[k.strip().lower()]=v.strip()
        fg_decl=decl.get("color");bg_decl=decl.get("background-color",decl.get("background"))
        fg=resolve(fg_decl) if fg_decl is not None else None
        bg=resolve(bg_decl) if bg_decl is not None else None
        if fg_decl is not None and fg is None and fg_decl not in {"inherit","currentColor","currentcolor","unset"}:raise ValueError("unmeasured foreground")
        if bg_decl is not None and bg is None and bg_decl not in {"transparent","inherit","none","unset"}:raise ValueError("unmeasured background")
        if fg:fgs.add(fg)
        if bg:bgs.add(bg)
        if fg and bg:pairs.add((fg,bg))
        elif fg:pending_fg.add(fg)
        elif bg:pending_bg.add(bg)
    if not fgs or not bgs:return []
    pairs.update((f,b) for f in pending_fg for b in bgs)
    pairs.update((f,b) for b in pending_bg for f in fgs)
    return [{"id":"source-pair-"+str(i+1),"foreground":f,"background":b,"textSize":"normal"} for i,(f,b) in enumerate(sorted(pairs))]
