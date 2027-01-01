"""Immutable candidate snapshot: no live-completeness claim and no write role."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
from pathlib import Path
import types
import threading
import time
from types import MappingProxyType
if __package__:
    from .project_search import ProjectSearch, MAX_BYTES, MAX_FILES, MAX_MATCHES, SKIP
else:
    from project_search import ProjectSearch, MAX_BYTES, MAX_FILES, MAX_MATCHES, SKIP

VERSION = 1
QUERY_PIN = "ab715d20823873535e70e5ddf6c6a280f9cbea28d76f91076a60651d2e9fa5bc"


def _load_query():
    path = Path(__file__).resolve().parents[1] / "cli" / "search_snapshot_query.py"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid query source")
    source = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if hashlib.sha256(source.encode()).hexdigest() != QUERY_PIN:
        raise ValueError("Query source SHA-256 mismatch")
    module = types.ModuleType("search_snapshot_query")
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


@dataclass(frozen=True)
class FileSnapshot:
    sha256: str
    text: str
    size: int
    validated: float

@dataclass(frozen=True)
class Snapshot:
    files: object
    skipped: object
    snapshot_id: str
    published: float

class ProjectSearchSnapshot:
    def __init__(self, workspace, *, trusted_workspace=False):
        if trusted_workspace is not True:
            raise PermissionError('Explicit trusted_workspace approval required')
        self._kernel = _load_query()
        self.ws = workspace
        self._search = ProjectSearch(workspace)
        self._state = None
        self._lock = threading.RLock()

    @property
    def files(self):
        with self._lock:
            return self._state.files if self._state else MappingProxyType({})

    @property
    def snapshot_id(self):
        with self._lock:
            return self._state.snapshot_id if self._state else None

    def _read(self, path):
        try:
            item = self.ws.read(path)
            raw = item['text'].encode('utf-8')
            if '\0' in item['text']:return None, 'nul', len(raw)
            if hashlib.sha256(raw).hexdigest() != item['sha256']:raise ValueError('Invalid source receipt')
            return FileSnapshot(item['sha256'], item['text'], len(raw), time.monotonic()), None, len(raw)
        except (ValueError, OSError) as exc:
            reason = 'non_utf8' if isinstance(exc, UnicodeDecodeError) else 'oversized' if isinstance(exc, ValueError) and str(exc)=='File too large' else 'unreadable'
            return None, reason, self.ws.max_bytes + 1

    def _install(self, files, skipped):
        if len(files)+len(skipped) > MAX_FILES or sum(x.size for x in files.values()) > MAX_BYTES:
            raise ValueError('Snapshot limit exceeded')
        digest = hashlib.sha256(b'project-search-snapshot\0' + VERSION.to_bytes(4, 'big'))
        for path, entry in sorted(files.items()):
            data=path.encode('utf-8');digest.update(b'F'+len(data).to_bytes(8,'big')+data+bytes.fromhex(entry.sha256))
        for path, reason in sorted(skipped.items()):
            data=path.encode('utf-8');r=reason.encode('ascii');digest.update(b'S'+len(data).to_bytes(8,'big')+data+len(r).to_bytes(4,'big')+r)
        state=Snapshot(MappingProxyType(dict(files)),MappingProxyType(dict(skipped)),digest.hexdigest(),time.monotonic())
        self._state=state
        return state.snapshot_id

    def rebuild(self):
        """Secure reads, bounded four-file prefetch; failure leaves prior snapshot intact."""
        with self._lock:
            files, skipped, charged = {}, {}, 0
            paths=self._search._paths()
            with ThreadPoolExecutor(max_workers=4) as pool:
                for i in range(0,len(paths),4):
                    batch=paths[i:i+4]
                    for path,(entry,reason,cost) in zip(batch,pool.map(self._read,batch)):
                        charged+=cost
                        if charged>MAX_BYTES:raise ValueError('Snapshot scan limit exceeded')
                        if entry is None:skipped[path]=reason
                        else:files[path]=entry
            return self._install(files,skipped)

    def refresh(self, changed_paths):
        """Only explicit changed paths are revalidated; other external changes remain unknown."""
        if type(changed_paths) is not list or len(changed_paths)>MAX_FILES or any(type(p) is not str or not p for p in changed_paths):
            raise ValueError('Explicit changed paths required')
        for path in changed_paths:
            parts=path.split('/')
            if any(not self.ws._valid(x) for x in parts) or any(x.casefold() in SKIP for x in parts[:-1]):raise PermissionError('Forbidden path')
        with self._lock:
            state=self._state
            if state is None:raise ValueError('Build snapshot first')
            inventory=set(self._search._paths());files=dict(state.files);skipped=dict(state.skipped)
            total=sum(x.size for x in files.values());charged=0
            for path in sorted(set(changed_paths)):
                old=files.get(path);known=old is not None or path in skipped
                if old:total-=old.size
                if path in inventory:
                    entry,reason,cost=self._read(path);charged+=cost
                    if charged>MAX_BYTES:raise ValueError('Snapshot scan limit exceeded')
                    if entry is None:
                        files.pop(path,None);skipped[path]=reason
                    else:
                        total+=entry.size
                        if total>MAX_BYTES:raise ValueError('Snapshot limit exceeded')
                        files[path]=old if old and old.sha256==entry.sha256 else entry
                        skipped.pop(path,None)
                elif known:
                    # Confirm the prior path is now absent; a replaced link is a forbidden path, not deletion.
                    try:missing=self.ws._path(path,missing=True)
                    except FileNotFoundError:missing=None
                    if missing is not None and missing.exists():raise PermissionError('Previously known path no longer eligible')
                    files.pop(path,None);skipped.pop(path,None)
                else:raise ValueError('Unknown changed path')
                if len(files)+len(skipped)>MAX_FILES:raise ValueError('Snapshot limit exceeded')
            return self._install(files,skipped)

    def search(self, query):
        self._kernel.validate_query(query)
        with self._lock:state=self._state
        if state is None:raise ValueError('Build snapshot first')
        matches = self._kernel.query_matches(state.files, query, MAX_MATCHES)
        now=time.monotonic();oldest=min((x.validated for x in state.files.values()),default=state.published)
        return dict(matches=matches,candidate_snapshot=True,live_complete=False,freshness='unknown',
                    age_ms=int((now-state.published)*1000),oldest_file_age_ms=int((now-oldest)*1000),
                    version=VERSION,snapshot_id=state.snapshot_id,skipped=[dict(path=p,reason=r)for p,r in sorted(state.skipped.items())],
                    files=len(state.files),query_node_id='search.snapshot_query.v1',query_source_sha256=QUERY_PIN)

    def verify(self, hit, query, *, snapshot_id):
        self._kernel.validate_query(query)
        if type(hit) is not dict or type(snapshot_id) is not str:raise ValueError('Invalid hit')
        path=hit.get('path')
        if type(path) is not str:return {'status':'HOLD','reason':'invalid_hit'}
        with self._lock:state=self._state
        if state is None or snapshot_id!=state.snapshot_id:return {'status':'HOLD','reason':'stale_snapshot'}
        entry=state.files.get(path)
        if entry is None:return {'status':'HOLD','reason':'unknown_hit'}
        try:
            current=self.ws.read(path)
            if current['sha256']!=entry.sha256:return {'status':'HOLD','reason':'source_changed'}
            lines=current['text'].split('\n');line,column=hit.get('line'),hit.get('column')
            if type(line) is not int or type(column) is not int or not 1<=line<=len(lines) or not 1<=column<=len(lines[line-1])+1:return {'status':'HOLD','reason':'invalid_hit'}
            offset=sum(len(x)+1 for x in lines[:line-1])+column-1
            if not current['text'].startswith(query,offset):return {'status':'HOLD','reason':'invalid_hit'}
        except (OSError,ValueError):return {'status':'HOLD','reason':'source_unavailable'}
        with self._lock:
            if self._state is not state:return {'status':'HOLD','reason':'stale_snapshot'}
        return {'status':'OK','sha256':entry.sha256,'snapshot_id':state.snapshot_id,'path':path}
