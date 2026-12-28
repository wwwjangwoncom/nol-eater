#!/usr/bin/env python3
"""Build pinned C++ automation locally using preinstalled Linux dependencies only."""
import hashlib,importlib.util,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("cpp_native",ROOT/"src/cli/automation_native_cpp.py")
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
def main():
    if sys.platform!="linux":return {"status":"UNSUPPORTED","reason":"Only Linux build verified; Windows toolchain not claimed"}
    cxx=shutil.which(os.environ.get("CXX","g++"))
    inc=Path(os.environ.get("JSONCPP_INCLUDE","/opt/slicer/5.12.4/include"))
    lib=Path(os.environ.get("JSONCPP_LIB","/opt/slicer/5.12.4/lib"))
    if not cxx or not (inc/"json/json.h").is_file() or not (lib/"libjsoncpp.so").is_file():
        return {"status":"UNSUPPORTED","reason":"Preinstalled compiler/JsonCpp unavailable; no installation attempted"}
    source=module.source_digest();module.BIN.mkdir(exist_ok=True)
    if module.BIN.is_symlink():raise ValueError("Native output path is not trusted")
    artifact,manifest=module.paths()
    if artifact.is_symlink() or manifest.is_symlink():raise ValueError("Unsafe native output path")
    with tempfile.TemporaryDirectory(prefix="cpp-automation-build-",dir=module.BIN) as temp:
        built=Path(temp)/"nol_automation_cpp"
        p=subprocess.run([cxx,"-std=c++17","-O2","-I"+str(inc),str(module.NATIVE/"automation_cpp.cpp"),"-L"+str(lib),"-ljsoncpp","-lcrypto","-l:libicuuc.so.76","-o",str(built)],cwd=ROOT,capture_output=True,text=True,timeout=240,shell=False)
        if p.returncode or not built.is_file():return {"status":"BUILD_FAILED","stderr":p.stderr[-5000:]}
        if source!=module.source_digest():raise ValueError("Native C++ source changed during build")
        binary=hashlib.sha256(built.read_bytes()).hexdigest()
        tmp=Path(temp)/"automation_cpp.json";tmp.write_text(json.dumps({"source_sha256":source,"binary_sha256":binary}),encoding="utf-8")
        os.replace(built,artifact);os.replace(tmp,manifest)
        return {"status":"BUILT","source_sha256":source,"binary_sha256":binary,"runtime_backend":"cpp-automation","extra_llm_calls":0}
if __name__=="__main__":
    result=main();print(json.dumps(result));raise SystemExit(int(result["status"]!="BUILT"))
