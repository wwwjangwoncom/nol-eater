"""Generated pyz entrypoint template: verify members, stage privately, run pinned local CLI."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import zipfile

MAX_TOTAL=16_000_000
MAX_MEMBER=4_000_000
MANIFEST="NOL_PACKAGE_MANIFEST.json"

def digest(data):return hashlib.sha256(data).hexdigest()

def safe_name(name):
    p=PurePosixPath(name)
    return (isinstance(name,str) and len(name)<=240 and not p.is_absolute()
            and p.as_posix()==name and bool(re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",name))
            and all(not x.startswith(".") and not x.endswith(".") and x.upper().split(".")[0] not in
                    {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
                    for x in p.parts))

def strict_json(data):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError("Duplicate package manifest key")
            result[k]=v
        return result
    return json.loads(data,object_pairs_hook=pairs)

def fail():
    print('{"error":{"code":"PACKAGE_INTEGRITY","message":"Package failed integrity or execution check"}}')
    return 1

def main():
    args=sys.argv[1:]
    # This artifact ships only the Python lane; no native binaries or installer.
    if args and args[0]=="run":
        for i in range(4,len(args)-1,2):
            if args[i]=="--backend" and args[i+1]!="python":
                print('{"error":{"code":"UNSUPPORTED","message":"This install-free package supports only the Python lane"}}')
                return 2 if len(args)>1 and args[1]=="notion.chat_room.v1" else 1
    try:
        with zipfile.ZipFile(Path(sys.argv[0]).resolve()) as archive:
            infos=archive.infolist()
            names=[x.filename for x in infos]
            if len(names)>500 or len(names)!=len({n.casefold() for n in names}) or sum(x.file_size for x in infos)>MAX_TOTAL:
                return fail()
            if any(x.is_dir() or x.compress_type!=zipfile.ZIP_STORED or x.file_size>MAX_MEMBER
                   or (x.filename!="__main__.py" and not safe_name(x.filename))
                   or (x.external_attr>>16)&0o170000!=0o100000 for x in infos):
                return fail()
            if "__main__.py" not in names or MANIFEST not in names:
                return fail()
            doc=strict_json(archive.read(MANIFEST))
            if not isinstance(doc,dict) or set(doc)!={"schema","files"} or doc["schema"]!="nol-quickstart-pyz/1":
                return fail()
            records=doc["files"]
            if not isinstance(records,list) or not records or len(records)>498:
                return fail()
            want={}
            for rec in records:
                if not isinstance(rec,dict) or set(rec)!={"path","size","sha256"}:
                    return fail()
                p=rec["path"]
                if not isinstance(p,str) or not safe_name(p) or p in want or p in ("__main__.py",MANIFEST):
                    return fail()
                if (type(rec["size"]) is not int or not 1<=rec["size"]<=MAX_MEMBER
                    or not isinstance(rec["sha256"],str) or not re.fullmatch("[0-9a-f]{64}",rec["sha256"])):
                    return fail()
                want[p]=rec
            if set(want)|{"__main__.py",MANIFEST}!=set(names) or "nol_start.py" not in want or "nol.py" not in want:
                return fail()
            checked={}
            for p,rec in want.items():
                data=archive.read(p)
                if len(data)!=rec["size"] or digest(data)!=rec["sha256"]:
                    return fail()
                checked[p]=data
        # New private temporary directory, never extract over the current checkout.
        with tempfile.TemporaryDirectory(prefix="nol-quickstart-") as folder:
            root=Path(folder)
            for name,data in checked.items():
                p=root.joinpath(*PurePosixPath(name).parts)
                p.parent.mkdir(parents=True,exist_ok=True)
                with p.open("xb") as f:f.write(data)
            # Preserve caller's cwd so --input-file is relative to the caller.
            proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(root/"nol_start.py"),*args],check=False)
            return proc.returncode
    except (OSError,ValueError,TypeError,KeyError,zipfile.BadZipFile,RuntimeError):
        return fail()

if __name__=="__main__":
    raise SystemExit(main())
