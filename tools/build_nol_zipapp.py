#!/usr/bin/env python3
"""Build reproducible install-free Python .pyz from trusted local source (no network)."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile

ROOT=Path(__file__).resolve().parents[1]
MANIFEST="NOL_PACKAGE_MANIFEST.json"
LIMIT=4_000_000

def require(ok):
    if not ok:raise ValueError("Untrusted or unsupported package input")
def local_file(path):
    p=ROOT/path
    require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(ROOT))
    for parent in p.parents:
        if parent==ROOT:break
        require(not parent.is_symlink())
    with p.open("rb") as f:data=f.read(LIMIT+1)
    require(1<=len(data)<=LIMIT)
    return data
def normalized_sha(data):
    return hashlib.sha256(data.decode("utf-8").replace("\r\n","\n").encode("utf-8")).hexdigest()

def pinned_constants(tree):
    wanted={"PIN","CORE_PIN","QA_PIN","WORKFLOW_PIN"}
    result={}
    for node in tree.body:
        if isinstance(node,ast.Assign):
            for target in node.targets:
                if isinstance(target,ast.Name) and target.id in wanted:
                    value=ast.literal_eval(node.value)
                    require(isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value))
                    require(target.id not in result or result[target.id]==value)
                    result[target.id]=value
    require(set(result)==wanted)
    return result

def automation_pins():
    # Discover only files pinned in the trusted public CLI, not arbitrary user files.
    tree=ast.parse(local_file("nol.py").decode("utf-8"))
    found=[]
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="AUTOMATION_PINS" for t in node.targets):
            found.append(ast.literal_eval(node.value))
    require(len(found)==1 and isinstance(found[0],dict))
    for key,value in found[0].items():
        require(isinstance(key,str) and re.fullmatch("[A-Za-z0-9_]+\\.py",key) and isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value))
        actual=normalized_sha(local_file("src/cli/"+key))
        require(actual==value)
    return sorted(found[0])
def payload():
    selected={"nol.py","nol_start.py","LICENSE","src/cli/registry.json","src/cli/qa_nodes.py",
              "src/cli/workflow_reuse.py","fixtures/automation_priority/notion.json"}
    selected.update("src/cli/"+key for key in automation_pins())
    # Existing nol.py verifies the full set of JS core source files, even in the Python lane.
    for directory in ("src/engine","src/universe"):
        folder=ROOT/directory
        require(folder.is_dir() and not folder.is_symlink())
        for p in folder.iterdir():
            if p.suffix in (".js",".mjs",".cjs"):
                require(re.fullmatch("[A-Za-z0-9_.-]+",p.name))
                selected.add(directory+"/"+p.name)
    files={name:local_file(name) for name in sorted(selected)}
    pins=pinned_constants(ast.parse(files["nol.py"].decode("utf-8")))
    for name,pin in (("src/cli/registry.json","PIN"),("src/cli/qa_nodes.py","QA_PIN"),
                     ("src/cli/workflow_reuse.py","WORKFLOW_PIN")):
        require(normalized_sha(files[name])==pins[pin])
    entries="".join(name+"\0"+normalized_sha(files[name])+"\n" for name in sorted(files)
                    if name.startswith(("src/engine/","src/universe/")))
    require(hashlib.sha256(entries.encode("utf-8")).hexdigest()==pins["CORE_PIN"])
    return files
def write_entry(archive,name,data):
    z=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
    z.create_system=3
    z.external_attr=(stat.S_IFREG|0o644)<<16
    z.compress_type=zipfile.ZIP_STORED
    archive.writestr(z,data)
def build(output):
    files=payload()
    manifest={"schema":"nol-quickstart-pyz/1","files":[
        {"path":p,"size":len(data),"sha256":hashlib.sha256(data).hexdigest()} for p,data in files.items()]}
    loader=local_file("tools/nol_zipapp_main.py")
    files={**files,"__main__.py":loader,MANIFEST:json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()}
    require(len(files)<=500 and sum(map(len,files.values()))<=16_000_000)
    # Never overwrite an existing artifact.
    with output.open("xb") as stream:
        with zipfile.ZipFile(stream,mode="w",compression=zipfile.ZIP_STORED) as archive:
            for name,data in sorted(files.items()):write_entry(archive,name,data)
    return {"path":str(output),"sha256":hashlib.sha256(output.read_bytes()).hexdigest(),
            "size":output.stat().st_size,"members":len(files),"packaging":"source-only-python-zipapp","network_calls":0}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    if args.output.suffix.lower()!=".pyz":raise SystemExit("Output must end with .pyz")
    try:print(json.dumps(build(args.output),ensure_ascii=False))
    except (OSError,ValueError,RuntimeError):raise SystemExit("Unable to build a new verified package")
if __name__=="__main__":main()
