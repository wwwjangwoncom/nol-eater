from __future__ import annotations

import os
import pathlib
import re
import tempfile
import urllib.parse

MAX_FILES = 1500
MAX_BYTES = 16 * 1024 * 1024
MAX_DEPTH = 16
MAX_EDITS = 200
SKIP_DIRS = {"node_modules", ".venv", ".git", "__pycache__"}
ALLOWED_EXT = {".py", ".pyi"}


class HoldError(RuntimeError):
    pass


def _norm_rel(path: str) -> str:
    if type(path) is not str or not path or path.startswith("/") or "\\" in path or ":" in path:
        raise HoldError("invalid relative path")
    parts=path.split("/")
    if any(not x or x.startswith(".") or x in SKIP_DIRS for x in parts):raise HoldError("invalid relative path")
    return path


def _utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _line_spans(text):
    out=[];start=0
    for m in re.finditer(r"\r\n|\r|\n",text):
        out.append((start,m.start()));start=m.end()
    out.append((start,len(text)));return out

def ui_to_lsp(text,line,col):
    spans=_line_spans(text)
    if type(line) is not int or type(col) is not int or not 1<=line<=len(spans):raise HoldError("invalid cursor")
    start,end=spans[line-1]
    if not 1<=col<=end-start+1:raise HoldError("invalid cursor")
    return {"line":line-1,"character":_utf16_len(text[start:start+col-1])}

def _pos_to_offset(text,pos):
    if type(pos) is not dict or type(pos.get("line")) is not int or type(pos.get("character")) is not int:
        raise HoldError("invalid edit position")
    spans=_line_spans(text);li=pos["line"];ch=pos["character"]
    if not 0<=li<len(spans) or ch<0:raise HoldError("invalid edit range")
    start,end=spans[li];acc=0
    for i,c in enumerate(text[start:end]):
        if acc==ch:return start+i
        acc+=_utf16_len(c)
        if acc>ch:raise HoldError("mid-surrogate position")
    if acc!=ch:raise HoldError("invalid edit character")
    return end

def lsp_to_ui(text,line,char):
    off=_pos_to_offset(text,{"line":line,"character":char})
    return line+1,off-_line_spans(text)[line][0]+1

