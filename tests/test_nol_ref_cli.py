"""Actual NOL reference CLI file, integer contracts, graph format and legacy parity."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'nol.py';SAMPLE=ROOT/'examples/nol-ref/selfhost.nol';INPUT=ROOT/'examples/nol-ref/selfhost-input.synthetic.json'
def call(args,data=None):
    p=subprocess.run([sys.executable,'-B',str(CLI),*args],input=data,capture_output=True)
    return p.returncode,json.loads(p.stdout)
class ActualRefCLI(unittest.TestCase):
    def test_file_compile_run_format_and_nested_attach(self):
        code,c=call(['ref','compile','--source',str(SAMPLE)]);self.assertEqual(code,0)
        code,f=call(['ref','format','--source',str(SAMPLE)]);self.assertEqual(code,0);self.assertEqual(c['graph_sha256'],f['graph_sha256'])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve(strict=True)/'formatted.nol';p.write_text(f['formatted_source'],encoding='utf-8',newline='\n')
            code,r=call(['ref','run','--source',str(p),'--input','-'],INPUT.read_bytes());self.assertEqual(code,0);self.assertEqual(r['graph_sha256'],c['graph_sha256']);self.assertEqual(len(r['executed_aliases']),6);self.assertEqual(r['runtime_llm_calls'],0);self.assertEqual(r['outputs']['qa']['status'],'HOLD')
        code,n=call(['ref','run','--source',str(ROOT/'examples/nol-ref/parent.nol'),'--attach',str(SAMPLE),'--input','-'],INPUT.read_bytes())
        self.assertEqual(code,0,n);self.assertEqual(n['executed_aliases'],['selfhost']);self.assertEqual(n['nested_graph_receipts']['selfhost']['executed_aliases'],['build','delta']);self.assertEqual(n['nested_graph_receipts']['selfhost']['dormant_aliases'],['catalog','index','qa','select']);self.assertEqual(n['outputs'],{'parity':True})
        print('ACTUAL_NOL_CLI',c['graph_sha256'],r['output_sha256'],n['output_sha256'])
    def test_exact_integer_and_invalid_ref(self):
        d=json.loads(INPUT.read_bytes());d['as_of']=0.0
        code,e=call(['ref','run','--source',str(SAMPLE),'--input','-'],json.dumps(d).encode());self.assertEqual(code,2);self.assertIn('epoch_ms',e['error']['message'])
        text=SAMPLE.read_text();lines=text.splitlines();i=next(i for i,x in enumerate(lines) if x.startswith('node '));lines[i]=lines[i][:-64]+'0'*64
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve(strict=True)/'bad.nol';p.write_text('\n'.join(lines),encoding='utf-8')
            code,e=call(['ref','compile','--source',str(p)]);self.assertEqual(code,2);self.assertEqual(e['error']['line'],i+1);self.assertEqual(e['error']['code'],'E_SHA')
    def test_strict_source_rejects_lexical_alias(self):
        # Resolve only our test-owned temp root; user-supplied lexical aliases must remain rejected.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(strict=True);folder=root/'folder';folder.mkdir();source=root/'fixture.nol'
            source.write_bytes(SAMPLE.read_bytes());alias=folder/'..'/source.name
            self.assertEqual(alias.resolve(strict=True),source);self.assertNotEqual(alias.absolute(),source)
            code,rejected=call(['ref','compile','--source',str(alias)])
            self.assertEqual(code,1);self.assertEqual(rejected['error']['code'],'SCHEMA')
            code,accepted=call(['ref','compile','--source',str(source)])
            self.assertEqual(code,0);self.assertEqual(accepted['status'],'COMPILED')
    def test_actual_concurrent_ide_compiler_requests(self):
        import concurrent.futures
        sys.path.insert(0,str(ROOT))
        import nol
        source=SAMPLE.read_text(encoding='utf-8')
        lines=source.splitlines();i=next(i for i,x in enumerate(lines) if x.startswith('node '));lines[i]=lines[i][:-64]+'0'*64
        invalid='\n'.join(lines)
        jobs=[source,invalid]*8
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:r=list(pool.map(nol.ref_analyze,jobs))
        self.assertTrue(all(x['status']=='COMPILED' for x in r[::2]))
        self.assertTrue(all(x['status']=='HOLD' and x['error']['code']=='E_SHA' and x['error']['line']==i+1 for x in r[1::2]))
    def test_immutable_graph_reattach_reuses_child(self):
        sys.path.insert(0,str(ROOT))
        import nol
        from src.cli.nol_ref_parser import compile_source
        from src.cli.nol_ref_catalog import catalog
        from src.cli.nol_ref_runtime import run_graph
        from src.cli.nol_ref_registry import GraphRegistry
        c=catalog(nol.automation_registry());g=compile_source(SAMPLE.read_text(),c);reg=GraphRegistry(c,nol.run)
        ref=reg.attach(g);p=compile_source((ROOT/'examples/nol-ref/parent.nol').read_text(),reg.catalog());data=json.loads(INPUT.read_bytes())
        r=run_graph(p,data,reg.catalog(),reg.execute);self.assertEqual(r['nested_graph_receipts']['selfhost']['executed_aliases'],['build','delta'])
        self.assertEqual(reg.detach(ref['node_id'])['source_sha256'],g['graph_sha256'])
        with self.assertRaises(ValueError):run_graph(p,data,reg.catalog(),reg.execute)
        self.assertEqual(reg.attach(g),ref);r2=run_graph(p,data,reg.catalog(),reg.execute)
        self.assertEqual(r2['output_sha256'],r['output_sha256']);self.assertEqual(r2['nested_graph_receipts']['selfhost']['cached_aliases'],['build','delta']);self.assertEqual(len(p['nodes']),1)
    def test_legacy_run_unchanged(self):
        code,r=call(['run','demo.add_one.v1','--input','{"version":"1.0.0","value":41}']);self.assertEqual(code,0);self.assertEqual(r['result']['value'],42);self.assertEqual(r['result_sha256'],'73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049')
if __name__=='__main__':unittest.main(verbosity=2)
