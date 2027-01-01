"""Real pinned provider acceptance; offline unit tests never imply live PASS."""
import pathlib, sys, tempfile, unittest, json, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/ide"))
from workspace import Workspace
from lsp_client import MultiLanguageLSP
from lsp_web_tools import verify_tools,build_manifest
from lsp_rust_provider import rust_spec

class ProviderSafety(unittest.TestCase):
    def test_unconfigured_explicit_hold(self):
        with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as p:
            svc=MultiLanguageLSP(Workspace(pathlib.Path(w).resolve()),pathlib.Path(p).resolve())
            try:
                for name in ('a.py','a.ts','a.js','a.html','a.css','a.rs','a.nol'):
                    self.assertEqual(svc.dispatch('diagnostics',{'path':name})['status'],'HOLD')
            finally:svc.close()
    def test_unpinned_tools_rejected(self):
        with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as p:
            root=pathlib.Path(w).resolve();tools=pathlib.Path(p).resolve()
            manifest=ROOT/'src/ide/lsp_data/web-tools'
            (tools/'package-lock.json').write_text('{}')
            with self.assertRaises(ValueError):verify_tools(tools,root,manifest/'manifest.json',manifest/'package-lock.json')
            exe=tools/'rust-analyzer.exe';exe.write_bytes(b'fake');(tools/'lib.rs').write_text('fn main() {}')
            with self.assertRaises(ValueError):rust_spec(exe,tools,root)
    def test_verified_private_copy_isolated(self):
        with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as p:
            workspace=pathlib.Path(w).resolve();base=pathlib.Path(p).resolve()
            tools=base/'tools';package=tools/'node_modules'/'tiny';package.mkdir(parents=True)
            (package/'entry.js').write_text('exports.value=1',encoding='utf8')
            lock=tools/'package-lock.json';lock.write_text(json.dumps({'packages':{'':{},'node_modules/tiny':{}}}),encoding='utf8')
            manifest=base/'manifest.json';manifest.write_text(json.dumps(build_manifest(tools)),encoding='utf8')
            copy=verify_tools(tools,workspace,manifest,lock,base/'private')
            (package/'entry.js').write_text('exports.value=2',encoding='utf8')
            self.assertEqual((copy/'tiny'/'entry.js').read_text(encoding='utf8'),'exports.value=1')
            with self.assertRaises(ValueError):verify_tools(tools,workspace,manifest,lock,base/'rejected')

def live(node,web,rust):
    fixtures={
      'typescript':{'a.ts':'export function greet(name: string): string { return "hi " + name; }\n','b.ts':'import { greet } from "./a";\nconst value = greet(42);\n'},
      'javascript':{'js_source.js':'export function greet(name) { return name; }\n','js_use.js':'import { greet } from "./js_source";\nconst value = greet(42);\n'},
      'html':{'a.html':'<div><'},
      'css':{'a.css':'a { color: #ggg; unknown-prop:1; }\n'},
      'rust':{'src/lib.rs':'mod util;\npub fn call()->i32 { util::greet() }\n','src/util.rs':'pub fn greet()->i32 { 42 }\n'},
    }
    receipts=[]
    with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as p:
        root=pathlib.Path(w).resolve();state=pathlib.Path(p).resolve()
        for group in fixtures.values():
            for name,text in group.items():
                f=root/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(text,encoding="utf8",newline="\n")
        svc=MultiLanguageLSP(Workspace(root),state,node,None,web,None if rust=='-' else rust)
        try:
            for language,files in fixtures.items():
                if language=="rust" and rust=="-":
                    receipts.append({"language":"rust","status":"HOLD","reason":"explicit pinned host archive unavailable"})
                    continue
                path=list(files)[-1] if language in ('typescript','javascript') else list(files)[0]
                text=files[path];start=time.monotonic()
                def req(action,**kw):
                    data={'path':path,'text':text};data.update(kw)
                    result=svc.dispatch(action,data)
                    assert result['status']=='OK',(language,action,result)
                    return result
                evidence={}
                if language in ('typescript','javascript','rust'):
                    col=text.splitlines()[1].index('greet')+1
                    expected='src/util.rs' if language=='rust' else list(files)[0]
                    result=req('definition',line=2,column=col)
                    assert any(x['path']==expected for x in result['locations']),result
                    evidence['definition']=expected
                    evidence['definition_s']=round(time.monotonic()-start,3)
                    refs=req('references',line=2,column=col)['locations']
                    assert any(x['path']==expected for x in refs),refs
                    evidence['references']=len(refs)
                    rename=req('rename_preview',line=2,column=col,new_name='hello')
                    assert rename['preview_only'] and all('hello' in edit['text'] for edit in rename['edits'])
                    evidence['rename_preview_files']=len(rename['edits'])
                    if language=='rust':
                        assert {e['path'] for e in rename['edits']}==set(files)
                    diagnostics=req('diagnostics')['diagnostics']
                    if language=='typescript':assert any("not assignable" in x['message'] for x in diagnostics),diagnostics
                    if language=='javascript':assert any('never read' in x['message'] for x in diagnostics),diagnostics
                    evidence['diagnostics']=len(diagnostics)
                elif language=='html':
                    result=req('completion',line=1,column=7)
                    assert result['preview_only'] and any(x['label']=='html' for x in result['items']),result
                    evidence['completion']='html'
                    evidence['diagnostic_response']=len(req('diagnostics')['diagnostics'])
                elif language=='css':
                    diagnostics=req('diagnostics')['diagnostics']
                    assert any(x['severity']=='error' for x in diagnostics),diagnostics
                    evidence['diagnostics']=len(diagnostics)
                    result=req('completion',line=1,column=9,text='a { colo')
                    assert result['preview_only'] and len(result['items'])>0,result
                    evidence['completion_items']=len(result['items'])
                assert all((root/name).read_text(encoding='utf8')==txt for name,txt in files.items())
                evidence['source_unchanged']=True
                evidence['wall_s']=round(time.monotonic()-start,3)
                receipts.append({'language':language,'status':'PASS','evidence':evidence});print(json.dumps(receipts[-1],sort_keys=True),flush=True)
        finally:svc.close()
    print(json.dumps(receipts,sort_keys=True))
    return 2 if any(r['status']=='HOLD' for r in receipts) else 0

if __name__=='__main__':
    if len(sys.argv)==5 and sys.argv[1]=='--live':
        result=unittest.main(argv=[sys.argv[0]],exit=False).result
        if not result.wasSuccessful():raise SystemExit(1)
        raise SystemExit(live(*sys.argv[2:]))
    else:unittest.main()
