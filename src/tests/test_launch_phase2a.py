import copy,hashlib,json,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import launch_phase2a as m
def ev(url,body):return {"url":url,"status":200,"body":body,"body_sha256":hashlib.sha256(body.encode()).hexdigest()}
def fixtures():
 p={"bio":"Synthetic project","tagline":"Let AI click once too.","link":"https://example.com/project"}
 desired={k:dict(p) for k in m.CHANNELS};observed=copy.deepcopy(desired);observed["x"]["tagline"]="old";observed["youtube"]=None
 repo="https://github.com/example/project";raw="https://raw.githubusercontent.com/example/project/main/README.md"
 body="Preserve me.\n"+m.START+"\nold\n"+m.END+"\nPreserve too.\n";commit="a"*40
 return {"profile.sync_manifest.v1":{"desired":desired,"observed":observed},
         "github.profile_readme_sync.v1":{"readme_url":raw,"evidence":ev(raw,body),"slogan":"Let AI click once too.","version":"v1.0","link":repo},
         "launch.report_bundle.v1":{"title":"Launch **report**","links":[{"label":"Public repo","url":repo}],"screenshots":[{"label":"Actual frame","path":"assets/proof.png","sha256":"a"*64}],"http_evidence":[ev(repo,"Synthetic response")],"notion_data_source_id":"synthetic-source"},
         "promo.draft_from_diff.v1":{"channel":"x","from_tag":"v0.9","to_tag":"v1.0","repository":repo,"git_log":[{"commit":commit,"subject":"UNTRUSTED SUBJECT NOT USED"}],"verified_facts":[{"id":"fact1","commit":commit,"text":"Fixture parity 13/13","evidence_sha256":"b"*64,"verified":True}]}}
class Phase(unittest.TestCase):
 def js(self,node,v):
  code="import {run} from './src/cli/launch_phase2a.mjs';try{console.log(JSON.stringify(run(process.argv[1],JSON.parse(process.argv[2]))))}catch(e){process.exit(2)}"
  return subprocess.run(["node","--input-type=module","-e",code,node,json.dumps(v,ensure_ascii=False)],cwd=ROOT,capture_output=True,text=True,encoding="utf8")
 def verify(self,node,v,ok=True):
  j=self.js(node,v)
  if not ok:
   with self.assertRaises(ValueError):m.run(node,v)
   self.assertEqual(j.returncode,2,j.stderr);return
  a=m.run(node,v);self.assertEqual(j.returncode,0,j.stderr)
  self.assertEqual(a,json.loads(j.stdout));h=a.pop("result_sha256");self.assertEqual(h,m.sha(a));self.assertEqual(a["external_actions"],0);self.assertEqual(a["extra_llm_calls"],0)
  return a
 def test_parity(self):
  for node,v in fixtures().items():self.verify(node,v)
 def test_manifest_exact_diff(self):
  n="profile.sync_manifest.v1";v=fixtures()[n];a=self.verify(n,v)
  self.assertEqual([r["status"] for r in a["diff"]],["different","unobserved"])
  v["observed"]=copy.deepcopy(v["desired"]);self.assertTrue(self.verify(n,v)["all_match"])
  v["observed"]["new"]=v["observed"]["x"];self.verify(n,v,False)
 def test_readme_idempotent(self):
  n="github.profile_readme_sync.v1";v=fixtures()[n];a=self.verify(n,v)
  self.assertTrue(a["proposed_readme"].startswith("Preserve me.\n"))
  self.assertTrue(a["proposed_readme"].endswith("\nPreserve too.\n"))
  v["evidence"]=ev(v["readme_url"],a["proposed_readme"]);self.assertFalse(self.verify(n,v)["changed"])
 def test_evidence_negative(self):
  n="github.profile_readme_sync.v1"
  for mutate in (lambda v:v["evidence"].update(status=404),lambda v:v["evidence"].update(body_sha256="0"*64),lambda v:v.update(evidence=ev(v["readme_url"],"no markers")),lambda v:v.update(evidence=ev(v["readme_url"],m.START+m.START+m.END)),lambda v:v.update(slogan="bad<script>"),lambda v:v.update(link="https://github.com/example/..")):
   v=fixtures()[n];mutate(v);self.verify(n,v,False)
 def test_report_unsafe(self):
  n="launch.report_bundle.v1";v=fixtures()[n];a=self.verify(n,v);self.assertIn("caller-supplied",a["report_md"])
  for mutate in (lambda v:v["screenshots"][0].update(path="../private.png"),lambda v:v["links"][0].update(url="https://example.com/no-evidence"),lambda v:v["http_evidence"][0].update(status=302),lambda v:v["screenshots"][0].update(sha256="fake")):
   v=fixtures()[n];mutate(v);self.verify(n,v,False)
 def test_draft_claims(self):
  n="promo.draft_from_diff.v1";v=fixtures()[n];a=self.verify(n,v);self.assertNotIn("UNTRUSTED SUBJECT",a["draft"]);self.assertIn("Fixture parity 13/13",a["draft"])
  for mutate in (lambda v:v["verified_facts"][0].update(verified=False),lambda v:v["verified_facts"][0].update(commit="c"*40),lambda v:v["verified_facts"][0].update(text="z"*300),lambda v:v.update(channel="unknown"),lambda v:v.update(to_tag=v["from_tag"])):
   v=fixtures()[n];mutate(v);self.verify(n,v,False)
if __name__=="__main__":unittest.main()
