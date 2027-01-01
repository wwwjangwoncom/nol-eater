from __future__ import annotations

import base64
import io
import re
import tempfile
import threading
import time
import hashlib
import os
import sys
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any

if __package__:
    from .lsp_transport import LSPTransport, LSPResponseError
    from .lsp_workspace import Mirror, HoldError, ui_to_lsp
else:
    from lsp_transport import LSPTransport, LSPResponseError
    from lsp_workspace import Mirror, HoldError, ui_to_lsp

PYRIGHT_VERSION = "1.1.414"
PYRIGHT_SRI = "sha512-FPZZb51jepDX4eP7TEYDeNFtmE3WgwkkEcJpvH3/QmUSsj0EAy3LXu+xB4T/FWDejtsXlCfFr/rbWFjwuwuXww=="
MAX_TAR_BYTES = 100 * 1024 * 1024
MAX_TAR_FILES = 20_000
ALLOWED_ACTIONS = frozenset({"status", "definition", "references", "completion", "diagnostics", "rename_preview"})
ENV_ALLOW = frozenset({"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL"})
LSP_METHODS = {
    "definition": "textDocument/definition",
    "references": "textDocument/references",
    "completion": "textDocument/completion",
    "rename_preview": "textDocument/rename",
}


def _sha512_b64(path: Path, max_bytes: int = MAX_TAR_BYTES) -> str:
    h, total = hashlib.sha512(), 0
    with path.open("rb") as f:
        while chunk := f.read(65536):
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"File exceeds {max_bytes} bytes: {path}")
            h.update(chunk)
    return base64.b64encode(h.digest()).decode("ascii")


def _safe_extract_pyright(tarball: Path, dest: Path) -> Path:
    expected = PYRIGHT_SRI.removeprefix("sha512-")
    with tarball.open("rb") as f:data=f.read(MAX_TAR_BYTES+1)
    if len(data)>MAX_TAR_BYTES or base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")!=expected:
        raise ValueError("Pinned Pyright integrity mismatch")
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as tf:
        members = tf.getmembers()
        if len(members) > MAX_TAR_FILES:
            raise ValueError("Tarball exceeds max member count")
        total = 0
        for m in members:
            if not (m.isfile() or m.isdir()):
                raise ValueError(f"Forbidden tar entry type: {m.name}")
            p = PurePosixPath(m.name)
            if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != "package":
                raise ValueError(f"Unsafe tar path: {m.name}")
            total += m.size
            if total > MAX_TAR_BYTES:
                raise ValueError("Tarball exceeds max extracted size")
        tf.extractall(path=dest, members=members, filter="data")
    entry = dest / "package" / "langserver.index.js"
    if not entry.is_file():
        raise FileNotFoundError(f"Missing langserver entrypoint: {entry}")
    return entry


def _resolve_node(node_exe: str | Path, workspace: Path) -> tuple[Path, str]:
    raw = Path(node_exe)
    if not raw.is_absolute():
        raise ValueError("node_exe must be an explicit absolute path")
    resolved = raw.resolve(strict=True)
    if resolved.name.lower() not in {"node", "node.exe"} or not resolved.is_file():
        raise ValueError("node_exe basename must be node or node.exe")
    if resolved.is_relative_to(workspace.resolve()) or raw.is_symlink():
        raise ValueError("node_exe must reside outside workspace")
    return resolved, _sha512_b64(resolved, MAX_TAR_BYTES)


