"""Literal UTF-8 search. Writes are atomic per file only."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import secrets
import threading

READ_WINDOW = 4
MAX_FILES = 1000
MAX_DIRS = 1000
MAX_BYTES = 16 << 20
MAX_MATCHES = 2000
MAX_PLAN_BYTES = 8 << 20
SKIP = {".git", "git", "private", ".private", "build", "dist", "target",
        "node_modules", "cache", ".cache", "__pycache__", ".pytest_cache",
        ".mypy_cache", ".ruff_cache", ".venv", "venv", ".tox"}


class ProjectSearch:
    def __init__(self, workspace):
        self.ws = workspace
        self._lock = threading.Lock()
        self._plans = {}  # latest preview and latest undo only

    def dispatch(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected an object")
        with self._lock:
            if action in ("search", "preview"):
                return self._scan(payload, action == "preview")
            if action not in ("apply", "undo"):
                raise ValueError("Unknown action")
            if payload.get("approved") is not True:
                raise PermissionError("Explicit approval required")
            plan = self._plans.get(action)
            if not plan or plan[0] != payload.get("plan_sha256"):
                raise ValueError("Unknown or consumed plan")
            if action == "apply":
                del self._plans[action]
            result = self._change(plan[1], action == "undo")
            if action == "undo" and result["status"] in ("OK", "HOLD"):
                del self._plans[action]
            result.update(skipped=plan[2], complete=not plan[2] and result["status"] == "OK")
            if action == "apply" and result["status"] == "OK":
                self._plans["undo"] = plan
            return result

    def _paths(self):
        dirs = [""]
        files = []
        for directory in dirs:
            for entry in self.ws.tree(directory)["entries"]:
                if entry["type"] == "directory":
                    if entry["name"].casefold() in SKIP:
                        continue
                    if len(dirs) >= MAX_DIRS:
                        raise ValueError("Directory limit exceeded")
                    dirs.append(entry["path"])
                else:
                    if len(files) >= MAX_FILES:
                        raise ValueError("File limit exceeded")
                    files.append(entry["path"])
        return sorted(files)

    def _scan(self, payload, preview):
        query = payload.get("query")
        replacement = payload.get("replacement") if preview else ""
        for value in (query, replacement):
            if not isinstance(value, str) or len(value) > 4096 or "\0" in value:
                raise ValueError("Invalid search or replacement text")
        if not query:
            raise ValueError("Empty query")
        delta = len(replacement.encode()) - len(query.encode())
        paths = self._paths()
        with ThreadPoolExecutor(max_workers=READ_WINDOW) as pool:
            return self._collect(paths, pool, query, replacement, preview, delta)

    def _collect(self, paths, pool, query, replacement, preview, delta):
        matches, changes, preview_rows = [], [], []
        skipped = []  # At most one entry per path, bounded by MAX_FILES.
        scanned = planned = 0
        pending = deque()
        for index, path in enumerate(paths):
            # Reserve the worst-case charge for every preceding in-flight
            # read. Only the last queued file may cross the scan limit.
            while len(pending) < READ_WINDOW and index + len(pending) < len(paths):
                if scanned + len(pending) * (self.ws.max_bytes + 1) > MAX_BYTES:
                    break
                pending.append(pool.submit(self.ws.read, paths[index + len(pending)]))
            try:
                original = pending.popleft().result()
            except (ValueError, OSError) as exc:
                reason = "unreadable"
                if isinstance(exc, UnicodeDecodeError):
                    reason = "non_utf8"
                elif isinstance(exc, ValueError) and str(exc) == "File too large":
                    reason = "oversized"
                skipped.append(dict(path=path, reason=reason))
                scanned += self.ws.max_bytes + 1
                if scanned > MAX_BYTES:
                    raise ValueError("Scan limit exceeded")
                continue
            text = original["text"]
            size = len(text.encode())
            scanned += size
            if scanned > MAX_BYTES:
                raise ValueError("Scan limit exceeded")
            if "\0" in text:
                skipped.append(dict(path=path, reason="nul"))
                continue
            count = text.count(query)
            if not count:
                continue
            if len(matches) + count > MAX_MATCHES:
                raise ValueError("Match limit exceeded")
            start, previous, line, line_start = 0, 0, 1, 0
            for _ in range(count):
                pos = text.index(query, start)
                line += text.count("\n", previous, pos)
                last = text.rfind("\n", previous, pos)
                if last >= 0:
                    line_start = last + 1
                excerpt_start=max(0,pos-64);excerpt_end=min(len(text),pos+len(query)+64)
                row=dict(path=path,line=line,column=pos-line_start+1)
                matches.append(row)
                if preview and query!=replacement:
                    preview_rows.append(dict(path=path,line=line,column=row["column"],before=text[excerpt_start:excerpt_end][:256],after=(text[excerpt_start:pos]+replacement+text[pos+len(query):excerpt_end])[:256],excerpt=True,truncated=(excerpt_end-excerpt_start>256 or pos-excerpt_start+len(replacement)+excerpt_end-pos-len(query)>256)))
                start = pos + len(query)
                previous = pos
            if preview and query != replacement:
                new_size = size + count * delta
                planned += size + new_size + len(path.encode())
                if new_size > self.ws.max_bytes or planned > MAX_PLAN_BYTES:
                    raise ValueError("Replacement limit exceeded")
                new = text.replace(query, replacement)
                changes.append((path, (original["sha256"], text),
                                (hashlib.sha256(new.encode()).hexdigest(), new)))
        result = {"matches": matches, "skipped": skipped, "complete": not skipped}
        if preview:
            self._plans.pop("apply", None)
            result["changes"]=preview_rows
            result["truncated"]=any(x["truncated"] for x in preview_rows)
            result["files"] = [dict(path=p, original_sha256=a[0], new_sha256=b[0])
                               for p, a, b in changes]
            if changes:
                digest = hashlib.sha256(secrets.token_bytes(16))
                for item in changes:
                    digest.update(json.dumps(item, ensure_ascii=False).encode())
                result["plan_sha256"] = digest.hexdigest()
                self._plans["apply"] = (digest.hexdigest(), changes, skipped)
        return result

    def _change(self, changes, undo):
        if undo:
            changes = [(p, b, a) for p, a, b in changes]
        for path, before, _ in changes:
            if self.ws.read(path)["sha256"] != before[0]:
                raise ValueError(f"SHA256 conflict: {path}")
        owned = []
        try:
            for path, before, after in changes:
                receipt = self.ws.write(path, after[1], before[0])
                if receipt["path"] != path or receipt["sha256"] != after[0]:
                    raise RuntimeError("Unexpected write receipt")
                owned.append((path, before, after))
        except Exception as exc:
            # Workspace raises this exact conflict before replacement. Matching
            # bytes alone cannot establish who wrote the failed destination.
            conflict = type(exc) is ValueError and exc.args == ("SHA256 conflict",)
            uncertain = [] if conflict else [path]
            for path, before, after in reversed(owned):
                try:
                    current = self.ws.read(path)["sha256"]
                    if current == before[0]:
                        continue
                    if current == after[0]:
                        receipt = self.ws.write(path, before[1], after[0])
                        if receipt["path"] == path and receipt["sha256"] == before[0]:
                            continue
                except Exception:
                    pass
                uncertain.append(path)
            return {"status": "HOLD" if uncertain else "ROLLED_BACK",
                    "uncertain": uncertain}
        return {"status": "OK", "files": len(changes)}
