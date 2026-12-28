"""Local host for restricted DAG evidence. No external network or source execution."""
import hashlib,json,pathlib,subprocess,sys,time
from repo_dag import index,language,parse,valid_path,MAX_BYTES,sha
def snapshot(root,paths):
    root=pathlib.Path(root).resolve();records=[]
    if len(paths)>4096:raise ValueError("inventory too large")
    for p in sorted(paths):
        if not valid_path(p):raise ValueError("bad relative path")
        f=root.joinpath(*p.split("/"))
        if f.is_symlink() or not f.is_file() or f.resolve()!=f or not f.resolve().is_relative_to(root):raise ValueError("path escaped/symlink or missing")
        st=f.stat()
        if st.st_size>MAX_BYTES:raise ValueError("source exceeds bound")
        raw=f.read_bytes();st2=f.stat()
        if (st.st_size,st.st_mtime_ns)!=(st2.st_size,st2.st_mtime_ns):raise ValueError("source changed while read")
        source=raw.decode("utf8");records.append({"path":p,"source":source})
    return records
def stable_snapshot(root,paths):
    # Two complete actual reads detect changes between bounded snapshots; not OS-level snapshot isolation.
    a=snapshot(root,paths);b=snapshot(root,paths)
    if a!=b:raise ValueError("snapshot changed")
    return a
def existing_index(root):
    """Inventory tracked Git HEAD blob bytes only, read-only, not working tree semantics."""
    root=pathlib.Path(root).resolve()
    head=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    data=subprocess.check_output(["git","-C",str(root),"ls-tree","-r","-l","-z",head])
    entries=[];total=0
    for item in data.split(b"\0"):
        if not item:continue
        meta,path=item.split(b"\t",1);mode,kind,oid,size=meta.decode("ascii").split();p=path.decode("utf8")
        if kind!="blob" or mode not in ("100644","100755"):entries.append({"path":p,"status":"HOLD","reason":"unsupported_git_object"});continue
        if len(entries)>=4096:raise ValueError("inventory count exceeds bound")
        n=int(size)
        if n>20_000_000 or total+n>64_000_000:
            entries.append({"path":p,"size_bytes":n,"status":"HOLD","reason":"blob_read_bound"});continue
        raw=subprocess.check_output(["git","-C",str(root),"cat-file","blob",oid]);total+=len(raw)
        if len(raw)!=n:raise ValueError("blob size mismatch")
        row={"path":p,"language":language(p),"size_bytes":len(raw),"source_sha256":sha(raw),"status":"HOLD","reason":"unsupported_language_or_dependency_graph"}
        if len(raw)<=MAX_BYTES and valid_path(p):
            try:obj,why=parse(p,raw.decode("utf8"))
            except UnicodeError:obj=None;why="nontext_source"
            if obj:row.update(status="PARSED_RESTRICTED_SOURCE",reason=None,deps=obj["deps"])
            else:row["reason"]=why
        entries.append(row)
    return {"status":"HOLD","scope":"tracked HEAD byte inventory; arbitrary dependency completeness not proven","commit":head,"files":len(entries),"parsed_restricted":sum(x["status"]=="PARSED_RESTRICTED_SOURCE" for x in entries),"inventory_sha256":sha(entries),"entries":entries,"runtime_llm_calls":0,"external_actions":0}
if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("usage: repo_dag_host.py <repo>")
    out=existing_index(sys.argv[1]);print(json.dumps({k:v for k,v in out.items() if k!="entries"},ensure_ascii=False))
