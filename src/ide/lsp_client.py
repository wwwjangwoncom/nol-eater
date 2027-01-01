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
    from .lsp_workspace import Mirror, HoldError, ui_to_lsp, _pos_to_offset
else:
    from lsp_transport import LSPTransport, LSPResponseError
    from lsp_workspace import Mirror, HoldError, ui_to_lsp, _pos_to_offset

PYRIGHT_VERSION = "1.1.414"
PYRIGHT_SRI = "sha512-FPZZb51jepDX4eP7TEYDeNFtmE3WgwkkEcJpvH3/QmUSsj0EAy3LXu+xB4T/FWDejtsXlCfFr/rbWFjwuwuXww=="
MAX_TAR_BYTES = 100 * 1024 * 1024
# Installed Node executables may exceed the archive extraction limit on Linux.
# Keep the bounded streaming executable hash separate from archive trust limits.
MAX_NODE_BYTES = 256 * 1024 * 1024
MAX_TAR_FILES = 20_000
ALLOWED_ACTIONS = frozenset({"status", "definition", "references", "completion", "diagnostics", "rename_preview", "format_preview"})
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
    return resolved, _sha512_b64(resolved, MAX_NODE_BYTES)


def _trusted_node_for_launch(node_path: Path, expected: str) -> Path:
    # The explicitly provisioned Node binary is an installer-managed trusted runtime,
    # not a workspace plugin. Recheck it immediately before spawning. Copying a
    # Windows native image into a short-lived directory leaves antivirus/image
    # handles that can prevent deterministic cleanup. All provider JS remains
    # copied and pinned in the private session; Node must stay owner-controlled.
    if _sha512_b64(node_path, MAX_NODE_BYTES)!=expected:raise HoldError("Node executable changed")
    return node_path


