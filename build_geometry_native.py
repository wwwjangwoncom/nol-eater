#!/usr/bin/env python3
"""Build the independent public numeric geometry backend locally; no network."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

def main():
    root = Path(__file__).resolve().parent
    engine = root / "src" / "engine"
    source = engine / "nol_geo_numeric.rs"
    binary = engine / ("nol-geo-native.exe" if os.name == "nt" else "nol-geo-native")
    compiler = shutil.which("rustc")
    if not compiler:
        raise SystemExit("HOLD: rustc unavailable; use the reference JS backend")
    with tempfile.TemporaryDirectory(prefix="nol-public-geometry-", dir=engine) as d:
        out = Path(d) / binary.name
        subprocess.run([compiler, "--edition=2021", "-C", "opt-level=3",
                        "-C", "debuginfo=0", str(source), "-o", str(out)],
                       cwd=root, check=True)
        os.replace(out, binary)
    print("Built public Rust numeric geometry backend:", binary.name)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
