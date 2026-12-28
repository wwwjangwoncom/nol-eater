import os, sys, subprocess
from v2.host import ROOT, parse, raw
from .core import core

suffix = ".exe" if os.name == "nt" else ""
native = dict(
    python=[sys.executable, "-m", "v3.core"],
    js=["node", ROOT / "v3/core.cjs"],
    rust=[ROOT / (".git/build/release/nol-v3" + suffix)],
    cpp=[ROOT / (".git/bin/v3" + suffix)],
)


def compute(q):
    lang = os.environ.get("NOL_BACKEND", "python")
    if lang == "python":
        return core(q)
    return parse(
        subprocess.check_output(native[lang], input=raw(q), cwd=ROOT, timeout=30)
    )