def _sanitized_env(private: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_ALLOW and k.upper() not in {"PATH","COMSPEC"}}
    home=private/"provider-home";home.mkdir(mode=0o700,exist_ok=True)
    for key in ("HOME","USERPROFILE","TEMP","TMP"):env[key]=str(home)
    env["PATH"]=str(Path(sys.executable).resolve().parent)
    env["PYTHONSAFEPATH"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["npm_config_ignore_scripts"] = "true"
    env["npm_config_offline"]="true"
    return env


def _safe_completion(item,text,pos,defaults=None):
    if type(item) is not dict or item.get("insertTextFormat",1)!=1 or item.get("insertTextMode",1)!=1 or item.get("additionalTextEdits") or item.get("command"):
        return None
    if defaults is not None:
        if type(defaults) is not dict or set(defaults)-{"commitCharacters","data","insertTextFormat","insertTextMode"}:
            return None
        if defaults.get("insertTextFormat",1)!=1 or defaults.get("insertTextMode",1)!=1:return None
    cursor=_pos_to_offset(text,pos)
    if "textEdit" in item:
        edit=item["textEdit"]
        if type(edit) is not dict or set(edit)!={"range","newText"} or type(edit["range"]) is not dict or set(edit["range"])!={"start","end"}:return None
        rng=edit["range"];new=edit["newText"]
        if rng["start"].get("line")!=rng["end"].get("line"):return None
        a=_pos_to_offset(text,rng["start"]);b=_pos_to_offset(text,rng["end"])
        if not a<=cursor<=b:return None
    else:
        new=item.get("insertText",item.get("label"))
        match=re.search(r"[A-Za-z0-9_$.-]*\Z",text[:cursor])
        a=cursor-len(match.group(0));b=cursor
        if cursor<len(text) and re.match(r"[A-Za-z0-9_$.-]",text[cursor]):return None
        if type(new) is not str or "." in new or ":" in new:return None
    if type(new) is not str or not re.fullmatch(r"[A-Za-z_$-][A-Za-z0-9_$:.-]{0,127}",new):return None
    # Browser editor uses absolute UTF-16 offsets; all ranges remain source-bound.
    return {"start":len(text[:a].encode("utf-16-le"))//2,"end":len(text[:b].encode("utf-16-le"))//2,"text":new}


class LSPService:
    """Explicitly enabled Python LSP on a source-only snapshot; no original workspace writes."""
    def __init__(self,workspace,state_dir,node_exe,pyright_tarball):
        self.workspace=workspace
        self.root=Path(workspace.root).resolve()
        self.state_dir=Path(state_dir).resolve()
        if self.state_dir.is_relative_to(self.root):raise HoldError("private state inside workspace")
        self.node_exe=Path(node_exe) if node_exe else None
        self.pyright_tarball=Path(pyright_tarball) if pyright_tarball else None
        self.engine="pyright";self.version=PYRIGHT_VERSION;self.language_ids={".py":"python",".pyi":"python"}
        self.mirror=None;self._transport=None;self._versions={};self._lock=threading.RLock()
        self._node_hash=None;self._failed=False;self._capabilities={};self._private=None
    def _prepare(self,private):
        if self.pyright_tarball is None or self.node_exe is None or not self.pyright_tarball.is_absolute():raise HoldError("explicit pinned Python tools required")
        node_path,self._node_hash=_resolve_node(self.node_exe,self.root)
        entry=_safe_extract_pyright(self.pyright_tarball,private/"pinned-pyright")
        node_path=_trusted_node_for_launch(node_path,self._node_hash)
        analysis={"autoSearchPaths":False,"useLibraryCodeForTypes":False,"diagnosticMode":"openFilesOnly",
                  "autoImportCompletions":False,"typeCheckingMode":"basic"}
        py={"pythonPath":sys.executable,"analysis":analysis}
        return {"argv":[str(node_path),str(entry),"--stdio"],"settings":{"python":py,"python.analysis":analysis,"pyright":{}},
                "init_options":{}}
    def _ensure_started(self):
        if self._failed:raise HoldError("LSP session failed; explicit refresh required")
        if self._transport is not None:return self._transport
        if sys.version_info<(3,12):raise HoldError("Python 3.12+ required for safe isolated LSP")
        tr=None
        try:
            self._private=tempfile.TemporaryDirectory(prefix="nol-lsp-session-",dir=self.state_dir)
            private=Path(self._private.name)
            self.mirror=Mirror(self.workspace,private,self.language_ids);self.mirror.snapshot()
            spec=self._prepare(private)
            tr=LSPTransport(spec["argv"],str(self.mirror.root),_sanitized_env(private),spec.get("configuration",spec["settings"]))
            root_uri=self.mirror.root.as_uri()
            result=tr.request("initialize",{"processId":os.getpid(),"rootUri":root_uri,
                        "workspaceFolders":[{"uri":root_uri,"name":"NOL source snapshot"}],
                        "capabilities":{"workspace":{"configuration":True},"textDocument":{"publishDiagnostics":{"versionSupport":True},"diagnostic":{"dynamicRegistration":False},"completion":{"completionItem":{"snippetSupport":True}}}},
                        "initializationOptions":spec.get("init_options",{})},timeout=10)
            if type(result) is not dict or type(result.get("capabilities")) is not dict:raise HoldError("invalid initialize")
            self._capabilities=result["capabilities"]
            tr.notify("initialized",{})
            if spec["settings"]:tr.notify("workspace/didChangeConfiguration",{"settings":spec["settings"]})
            self._transport=tr;return tr
        except Exception:
            if tr is not None:tr.close()
            self._failed=True;self.close()
            raise HoldError("provider initialization rejected") from None
    def _sync(self,tr,path,text=None):
        uri=self.mirror.uri(path)
        old=self.mirror.text(path)
        if text is not None and text!=old:self.mirror.update(path,text)
        else:text=old
        version=self._versions.get(uri,0)
        if version==0:
            tr.notify("textDocument/didOpen",{"textDocument":{"uri":uri,"languageId":self.language_ids[Path(path).suffix.lower()],"version":1,"text":text}})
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
        if action=="status":return {"status":"OK","started":self._transport is not None,"engine":self.engine,"version":self.version,
             "scope":"trusted source-only snapshot; workspace code execution not requested; no OS network sandbox","node_sha512":self._node_hash}
        if action=="refresh":
            self.close();self._failed=False
            return {"status":"OK","started":False}
        if type(action) is not str or action not in ALLOWED_ACTIONS:return {"status":"HOLD","reason":"unsupported action"}
        d=payload
        if type(d) is not dict or set(d)-{"path","text","line","column","new_name"}:return {"status":"HOLD","reason":"invalid request"}
        path=d.get("path");text=d.get("text")
        if type(path) is not str or Path(path).suffix.lower() not in self.language_ids or (text is not None and type(text) is not str):
            return {"status":"HOLD","reason":"language not supported by this provider"}
        if action=="rename_preview" and (type(d.get("new_name")) is not str or not (d["new_name"].isidentifier() or re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$-]{0,120}",d["new_name"]))):return {"status":"HOLD","reason":"invalid identifier"}
        with self._lock:
            try:
                fresh=self._transport is None
                tr=self._ensure_started();uri=self._sync(tr,path,text)
                cap={"definition":"definitionProvider","references":"referencesProvider","completion":"completionProvider","rename_preview":"renameProvider"}.get(action)
                if cap and not self._capabilities.get(cap):return {"status":"HOLD","reason":"provider does not advertise "+cap}
                if action=="format_preview":
                    if not self._capabilities.get("documentFormattingProvider"):
                        return {"status":"HOLD","reason":"provider does not advertise formatting"}
                    raw=tr.request("textDocument/formatting",{"textDocument":{"uri":uri},"options":{"tabSize":4,"insertSpaces":True}})
                    if type(raw) is not list:return {"status":"HOLD","reason":"invalid formatting response"}
                    original=self.mirror.text(path)
                    if text is not None and original!=text:raise HoldError("format source mismatch")
                    out=self.mirror.preview_edit({"changes":{uri:raw}},self._versions)
                    if len(out)!=1 or out[0]["path"]!=path:raise HoldError("formatting must affect one file")
                    return {"status":"OK","engine":self.engine,"path":path,"source_sha256":hashlib.sha256(original.encode("utf8")).hexdigest(),
                            "version":self._versions.get(uri),"text":out[0]["text"],"preview_only":True}
                if action=="diagnostics":
                    # Prefer real diagnostic pull where negotiated; otherwise wait for actual publication.
                    if self._capabilities.get("diagnosticProvider"):
                        report=tr.request("textDocument/diagnostic",{"textDocument":{"uri":uri}})
                        raw=report.get("items") if type(report) is dict else None
                    else:
                        if self._capabilities.get("documentSymbolProvider"):tr.request("textDocument/documentSymbol",{"textDocument":{"uri":uri}})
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
                    return {"status":"OK","engine":self.engine,"diagnostics":out,"async_updates":True}
                pos=ui_to_lsp(self.mirror.text(path),d.get("line"),d.get("column"))
                params={"textDocument":{"uri":uri},"position":pos}
                if action=="references":params["context"]={"includeDeclaration":True}
                if action=="rename_preview":params["newName"]=d["new_name"]
                result=tr.request(LSP_METHODS[action],params)
                # New TS/Rust indexes may initially resolve only an import alias or nothing.
                # A bounded first-request retry avoids silently treating an unbuilt index as definitive.
                if fresh and action=="definition" and self.engine in {"typescript","rust-analyzer"}:
                    deadline=time.monotonic()+2.5
                    while not any(x["path"]!=path for x in self._locations(result)) and time.monotonic()<deadline:
                        time.sleep(min(.15,max(0,deadline-time.monotonic())))
                        remaining=deadline-time.monotonic()
                        if remaining<.8:break
                        result=tr.request(LSP_METHODS[action],params,timeout=remaining)
                if action=="rename_preview":
                    if type(result) is not dict:return {"status":"HOLD","reason":"no verified workspace edit"}
                    edits=self.mirror.preview_edit(result,self._versions)
                    return {"status":"OK","edits":edits,"preview_only":True}
                if action=="completion":
                    items=result.get("items",[]) if type(result) is dict else result or []
                    source=self.mirror.text(path);out=[]
                    if text is not None and source!=text:raise HoldError("completion source mismatch")
                    defaults=result.get("itemDefaults") if type(result) is dict else None
                    for item in items[:200] if type(items) is list else []:
                        if type(item) is not dict or type(item.get("label")) is not str:continue
                        entry={k:item[k] for k in ("label","kind","detail") if k in item}
                        try:edit=_safe_completion(item,source,pos,defaults)
                        except (HoldError,ValueError,TypeError,KeyError,AttributeError):edit=None
                        if edit is not None:entry["safe_edit"]=edit
                        else:entry["hold"]="snippet or unsupported/multifile edit"
                        out.append(entry)
                    return {"status":"OK","items":out,"preview_only":True,"source_sha256":hashlib.sha256(source.encode("utf8")).hexdigest()}
                return {"status":"OK","locations":self._locations(result)}
            except (HoldError,ValueError,KeyError,TypeError,PermissionError,OSError,LSPResponseError,ImportError,EOFError):
                if self._transport is None or getattr(self._transport,"_failed",False):
                    self._failed=True
                    self.close()
                return {"status":"HOLD","reason":"LSP request or trust/snapshot validation failed"}
    def close(self):
        with self._lock:
            if self._transport:
                self._transport.close();self._transport=None
            self._versions.clear();self.mirror=None
            if self._private is not None:
                # Windows process-tree termination and antivirus image handles can lag briefly.
                # Never claim cleanup complete until private bytes are removed.
                deadline=time.monotonic()+5
                while True:
                    try:self._private.cleanup();self._private=None;break
                    except PermissionError:
                        if time.monotonic()>=deadline:raise HoldError("provider cleanup pending") from None
                        time.sleep(.1)


class ExternalLSPService(LSPService):
    def __init__(self,workspace,state_dir,engine,node_exe=None,web_tools=None,rust_executable=None,web_bundle=None):
        super().__init__(workspace,state_dir,node_exe,None)
        self.engine=engine;self.web_tools=web_tools;self.rust_executable=rust_executable;self.web_bundle=web_bundle
        if engine=="typescript":
            self.version="6.1.0 / TypeScript 5.9.3"
            self.language_ids={".js":"javascript",".jsx":"javascriptreact",".mjs":"javascript",".cjs":"javascript",".ts":"typescript",".tsx":"typescriptreact"}
        elif engine=="html":self.version="4.10.0";self.language_ids={".html":"html",".htm":"html"}
        elif engine=="css":self.version="4.10.0";self.language_ids={".css":"css"}
        elif engine=="rust-analyzer":self.version="0.3.3170";self.language_ids={".rs":"rust"}
        else:raise HoldError("unsupported language provider")
    def _prepare(self,private):
        if self.engine=="rust-analyzer":
            if __package__:from .lsp_rust_provider import rust_spec
            else:from lsp_rust_provider import rust_spec
            if self.rust_executable is None:raise HoldError("pinned Rust Analyzer executable required")
            return rust_spec(self.rust_executable,self.mirror.root,self.root,private/"pinned-rust")
        if self.node_exe is None or self.web_tools is None:raise HoldError("pinned web language tools required")
        if __package__:from .lsp_web_tools import verify_tools
        else:from lsp_web_tools import verify_tools
        node_path,self._node_hash=_resolve_node(self.node_exe,self.root)
        pins=Path(__file__).resolve().parent/"lsp_data"/"web-tools"
        nm=self.web_bundle() if self.web_bundle else verify_tools(self.web_tools,self.root,pins/"manifest.json",pins/"package-lock.json",private/"pinned-web")
        node_path=_trusted_node_for_launch(node_path,self._node_hash)
        if self.engine=="typescript":
            if __package__:from .lsp_ts_provider import build_ts_provider_spec
            else:from lsp_ts_provider import build_ts_provider_spec
            return build_ts_provider_spec(self.mirror.root,node_path,nm)
        if __package__:from .lsp_html_css_provider import web_spec
        else:from lsp_html_css_provider import web_spec
        return web_spec(self.engine,node_path,nm.parent,self.mirror.root)

class MultiLanguageLSP:
    def __init__(self,workspace,state_dir,node_exe=None,pyright_tarball=None,web_tools=None,rust_executable=None,rustfmt_executable=None):
        self.workspace=workspace;self.state_dir=state_dir;self.node=node_exe;self.pyright=pyright_tarball
        self.web=web_tools;self.rust=rust_executable;self.rustfmt=rustfmt_executable;self.services={}
        self._web_private=None;self._web_nm=None
    def _shared_web_bundle(self):
        if self._web_nm is not None:return self._web_nm
        if __package__:from .lsp_web_tools import verify_tools
        else:from lsp_web_tools import verify_tools
        pins=Path(__file__).resolve().parent/"lsp_data"/"web-tools"
        private=tempfile.TemporaryDirectory(prefix="nol-lsp-web-bundle-",dir=self.state_dir)
        try:
            self._web_nm=verify_tools(self.web,self.workspace.root,pins/"manifest.json",pins/"package-lock.json",Path(private.name)/"pinned-web")
            self._web_private=private;return self._web_nm
        except Exception:private.cleanup();raise
    def dispatch(self,action,payload=None):
        if action=="status":return {"status":"OK","enabled":True,"providers":{
            "python":bool(self.node and self.pyright),"javascript_typescript":bool(self.node and self.web),
            "html_css":bool(self.node and self.web),"rust":bool(self.rust),"rustfmt":bool(self.rustfmt)},
            "started":sorted(k for k,v in self.services.items() if v._transport is not None)}
        if action=="refresh":
            try:self.close();return {"status":"OK","started":False}
            except HoldError:return {"status":"HOLD","reason":"provider cleanup pending"}
        if type(payload) is not dict or type(payload.get("path")) is not str:return {"status":"HOLD","reason":"invalid path"}
        ext=Path(payload["path"]).suffix.lower()
        if action=="format_preview" and ext==".rs":
            if not self.rustfmt:return {"status":"HOLD","reason":"explicit installed rustfmt not configured"}
            try:
                if __package__:from .rustfmt_provider import format_rust_safe
                else:from rustfmt_provider import format_rust_safe
                if set(payload)-{"path","text","line","column"}:raise HoldError("invalid format request")
                path=payload["path"];record=self.workspace.read(path);text=payload.get("text",record["text"])
                if type(text) is not str:raise HoldError("invalid buffer")
                with tempfile.TemporaryDirectory(prefix="nol-rustfmt-",dir=self.state_dir) as temp:
                    private=Path(temp)
                    result,sha=format_rust_safe(self.rustfmt,text,private,self.workspace.root,_sanitized_env(private))
                if self.workspace.read(path)["sha256"]!=record["sha256"]:raise HoldError("stale source")
                return {"status":"OK","engine":"rustfmt","tool_sha256":sha,"path":path,"source_sha256":hashlib.sha256(text.encode("utf8")).hexdigest(),
                        "version":None,"text":result,"preview_only":True}
            except Exception:return {"status":"HOLD","reason":"rustfmt unavailable, stale or rejected source"}
        if ext in {".py",".pyi"}:engine="pyright";enabled=bool(self.node and self.pyright)
        elif ext in {".js",".jsx",".mjs",".cjs",".ts",".tsx"}:engine="typescript";enabled=bool(self.node and self.web)
        elif ext in {".html",".htm"}:engine="html";enabled=bool(self.node and self.web)
        elif ext==".css":engine="css";enabled=bool(self.node and self.web)
        elif ext==".rs":engine="rust-analyzer";enabled=bool(self.rust)
        else:return {"status":"HOLD","reason":"no verified LSP provider for extension"}
        if not enabled:return {"status":"HOLD","reason":"explicit pinned "+engine+" tool not configured"}
        if engine not in self.services:
            self.services[engine]=LSPService(self.workspace,self.state_dir,self.node,self.pyright) if engine=="pyright" else ExternalLSPService(self.workspace,self.state_dir,engine,self.node,self.web,self.rust,self._shared_web_bundle)
        return self.services[engine].dispatch(action,payload)
    def close(self):
        for k,service in list(self.services.items()):
            service.close();del self.services[k]
        if self._web_private is not None:
            self._web_private.cleanup();self._web_private=None;self._web_nm=None
