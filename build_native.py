#!/usr/bin/env python3
"""Build local native example backends; never download or install compilers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "src/cli/native"
OUT = SOURCE / "bin"

def build(name):
    compiler = shutil.which("rustc" if name == "rust" else "g++")
    msvc = name == "cpp" and not compiler and shutil.which("cl")
    compiler = msvc or compiler
    if not compiler:
        return {"status": "UNSUPPORTED", "reason": "compiler not installed or not on PATH"}
    OUT.mkdir(exist_ok=True)
    src = SOURCE / ("nol_rust.rs" if name == "rust" else "nol_cpp.cpp")
    artifact = OUT / ("nol_" + name + (".exe" if os.name == "nt" else ""))
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        output = Path(temp) / artifact.name
        if name == "rust":
            command = [compiler, "--edition=2021", "-O", str(src), "-o", str(output)]
        elif msvc:
            command = [compiler, "/nologo", "/std:c++17", "/O2", "/EHsc", "/fp:strict", str(src), "/Fe:" + str(output)]
        else:
            command = [compiler, "-std=c++17", "-O2", "-fno-fast-math", str(src), "-o", str(output)]
        result = subprocess.run(command, shell=False, cwd=temp, capture_output=True, text=True, timeout=120)
        if result.returncode or not output.is_file():
            return {"status": "BUILD_FAILED", "stderr": result.stderr[-4000:], "stdout": result.stdout[-4000:]}
        source_hash = hashlib.sha256(src.read_bytes()).hexdigest()
        artifact_hash = hashlib.sha256(output.read_bytes()).hexdigest()
        os.replace(output, artifact)
        manifest = {"source_sha256": source_hash, "binary_sha256": artifact_hash}
        (OUT / (name + ".json")).write_text(json.dumps(manifest), encoding="utf-8")
        return {"status": "BUILT", "source_sha256": source_hash, "binary_sha256": artifact_hash}
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=["rust", "cpp", "all"], default="all", nargs="?")
    args = parser.parse_args()
    selected = ["rust", "cpp"] if args.backend == "all" else [args.backend]
    results = {name: build(name) for name in selected}
    print(json.dumps(results, indent=2))
    raise SystemExit(int(any(x["status"] != "BUILT" for x in results.values())))
