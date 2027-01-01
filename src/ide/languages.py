import ast, io, re, tokenize
from html.parser import HTMLParser
from pathlib import PurePosixPath

MAX_BYTES = 1_048_576
EXT = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
       ".ts": "typescript", ".tsx": "typescript", ".rs": "rust", ".css": "css",
       ".html": "html", ".htm": "html", ".nol":"nol"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
DECL = {
    "javascript": [(r"\b(?:function\*?|class)\s+([A-Za-z_$][\w$]*)", "decl"), (r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=", "var")],
    "typescript": [(r"\b(?:function\*?|class|interface|type|enum)\s+([A-Za-z_$][\w$]*)", "decl"), (r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*[:=]", "var")],
    "rust": [(r"\b(?:fn|struct|enum|trait|mod|type|const|static)\s+([A-Za-z_]\w*)", "decl")],
    "css": [(r"^\s*([.#]?[A-Za-z_][\w-]*)\s*\{", "selector"), (r"^\s*@([a-z-]+)\b", "at-rule")],
}

def _diag(path, line, col, sev, msg):
    return {"path": path, "line": max(1, line), "column": max(1, col), "severity": sev, "message": msg}

def _lc(text, idx):
    line = text.count("\n", 0, idx) + 1
    return line, idx - text.rfind("\n", 0, idx)

def _m(buf, start, end):
    for j in range(start, end):
        if buf[j] != "\n": buf[j] = " "

def _mask(text, lang):
    lg = lang.lower()
    is_js = lg in ("js", "ts", "javascript", "typescript", "jsx", "tsx")
    is_rs = lg in ("rs", "rust")
    is_css = lg == "css"
    if not (is_js or is_rs or is_css): return text, None, None
    n, i, buf = len(text), 0, list(text)
    prev_tok, kw_expr = "", {"return", "throw", "case", "delete", "void", "typeof", "in", "of", "instanceof", "new", "yield", "await", "else", "do"}
    div_prev = {"id", "num", "]", "str", "++", "--"}
    while i < n:
        c, nx = text[i], text[i + 1] if i + 1 < n else ""
        if c.isspace(): i += 1; continue
        if (is_js or is_rs) and c == "/" and nx == "/":
            j = text.find("\n", i + 2)
            end = n if j < 0 else j
            _m(buf, i, end); i = end; continue
        if c == "/" and nx == "*":
            depth, j = 1, i + 2
            while j < n and depth:
                if is_rs and text[j:j + 2] == "/*": depth += 1; j += 2
                elif text[j:j + 2] == "*/": depth -= 1; j += 2
                else: j += 1
            if depth: return None, _lc(text, i), "HOLD: unterminated block comment"
            _m(buf, i, j); i = j; continue
        if is_rs and (c == "r" or (c == "b" and nx == "r")):
            j = i + (2 if c == "b" else 1)
            k = j
            while k < n and text[k] == "#": k += 1
            if k < n and text[k] == '"':
                close = '"' + "#" * (k - j)
                end = text.find(close, k + 1)
                if end < 0: return None, _lc(text, i), "HOLD: unterminated raw string"
                end += len(close); _m(buf, i, end); i = end; prev_tok = "str"; continue
        if c in ('"', "'"):
            if is_rs and c == "'":
                j = i + 1
                if j < n and text[j] == "\\": j += 2
                elif j < n: j += 1
                if j < n and text[j] == "'":
                    _m(buf, i, j + 1); i = j + 1; prev_tok = "str"; continue
                if i + 1 < n and (text[i + 1].isalpha() or text[i + 1] == "_"):
                    i += 1
                    while i < n and (text[i].isalnum() or text[i] == "_"): i += 1
                    prev_tok = "id"; continue
                return None, _lc(text, i), "HOLD: malformed char or lifetime"
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\": j += 2
                elif text[j] == "\n" and not is_rs: return None, _lc(text, i), "HOLD: unterminated string"
                else: j += 1
            if j >= n: return None, _lc(text, i), "HOLD: unterminated string"
            _m(buf, i, j + 1); i = j + 1; prev_tok = "str"; continue
        if is_js and c == "`":
            j = i + 1
            while j < n and text[j] != "`":
                if text[j] == "\\": j += 2
                elif text[j:j + 2] == "${": return None, _lc(text, j), "HOLD: ambiguous nested template literal"
                else: j += 1
            if j >= n: return None, _lc(text, i), "HOLD: unterminated template literal"
            _m(buf, i, j + 1); i = j + 1; prev_tok = "str"; continue
        if is_js and c == "/" and nx not in ("/", "*"):
            if prev_tok in div_prev: i += 1; prev_tok = "/"; continue
            if prev_tok in ("", "kw_expr", "(", "[", "{", ",", ";", ":", "?", "=", "!", "&", "|", "^", "~", "+", "-", "*", "%", "<", ">", "/"):
                j, in_cls = i + 1, False
                while j < n:
                    ch = text[j]
                    if ch == "\\": j += 2; continue
                    if ch == "\n": return None, _lc(text, i), "HOLD: unterminated regex literal"
                    if ch == "[": in_cls = True
                    elif ch == "]": in_cls = False
                    elif ch == "/" and not in_cls: break
                    j += 1
                if j >= n: return None, _lc(text, i), "HOLD: unterminated regex literal"
                j += 1
                while j < n and text[j].isalpha(): j += 1
                _m(buf, i, j); i = j; prev_tok = "str"; continue
            return None, _lc(text, i), "HOLD: ambiguous slash"
        if c.isalpha() or c in ("_", "$"):
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in ("_", "$")): j += 1
            w = text[i:j]; prev_tok = "kw_expr" if (is_js and w in kw_expr and prev_tok != ".") else "id"; i = j; continue
        if c.isdigit():
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in (".", "_")): j += 1
            prev_tok = "num"; i = j; continue
        if is_js and text[i:i + 2] in ("++", "--"): prev_tok = text[i:i + 2]; i += 2; continue
        prev_tok = c; i += 1
    return "".join(buf), None, None



class _HTML(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True); self.path, self.stack, self.diags, self.syms = path, [], [], []
    def handle_starttag(self, tag, attrs):
        l, c = self.getpos()
        if len(self.syms) < MAX_ITEMS: self.syms.append({"name": tag, "kind": "element", "line": l, "column": c + 1})
        if tag.lower() not in VOID:
            if len(self.stack) >= MAX_ITEMS: raise ValueError("HTML depth exceeds bound")
            self.stack.append((tag.lower(), l, c + 1))
    def handle_startendtag(self, tag, attrs):
        l, c = self.getpos()
        if len(self.syms) < MAX_ITEMS: self.syms.append({"name": tag, "kind": "element", "line": l, "column": c + 1})
    def handle_endtag(self, tag):
        t = tag.lower(); l, c = self.getpos()
        if t in VOID: return
        if not self.stack or self.stack[-1][0] != t:
            if len(self.diags) < MAX_ITEMS: self.diags.append(_diag(self.path, l, c + 1, "error", f"mismatched </{tag}>"))
        else: self.stack.pop()

def _nol_analyze(text):
    import sys
    from pathlib import Path
    root=str(Path(__file__).resolve().parents[2])
    if root not in sys.path:sys.path.insert(0,root)
    import nol
    return nol.ref_analyze(text)

def analyze(path, text):
    ext = PurePosixPath(str(path).replace("\\", "/")).suffix.lower()
    lang = EXT.get(ext, "unknown")
    base = {"language": lang, "engine": "none", "status": "HOLD", "capabilities": [],
            "limitations": ["no LSP", "static single-file only", "HTML tag-stack is strict, optional-end-tag and embedded languages not fully parsed", "no type/borrow/cross-file resolution"],
            "diagnostics": [], "symbols": []}
    if not isinstance(text, str) or len(text)>MAX_BYTES or len(text.encode("utf-8", "replace")) > MAX_BYTES:
        base["diagnostics"].append(_diag(path, 1, 1, "error", "input exceeds 1MB limit")); return base
    if lang=="nol":
        base.update(engine="nol:locked-reference",capabilities=["syntax","symbols","typed-ports","pinned-reference","canonical-format"],limitations=["@R locked reference graph only","no LLM or node execution during diagnostics","attached child graph compile requires explicit CLI attachment"])
        try:r=_nol_analyze(text)
        except Exception:
            base["diagnostics"].append(_diag(path,1,1,"info","Locked NOL reference compiler unavailable"));return base
        if r["status"]!="COMPILED":
            e=r["error"];base["status"]="ERROR";base["diagnostics"].append(_diag(path,e["line"],e["column"],"error",e["code"]+": "+e["message"]));return base
        for i,line in enumerate(text.splitlines(),1):
            m=re.match(r"^(node|in|emit) ([A-Za-z][A-Za-z0-9_]*)",line)
            if m:base["symbols"].append({"name":m[2],"kind":m[1],"line":i,"column":m.start(2)+1})
        base.update(status="OK",graph_sha256=r["graph_sha256"]);return base
    if lang == "unknown":
        base["diagnostics"].append(_diag(path, 1, 1, "info", f"unsupported extension: {ext or 'none'}")); return base
    if lang == "python":
        base.update(engine="stdlib:ast", capabilities=["syntax", "symbols", "local-definition", "safe-whitespace-format"])
        try: tree = ast.parse(text, filename=path)
        except (ValueError, RecursionError, UnicodeError) as e:
            base["diagnostics"].append(_diag(path, 1, 1, "error", "parser refused input")); return base
        except SyntaxError as e:
            base["status"] = "ERROR"; base["diagnostics"].append(_diag(path, e.lineno or 1, e.offset or 1, "error", e.msg)); return base
        for n in ast.walk(tree):
            if len(base["symbols"]) >= MAX_ITEMS: break
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                base["symbols"].append({"name": n.name, "kind": type(n).__name__, "line": n.lineno, "column": n.col_offset + 1})
        base["status"] = "OK"; return base
    if lang == "html":
        base.update(engine="stdlib:html.parser", capabilities=["tag-stack", "symbols"])
        p = _HTML(path)
        try: p.feed(text); p.close()
        except (ValueError, AssertionError, RecursionError):
            base["diagnostics"].append(_diag(path, 1, 1, "error", "HTML parser refused input")); return base
        p.diags.extend(_diag(path, l, c, "error", f"unclosed <{t}>") for t, l, c in p.stack[:MAX_ITEMS])
        base.update(diagnostics=p.diags[:MAX_ITEMS], symbols=p.syms[:MAX_ITEMS], status="ERROR" if p.diags else "OK"); return base
    base.update(engine="mask+delimiters+regex", capabilities=["delimiters", "regex-declarations"])
    masked, pos, err = _mask(text, lang)
    if err:
        base["status"] = "HOLD"; base["diagnostics"].append(_diag(path, pos[0], pos[1], "error", err)); return base
    diags = _delims(masked, path)
    syms = _symbols(masked, lang)
    base.update(diagnostics=diags, symbols=syms, status="ERROR" if diags else "OK"); return base



import ast, io, re, tokenize

_PROT = {tokenize.STRING, tokenize.COMMENT}
if hasattr(tokenize, "FSTRING_MIDDLE"):
    _PROT.add(tokenize.FSTRING_MIDDLE)

def _hold(text, reason, engine="none"):
    return {"status": "HOLD", "text": text, "changed": False, "engine": engine, "reason": reason}

def _scan(text):
    spans, vals = [], []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in _PROT:
            spans.append((tok.start[0], tok.end[0], tok.end[1]))
            vals.append((tok.type, tok.string))
    return spans, vals

def format_text(path, text):
    if not isinstance(text, str):
        return _hold(text, "non_string")
    try:
        if len(text.encode("utf-8")) > MAX_BYTES:
            return _hold(text, "oversize")
    except UnicodeError:
        return _hold(text, "unicode_error")
    ext = PurePosixPath(str(path)).suffix.lower()
    if ext==".nol":
        try:r=_nol_analyze(text)
        except Exception:return _hold(text,"locked_reference_compiler_unavailable","nol:locked-reference")
        if r["status"]!="COMPILED":return _hold(text,r["error"]["code"],"nol:locked-reference")
        return {"status":"OK","text":r["formatted_source"],"changed":text!=r["formatted_source"],"engine":"nol:locked-reference","reason":"canonical graph-equivalent format","graph_sha256":r["graph_sha256"]}
    if ext not in EXT or (isinstance(EXT, dict) and EXT[ext] != "python"):
        return _hold(text, "unsupported_language")
    try:
        orig_tree = ast.parse(text)
        if sum(1 for _ in ast.walk(orig_tree)) > 100000: return _hold(text, "AST node cap", "py_tokenize")
        orig_ast = ast.dump(orig_tree)
        spans, orig_vals = _scan(text)
    except (SyntaxError, tokenize.TokenError, IndentationError, ValueError, UnicodeError, RecursionError):
        return _hold(text, "syntax_or_token_error", "py_tokenize")
    parts = re.split(r"(\r\n|\r|\n)", text)
    locked, end_col = set(), {}
    for sline, eline, ecol in spans:
        locked.update(range(sline, eline))
        if eline not in end_col or ecol > end_col[eline]:
            end_col[eline] = ecol
    out = []
    for idx in range(0, len(parts), 2):
        line, ln = parts[idx], idx // 2 + 1
        trimmed = line.rstrip(" \t")
        out.append(trimmed if ln not in locked and len(trimmed) >= end_col.get(ln, 0) else line)
        if idx + 1 < len(parts):
            out.append(parts[idx + 1])
    new_text = "".join(out)
    if new_text == text:
        return {"status": "OK", "text": text, "changed": False, "engine": "py_tokenize", "reason": "unchanged"}
    try:
        if ast.dump(ast.parse(new_text)) != orig_ast or _scan(new_text)[1] != orig_vals:
            return _hold(text, "verification_failed", "py_tokenize")
    except (SyntaxError, tokenize.TokenError, IndentationError, ValueError, UnicodeError, RecursionError):
        return _hold(text, "verification_error", "py_tokenize")
    return {"status": "OK", "text": new_text, "changed": True, "engine": "py_tokenize", "reason": "trimmed_trailing_ws"}

import bisect
import io
import re
import tokenize

MAX_ITEMS = 2000
_ID = re.compile(r"[A-Za-z_$][A-Za-z0-9_$-]*")
_PAIRS = {")": "(", "]": "[", "}": "{"}
_OPENS = set(_PAIRS.values())


def _starts(text):
    out = [0]
    i = text.find("\n")
    while i != -1:
        out.append(i + 1)
        i = text.find("\n", i + 1)
    return out


def _lc_fast(starts, offset):
    row = bisect.bisect_right(starts, offset) - 1
    return row + 1, offset - starts[row] + 1


def _delims(masked, path, starts=None):
    if starts is None:
        starts = _starts(masked)
    stack, diags = [], []
    for i, ch in enumerate(masked):
        if ch in _OPENS:
            stack.append((ch, i))
        elif ch in _PAIRS:
            if not stack or stack[-1][0] != _PAIRS[ch]:
                if len(diags) < MAX_ITEMS:
                    ln, col = _lc_fast(starts, i)
                    diags.append(_diag(path, ln, col, "error", f"Unmatched {ch!r}"))
            else:
                stack.pop()
    for ch, i in stack:
        if len(diags) >= MAX_ITEMS:
            break
        ln, col = _lc_fast(starts, i)
        diags.append(_diag(path, ln, col, "error", f"Unclosed {ch!r}"))
    return diags


def _symbols(masked, lang, starts=None):
    if starts is None:
        starts = _starts(masked)
    syms = []
    for pat, kind in DECL.get(lang, ()):
        for m in re.finditer(pat, masked, re.M):
            if len(syms) >= MAX_ITEMS:
                return syms
            name = m.group(1)
            ln, col = _lc_fast(starts, m.start(1))
            syms.append({"name": name, "kind": kind, "line": ln, "column": col})
    return syms


def _ident_at(text, lang, line, column):
    if type(line) is not int or type(column) is not int or line < 1 or column < 1:
        return None, "invalid coords"
    if lang == "python":
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                if tok.type == tokenize.NAME and tok.start[0] == line:
                    c0, c1 = tok.start[1] + 1, tok.end[1] + 1
                    if c0 <= column < c1:
                        return tok.string, None
                elif tok.type in (tokenize.STRING, tokenize.COMMENT):
                    continue
        except (tokenize.TokenError, SyntaxError, ValueError):
            return None, "HOLD"
        return None, "no identifier at cursor"
    masked, _, err = _mask(text, lang)
    if err is not None:
        return None, "HOLD"
    starts = _starts(masked)
    if line > len(starts):
        return None, "invalid coords"
    row_start = starts[line - 1]
    row_end = starts[line] if line < len(starts) else len(masked)
    off = row_start + column - 1
    if off >= row_end or not (masked[off].isalnum() or masked[off] in "_$-"):
        return None, "no identifier at cursor"
    for m in _ID.finditer(masked, row_start, row_end):
        if m.start() <= off < m.end():
            return m.group(0), None
    return None, "no identifier at cursor"


def definition(path, text, line, column):
    if not isinstance(path, str): return {"status": "HOLD", "definitions": [], "reason": "invalid path"}
    lang = EXT.get(PurePosixPath(path.replace(chr(92), "/")).suffix.lower(), "unknown")
    if lang == "html" or lang not in ("python", "javascript", "typescript", "rust", "css"):
        return {"status": "HOLD", "definitions": [], "reason": "unsupported"}
    try:
        if not isinstance(text, str) or len(text)>MAX_BYTES or len(text.encode("utf-8"))>MAX_BYTES:
            return {"status": "HOLD", "definitions": [], "reason": "invalid/oversize buffer"}
    except UnicodeError:
        return {"status": "HOLD", "definitions": [], "reason": "invalid Unicode"}
    name, err = _ident_at(text, lang, line, column)
    if err:
        status = "HOLD" if err == "HOLD" else "ERROR"
        return {"status": status, "definitions": [], "reason": err}
    res = analyze(path, text)
    if res.get("status") != "OK":
        return {"status": "HOLD", "definitions": [], "reason": res.get("status", "HOLD")}
    hits = [s for s in res.get("symbols", []) if s["name"] == name]
    if len(hits) != 1:
        reason = "not found" if not hits else "ambiguous"
        return {"status": "ERROR", "definitions": [], "reason": reason}
    h = hits[0]
    return {"status": "OK", "definitions": [{"path": path, "line": h["line"], "column": h["column"], "kind": h["kind"], "name": h["name"]}]}
