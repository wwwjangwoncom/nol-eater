"""Trusted host observer for local MP4/MOV bytes, not a node or a downloader.

The caller selects an authorized root and an existing safe relative media path.
No source bytes are altered. A bounded private snapshot ties all probes and frame
hashes to the same observed bytes; optional frame output is create-only.
"""
import argparse,hashlib,json,os,re,shutil,stat,subprocess,tempfile
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
MAX_BYTES=512*1024*1024
SAFE=re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
def require(c,msg):
    if not c:raise ValueError(msg)
def relpath(root,relative,existing=True):
    require(isinstance(relative,str) and len(relative)<=512 and SAFE.fullmatch(relative),"Unsafe relative path")
    parts=relative.split("/");require(all(p not in (".","..") for p in parts),"Traversal")
    p=root
    for i,x in enumerate(parts):
        p=p/x
        if p.exists() or p.is_symlink():
            require(not p.is_symlink(),"Symlink not allowed")
            if i<len(parts)-1:require(p.is_dir(),"Invalid parent")
        else:require(i==len(parts)-1 and not existing,"Missing path")
    require(p.parent.resolve().is_relative_to(root),"Outside root")
    if existing:require(p.is_file() and p.resolve().is_relative_to(root),"Not a local regular file")
    return p
def command(exe,args,timeout=60):
    path=shutil.which(exe);require(path is not None,"Required media tool unavailable")
    p=subprocess.run([path,*args],stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout,shell=False)
    require(p.returncode==0,"Media tool rejected input")
    return p.stdout
def observe(root,relative,expected_sha256,expected_size,drive_id=None,frame_ms=6000,frame_output=None):
    root=Path(root);require(root.is_dir() and not root.is_symlink(),"Invalid root");root=root.resolve()
    require(type(expected_size) is int and 1<=expected_size<=MAX_BYTES,"Invalid expected size")
    require(isinstance(expected_sha256,str) and re.fullmatch(r"[0-9a-f]{64}",expected_sha256),"Invalid expected hash")
    require(drive_id is None or isinstance(drive_id,str) and re.fullmatch(r"[A-Za-z0-9_-]{10,128}",drive_id),"Invalid Drive ID")
    require(type(frame_ms) is int and 0<=frame_ms<=604800000,"Invalid frame time")
    p=relpath(root,relative);require(p.suffix.lower() in (".mp4",".mov"),"Only MP4/MOV supported")
    out=relpath(root,frame_output,False) if frame_output else None
    if out:require(out.suffix.lower()==".png" and not out.exists(),"Frame output must be a new PNG")
    with tempfile.TemporaryDirectory(prefix="nol-observe-") as td:
        snap=Path(td)/"snapshot.mp4";h=hashlib.sha256();size=0
        flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
        with os.fdopen(os.open(p,flags),"rb") as src,snap.open("xb") as dest:
            start=os.fstat(src.fileno());require(stat.S_ISREG(start.st_mode) and 1<=start.st_size<=MAX_BYTES,"Source exceeds bounds")
            while chunk:=src.read(1024*1024):
                size+=len(chunk);require(size<=MAX_BYTES,"Source exceeds bounds");h.update(chunk);dest.write(chunk)
            end=os.fstat(src.fileno())
            require(size==start.st_size==end.st_size and start.st_mtime_ns==end.st_mtime_ns,"Source changed during read")
        actual=h.hexdigest()
        common=["-v","error","-f","mov","-enable_drefs","0","-use_absolute_path","0","-protocol_whitelist","file,pipe"]
        pr=json.loads(command("ffprobe",common+["-show_entries","format=duration:stream=codec_type,width,height","-of","json",str(snap)]))
        vs=[s for s in pr["streams"] if s["codec_type"]=="video"];au=sum(s["codec_type"]=="audio" for s in pr["streams"])
        require(1<=len(vs)<=128 and au<=128,"Invalid stream count")
        w,he=vs[0]["width"],vs[0]["height"];require(type(w) is int and type(he) is int and 1<=w<=8192 and 1<=he<=8192,"Media dimensions exceed observer bound")
        duration=int((Decimal(pr["format"]["duration"])*1000).to_integral_value(rounding=ROUND_HALF_UP))
        require(0<=frame_ms<duration<=604800000,"Frame outside media duration")
        frame=command("ffmpeg",common+["-ss",f"{frame_ms//1000}.{frame_ms%1000:03d}","-i",str(snap),"-map","0:v:0","-frames:v","1","-threads","1","-f","image2pipe","-vcodec","png","pipe:1"],90)
        require(frame.startswith(b"\x89PNG\r\n\x1a\n") and 24<=len(frame)<=64*1024*1024,"Invalid frame output")
        frame_hash=hashlib.sha256(frame).hexdigest()
        if out:
            with out.open("xb") as f:f.write(frame)
        probe={"source_sha256":actual,"width":w,"height":he,"duration_ms":duration,"video_streams":len(vs),"audio_streams":au}
        return {"items":[{"path":relative,"kind":"video","drive_id":drive_id,"expected_sha256":expected_sha256,"expected_size":expected_size,"observed":{"sha256":actual,"size":size,"probe":probe,"frames":[{"source_sha256":actual,"at_ms":frame_ms,"sha256":frame_hash}]}}]}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",required=True);p.add_argument("--path",required=True);p.add_argument("--expected-sha256",required=True);p.add_argument("--expected-size",required=True,type=int);p.add_argument("--drive-id");p.add_argument("--frame-ms",type=int,default=6000);p.add_argument("--frame-output");a=p.parse_args()
    try:print(json.dumps(observe(a.root,a.path,a.expected_sha256,a.expected_size,a.drive_id,a.frame_ms,a.frame_output),sort_keys=True,separators=(",",":")))
    except (ValueError,KeyError,OSError,RuntimeError,subprocess.SubprocessError) as e:print(json.dumps({"error":"Local observation HOLD","reason":str(e)}));raise SystemExit(2)
