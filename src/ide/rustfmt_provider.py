"""Explicit installed Rustfmt, stdin-only formatting in a private directory."""
from pathlib import Path
import hashlib
import os
import stat
import subprocess
import re
import tempfile

MAX_BYTES=1024*1024

def format_rust_safe(rustfmt_bin,source_text,private_tmp_dir,workspace_dir,sanitized_env):
    raw_in=source_text.encode("utf8")
    if len(raw_in)>MAX_BYTES:raise ValueError("rustfmt input limit")
    # Stable rustfmt may resolve child modules/include paths. Fail closed on
    # possible external module/include syntax, including conservative false positives.
    if "\x00" in source_text or re.search(r"\b(?:mod|include|include_str|include_bytes)\b",source_text):
        raise ValueError("rustfmt external module/include syntax outside source-only scope")
    raw=Path(rustfmt_bin)
    workspace=Path(workspace_dir).resolve(strict=True)
    private=Path(private_tmp_dir).resolve(strict=True)
    if not raw.is_absolute() or raw.is_symlink():raise ValueError("explicit rustfmt required")
    for part in (raw,*raw.parents):
        info=part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400:
            raise ValueError("rustfmt linked path rejected")
    exe=raw.resolve(strict=True);st=exe.stat()
    if raw!=exe or (exe.parent.name.lower()=="bin" and exe.parent.parent.name.lower()==".cargo"):
        raise ValueError("direct installed rustfmt toolchain binary required")
    if not stat.S_ISREG(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400:
        raise ValueError("rustfmt executable rejected")
    if exe.name.lower() not in {"rustfmt","rustfmt.exe"} or exe.is_relative_to(workspace) or private.is_relative_to(workspace):
        raise ValueError("untrusted rustfmt location")
    cfg=private/"rustfmt.toml"
    cfg.write_text('edition = "2021"\nmax_width = 100\n',encoding="utf8")
    h=hashlib.sha256()
    with exe.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):h.update(chunk)
    env={k:v for k,v in sanitized_env.items() if k in {"SYSTEMROOT","WINDIR","LANG","LC_ALL"}}
    for key in ("HOME","USERPROFILE","XDG_CONFIG_HOME","RUSTUP_HOME","CARGO_HOME","TEMP","TMP"):env[key]=str(private)
    env["PATH"]=str(Path(env["SYSTEMROOT"])/"System32") if os.name=="nt" and "SYSTEMROOT" in env else ""
    # Keep output memory capped; actual trusted Rustfmt is bounded by input and timeout.
    with tempfile.TemporaryFile(dir=private) as out:
        proc=subprocess.run([str(exe),"--emit","stdout","--edition","2021","--config-path",str(cfg)],
                            input=raw_in,stdout=out,stderr=subprocess.DEVNULL,
                            env=env,cwd=private,shell=False,timeout=8,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0) if os.name=="nt" else 0)
        out.seek(0);data=out.read(MAX_BYTES+1)
    if proc.returncode!=0 or len(data)>MAX_BYTES:raise ValueError("rustfmt rejected source")
    return data.decode("utf8"),h.hexdigest()