class Mirror:
    def __init__(self, workspace: object, state_dir: str | os.PathLike[str], extensions=None) -> None:
        self._ws = workspace
        self.extensions=ALLOWED_EXT if extensions is None else frozenset(extensions)
        base = pathlib.Path(state_dir).resolve()
        if base.is_relative_to(pathlib.Path(workspace.root).resolve()):raise HoldError("private LSP state cannot be within workspace")
        base.mkdir(parents=True, exist_ok=True)
        self._root = pathlib.Path(tempfile.mkdtemp(prefix="lsp_mirror_", dir=base)).resolve()
        self._docs: dict[str, dict[str, str]] = {}
        self._buffers: dict[str, str] = {}

    @property
    def root(self) -> pathlib.Path:
        return self._root

    @property
    def documents(self) -> dict[str, dict[str, str]]:
        return {k: dict(v) for k, v in self._docs.items()}

    def snapshot(self) -> dict[str, dict[str, str]]:
        total, count, scanned = 0, 0, 0
        stack: list[tuple[str, int]] = [("", 0)]
        if self._docs:raise HoldError("create a new mirror to refresh")
        while stack:
            rel, depth = stack.pop()
            if depth > MAX_DEPTH:
                raise HoldError("HOLD: max directory depth exceeded")
            entries=self._ws.tree(rel)["entries"]
            scanned+=len(entries)
            if scanned>20000:raise HoldError("snapshot scan limit")
            for ent in entries:
                if not isinstance(ent, dict):
                    continue
                name = str(ent.get("name", ""))
                if not name or name.startswith(".") or name in SKIP_DIRS:continue
                expected=f"{rel}/{name}" if rel else name
                if ent.get("path")!=expected:raise HoldError("unexpected snapshot path")
                epath=_norm_rel(expected)
                kind = str(ent.get("type", "")).lower()
                if kind in {"dir", "directory"}:
                    stack.append((epath, depth + 1))
                elif kind == "file" and pathlib.PurePosixPath(epath).suffix.lower() in self.extensions:
                    count += 1
                    if count > MAX_FILES:
                        raise HoldError("HOLD: max file count exceeded")
                    rec = self._ws.read(epath)  # type: ignore[attr-defined]
                    text, sha = str(rec["text"]), str(rec["sha256"])
                    size = len(text.encode("utf-8"))
                    total += size
                    if total > MAX_BYTES:
                        raise HoldError("HOLD: max byte budget exceeded")
                    dest = (self._root / epath).resolve()
                    if not dest.is_relative_to(self._root):
                        raise HoldError("HOLD: path escaped mirror")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(text, encoding="utf-8", newline="")
                    self._docs[epath] = {"text": text, "sha256": sha}
        return self.documents

    def uri(self, path: str) -> str:
        rel = _norm_rel(path)
        if rel not in self._docs:
            raise KeyError(f"HOLD: unmirrored path {rel!r}")
        return (self._root / rel).resolve().as_uri()

    def _from_uri(self, raw_uri: str) -> str:
        u = urllib.parse.urlsplit(raw_uri)
        if u.scheme != "file" or u.netloc or u.query or u.fragment or not u.path.startswith("/"):
            raise ValueError("HOLD: external URI rejected")
        p = urllib.parse.unquote(u.path)
        if os.name == "nt" and len(p) >= 3 and p[0] == "/" and p[2] == ":":
            p = p[1:]
        resolved = pathlib.Path(p).resolve()
        if not resolved.is_relative_to(self._root):
            raise ValueError("HOLD: URI outside mirror")
        rel = resolved.relative_to(self._root).as_posix()
        if rel not in self._docs:
            raise KeyError(f"HOLD: unmirrored URI {raw_uri!r}")
        return rel

    def map_location(self, loc: dict[str, object]) -> dict[str, object]:
        rel = self._from_uri(str(loc["uri"]))
        text = self._buffers.get(rel, self._docs[rel]["text"])
        rng = loc["range"]
        s = lsp_to_ui(text, rng["start"]["line"], rng["start"]["character"])  # type: ignore[index]
        e = lsp_to_ui(text, rng["end"]["line"], rng["end"]["character"])  # type: ignore[index]
        return {"path": rel, "start": {"line": s[0], "column": s[1]}, "end": {"line": e[0], "column": e[1]}}

    def update(self, path: str, text: str) -> None:
        rel = _norm_rel(path)
        if rel not in self._docs:
            raise KeyError(f"HOLD: unmirrored path {rel!r}")
        dest = (self._root / rel).resolve()
        if not dest.is_relative_to(self._root):raise HoldError("mirror update path escaped")
        if type(text) is not str or len(text.encode("utf-8"))>1024*1024:raise HoldError("buffer exceeds limit")
        if sum(len(v.encode("utf-8")) for k,v in self._buffers.items() if k!=rel)+len(text.encode("utf-8"))>MAX_BYTES:raise HoldError("buffer budget exceeded")
        dest.write_text(text, encoding="utf-8", newline="")
        self._buffers[rel] = text

    def text(self,path):
        path=_norm_rel(path)
        return self._buffers.get(path,self._docs[path]["text"])

    def preview_edit(self,edit,versions=None):
        if type(edit) is not dict or set(edit)-{"changes","documentChanges"} or len(edit)!=1:
            raise HoldError("unsupported or ambiguous workspace edit")
        by_rel={}
        def add(uri,items,version=None):
            if type(uri) is not str or type(items) is not list:raise HoldError("invalid workspace edit")
            rel=self._from_uri(uri)
            if rel in by_rel:raise HoldError("duplicate canonical edit path")
            if version is not None and (type(version) is not int or (versions or {}).get(self.uri(rel))!=version):
                raise HoldError("stale document version")
            by_rel[rel]=items
        if "changes" in edit:
            if type(edit["changes"]) is not dict:raise HoldError("invalid changes")
            for uri,items in edit["changes"].items():add(uri,items)
        else:
            if type(edit["documentChanges"]) is not list:raise HoldError("invalid document changes")
            for dc in edit["documentChanges"]:
                if type(dc) is not dict or set(dc)!={"textDocument","edits"} or type(dc["textDocument"]) is not dict:
                    raise HoldError("resource operation rejected")
                td=dc["textDocument"]
                add(td.get("uri"),dc["edits"],td.get("version"))
        if sum(len(v) for v in by_rel.values())>MAX_EDITS:raise HoldError("edit count exceeded")
        # Rename depends on all source snapshots, so reject any externally changed mirrored file.
        for rel,rec in self._docs.items():
            if self._ws.read(rel)["sha256"]!=rec["sha256"]:raise HoldError("stale source snapshot")
        out=[]
        for rel,items in sorted(by_rel.items()):
            text=self.text(rel);spans=[]
            for it in items:
                if type(it) is not dict or set(it)!={"range","newText"} or type(it["newText"]) is not str or len(it["newText"].encode("utf-8"))>1024*1024:
                    raise HoldError("invalid or oversized text edit")
                rng=it["range"]
                if type(rng) is not dict or set(rng)!={"start","end"}:raise HoldError("invalid range")
                a=_pos_to_offset(text,rng["start"]);b=_pos_to_offset(text,rng["end"])
                if a>b:raise HoldError("reversed edit")
                spans.append((a,b,it["newText"]))
            spans.sort()
            for i in range(1,len(spans)):
                if spans[i][0]<spans[i-1][1] or spans[i][0]==spans[i-1][0]:raise HoldError("overlapping edits")
            for a,b,new in reversed(spans):text=text[:a]+new+text[b:]
            if len(text.encode("utf-8"))>1024*1024:raise HoldError("result size exceeded")
            out.append({"path":rel,"expected_sha256":self._docs[rel]["sha256"],"text":text})
        return out
