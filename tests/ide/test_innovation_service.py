"""Actual static browser, restricted dependency build and fail-closed local input tests.
No external model invocation from normal automated tests; separately measured capture receipt.
"""
import base64, hashlib, json, pathlib, sys, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from src.ide.innovations import InnovationService, save_once, sha, css_declarations, unique_color_source
from src.cli.repo_dag import make_source

class InnovationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='nol-synthetic-innovation-test-')
        self.base=pathlib.Path(self.temp.name).resolve();self.root=self.base/'work';self.root.mkdir()
        self.state=self.base/'private-state';self.s=InnovationService(self.root,self.state)
    def tearDown(self):self.temp.cleanup()
    def write(self,path,body):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(body,encoding='utf-8',newline='\n')
    def test_approval_and_state_fail_closed(self):
        for p in ({'task_id':'mail-triage','approved':False,'overage_disabled_confirmed':True},{'task_id':'mail-triage','approved':True},{'task_id':'mail-triage','approved':True,'overage_disabled_confirmed':False},{'task_id':'arbitrary-command','approved':True},{'task_id':'mail-triage','approved':True,'prompt':'private'}):
            d=self.s.dispatch('ai-capture',p);self.assertEqual(d['status'],'REJECT');self.assertEqual(d['runtime_llm_calls'],0)
        self.assertEqual(list(self.state.glob('capture-*')),[])
        self.assertEqual(self.s.dispatch('ai-reuse',{'capture_id':'../secret'})['status'],'REJECT')
        self.assertEqual(self.s.dispatch('ai-reuse',{'capture_id':'0'*64})['status'],'REJECT')
        body={'schema':'fake'};cid=sha(body);path=self.state/('capture-'+cid+'.json');save_once(path,body)
        path.write_text('{"body":{"schema":"tampered"},"sha256":"'+sha(body)+'"}',encoding='utf-8')
        self.assertEqual(self.s.dispatch('ai-reuse',{'capture_id':cid})['status'],'REJECT')
    def test_real_dependency_reexecution(self):
        self.write('dag/leaf.py',make_source('python',7,[]));self.write('dag/consumer.py',make_source('python',11,['dag/leaf.py']));self.write('dag/independent.py',make_source('python',3,[]));paths=['dag/consumer.py','dag/independent.py','dag/leaf.py']
        a=self.s.dispatch('impact',{'paths':paths});assert a['status']=='PASS',a;self.assertEqual(set(a['executed']),set(paths));self.assertTrue(a['cold_equal'])
        b=self.s.dispatch('impact',{'paths':paths[::-1]});self.assertEqual(b['output_sha256'],a['output_sha256']);self.assertEqual(b['executed'],[]);self.assertEqual(set(b['cache_hits']),set(paths))
        self.write('dag/leaf.py',make_source('python',17,[]));c=self.s.dispatch('impact',{'paths':paths});self.assertEqual(c['status'],'PASS');self.assertTrue(c['cold_equal']);self.assertEqual(set(c['executed']),{'dag/leaf.py','dag/consumer.py'});self.assertEqual(c['cache_hits'],['dag/independent.py']);self.assertNotEqual(a['output_sha256'],c['output_sha256']);print('ACTUAL_IMPACT',json.dumps({'before':a['output_sha256'],'after':c['output_sha256'],'executed':c['executed'],'cache_hits':c['cache_hits'],'cold_equal':c['cold_equal'],'elapsed_ms':c['elapsed_ms']}))
        self.write('dag/leaf.py','import os\n');self.assertEqual(self.s.dispatch('impact',{'paths':paths})['status'],'HOLD')
        self.assertEqual(self.s.dispatch('impact',{'paths':['../escape.py']})['status'],'REJECT')
    def test_real_design_violation_and_saved_fix(self):
        self.write('index.html','<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Fixture</title><link rel="stylesheet" href="styles.css"></head><body><main><h1>Static fixture</h1><p>Sample visible text</p><button type="button">Continue</button></main></body></html>')
        self.write('styles.css','html,body{background-color:#ffffff;color:#eee;font-size:16px;line-height:1.5;} button{color:#ffffff;background-color:#000000;border:0;min-height:32px;min-width:80px;appearance:none;} button:focus-visible{outline-style:solid;outline-width:2px;outline-color:#000000;outline-offset:2px;}\n')
        a=self.s.dispatch('design',{'path':'index.html','style_paths':['styles.css']})
        self.assertEqual(a['status'],'FAIL',a.get('diagnostics'));self.assertEqual(len(a['measurements']),10);self.assertTrue(any(x['code']=='contrast_AA_FAIL' and x['path']=='styles.css' and x['line']==1 for x in a['diagnostics']));self.assertEqual(a['network_calls'],0)
        self.write('styles.css','html,body{background-color:#ffffff;color:#000000;font-size:16px;line-height:1.5;} button{color:#ffffff;background-color:#000000;border:0;min-height:32px;min-width:80px;appearance:none;} button:focus-visible{outline-style:solid;outline-width:2px;outline-color:#000000;outline-offset:2px;}\n')
        b=self.s.dispatch('design',{'path':'index.html','style_paths':['styles.css']})
        self.assertEqual(b['status'],'PASS_STATIC',b.get('diagnostics'));self.assertEqual(len(b['measurements']),10);self.assertEqual(b['diagnostics'],[]);self.assertNotEqual(a['source_sha256'],b['source_sha256']);self.assertEqual(b['network_calls'],0);self.assertEqual(b['runtime_llm_calls'],0)
        png=base64.b64decode(b['preview_png_base64']);self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'));self.assertEqual(hashlib.sha256(png).hexdigest(),b['preview_sha256']);print('ACTUAL_DESIGN',json.dumps({'before':a['status'],'after':b['status'],'before_source':a['source_sha256'],'after_source':b['source_sha256'],'preview_sha256':b['preview_sha256'],'measurements':len(b['measurements']),'network_calls':b['network_calls'],'elapsed_ms':b['elapsed_ms']}))
    def test_flat_css_and_unique_hex_source(self):
        self.assertEqual(unique_color_source({'a.css':css_declarations('p{\n color:#EeE;\n background:#eeeeee;\n}')},'#eeeeee'),('a.css',2))
        self.assertEqual(unique_color_source({'a.css':css_declarations('p{\n color:#eeef;\n}')},'#eeeeee'),('a.css',2))
        self.assertIsNone(unique_color_source({'a.css':css_declarations('p{color:#eee} a{color:#eeeeee}')},'#eeeeee'))
        self.assertIsNone(unique_color_source({'a.css':css_declarations('p{background:#eee}')},'#eeeeee'))
        self.write('index.html','<html><head><link rel="stylesheet" href="styles.css"></head><body><p>fixture</p></body></html>')
        for css in ('a{opacity:0;b{color:red}}','a{color:#eee','a{color:#eee}}','@media screen{a{color:red}}','a{color:#eee}broken','a{color}','a{color:#eee:bad}'):
            with self.subTest(css=css):
                self.write('styles.css',css)
                r=self.s.dispatch('design',{'path':'index.html','style_paths':['styles.css']})
                self.assertEqual(r['status'],'HOLD');self.assertEqual(r['measurements'],[]);self.assertIsNone(r['preview_png_base64']);self.assertEqual(r['network_calls'],0)
    def test_design_rejects_active_markup_and_external_css(self):
        self.write('index.html','<html><body><script>fetch("https://example.test/")</script></body></html>')
        self.assertEqual(self.s.dispatch('design',{'path':'index.html','style_paths':[]})['status'],'HOLD')
        self.write('index.html','<html><head><link rel="stylesheet" href="styles.css"></head><body><p>fixture</p></body></html>');self.write('styles.css','@import "https://example.test/x.css";')
        r=self.s.dispatch('design',{'path':'index.html','style_paths':['styles.css']});self.assertEqual(r['status'],'HOLD');self.assertEqual(r['network_calls'],0);self.assertIsNone(r['preview_png_base64'])
        self.assertEqual(self.s.dispatch('design',{'path':'../secret.html','style_paths':[]})['status'],'REJECT')
if __name__=='__main__':unittest.main(verbosity=2)
