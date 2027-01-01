import hashlib
import re
import unicodedata

MAX_FILES = 1000
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_QUERY_CHARS = 4096
MAX_MATCHES = 2000

EXCLUDED_DIRS = frozenset({
    ".git",
    "private",
    "build",
    "dist",
    "target",
    "node_modules",
    "cache",
    "__pycache__",
    ".venv",
})

WINDOWS_DEVICE_NAMES = frozenset({
    "con",
    "prn",
    "aux",
    "nul",
    "com0",
    "com1",
    "com2",
    "com3",
    "com4",
    "com5",
    "com6",
    "com7",
    "com8",
    "com9",
    "lpt0",
    "lpt1",
    "lpt2",
    "lpt3",
    "lpt4",
    "lpt5",
    "lpt6",
    "lpt7",
    "lpt8",
    "lpt9",
    "conin$",
    "conout$",
    "clock$",
})

SECRET_EXTS = frozenset({
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".kdbx",
    ".crt",
    ".der",
})

SECRET_EXACT_NAMES = frozenset({
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".htpasswd",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "authorized_keys",
    "known_hosts",
})

SECRET_TOKEN_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:secret|secrets|token|tokens|password|passwords|passwd|pwd|credential|credentials|apikey|api_key|private_key|privkey)(?:$|[^a-z0-9])"
)

HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _encode_utf8_strict(value: str) -> bytes:
    try:
        return value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("Invalid UTF-8 string") from exc


def _is_secret_segment(segment: str, is_filename: bool) -> bool:
    low = segment.casefold()
    if low == ".ssh" or low == ".gnupg" or low == ".aws":
        return True
    if not is_filename:
        return False
    if low in SECRET_EXACT_NAMES:
        return True
    if low.startswith(".env.") or low.endswith(".env"):
        return True
    for ext in SECRET_EXTS:
        if low.endswith(ext):
            return True
    if SECRET_TOKEN_RE.search(low) is not None:
        return True
    return False


def _validate_path(path: str) -> bytes:
    if not isinstance(path, str) or not path:
        raise ValueError("Path must be a non-empty string")
    if "\x00" in path:
        raise ValueError("Path contains NUL")
    if unicodedata.normalize("NFC", path) != path:
        raise ValueError("Path must be NFC normalized")
    if "\\" in path:
        raise ValueError("Backslash not allowed in POSIX path")
    if path.startswith("/") or path.endswith("/"):
        raise ValueError("Path must be relative and not end with slash")
    if re.match(r"^[A-Za-z]:", path):
        raise ValueError("Drive-prefixed path not allowed")

    path_bytes = _encode_utf8_strict(path)
    segments = path.split("/")
    num_segments = len(segments)

    for idx, seg in enumerate(segments):
        if not seg or seg in (".", ".."):
            raise ValueError("Empty or traversal path segment")
        if seg.endswith(" ") or seg.endswith("."):
            raise ValueError("Trailing space or dot in segment")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in seg):
            raise ValueError("Control character in path segment")

        seg_fold = seg.casefold()
        if idx < num_segments - 1 and seg_fold in EXCLUDED_DIRS:
            raise ValueError("Excluded directory in path")
        if seg_fold in EXCLUDED_DIRS:
            raise ValueError("Excluded segment in path")

        stem = seg_fold.split(".", 1)[0].rstrip(" .")
        if stem in WINDOWS_DEVICE_NAMES or seg_fold in WINDOWS_DEVICE_NAMES:
            raise ValueError("Windows reserved device name in path")

        if _is_secret_segment(seg, is_filename=(idx == num_segments - 1)):
            raise ValueError("Secret filename or directory rejected")

    return path_bytes


def _validate_query(query: object) -> str:
    if not isinstance(query, str):
        raise ValueError("Query must be a string")
    if not query or len(query) > MAX_QUERY_CHARS:
        raise ValueError("Query length out of bounds")
    if "\x00" in query:
        raise ValueError("Query contains NUL")
    _encode_utf8_strict(query)
    return query


