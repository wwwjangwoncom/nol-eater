import json, pathlib, struct, subprocess, sys, tempfile, unittest, zlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
GATE=ROOT/"tools/design_gate.py"
CSS=":root{--nol-color-text:#161616;--nol-color-bg:#ffffff;--nol-spacing-md:1rem} body{color:var(--nol-color-text);background:var(--nol-color-bg);padding:var(--nol-spacing-md);border-radius:0}"
def png(w,h=2):
    def chunk(t,b):return struct.pack(">I",len(b))+t+b+struct.pack(">I",zlib.crc32(t+b)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress((b"\x00"+b"\xff\xff\xff"*w)*h))+chunk(b"IEND",b"")
def fixture(root):
    (root/"ui.css").write_text(CSS,encoding="utf8")
    (root/"mobile.png").write_bytes(png(375));(root/"desktop.png").write_bytes(png(1440))
    plan={"schema":"nol.design-plan.v1","baseSystem":"ibm-carbon","sourceFiles":["ui.css"],
    "tokens":{"--nol-color-text":{"kind":"color","name":"text-primary","theme":"white"},
              "--nol-color-bg":{"kind":"color","name":"background","theme":"white"},
              "--nol-spacing-md":{"kind":"spacing","name":"spacing-05"}},
    "screens":[{"id":"mobile","viewportWidth":375,"layout":{"columns":4,"gutterPx":16,"marginPx":0,"touchTargetPx":48}},
               {"id":"desktop","viewportWidth":1440,"layout":{"columns":16,"gutterPx":32,"marginPx":16,"touchTargetPx":48}}],
    "checks":[{"id":"text","foreground":"#161616","background":"#ffffff","textSize":"normal"}],
    "ui":{"focusVisible":True,"keyboardReachable":True,"ariaLabel":True,"touchTargetPx":48,"platform":"wcag-aa"},
    "evidenceScope":"declared-css-and-screens","evidenceFiles":["mobile.png","desktop.png"]}
    (root/"design_plan.json").write_text(json.dumps(plan),encoding="utf8");return plan
def call(root,cmd,*extra):
    p=subprocess.run([sys.executable,"-X","utf8","-B",str(GATE),cmd,"--project",str(root),*extra],capture_output=True,text=True,encoding="utf8")
    return p.returncode,json.loads(p.stdout or p.stderr)
class GateTests(unittest.TestCase):
    def test_actual_gate(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);plan=fixture(root)
            self.assertNotEqual(call(root,"check")[0],0)
            rc,r=call(root,"audit");self.assertEqual(rc,0,r);self.assertEqual(r["status"],"PASS_SCOPED")
            rc,r=call(root,"check");self.assertEqual(rc,0,r)
            rc,r=call(root,"check","--require-browser");self.assertEqual(rc,1,r);self.assertIn("browser_certification",r["reason"])
            old=(root/"design_audit.json").read_bytes()
            (root/"ui.css").write_text(CSS+"\n",encoding="utf8");self.assertNotEqual(call(root,"check")[0],0)
            (root/"ui.css").write_text(CSS,encoding="utf8")
            forged=json.loads(old);forged["status"]="PASS";(root/"design_audit.json").write_text(json.dumps(forged),encoding="utf8");self.assertNotEqual(call(root,"check")[0],0)
            (root/"design_audit.json").write_bytes(old)
            real=(root/"mobile.png").read_bytes();(root/"mobile.png").write_bytes(real[:24]);self.assertNotEqual(call(root,"check")[0],0)
            (root/"mobile.png").write_bytes(real)
            (root/"ui.css").write_text(CSS+"\na{color:var(--ant-primary)}",encoding="utf8");self.assertNotEqual(call(root,"audit")[0],0)
            (root/"ui.css").write_text(CSS,encoding="utf8")
            (root/"hidden.css").write_text("a{color:#ccc}",encoding="utf8");self.assertNotEqual(call(root,"audit")[0],0);(root/"hidden.css").unlink()
            plan["checks"][0]["foreground"]="#ccc";(root/"design_plan.json").write_text(json.dumps(plan),encoding="utf8");self.assertNotEqual(call(root,"audit")[0],0)
            plan=fixture(root);plan["tokens"]["--nol-color-low"]={"kind":"color","name":"layer-01","theme":"white"}
            # Caller declares only good contrast, but actual source includes a bad tokenized pair.
            (root/"ui.css").write_text(CSS.replace("1rem}","1rem;--nol-color-low:#f4f4f4}")+"\na{color:var(--nol-color-low);background:var(--nol-color-bg)}",encoding="utf8")
            (root/"design_plan.json").write_text(json.dumps(plan),encoding="utf8");rc,bad=call(root,"audit");self.assertNotEqual(rc,0,bad)
            plan=fixture(root);plan["screens"][0]["layout"]["columns"]=99;(root/"design_plan.json").write_text(json.dumps(plan),encoding="utf8");self.assertNotEqual(call(root,"audit")[0],0)
    def test_verified_typography_size(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);plan=fixture(root)
            additions={"--nol-size-md":{"kind":"spacing","name":"size.size-md"},
                       "--nol-typography-body":{"kind":"typography","name":"styles.bodyLong01.fontSizeRem"},
                       "--nol-typography-line":{"kind":"typography","name":"styles.bodyLong01.lineHeightRatio"}}
            plan["tokens"].update(additions)
            css=CSS+"""
:root{--nol-size-md:2.5rem;--nol-typography-body:0.875rem;--nol-typography-line:1.42857}
            button{min-block-size:var(--nol-size-md);font-size:var(--nol-typography-body);line-height:var(--nol-typography-line)}"""
            def write(p,c):
                (root/"design_plan.json").write_text(json.dumps(p),encoding="utf8")
                (root/"ui.css").write_text(c,encoding="utf8")
            write(plan,css);rc,r=call(root,"audit");self.assertEqual(rc,0,r)
            self.assertEqual(call(root,"check")[0],0)
            write(plan,css.replace("0.875rem","0.75rem"));self.assertNotEqual(call(root,"audit")[0],0)
            write(plan,css.replace("font-size:var(--nol-typography-body)","font-size:var(--nol-size-md)"));self.assertNotEqual(call(root,"audit")[0],0)
            write(plan,css.replace("font-size:var(--nol-typography-body)","font-size:12px"));self.assertNotEqual(call(root,"audit")[0],0)
            write(plan,css.replace("font-size:var(--nol-typography-body)","font-size:var(--nol-typography-line)"));self.assertNotEqual(call(root,"audit")[0],0)
            plan["tokens"]["--nol-size-md"]={"kind":"spacing","name":"spacing-05"}
            write(plan,css);self.assertNotEqual(call(root,"audit")[0],0)
            plan["tokens"]["--nol-size-md"]={"kind":"typography","name":"styles.bodyLong01.fontSizeRem"}
            write(plan,css);self.assertNotEqual(call(root,"audit")[0],0)
    def test_scanner(self):
        sys.path.insert(0,str(ROOT/"tools"));from design_gate_css import scan_css
        values={"--nol-color-text":"#161616","--nol-color-bg":"#ffffff","--nol-spacing-md":"1rem"}
        self.assertEqual(scan_css(CSS,values),[])
        for bad in ("a{background-color:var(--nol-color-bg);background:var(--nol-color-text)}","a{opacity:0.1;filter:blur(1px)}","a{color:#ccc}","a{padding:11px}","a{border-radius:3px}","a{color:var(--nol-color-text,#ccc)}","a{--ant-foo:red}"):
            self.assertTrue(scan_css(CSS+bad,values))
if __name__=="__main__":unittest.main()
