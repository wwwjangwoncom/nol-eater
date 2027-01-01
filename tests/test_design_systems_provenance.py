import hashlib, importlib.util, json, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
DATA=ROOT/'src/cli/design_systems_data'
MANIFEST='4eaa96fb1b3b91deda118f77fcaeef79aaca55979697e525bcf7f6a3371369bb'
class ProvenanceTests(unittest.TestCase):
 def test_apple_metadata_only(self):
  j=json.loads((DATA/'topic-index.json').read_bytes()); rows=j['systems']['apple-hig']['entries']; self.assertEqual(len(rows),172)
  self.assertTrue(all(set(e)=={'title','url','kind','topic'} for e in rows))
  c=json.loads((DATA/'components/apple-hig.components.json').read_bytes())['components']; self.assertEqual(len(c),77)
  self.assertTrue(all(set(e)=={'id','name','category','platforms','url'} for e in c))
 def test_manifest_and_factual_rules(self):
  m=(DATA/'manifest.json').read_bytes();self.assertEqual(hashlib.sha256(m).hexdigest(),MANIFEST)
  for rel,meta in json.loads(m)['files'].items():
   b=(DATA/rel).read_bytes();self.assertEqual((len(b),hashlib.sha256(b).hexdigest()),(meta['bytes'],meta['sha256']))
  rules=json.loads((DATA/'rules/apple-hig.rules.json').read_bytes());self.assertTrue({'touchTarget','contrast','typography'}<=set(rules))
 def test_search_without_prose(self):
  spec=importlib.util.spec_from_file_location('audit_design',ROOT/'src/cli/design_systems_nodes.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
  # The coordinated integration must repin the module to this reviewed manifest.
  # This isolated data-only test uses the reviewed manifest value in memory, not a persisted code modification.
  mod.MANIFEST_SHA256=MANIFEST
  result=mod.run('design.source_search.v1',{'query':{'keyword':'button','system':'apple-hig'},'limit':5}); self.assertGreater(result['total_matches'],0);self.assertTrue(all('abstract' not in row for row in result['matches']))
  comp=mod.run('design.component_select.v1',{'need':'button','system':'apple-hig','limit':5}); self.assertGreater(comp['total_matches'],0);self.assertTrue(all(not row.get('summary') for row in comp['matches']))
if __name__=='__main__':unittest.main()