def _split_lines_with_endings(text: str) -> list[str]:
    lines: list[str] = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "\n":
            lines.append(text[start : i + 1])
            i += 1
            start = i
        elif ch == "\r":
            if i + 1 < n and text[i + 1] == "\n":
                lines.append(text[start : i + 2])
                i += 2
            else:
                lines.append(text[start : i + 1])
                i += 1
            start = i
        else:
            i += 1
    if start < n:
        lines.append(text[start:n])
    return lines


def _find_matches_in_text(path: str, text: str, query: str, hits: list[dict[str, object]]) -> None:
    if not text:
        return

    line_starts: list[int] = [0]
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "\n":
            i += 1
            line_starts.append(i)
        elif ch == "\r":
            if i + 1 < n and text[i + 1] == "\n":
                i += 2
            else:
                i += 1
            line_starts.append(i)
        else:
            i += 1

    qlen = len(query)
    pos = 0
    line_idx = 0
    num_starts = len(line_starts)

    while True:
        found = text.find(query, pos)
        if found == -1:
            break

        while line_idx + 1 < num_starts and line_starts[line_idx + 1] <= found:
            line_idx += 1

        line_no = line_idx + 1
        col_no = (found - line_starts[line_idx]) + 1

        hits.append({
            "path": path,
            "line": line_no,
            "column": col_no,
        })
        if len(hits) > MAX_MATCHES:
            raise ValueError("Maximum match count exceeded")

        pos = found + qlen


def solve(data: dict) -> dict:
    if not isinstance(data, dict) or set(data.keys()) != {"files", "query"}:
        raise ValueError("Input must be a dict with exact keys 'files' and 'query'")

    query = _validate_query(data["query"])
    raw_files = data["files"]

    if not isinstance(raw_files, list):
        raise ValueError("'files' must be a list")
    if len(raw_files) > MAX_FILES:
        raise ValueError("Too many files")

    seen_casefold: set[str] = set()
    total_bytes = 0
    validated_records: list[tuple[str, bytes, bytes, str]] = []

    for entry in raw_files:
        if not isinstance(entry, dict) or set(entry.keys()) != {"path", "sha256", "text"}:
            raise ValueError("Each file entry must be a dict with exact keys 'path', 'sha256', 'text'")

        path = entry["path"]
        sha256_hex = entry["sha256"]
        text = entry["text"]

        path_bytes = _validate_path(path)
        folded = path.casefold()
        if folded in seen_casefold:
            raise ValueError("Duplicate case-insensitive path")
        seen_casefold.add(folded)

        if not isinstance(text, str):
            raise ValueError("File text must be a string")
        if "\x00" in text:
            raise ValueError("File text contains NUL")

        text_bytes = _encode_utf8_strict(text)
        file_len = len(text_bytes)
        if file_len > MAX_FILE_BYTES:
            raise ValueError("File exceeds 2 MiB limit")
        total_bytes += file_len
        if total_bytes > MAX_TOTAL_BYTES:
            raise ValueError("Total files size exceeds 16 MiB limit")

        if not isinstance(sha256_hex, str) or HEX64_RE.match(sha256_hex) is None:
            raise ValueError("Invalid sha256 hex digest format")

        actual_digest = hashlib.sha256(text_bytes).digest()
        expected_digest = bytes.fromhex(sha256_hex)
        if actual_digest != expected_digest:
            raise ValueError("File sha256 mismatch")

        validated_records.append((path, path_bytes, actual_digest, text))

    validated_records.sort(key=lambda item: item[0])

    snap_hasher = hashlib.sha256()
    snap_hasher.update(b"project-search-snapshot\x00")
    snap_hasher.update((1).to_bytes(4, byteorder="big", signed=False))

    hits: list[dict[str, object]] = []
    for path, path_bytes, digest_bytes, text in validated_records:
        snap_hasher.update(b"F")
        snap_hasher.update(len(path_bytes).to_bytes(8, byteorder="big", signed=False))
        snap_hasher.update(path_bytes)
        snap_hasher.update(digest_bytes)

        _find_matches_in_text(path, text, query, hits)

    return {
        "hits": hits,
        "snapshot": snap_hasher.hexdigest(),
    }
