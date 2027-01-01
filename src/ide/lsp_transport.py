"""Bounded synchronous JSON-RPC 2.0 LSP stdio transport."""

from __future__ import annotations

import json
import os
import urllib.parse
import queue
import subprocess
import sys
import signal
import threading
import time
from typing import Any, Callable

WIN_GATE = 'import json,os,subprocess,sys\nb=bytearray()\nwhile len(b)<65536:\n c=os.read(0,1)\n if not c:sys.exit(2)\n if c==b"\\n":break\n b.extend(c)\nelse:sys.exit(2)\nargs=json.loads(bytes(b))\nsys.exit(subprocess.call(args,shell=False))\n'

MAX_MSG_BYTES = 2 * 1024 * 1024
MAX_HEADERS = 32
MAX_HEADER_BYTES = 8192
MAX_HEADER_LINE = 1024
QUEUE_CAP = 64
MAX_DOCS = 64
MAX_DIAGS = 256
MAX_TIMEOUT = 10.0

def _uri_key(uri):
    try:
        u=urllib.parse.urlsplit(uri)
        if u.scheme!="file" or u.netloc or u.query or u.fragment:return uri
        p=urllib.parse.unquote(u.path)
        return os.path.normcase(p) if os.name=="nt" else p
    except ValueError:return uri



class LSPResponseError(RuntimeError):
    """Generic LSP response/transport error without stderr or source leaks."""


