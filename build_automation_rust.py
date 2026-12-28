#!/usr/bin/env python3
"""Build the independent native Rust automation node executable offline and pinned."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parent
module_path=ROOT/"src/cli/automation_native_rust.py"
spec=importlib.util.spec_from_file_location("rust_native",module_path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def main():
    cargo=shutil.which("cargo")
    if not cargo:return {"status":"UNSUPPORTED","reason":"Cargo unavailable; no compiler download attempted"}
    source=module.source_digest()
    module.BIN.mkdir(exist_ok=True)
    if module.BIN.is_symlink():raise ValueError("Native output path is not trusted")
    artifact,manifest=module.paths()
    if artifact.is_symlink() or manifest.is_symlink():raise ValueError("Unsafe native output path")
    # Unique target per invocation avoids Cargo accidentally reusing a different checkout's binary.
    with tempfile.TemporaryDirectory(prefix="rust-automation-target-",dir=module.BIN) as temp:
        p=subprocess.run([cargo,"build","--release","--offline","--locked","--target-dir",temp],
                         cwd=module.CRATE,capture_output=True,text=True,timeout=240,shell=False)
        built=Path(temp)/"release"/("nol-automation-rust.exe" if os.name=="nt" else "nol-automation-rust")
        if p.returncode or not built.is_file():return {"status":"BUILD_FAILED","stderr":p.stderr[-5000:]}
        if source!=module.source_digest():raise ValueError("Native source changed during build")
        binary=hashlib.sha256(built.read_bytes()).hexdigest()
        os.replace(built,artifact)
        tmp=manifest.with_suffix(".tmp")
        if tmp.exists() or tmp.is_symlink():raise ValueError("Unsafe existing manifest temp")
        tmp.write_text(json.dumps({"source_sha256":source,"binary_sha256":binary}),encoding="utf-8")
        os.replace(tmp,manifest)
        return {"status":"BUILT","source_sha256":source,"binary_sha256":binary,"runtime_backend":"rust-native-automation","extra_llm_calls":0}
if __name__=="__main__":
    result=main();print(json.dumps(result));raise SystemExit(int(result["status"]!="BUILT"))
