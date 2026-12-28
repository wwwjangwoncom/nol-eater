"""Actual local/zipapp release quickstart checks with isolated cwd, no PATH or venv."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
import zipfile

ROOT=Path(__file__).resolve().parents[2]
PYTHON=Path(sys.executable).resolve()
A="8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61"
B="a08428f8e34a3b8771907b97e21a7549c4cd710e39845598aad9f783a1c08a03"
def hash_file(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def call(script,args,cwd,env):
    t=time.perf_counter()
    p=subprocess.run([str(PYTHON),"-I","-B","-X","utf8",str(script),*args],cwd=cwd,env=env,
                     capture_output=True,encoding="utf-8",timeout=30)
    return p,round((time.perf_counter()-t)*1000,3)
def corrupt(src,dst,mode):
    with zipfile.ZipFile(src) as original,zipfile.ZipFile(dst,"w") as target:
        for info in original.infolist():
            data=original.read(info)
            if mode=="tamper" and info.filename=="nol.py":data+=b"# tamper"
            target.writestr(info,data)
        if mode=="duplicate":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore",UserWarning);target.writestr(original.getinfo("nol.py"),original.read("nol.py"))
        if mode=="traversal":
            info=zipfile.ZipInfo("../escape.txt");info.create_system=3;info.external_attr=0o100644<<16
            target.writestr(info,b"not allowed")
class TestQuickstart(unittest.TestCase):
    def test_clean_local_and_package(self):
        guard=[ROOT/"src/grader/grader_worker.mjs",ROOT/"src/engine/machine.wasm",ROOT/"NOL_TASK/impact_03b.json",ROOT/"NOL_TASK/webview_03b.json",ROOT/"nol.py"]
        before={p:hash_file(p) for p in guard}
        with tempfile.TemporaryDirectory(prefix="nol-quickstart-clean-") as tmp:
            cwd=Path(tmp);self.assertEqual(list(cwd.iterdir()),[])
            # Preserve only OS runtime variables; no inherited user Python import settings,
            # credentials, venv or PATH lookup. Absolute already-installed interpreter.
            env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","COMSPEC","SYSTEMDRIVE","TEMP","TMP","HOME","USERPROFILE","LOCALAPPDATA"}}
            env["PATH"]="";env["PYTHONNOUSERSITE"]="1";env["PYTHONUTF8"]="1";env["PYTHONIOENCODING"]="utf-8"
            self.assertEqual(env["PATH"],"")
            local_times=[];package_times=[]
            for _ in range(3):
                p,t=call(ROOT/"nol_start.py",[],cwd,env);self.assertEqual(p.returncode,0,p.stderr+p.stdout)
                q=json.loads(p.stdout);self.assertEqual(q["status"],"PASS")
                self.assertEqual([x["result_sha256"] for x in q["steps"]],[A,B]);self.assertEqual(q["extra_llm_calls"],0);self.assertLess(t,30000);local_times.append(t)
            pack1=cwd/"nol-eater.pyz";pack2=cwd/"nol-eater-second.pyz"
            for pack in (pack1,pack2):
                p,_=call(ROOT/"tools/build_nol_zipapp.py",["--output",str(pack)],cwd,env);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
                self.assertEqual(json.loads(p.stdout)["sha256"],hash_file(pack))
            self.assertEqual(hash_file(pack1),hash_file(pack2))
            # Existing output is never overwritten.
            h=hash_file(pack1);p,_=call(ROOT/"tools/build_nol_zipapp.py",["--output",str(pack1)],cwd,env);self.assertNotEqual(p.returncode,0);self.assertEqual(hash_file(pack1),h)
            for _ in range(3):
                p,t=call(pack1,[],cwd,env);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
                q=json.loads(p.stdout);self.assertEqual([x["result_sha256"] for x in q["steps"]],[A,B]);self.assertEqual(q["extra_llm_calls"],0);self.assertLess(t,30000);package_times.append(t)
            # Input file exceeds Windows process argument size; no shell quoting.
            payload=cwd/"input file.json";payload.write_text('{"version":"1.0.0","value":7}'+" "*50000,encoding="utf8")
            for script in (ROOT/"nol_start.py",pack1):
                p,_=call(script,["run","demo.double.v1","--input-file",str(payload)],cwd,env);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(json.loads(p.stdout)["result_sha256"],A)
            quiet=ROOT/"fixtures/notion_chat_room/quiet.json"
            if quiet.is_file():
                p,_=call(ROOT/"nol_start.py",["run","notion.chat_room.v1","--input-file",str(quiet)],cwd,env)
                self.assertEqual(p.returncode,1);self.assertTrue(json.loads(p.stdout)["result"]["value"]["quiet"])
            p,_=call(pack1,["run","demo.double.v1","--input-file",str(payload),"--backend","rust"],cwd,env);self.assertNotEqual(p.returncode,0);self.assertEqual(json.loads(p.stdout)["error"]["code"],"UNSUPPORTED")
            p,_=call(ROOT/"nol.py",["list","--automation"],cwd,env);expected=json.loads(p.stdout);self.assertEqual(p.returncode,0)
            for script in (ROOT/"nol_start.py",pack1):
                p,_=call(script,["list","--automation"],cwd,env);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(json.loads(p.stdout),expected)
            for mode in ("tamper","duplicate","traversal"):
                bad=cwd/(mode+".pyz");corrupt(pack1,bad,mode);p,_=call(bad,[],cwd,env)
                self.assertNotEqual(p.returncode,0);self.assertEqual(json.loads(p.stdout)["error"]["code"],"PACKAGE_INTEGRITY")
            self.assertFalse((cwd.parent/"escape.txt").exists())
            print(json.dumps({"status":"PASS","clean_cwd":True,"path_empty":True,"python_installed":True,
                 "local_wall_ms":local_times,"package_wall_ms":package_times,"package_sha256":h,
                 "package_size":pack1.stat().st_size,"reproducible_builds":2,"extra_llm_calls":0}))
        self.assertEqual(before,{p:hash_file(p) for p in guard})
if __name__=="__main__":unittest.main()