class LSPTransport:
    def __init__(
        self,
        argv: list[str] | tuple[str, ...],
        cwd: str,
        env: dict[str, str] | None,
        settings: dict[str, Any] | Callable[[Any], Any] | None = None,
    ) -> None:
        if not argv or not all(isinstance(a, str) and a for a in argv):
            raise ValueError("argv must be a non-empty sequence of strings")
        self._settings = settings
        self._lock = threading.RLock()
        self._diag_lock = threading.Lock()
        self._term_lock = threading.Lock()
        self._next_id = 0
        self._closed = False
        self._failed = False
        self._terminated = False
        self._diags = {}
        self._queue = queue.Queue(maxsize=QUEUE_CAP)
        self._out = queue.Queue(maxsize=16)
        self._job=None
        kwargs=dict(cwd=cwd,env=dict(env) if env else {},stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,shell=False,bufsize=0)
        if os.name=="nt":
            if __package__:from .win_job import Job
            else:from win_job import Job
            self._job=Job()
            try:
                self._proc=subprocess.Popen([sys.executable,"-I","-S","-B","-c",WIN_GATE],**kwargs,
                                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                self._job.assign(self._proc)
                gate=(json.dumps(list(argv),ensure_ascii=True)+"\n").encode("ascii")
                if len(gate)>=65536:raise ValueError("trusted argv too large")
                self._write_all(gate)
            except BaseException:
                self._job.close()
                if hasattr(self,"_proc"):
                    try:self._proc.kill();self._proc.wait(timeout=2)
                    except OSError:pass
                raise
        else:
            self._proc=subprocess.Popen(list(argv),**kwargs,start_new_session=True)
        self._writer = threading.Thread(target=self._write_loop,daemon=True)
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._err_drain = threading.Thread(target=self._drain_stderr, daemon=True)
        self._writer.start();self._reader.start();self._err_drain.start()

    def _write_all(self,frame):
        rem=memoryview(frame)
        while rem:
            n=self._proc.stdin.write(rem)
            if not n:raise OSError("short LSP pipe write")
            rem=rem[n:]
        self._proc.stdin.flush()

    def _write_loop(self):
        try:
            while not self._closed:
                try:item=self._out.get(timeout=.2)
                except queue.Empty:continue
                if item is None:break
                frame,done,ok=item
                try:
                    self._write_all(frame);ok.append(True)
                finally:done.set()
        except (OSError,ValueError):self._fail_closed()
    def _drain_stderr(self) -> None:
        stream = self._proc.stderr
        if stream is None:
            return
        try:
            while stream.read(4096):
                pass
        except Exception:
            pass

    def _fail_closed(self):
        self._failed=True
        self._terminate()
    def _terminate(self):
        with self._term_lock:
            if self._terminated:return
            self._terminated=True;self._closed=True
            for q in (self._queue,self._out):
                try:q.put_nowait(None)
                except queue.Full:pass
            try:
                if self._job:
                    self._job.close()
                elif os.name=="posix":os.killpg(self._proc.pid,signal.SIGKILL)
                elif self._proc.poll() is None:self._proc.kill()
            except (OSError,ProcessLookupError):pass
            try:self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:self._proc.kill();self._proc.wait(timeout=2)
                except (OSError,subprocess.TimeoutExpired):pass
    def _read_exact(self, stream: Any, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            chunk = stream.read(n - len(buf))
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _read_frame(self, stream: Any) -> dict[str, Any] | None:
        headers = 0
        total_hdr = 0
        content_len: int | None = None
        while True:
            line = stream.readline(MAX_HEADER_LINE + 1)
            if not line or len(line) > MAX_HEADER_LINE:
                return None
            total_hdr += len(line)
            if total_hdr > MAX_HEADER_BYTES:
                return None
            if line in (b"\r\n", b"\n"):
                break
            headers += 1
            if headers > MAX_HEADERS or b":" not in line:
                return None
            name, val = line.split(b":", 1)
            if name.strip().lower() == b"content-length":
                raw = val.strip()
                if not raw.isdigit() or content_len is not None:
                    return None
                content_len = int(raw)
                if content_len < 0 or content_len > MAX_MSG_BYTES:
                    return None
        if content_len is None:
            return None
        body = self._read_exact(stream, content_len)
        if body is None:
            return None
        msg = json.loads(body.decode("utf-8"))
        return msg if isinstance(msg, dict) else None

    def _read_loop(self) -> None:
        stream = self._proc.stdout
        try:
            while not self._closed and stream is not None:
                msg = self._read_frame(stream)
                if msg is None:
                    break
                if "method" in msg:self._handle_incoming(msg)
                else:self._queue.put(msg, timeout=1.0)
        except Exception:
            pass
        finally:
            self._fail_closed()

    def _send(self,payload,wait=True):
        if self._closed or self._failed:raise LSPResponseError("LSP transport unavailable")
        data=json.dumps(payload,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
        if len(data)>MAX_MSG_BYTES:raise LSPResponseError("LSP message exceeds limit")
        frame=f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")+data
        done=threading.Event();ok=[]
        try:self._out.put_nowait((frame,done,ok))
        except queue.Full:self._fail_closed();raise LSPResponseError("LSP outbound limit")
        if wait and (not done.wait(MAX_TIMEOUT) or not ok):
            self._fail_closed();raise LSPResponseError("LSP write failed")

    def _handle_incoming(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        if not isinstance(method, str):
            return
        if "id" in msg:
            req_id = msg["id"]
            if method == "workspace/configuration":
                params=msg.get("params")
                items=params.get("items",[]) if type(params) is dict else []
                if type(items) is not list or len(items)>64:items=[]
                if callable(self._settings):
                    res = self._settings(items)
                elif isinstance(self._settings, dict):
                    res = [self._settings.get(i.get("section"), {}) if isinstance(i, dict) else {} for i in items]
                else:
                    res = [None for _ in items] if isinstance(items, list) else []
                self._send({"jsonrpc": "2.0", "id": req_id, "result": res},wait=False)
            elif method in {"window/showMessageRequest","client/registerCapability","client/unregisterCapability"}:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": None},wait=False)
            else:
                self._send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not supported"}},wait=False)
        elif method == "textDocument/publishDiagnostics":
            params = msg.get("params")
            if isinstance(params, dict) and isinstance(params.get("uri"), str):
                diags = params.get("diagnostics")
                if isinstance(diags, list):
                    uri = _uri_key(params["uri"])
                    with self._diag_lock:
                        if len(uri)<=8192 and (uri in self._diags or len(self._diags) < MAX_DOCS):
                            self._diags[uri] = (params.get("version"),[d for d in diags[:MAX_DIAGS] if isinstance(d,dict)])

    def notify(self, method: str, params: Any = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: Any = None, timeout: float = 8.0) -> Any:
        wait = min(max(float(timeout), 0.01), MAX_TIMEOUT)
        deadline = time.monotonic() + wait
        with self._lock:
            self._next_id += 1
            req_id = self._next_id
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._fail_closed()
                    raise LSPResponseError("LSP request timed out")
                try:
                    msg = self._queue.get(timeout=remaining)
                except queue.Empty:
                    self._fail_closed()
                    raise LSPResponseError("LSP request timed out") from None
                if msg is None:
                    raise LSPResponseError("LSP transport closed")
                if msg.get("id") == req_id and "method" not in msg:
                    if "error" in msg:
                        raise LSPResponseError("LSP request failed")
                    return msg.get("result")
                self._handle_incoming(msg)

    def clear_diagnostics(self,uri):
        with self._diag_lock:self._diags.pop(_uri_key(uri),None)
    def diagnostics(self, uri: str, version=None):
        with self._diag_lock:
            item=self._diags.get(_uri_key(uri))
            if item is None or (version is not None and item[0] is not None and item[0]!=version):return None
            return list(item[1])

    def close(self):
        with self._lock:
            if not self._closed:
                try:self.request("shutdown",None,timeout=2);self.notify("exit",None)
                except Exception:pass
            self._terminate()
        current=threading.current_thread()
        for t in (self._reader,self._writer,self._err_drain):
            if t is not current:t.join(timeout=1)
        if self._proc.poll() is not None:
            for f in (self._proc.stdin,self._proc.stdout,self._proc.stderr):
                if f is not None:
                    try:f.close()
                    except (OSError,ValueError):pass
