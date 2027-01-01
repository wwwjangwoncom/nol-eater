"""Secret-free environment fingerprint from a fixed allowlist only.

Never iterates os.environ, so unlisted variables (tokens, paths, keys) cannot
reach the digest. The audit root is represented by presence only.
"""
import hashlib, json, os, platform, sys

# Only these environment variables are ever read, and only their value for
# NOL_BACKEND (a short enum-like selector). Others are reported as present/absent.
VALUE_KEYS = ("NOL_BACKEND",)
PRESENCE_KEYS = ("NOL_AUDIT_ROOT", "NOL_AUDIT_EXPECTED_HEAD")


def fields():
    backend = os.environ.get("NOL_BACKEND", "python")
    if backend not in {"python", "js", "rust", "cpp"}:
        backend = "INVALID"
    arch = platform.machine().lower()
    if arch not in {"amd64", "x86_64", "x86", "i386", "i686", "arm64", "aarch64", "armv7l", "riscv64"}: arch = "UNKNOWN"
    system=platform.system()
    implementation=platform.python_implementation()
    if system not in {"Windows","Linux","Darwin","FreeBSD","OpenBSD","NetBSD","SunOS","AIX"}: system="UNKNOWN"
    if implementation not in {"CPython","PyPy","Jython","IronPython","GraalVM"}: implementation="UNKNOWN"
    return {
        "schema": "nol-env-fp/1",
        "python": list(sys.version_info[:3]),
        "os": os.name,
        "system":system,
        "implementation":implementation,
        "machine": arch,
        "NOL_BACKEND": backend,
        "present": {k: k in os.environ for k in PRESENCE_KEYS},
    }


def fingerprint():
    f = fields()
    blob = json.dumps(f, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {"schema": f["schema"], "sha256": hashlib.sha256(blob).hexdigest(), "fields": f}