def _sanitized_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_ALLOW and k.upper() not in {"PATH","COMSPEC"}}
    env["PATH"]=str(Path(sys.executable).resolve().parent)
    env["PYTHONSAFEPATH"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["npm_config_ignore_scripts"] = "true"
    env["npm_config_offline"]="true"
    return env


class LSPService:
    """Explicitly enabled Python LSP on a source-only snapshot; no original workspace writes."""
    def __init__(self,workspace,state_dir,node_exe,pyright_tarball):
        self.workspace=workspace
        self.root=Path(workspace.root).resolve()
        self.state_dir=Path(state_dir).resolve()
        if self.state_dir.is_relative_to(self.root):raise HoldError("private state inside workspace")
        self.node_exe=Path(node_exe)
        self.pyright_tarball=Path(pyright_tarball)
        if not self.pyright_tarball.is_absolute():raise HoldError("explicit absolute pinned tarball required")
        self.mirror=None;self._transport=None;self._versions={};self._lock=threading.RLock()
        self._node_hash=None;self._failed=False;self._capabilities={};self._private=None
    def _ensure_started(self):
        if self._failed:raise HoldError("LSP session failed; explicit refresh required")
        if self._transport is not None:return self._transport
        if sys.version_info<(3,12):raise HoldError("Python 3.12+ required for safe isolated LSP")
        node_path,self._node_hash=_resolve_node(self.node_exe,self.root)
        self._private=tempfile.TemporaryDirectory(prefix="nol-lsp-session-",dir=self.state_dir)
        private=Path(self._private.name)
        self.mirror=Mirror(self.workspace,private);self.mirror.snapshot()
        dest=private/"pinned-pyright"
        entry=_safe_extract_pyright(self.pyright_tarball,dest)
        if _sha512_b64(node_path)!=self._node_hash:raise HoldError("Node executable changed")
        analysis={"autoSearchPaths":False,"useLibraryCodeForTypes":False,"diagnosticMode":"openFilesOnly",
                  "autoImportCompletions":False,"typeCheckingMode":"basic"}
        py={"pythonPath":sys.executable,"analysis":analysis}
        settings={"python":py,"python.analysis":analysis,"pyright":{}}
        tr=LSPTransport([str(node_path),str(entry),"--stdio"],str(self.mirror.root),_sanitized_env(),settings)
        try:
            root_uri=self.mirror.root.as_uri()
            result=tr.request("initialize",{"processId":os.getpid(),"rootUri":root_uri,
                        "workspaceFolders":[{"uri":root_uri,"name":"NOL Python snapshot"}],
                        "capabilities":{"workspace":{"configuration":True},"textDocument":{"publishDiagnostics":{"versionSupport":True}}},
                        "initializationOptions":{}},timeout=10)
            if type(result) is not dict or type(result.get("capabilities")) is not dict:raise HoldError("invalid initialize")
            self._capabilities=result["capabilities"]
            tr.notify("initialized",{})
            tr.notify("workspace/didChangeConfiguration",{"settings":{"python":py}})
            self._transport=tr;return tr
        except Exception:tr.close();raise
    def _sync(self,tr,path,text=None):
        uri=self.mirror.uri(path)
        old=self.mirror.text(path)
        if text is not None and text!=old:self.mirror.update(path,text)
        else:text=old
        version=self._versions.get(uri,0)
        if version==0:
            tr.notify("textDocument/didOpen",{"textDocument":{"uri":uri,"languageId":"python","version":1,"text":text}})
            self._versions[uri]=1
        elif text!=old:
            tr.clear_diagnostics(uri)
            self._versions[uri]=version+1
            tr.notify("textDocument/didChange",{"textDocument":{"uri":uri,"version":version+1},"contentChanges":[{"text":text}]})
        return uri
    def _locations(self,result):
        out=[]
        for item in (result if type(result) is list else [result])[:200]:
            if type(item) is not dict:continue
            try:
                if "targetUri" in item:item={"uri":item["targetUri"],"range":item["targetSelectionRange"]}
                loc=self.mirror.map_location(item)
                out.append({"path":loc["path"],"line":loc["start"]["line"],"column":loc["start"]["column"],"end":loc["end"]})
            except (ValueError,KeyError,HoldError):continue
        return out
    def dispatch(self,action,payload=None):
        if action=="status":return {"status":"OK","started":self._transport is not None,"engine":"pyright","version":PYRIGHT_VERSION,
             "scope":"trusted source-only Python snapshot; no workspace code execution","node_sha512":self._node_hash}
        if action=="refresh":
            self.close();self._failed=False
            return {"status":"OK","started":False}
        if type(action) is not str or action not in ALLOWED_ACTIONS:return {"status":"HOLD","reason":"unsupported action"}
        d=payload
        if type(d) is not dict or set(d)-{"path","text","line","column","new_name"}:return {"status":"HOLD","reason":"invalid request"}
        path=d.get("path");text=d.get("text")
        if type(path) is not str or Path(path).suffix.lower() not in {".py",".pyi"} or (text is not None and type(text) is not str):
            return {"status":"HOLD","reason":"Python source only"}
        if action=="rename_preview" and (type(d.get("new_name")) is not str or not d["new_name"].isidentifier()):return {"status":"HOLD","reason":"invalid identifier"}
        with self._lock:
            try:
                tr=self._ensure_started();uri=self._sync(tr,path,text)
                if action=="diagnostics":
                    # Prefer real diagnostic pull where negotiated; otherwise wait for actual publication.
                    if self._capabilities.get("diagnosticProvider"):
                        report=tr.request("textDocument/diagnostic",{"textDocument":{"uri":uri}})
                        raw=report.get("items") if type(report) is dict else None
                    else:
                        tr.request("textDocument/documentSymbol",{"textDocument":{"uri":uri}})
                        deadline=time.monotonic()+3
                        raw=tr.diagnostics(uri,self._versions.get(uri))
                        while raw is None and time.monotonic()<deadline:
                            time.sleep(.05);raw=tr.diagnostics(uri,self._versions.get(uri))
                    if type(raw) is not list:return {"status":"HOLD","reason":"diagnostics not published yet"}
                    out=[]
                    for diag in raw[:256]:
                        if type(diag) is not dict:continue
                        loc=self._locations({"uri":uri,"range":diag.get("range")})
                        if loc:out.append({**loc[0],"severity":{1:"error",2:"warning",3:"info",4:"hint"}.get(diag.get("severity"),"info"),"message":str(diag.get("message",""))[:1000]})
                    return {"status":"OK","engine":"pyright","diagnostics":out,"async_updates":True}
                pos=ui_to_lsp(self.mirror.text(path),d.get("line"),d.get("column"))
                params={"textDocument":{"uri":uri},"position":pos}
                if action=="references":params["context"]={"includeDeclaration":True}
                if action=="rename_preview":params["newName"]=d["new_name"]
                result=tr.request(LSP_METHODS[action],params)
                if action=="rename_preview":
                    if type(result) is not dict:return {"status":"HOLD","reason":"no verified workspace edit"}
                    edits=self.mirror.preview_edit(result,self._versions)
                    return {"status":"OK","edits":edits,"preview_only":True}
                if action=="completion":
                    items=result.get("items",[]) if type(result) is dict else result or []
                    return {"status":"OK","items":[{k:x[k] for k in ("label","kind","detail") if k in x} for x in items[:200] if type(x) is dict]}
                return {"status":"OK","locations":self._locations(result)}
            except (HoldError,ValueError,KeyError,TypeError,PermissionError,OSError,LSPResponseError):
                if self._transport is None:
                    self._failed=True
                    self.close()
                return {"status":"HOLD","reason":"LSP request or trust/snapshot validation failed"}
    def close(self):
        with self._lock:
            if self._transport:
                self._transport.close();self._transport=None
            self._versions.clear();self.mirror=None
            if self._private is not None:self._private.cleanup();self._private=None
