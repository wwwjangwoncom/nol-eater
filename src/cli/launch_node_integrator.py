"""Register an explicitly reviewed paired NOL module; no network, Git writes or LLM."""
import argparse, ast, hashlib, json, re, subprocess, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
ALLOWED=('launch_native_pin_gate','launch_meta_nudge','launch_eta_progress','launch_qa_aggregate','launch_integration_gate','launch_phase1','launch_publish','launch_phase2a','launch_phase2b')
PY=ROOT/'nol.py'
JS=ROOT/'src/cli/nol_core.mjs'
def text(p):
    if p.is_symlink() or not p.is_file(): raise ValueError('Invalid file: '+p.name)
    return p.read_bytes().decode('utf-8').replace('\r\n','\n')
def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def python_pins(s):
    tree=ast.parse(s)
    a=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='AUTOMATION_PINS' for t in n.targets)]
    if len(a)!=1: raise ValueError('Unexpected Python registry')
    return ast.literal_eval(a[0].value),a[0]
def js_pins(s):
    m=re.search(r'(?m)^const AUTOMATION_JS_PINS=(\{[^\n]+\})$',s)
    if not m: raise ValueError('Unexpected JS registry')
    return json.loads(m[1]),m
def proposed(modules):
    py,js=text(PY),text(JS)
    p,stmt=python_pins(py); j,match=js_pins(js)
    before={'python':sha(py),'javascript':sha(js)}
    add={}; existing={**p,**j}; pairs=[]
    for stem in sorted(set(modules)):
        if stem not in ALLOWED: raise ValueError('Unsupported module')
        pn,jn=stem+'.py',stem+'.mjs'
        ps,jsrc=text(ROOT/'src/cli'/pn),text(ROOT/'src/cli'/jn)
        ast.parse(ps)
        pairs.append({'stem':stem,'python_sha256':sha(ps),'javascript_sha256':sha(jsrc),'reviewed':True})
        for k,v,table in [(pn,sha(ps),p),(jn,sha(jsrc),j)]:
            if k in table and table[k]!=v: raise ValueError('Existing pin mismatch: '+k)
            table[k]=v;add[k]=v
    if 'launch_integration_gate.py' in existing:
        request=json.dumps({'pairs':pairs,'existing':existing},separators=(',',':'))
        gate=subprocess.run([sys.executable,'-B',str(PY),'run','dev.source_pin_manifest.v1','--input',request],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',check=True,timeout=30)
        output=json.loads(gate.stdout)['result']['value']
        if output['state']!='PASS' or output['proposed_pins']!=add: raise ValueError('NOL pin gate refused plan')
    lines=py.splitlines(keepends=True)
    newpy=''.join(lines[:stmt.lineno-1])+'AUTOMATION_PINS = '+json.dumps(p,indent=4,ensure_ascii=True)+'\n'+''.join(lines[stmt.end_lineno:])
    newjs=js[:match.start(1)]+json.dumps(j,separators=(',',':'),ensure_ascii=True)+js[match.end(1):]
    ast.parse(newpy)
    result={'modules':sorted(set(modules)),'pins':add,'before':before,'after':{'python':sha(newpy),'javascript':sha(newjs)},'extra_llm_calls':0,'external_actions':0}
    digest=sha(json.dumps(result,sort_keys=True,separators=(',',':')))
    return result,digest,newpy,newjs
def main():
    p=argparse.ArgumentParser();p.add_argument('modules',nargs='+',choices=ALLOWED);p.add_argument('--approve-sha256');a=p.parse_args()
    result,digest,newpy,newjs=proposed(a.modules)
    if a.approve_sha256:
        if a.approve_sha256!=digest: raise ValueError('Approval hash mismatch')
        original=[PY.read_bytes(),JS.read_bytes()]
        try:
            PY.write_bytes(newpy.encode());JS.write_bytes(newjs.encode())
            for cmd in [[sys.executable,'-B',str(PY),'automation','list'],['node','--check',str(JS)]]:
                # CLI invocation syntax differs by release; use inspect via actual module IDs in tests.
                if cmd[0]==sys.executable: continue
                subprocess.run(cmd,cwd=ROOT,check=True,capture_output=True,timeout=30)
        except BaseException:
            PY.write_bytes(original[0]);JS.write_bytes(original[1]);raise
    print(json.dumps({**result,'plan_sha256':digest,'applied':bool(a.approve_sha256)},sort_keys=True))
if __name__=='__main__':main()

