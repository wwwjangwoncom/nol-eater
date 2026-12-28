import json,sys,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import notion_chat_room as m
class Room(unittest.TestCase):
 def fixture(self,name):return json.loads((ROOT/"fixtures/notion_chat_room"/(name+".json")).read_text())
 def js(self,d):
  code="import {run,NODE} from './src/cli/notion_chat_room.mjs';try{console.log(JSON.stringify(run(NODE,JSON.parse(process.argv[1]))))}catch(e){process.exit(2)}"
  return subprocess.run(["node","--input-type=module","-e",code,json.dumps(d)],cwd=ROOT,capture_output=True,text=True)
 def test_parity(self):
  for name in ("poll","quiet","post","status"):
   d=self.fixture(name);p=m.run(m.NODE,d);j=self.js(d);self.assertEqual(j.returncode,0,j.stderr);self.assertEqual(p,json.loads(j.stdout))
 def test_cursor_tie(self):
  p=m.run(m.NODE,self.fixture("poll"));self.assertEqual(p["changes"][0]["row"]["page_id"],"page-b");self.assertEqual(p["count"],1)
  self.assertTrue(m.run(m.NODE,self.fixture("quiet"))["quiet"])
 def test_dedup(self):
  d=self.fixture("post");p=m.run(m.NODE,d);d["seen_hashes"]=[p["dedup_sha256"]];p=m.run(m.NODE,d);self.assertTrue(p["duplicate"]);self.assertIsNone(p["payload"]);self.assertEqual(p,json.loads(self.js(d).stdout))
 def test_invalid(self):
  for bad in ("2026-12-28T12:00:00","2026-02-30T12:00:00Z","2026-12-28T12:00:00+14:01"):
   d=self.fixture("post");d["entry"]["timestamp"]=bad
   with self.assertRaises(ValueError):m.run(m.NODE,d)
   self.assertEqual(self.js(d).returncode,2)
 def test_scope(self):
  d=self.fixture("post");d["entry"]["speaker"]="unknown"
  with self.assertRaises(ValueError):m.run(m.NODE,d)
  self.assertEqual(self.js(d).returncode,2)
