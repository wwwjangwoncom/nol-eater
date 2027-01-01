"""Explicit local artifact I/O and existing verified reference-registry execution."""
import gzip
import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

def _path(raw,suffix,output=False):
    p=Path(raw).absolute()
    if p.suffix.lower()!=suffix or p.parent.resolve(strict=True)!=p.parent:raise ValueError("noncanonical artifact path")
    for part in (p.parent,*p.parent.parents):
        info=part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400:
            raise ValueError("linked artifact directory")
    if output:
        if p.exists() or p.is_symlink():raise ValueError("artifact already exists")
    else:
        info=p.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or getattr(info,"st_file_attributes",0)&0x400:
            raise ValueError("artifact must be regular, unlinked file")
    return p

def _read(raw,limit,suffix=".nolg"):
    p=_path(raw,suffix);before=p.lstat()
    flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0)
    fd=os.open(p,flags)
    try:
        actual=os.fstat(fd)
        if not stat.S_ISREG(actual.st_mode) or (before.st_dev,before.st_ino)!=(actual.st_dev,actual.st_ino) or actual.st_nlink!=1:
            raise ValueError("artifact file identity changed")
        with os.fdopen(fd,"rb",closefd=False) as f:data=f.read(limit+1)
        after=os.fstat(fd)
        if len(data)>limit or (actual.st_size,actual.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise ValueError("artifact changed or exceeds bound")
    finally:os.close(fd)
    return data

def _write(raw,data):
    path=_path(raw,".nolg",True)
    parent=path.parent.stat()
    fd,temp=tempfile.mkstemp(prefix=".nol-artifact-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno());written=os.fstat(f.fileno())
        again=path.parent.stat()
        if (parent.st_dev,parent.st_ino)!=(again.st_dev,again.st_ino) or _path(raw,".nolg",True)!=path:raise ValueError("artifact parent changed")
        observed=Path(temp).lstat()
        if (written.st_dev,written.st_ino)!=(observed.st_dev,observed.st_ino):raise ValueError("temporary artifact changed")
        # Atomic exclusive publication: never replace an existing graph artifact.
        os.link(temp,path)
        published=path.lstat()
        if (published.st_dev,published.st_ino)!=(written.st_dev,written.st_ino):raise ValueError("published artifact identity changed")
    finally:os.unlink(temp)

def _metrics(graph,data,catalog,parser,loaded,attached,code_paths):
    canon=parser.canonical(graph).encode("utf8")
    used={n["node_id"] for n in graph["nodes"].values()}
    sub={k:catalog[k] for k in sorted(used)}
    leaf_ids=set();child_source_bytes=0
    for node in used:
        if node in attached:
            cg,child_bytes=attached[node]
            child_source_bytes+=child_bytes
            leaf_ids.update(p["node_id"] for p in cg["nodes"].values())
        elif node in loaded:leaf_ids.add(node)
    leaf_paths={Path(loaded[n][0].__file__).resolve() for n in leaf_ids}
    used_bytes=len(parser.canonical(sub).encode("utf8"))
    leaf_bytes=sum(p.stat().st_size for p in leaf_paths)
    runtime_bytes=sum(p.stat().st_size for p in set(code_paths))
    return {"artifact_bytes":len(data),"canonical_graph_json_bytes":len(canon),
            "gzip_canonical_json_bytes":len(gzip.compress(canon,mtime=0)),
            "canonical_nol_source_bytes":len(parser.format_graph(graph).encode("utf8")),
            "used_catalog_metadata_bytes":used_bytes,"full_available_catalog_metadata_bytes":len(parser.canonical(catalog).encode("utf8")),
            "external_unique_leaf_source_bytes":leaf_bytes,"external_child_reference_source_bytes":child_source_bytes,
            "external_reference_runtime_codec_host_source_bytes":runtime_bytes,
            "illustrative_graph_plus_used_metadata_sources_runtime_bytes":len(data)+used_bytes+leaf_bytes+child_source_bytes+runtime_bytes,
            "scope":"shared artifact requires matching trusted catalog and attached child references; illustrative bundle excludes interpreter, installed dependencies and other host imports"}

def execute(action,opts,source,registry,parser,runtime,codec,loaded,attached,code_paths,verify_codec,attached_paths=(),*,native_verify=None,child_graphs=()):
    cat=registry.catalog()
    if action=="pack":
        text=source(opts["--source"]);g=parser.compile_source(text,cat)
        t=time.perf_counter();data=codec.pack_graph(g,cat,parser.compile_source,parser.format_graph,proof_sha=opts.get("--proof-sha"),artifact_version=int(opts.get("--artifact-version","2")))
        pack_ms=(time.perf_counter()-t)*1000
        decoded=codec.unpack_graph(data,cat,parser.compile_source,parser.format_graph)
        if decoded["graph"]!=g:raise ValueError("artifact roundtrip mismatch")
        result={"status":"PACKED","graph_sha256":g["graph_sha256"],"contract_sha256":g["contract_sha256"],
                "artifact_sha256":decoded["artifact_sha256"],"proof_certificate_sha256":decoded["proof_certificate_sha256"],
                "proof_verified":False,"pack_ms":pack_ms}
    elif action in {"unpack","run-packed","verify-packed"}:
        data=_read(opts["--artifact"],codec.MAX_ARTIFACT_BYTES)
        if "--expected-artifact-sha" in opts and hashlib.sha256(data).hexdigest()!=opts["--expected-artifact-sha"]:raise ValueError("expected artifact SHA mismatch")
        if "--expected-graph-sha" in opts and data[6:38].hex()!=opts["--expected-graph-sha"]:raise ValueError("expected graph SHA mismatch")
        t=time.perf_counter();decoded=codec.unpack_graph(data,cat,parser.compile_source,parser.format_graph)
        unpack_ms=(time.perf_counter()-t)*1000;g=decoded["graph"]
        if "--expected-graph-sha" in opts and opts["--expected-graph-sha"]!=g["graph_sha256"]:raise ValueError("expected graph SHA mismatch")
        if "--expected-artifact-sha" in opts and opts["--expected-artifact-sha"]!=decoded["artifact_sha256"]:raise ValueError("expected artifact SHA mismatch")
        result={"status":"UNPACKED","graph_sha256":g["graph_sha256"],"contract_sha256":g["contract_sha256"],"unpack_ms":unpack_ms,**decoded}
        if action=="run-packed":
            raw=sys.stdin.buffer.read(2_000_001) if opts["--input"]=="-" else opts["--input"].encode("utf8")
            if len(raw)>2_000_000:raise ValueError("artifact runtime input bound")
            verify_codec()
            workers=int(opts.get("--workers","1"))
            result["execution"]=registry.run(g,runtime._decode(raw.decode("utf8","strict")),parallel_workers=workers,parallel_safe=workers>1)
            result["status"]="EXECUTED"
        elif action=="verify-packed":
            # Explicit certificate and original source only; an artifact address
            # by itself is never proof or permission to fetch any external data.
            address=decoded["proof_certificate_sha256"]
            if address is None:raise ValueError("artifact has no proof certificate address")
            cert=runtime._decode(_read(opts["--certificate"],4*1024*1024,".json"))
            if type(cert) is not dict or cert.get("certificate_sha256")!=address:raise ValueError("certificate address mismatch")
            if "certificate" in cert:
                if type(cert["certificate"]) is not dict or cert["certificate"].get("certificate_sha256")!=address:raise ValueError("certificate wrapper address mismatch")
                cert=cert["certificate"]
            text=source(opts["--source"])
            if parser.compile_source(text,cat)!=g:raise ValueError("proof source graph differs from packed graph")
            src_sha=hashlib.sha256(text.encode("utf8")).hexdigest()
            if (cert.get("graph_sha256")!=g["graph_sha256"] or
                cert.get("contract_sha256")!=g["contract_sha256"] or
                cert.get("source_sha256")!=src_sha):
                raise ValueError("certificate semantic binding mismatch")
            raw=sys.stdin.buffer.read(2_000_001) if opts["--input"]=="-" else opts["--input"].encode("utf8")
            if len(raw)>2_000_000:raise ValueError("proof input bound")
            payload=runtime._decode(raw)
            in_sha=runtime._sha(runtime._encode(payload))
            if cert.get("input_sha256")!=in_sha:raise ValueError("certificate input binding mismatch")
            before_cert=runtime._encode(cert)
            if not callable(native_verify):
                return {"status":"HOLD","reason":"native explicit proof verifier unavailable","proof_verified":False,"proof_certificate_sha256":address,"runtime_llm_calls":0,"external_actions":0}
            req_out=tuple(opts["--outputs"].split(",")) if "--outputs" in opts else None
            prop_id=opts.get("--property")
            verify_codec()
            recomputed=native_verify(cert,text,payload,registry,child_graphs=tuple(child_graphs),requested_outputs=req_out,property_id=prop_id)
            if (type(recomputed) is not dict or
                runtime._encode(recomputed)!=before_cert or
                recomputed.get("certificate_sha256")!=address or
                recomputed.get("graph_sha256")!=g["graph_sha256"] or
                recomputed.get("source_sha256")!=src_sha or
                recomputed.get("contract_sha256")!=g["contract_sha256"] or
                type(recomputed.get("runtime_llm_calls")) is not int or recomputed["runtime_llm_calls"]!=0 or
                type(recomputed.get("external_actions")) is not int or recomputed["external_actions"]!=0):
                return {"status":"HOLD","reason":"native proof verification did not match bound artifact","proof_verified":False,"proof_certificate_sha256":address,"runtime_llm_calls":0,"external_actions":0}
            out_sha=recomputed.get("output_sha256")
            if recomputed.get("input_sha256")!=in_sha or not runtime._matches(out_sha,"sha256"):
                return {"status":"HOLD","reason":"native proof receipt missing bound input/output digest","proof_verified":False,"proof_certificate_sha256":address,"runtime_llm_calls":0,"external_actions":0}
            result["status"]="VERIFIED_BOUNDED"
            result["verification"]={
                "status":"VERIFIED_BOUNDED",
                "certificate_sha256":address,
                "graph_sha256":g["graph_sha256"],
                "contract_sha256":g["contract_sha256"],
                "source_sha256":src_sha,
                "input_sha256":in_sha,
                "output_sha256":out_sha,
                "runtime_llm_calls":0,"external_actions":0,
            }
            result["proof_verified"]=True
    else:raise ValueError("invalid artifact action")
    result["metrics"]=_metrics(g,data,cat,parser,loaded,attached,code_paths)
    if action=="pack":_write(opts["--artifact"],data)
    result["local_artifact_write"]=action=="pack"
    result["proof_verified"]=bool(action=="verify-packed" and result.get("proof_verified") is True)
    result.update({"artifact_format":"NOLG/"+str(decoded["artifact_version"]),"integrity_scope":"canonical SHA256 integrity, not signature/authentication; independently expected artifact or graph SHA recommended",
                   "external_actions":0,"runtime_llm_calls":0})
    return result
