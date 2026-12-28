"""Materialize a local upload using the selected T15 implementation and FFmpeg."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NODE = "launch.media_upload_pack.v1"


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    return exe


def probe(path):
    fmt = path.suffix.lower()[1:]
    demux = {"mp4":"mov", "png":"png_pipe", "gif":"gif"}[fmt]
    source = ["-protocol_whitelist","file","-f",demux,"-i",str(path)]
    p = subprocess.run([ffmpeg(),"-nostdin","-hide_banner",*source,"-map","0:v:0",
                        "-frames:v","1","-f","null","-"], capture_output=True, timeout=60, check=True)
    match = re.search(rb"Video: [^\r\n]*?[, ](\d+)x(\d+)(?:[ ,\[])",p.stderr)
    if not match:
        raise ValueError("invalid video dimensions")
    return dict(format=fmt, width=int(match[1]), height=int(match[2]), bytes=path.stat().st_size), source


def plan(cmd, data):
    p = subprocess.run([*cmd,"run",NODE,"--input","-"],input=json.dumps(data).encode(),
                       capture_output=True,timeout=20)
    result = json.loads(p.stdout)
    if p.returncode or not result["ok"]:
        raise ValueError(result.get("error","HOLD"))
    return result


def materialize(cmd, metadata, src, dest):
    src, dest = src.resolve(strict=True), dest.absolute()
    if dest.exists() or dest.is_symlink():
        raise ValueError("destination exists")
    info, args = probe(src)
    decision = plan(cmd,{**metadata,**info})
    if dest.suffix.lower() != "."+decision["format"]:
        raise ValueError("wrong output extension")
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        out = Path(folder)/dest.name
        if decision["action"]=="KEEP":
            shutil.copyfile(src,out)
        else:
            w,h = decision["max_width"], decision["max_height"]
            scale = f"scale='min({w},iw)':'min({h},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
            extra = ["-frames:v","1","-threads","1"] if decision["format"]=="png" else []
            subprocess.run([ffmpeg(),"-nostdin","-loglevel","error",*args,"-map_metadata","-1",
                            "-vf",scale,*extra,str(out)],check=True,timeout=180)
        actual,_ = probe(out)
        checked = plan(cmd,{**metadata,**actual})
        if checked["status"]!="READY":
            raise ValueError("post-conversion checks failed")
        with out.open("rb") as f:
            digest = hashlib.file_digest(f,"sha256").hexdigest()
        # Publish only verified bytes and never overwrite an existing user file.
        import os
        os.link(out,dest)
    return dict(action=decision["action"],pack=checked,media=actual,sha256=digest)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("backend",help="python, js or a built Rust/C++ executable")
    ap.add_argument("source",type=Path)
    ap.add_argument("destination",type=Path)
    a=ap.parse_args()
    command={"python":[sys.executable,ROOT/"nol.py"],"js":["node",ROOT/"nol.mjs"]}.get(a.backend,[a.backend])
    try:
        result=materialize(command,json.load(sys.stdin.buffer),a.source,a.destination)
        print(json.dumps(result,sort_keys=True,separators=(",",":")))
    except (ValueError,KeyError,OSError,subprocess.SubprocessError,ImportError):
        print('{"ok":false,"status":"HOLD"}')
        sys.exit(2)
