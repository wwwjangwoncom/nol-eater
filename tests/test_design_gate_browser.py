import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
GATE=ROOT/"tools/design_gate.py"
FIXTURE=ROOT/"examples/design-gate-static-demo"

def call(root,command,*opts):
    p=subprocess.run([sys.executable,"-B","-X","utf8",str(GATE),command,"--project",str(root),*opts],capture_output=True,text=True,encoding="utf8")
    return p.returncode,json.loads(p.stdout or p.stderr)

class BrowserGateTests(unittest.TestCase):
    def scratch(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root=Path(d.name)
        for p in FIXTURE.iterdir():
            if p.is_file():shutil.copy2(p,root/p.name)
        return root

    def test_positive_live_and_replay(self):
        root=self.scratch()
        rc,audit=call(root,"audit")
        self.assertEqual(rc,0,audit)
        rc,result=call(root,"check","--require-browser")
        self.assertEqual(rc,0,result)
        self.assertEqual(result["status"],"PASS_STATIC_BROWSER")
        proof=result["browser_proof"]
        self.assertEqual(proof["viewports"],[390,768,800,1280,1440])
        self.assertEqual(proof["schemes"],["light","dark"])
        self.assertEqual(len(proof["measurements"]),10)
        self.assertEqual(proof["external_request_attempts"],0)
        self.assertEqual(proof["runtime_llm_calls"],0)
        for m in proof["measurements"]:
            self.assertGreaterEqual(m["visible_text_nodes"],3)
            self.assertGreaterEqual(m["control_count"],1)
            self.assertEqual(m["control_count"],m["keyboard_focus_count"])
            self.assertFalse(m["horizontal_overflow"])
        h=proof.pop("browser_proof_sha256")
        self.assertEqual(h,hashlib.sha256(json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest())
        print("LIVE_PROOF",h,proof["browser_version"],len(proof["measurements"]),flush=True)

    def test_browser_finds_runtime_contrast_and_overflow(self):
        root=self.scratch()
        css=(root/"ui.css").read_text(encoding="utf8")
        # Pair declarations pass the static scanner, but actual cascade makes
        # paragraph text dark over the dark panel after transparent override.
        (root/"ui.css").write_text(css+"\nsection{color:var(--nol-color-bg);background:var(--nol-color-text)} section p{color:var(--nol-color-text);background:var(--nol-color-bg)} section p:last-child{background:transparent}",encoding="utf8")
        html=(root/"index.html").read_text(encoding="utf8")
        (root/"index.html").write_text(html.replace("<p>Accessible contrast.</p>","<section><p>Accessible contrast.</p></section>"),encoding="utf8")
        rc,audit=call(root,"audit")
        self.assertEqual(rc,0,audit)
        rc,result=call(root,"check","--require-browser")
        self.assertEqual(rc,1,result)
        self.assertIn("AA_FAIL",result["reason"])
        print("LIVE_AA_BLOCK",result["reason"],flush=True)
        (root/"index.html").write_text(html.replace("Accessible contrast.", "Unbroken"*200),encoding="utf8")
        (root/"ui.css").write_text(css,encoding="utf8")
        rc,audit=call(root,"audit")
        self.assertEqual(rc,0,audit)
        rc,result=call(root,"check","--require-browser")
        self.assertEqual(rc,1,result)
        self.assertIn("overflow",result["reason"])
        print("LIVE_OVERFLOW_BLOCK",result["reason"],flush=True)

if __name__=="__main__":unittest.main()
