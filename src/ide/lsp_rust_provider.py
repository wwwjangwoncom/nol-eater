"""Pinned Rust Analyzer 2026-12-28; execute only authenticated, private bytes."""
import gzip
import hashlib
import io
import json
import os
import platform
import stat
import sys
import zipfile
from pathlib import Path

RUST_ANALYZER_SHA256 = "4401d88fe522d135df21dcc1401374d2fec4c289354553f54c9a19ee6f7c2c9f"
MAX_BYTES=150*1024*1024
ASSETS={
    ("win32","x86_64"):("rust-analyzer-x86_64-pc-windows-msvc.zip","905b2203b3160fa88dcac0e10e69d9eb08b5827596bdd15d907f8740769c2849"),
    ("linux","x86_64"):("rust-analyzer-x86_64-unknown-linux-gnu.gz","2611c78a21cddfc3f7e8755783b1d984b81f4cf23f5cfec70a4f3a0378429578"),
    ("darwin","x86_64"):("rust-analyzer-x86_64-apple-darwin.gz","5111c8b7c93dffe7e0f6243c8b20ce2991bca8eefd3f2991750be56729fb0444"),
    ("darwin","aarch64"):("rust-analyzer-aarch64-apple-darwin.gz","556215a084e400e6deb987b8709af36ccc06813c48188e417806e617a211eb44"),
}
def platform_asset():
    machine=platform.machine().lower()
    return ASSETS.get((sys.platform,{"amd64":"x86_64","arm64":"aarch64"}.get(machine,machine)))
def _read_pinned(raw,workspace):
    raw=Path(raw)
    if not raw.is_absolute():raise ValueError("explicit Rust Analyzer artifact path required")
    st=raw.lstat()
    if not stat.S_ISREG(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400 or raw.is_symlink():
        raise ValueError("Rust artifact must be a regular file")
    if raw.resolve().is_relative_to(Path(workspace).resolve()):raise ValueError("Rust tool must be outside workspace")
    fd=os.open(raw,os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    try:
        observed=os.fstat(fd)
        if not stat.S_ISREG(observed.st_mode) or (st.st_dev,st.st_ino)!=(observed.st_dev,observed.st_ino):
            raise ValueError("Rust artifact identity changed")
        with os.fdopen(fd,"rb",closefd=False) as f:data=f.read(MAX_BYTES+1)
    finally:os.close(fd)
    if len(data)>MAX_BYTES:raise ValueError("Rust artifact size cap")
    return data
def rust_executable(artifact,workspace,private):
    asset=platform_asset()
    if asset is None:raise ValueError("unsupported Rust Analyzer host architecture")
    data=_read_pinned(artifact,workspace);digest=hashlib.sha256(data).hexdigest()
    if sys.platform=="win32" and digest==RUST_ANALYZER_SHA256:
        exe_bytes=data
    elif digest==asset[1]:
        if asset[0].endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                info=z.getinfo("rust-analyzer.exe")
                if info.file_size>MAX_BYTES:raise ValueError("Rust archive size cap")
                with z.open(info) as f:exe_bytes=f.read(MAX_BYTES+1)
        else:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:exe_bytes=f.read(MAX_BYTES+1)
    else:raise ValueError("Rust Analyzer pinned artifact SHA256 mismatch")
    if len(exe_bytes)>MAX_BYTES:raise ValueError("Rust executable size cap")
    if sys.platform=="win32" and hashlib.sha256(exe_bytes).hexdigest()!=RUST_ANALYZER_SHA256:
        raise ValueError("Rust executable SHA256 mismatch")
    private=Path(private);private.mkdir(mode=0o700,parents=True,exist_ok=True)
    exe=private/("rust-analyzer.exe" if sys.platform=="win32" else "rust-analyzer")
    with exe.open("xb") as out:out.write(exe_bytes)
    if os.name!="nt":exe.chmod(0o700)
    return exe

def rust_spec(executable,mirror,workspace_root,private=None):
    mir=Path(mirror).resolve()
    # A generated project is the only project description ever presented to the server.
    # No Cargo.toml, .cargo config, build scripts or proc-macro setup are loaded from the original.
    for parent in (mir,*mir.parents):
        if (parent/"Cargo.toml").exists() or (parent/".cargo"/"config.toml").exists() or (parent/".cargo"/"config").exists():
            raise ValueError("unsafe ancestor Cargo configuration")
    root_mod=next((mir/p for p in ("src/lib.rs","src/main.rs","lib.rs","main.rs") if (mir/p).is_file()),None)
    if root_mod is None:raise FileNotFoundError("No Rust entry file found")
    exe=rust_executable(executable,workspace_root,private or mir.parent/"rust-tools")
    proj=mir/"rust-project.json"
    proj.write_text(json.dumps({"crates":[{"root_module":str(root_mod),"edition":"2021","deps":[],"is_workspace_member":True}]},indent=2),encoding="utf8")
    config={
        "linkedProjects":[str(proj)],
        "cargo":{"buildScripts":{"enable":False},"offline":True,"autoreload":False},
        "procMacro":{"enable":False},"checkOnSave":False,
        "check":{"enable":False,"allTargets":False},
        "diagnostics":{"enable":True},
    }
    def configuration(items):
        return [config if isinstance(item,dict) and item.get("section") in {None,"","rust-analyzer"} else {} for item in items]
    return {"argv":[str(exe)],"settings":{},"configuration":configuration,"init_options":config,"language_ids":{".rs":"rust"}}
