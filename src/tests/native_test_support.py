"""Native regression test transport (Carbon Low draft, adapter API corrected locally)."""
import hashlib
import importlib.util
import json
import re
from pathlib import Path

def json_input(args,kwargs):
    if not isinstance(args,(list,tuple)) or not isinstance(kwargs,dict):
        raise TypeError("invalid args or kwargs")
    vals=[];i=0
    while i<len(args):
        arg=args[i]
        if not isinstance(arg,str):raise TypeError("argument must be str")
        if arg=="--input":
            if i+1>=len(args) or not isinstance(args[i+1],str):raise ValueError("missing --input value")
            vals.append(args[i+1]);i+=2;continue
        if arg.startswith("--input="):vals.append(arg[8:])
        i+=1
    if len(vals)!=1 or not vals[0]:raise ValueError("expected exactly one --input")
    target=vals[0]
    if target=="-":
        if "input" not in kwargs:raise ValueError("missing stdin input")
        raw=kwargs["input"]
        if isinstance(raw,bytes):return raw.decode("utf-8",errors="strict")
        if isinstance(raw,str):return raw
        raise TypeError("stdin input must be str or bytes")
    if "input" in kwargs and kwargs["input"] is not None:raise ValueError("ambiguous JSON transport")
    return target

def _check_regular_file(p):
    if p.is_symlink() or any(parent.is_symlink() for parent in p.parents) or not p.is_file():
        raise ValueError(f"invalid or symlinked file: {p}")
    return p.read_bytes()

def pinned_cpp_binary(root):
    base=Path(root)
    if base.is_symlink() or not base.is_dir():raise ValueError("invalid root")
    src=base/"src"/"cli"/"automation_native_cpp.py"
    source=_check_regular_file(src).replace(b"\r\n",b"\n")
    pin=re.findall(rb'^CPP_AUTOMATION_PIN = "([a-f0-9]{64})"$',_check_regular_file(base/"nol.py").replace(b"\r\n",b"\n"),re.M)
    if len(pin)!=1 or hashlib.sha256(source).hexdigest().encode()!=pin[0]:
        raise ValueError("adapter source digest mismatch")
    spec=importlib.util.spec_from_file_location("_nol_eater_native_cpp",src)
    if spec is None or spec.loader is None:raise ImportError("cannot load adapter spec")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    source_sha=mod.source_digest()
    bin_path,man_path=mod.paths()
    bin_sha=hashlib.sha256(_check_regular_file(bin_path)).hexdigest()
    manifest=json.loads(_check_regular_file(man_path).decode("utf-8",errors="strict"))
    if manifest!={"source_sha256":source_sha,"binary_sha256":bin_sha}:raise ValueError("manifest digest mismatch")
    return bin_path
