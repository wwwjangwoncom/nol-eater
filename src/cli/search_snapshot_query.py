"""Literal search over explicit, verified candidate files."""
import hashlib
import re
from types import SimpleNamespace
import unicodedata

IDS = ("search.snapshot_query.v1",)
MAX_FILES = 1000
MAX_FILE_BYTES = 2 << 20
MAX_BYTES = 16 << 20
MAX_MATCHES = 2000
SKIP_DIRS = {".git","git","private",".private","build","dist","target","node_modules","cache",".cache","__pycache__",".pytest_cache",".mypy_cache",".ruff_cache",".venv","venv",".tox"}

# Mirror workspace component exclusions without importing IDE code.
_SECRET = re.compile(
    r"^(?:\.git|\.ssh|\.aws|\.azure|\.gnupg|\.kube|\.docker|\.config|"
    r"\.npmrc|\.pypirc|\.netrc|\.git-credentials|\.env(?:[._-].*)?|"
    r"id_(?:rsa|dsa|ecdsa|ed25519)(?:\..*)?|"
    r"(?:.*[._-])?(?:secrets?|credentials?|passwords?|tokens?|"
    r"private[_-]?keys?|api[_-]?keys?|service[_-]?accounts?)(?:[._-].*)?|"
    r".*\.(?:pem|key|pfx|p12|jks|keystore|kdbx))$", re.I
)
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.I)


def describe(node_id):
    if node_id not in IDS:
        raise ValueError("Unknown node")
    return dict(name="Snapshot query", description="Literal candidate search over supplied UTF-8 files only",
                ports={"input":"snapshot_query.input@1.0.0","output":"snapshot_candidates@1.0.0"}, capabilities={"file":False,"network":False,"side_effect":False},
                input={"query": "string", "files": [{"path": "relative NFC path",
                       "sha256": "lowercase hex", "text": "string"}]},
                output="Candidate positions only, one-based line and column",
                supported_backends=["python"], unsupported_backends=["js", "rust", "cpp"],
                limits=dict(files=MAX_FILES, file_bytes=MAX_FILE_BYTES, total_bytes=MAX_BYTES,
                            matches=MAX_MATCHES, query_chars=4096, path_bytes=4096, cli_string_chars=32768, cli_json_chars=2000000))


def validate_query(query):
    if type(query) is not str or not 1 <= len(query) <= 4096 or "\0" in query:
        raise ValueError("Invalid query")
    query.encode("utf-8")


def query_matches(files, query, max_matches=MAX_MATCHES):
    """Both callers supply validated queries and entries with a text attribute."""
    matches = []
    for path, entry in sorted(files.items()):
        text = entry.text
        count = text.count(query)
        if len(matches) + count > max_matches:
            raise ValueError("Match limit exceeded")
        start = previous = line_start = 0
        line = 1
        for _ in range(count):
            pos = text.index(query, start)
            line += text.count("\n", previous, pos)
            last = text.rfind("\n", previous, pos)
            if last >= 0:
                line_start = last + 1
            matches.append(dict(path=path, line=line, column=pos - line_start + 1))
            start = pos + len(query)
            previous = pos
    return matches


def _path_key(path):
    if (type(path) is not str or len(path) > 4096 or len(path.encode()) > 4096
            or path != unicodedata.normalize("NFC", path)):
        raise ValueError("Invalid path")
    parts = path.split("/")
    if any(part.casefold() in SKIP_DIRS for part in parts[:-1]):raise ValueError("Excluded directory")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or len(part.encode()) > 255
                or re.search(r'[\x00-\x1f<>:"\\|?*]|~[0-9]', part)
                or _SECRET.fullmatch(part) or _DEVICE.fullmatch(part)
                or part.casefold().startswith(".workspace-tmp-")):
            raise ValueError("Unsafe path")
    return path.casefold()


def run(node_id, data):
    if node_id not in IDS or type(data) is not dict or data.keys() != {"files", "query"}:
        raise ValueError("Invalid input")
    query = data["query"]
    validate_query(query)
    rows = data["files"]
    if type(rows) is not list or len(rows) > MAX_FILES:
        raise ValueError("Invalid file list")
    files, seen = {}, set()
    total = 0
    for row in rows:
        if type(row) is not dict or row.keys() != {"path", "sha256", "text"}:
            raise ValueError("Invalid file")
        path, text, sha = row["path"], row["text"], row["sha256"]
        key = _path_key(path)
        if key in seen:
            raise ValueError("Duplicate path")
        seen.add(key)
        if type(text) is not str or len(text) > MAX_FILE_BYTES or "\0" in text:
            raise ValueError("Invalid text")
        raw = text.encode()
        total += len(raw)
        if len(raw) > MAX_FILE_BYTES or total > MAX_BYTES:
            raise ValueError("Snapshot limit exceeded")
        if type(sha) is not str or sha != hashlib.sha256(raw).hexdigest():
            raise ValueError("Invalid source receipt")
        files[path] = SimpleNamespace(text=text, sha256=sha)

    digest = hashlib.sha256(b"project-search-snapshot\0" + (1).to_bytes(4, "big"))
    for path, entry in sorted(files.items()):
        name = path.encode()
        digest.update(b"F" + len(name).to_bytes(8, "big") + name + bytes.fromhex(entry.sha256))
    return dict(matches=query_matches(files, query), files=len(files), snapshot_id=digest.hexdigest(),
                candidate_snapshot=True, live_complete=False, freshness="unknown", version=1)
