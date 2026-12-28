import copy
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import notion_chat_transport as n

S = "4aafff38-2a24-4ee8-aaaa-0a00ddd10100"
X = "abbbff38-2a24-4ee8-aaaa-0a00ddd10100"
P = "4aafff38-2a24-4ee8-aaaa-0a00ddd10101"
P2 = "4aafff38-2a24-4ee8-aaaa-0a00ddd10102"
ENTRY = {"speaker":"tester","type":"지시","status":"대기","timestamp":"2026-12-28T00:00:00Z",
         "message":"Synthetic test","detail":"","link":None,"assignee":"test-b"}
POST = {"op":"post","speakers":["tester","test-b"],"entry":ENTRY}
POLL = {"op":"poll","speakers":POST["speakers"],"cursor":None}
STATUS = {"op":"status","speakers":POST["speakers"]}

def rich(t): return [{"type":"text","plain_text":t}] if t else []

def page(pid=P, source=S, t="2026-12-28T00:00:00Z", fingerprint=""):
    return {"id":pid,"object":"page","parent":{"type":"data_source_id","data_source_id":source},
            "last_edited_time":t,"properties":{"Message":{"title":rich(ENTRY["message"])},
             "Speaker":{"select":{"name":"tester"}},"Type":{"select":{"name":"지시"}},
             "Status":{"select":{"name":"대기"}},"Timestamp":{"date":{"start":ENTRY["timestamp"]}},
             "Detail":{"rich_text":[]},"Link":{"url":None},"Dedup":{"rich_text":rich(fingerprint)},
             "Assignee":{"select":{"name":"test-b"}}}}

def listing(results=(),cursor=None,**kwargs):
    return (200,None,{"object":"list","results":list(results),"has_more":bool(cursor),"next_cursor":cursor,**kwargs})

def schema():
    fields={k:{"type":v} for k,v in n.SCHEMA.items()}
    fields["Assignee"]={"type":"select"}
    for k, v in (("Speaker","tester"),("Type","지시"),("Status","대기"),("Assignee","test-b")):
        fields[k]["select"]={"options":[{"name":v}]}
    return (200,None,{"id":S,"object":"data_source","properties":fields})

class Transport(unittest.TestCase):
    def setUp(self):
        self.calls=[];self.replies=[];self.sleeps=[]
        self.a=n.Adapter(S,[S],self.fake,self.sleeps.append)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.j=str(pathlib.Path(self.tmp.name)/"writer.sqlite")
        self.hash=self.a.run(POST)["dedup_sha256"]

    def fake(self,method,path,body):
        self.calls.append((method,path,copy.deepcopy(body)))
        self.assertTrue(self.replies,"unexpected I/O")
        return self.replies.pop(0)

    def approved(self):
        return self.a.run(POST,approval=self.hash,journal_path=self.j)

    def test_poll_pagination_cursor_and_same_time_order(self):
        self.replies=[schema(),listing([page(P2)],"opaque-A"),listing([page()])]
        first=self.a.run(POLL)
        self.assertEqual([c["row"]["page_id"] for c in first["changes"]],[P,P2])
        self.assertEqual(first["cursor"]["page_id"],P2)
        self.assertEqual(self.calls[1][1].count("filter_properties="),9)
        self.assertEqual(self.calls[2][2]["start_cursor"],"opaque-A")
        self.replies=[schema(),listing([page(),page(P2)])]
        second=self.a.run({**POLL,"cursor":first["cursor"],"seen":first["seen"]})
        self.assertTrue(second["quiet"])

    def test_status_and_retry_after(self):
        self.replies=[(429,"2",None),schema(),listing([page()])]
        out=self.a.run(STATUS)
        self.assertEqual(out["assignee_counts"],{"test-b":1})
        self.assertEqual(self.sleeps,[2])

    def test_preview_wrong_approval_allowlist_and_untrusted_approval(self):
        self.assertEqual(self.a.run(POST)["state"],"preview")
        with self.assertRaisesRegex(n.TransportError,"exact post"):
            self.a.run(POST,approval="a"*64,journal_path=self.j)
        with self.assertRaisesRegex(n.TransportError,"allowlisted"):
            n.Adapter(S,[X],self.fake)
        with self.assertRaises(ValueError):
            self.a.run({**POST,"approval":self.hash})
        self.assertEqual(self.calls,[])

    def test_preflight_blocks_bad_schema_and_option(self):
        wrong=schema()
        wrong[2]["properties"]["Dedup"]["type"]="select"
        self.replies=[wrong]
        with self.assertRaisesRegex(n.TransportError,"schema mismatch"):
            self.approved()
        wrong=schema()
        wrong[2]["properties"]["Speaker"]["select"]["options"]=[]
        self.replies=[wrong]
        with self.assertRaisesRegex(n.TransportError,"not preconfigured"):
            self.approved()
        self.assertFalse(pathlib.Path(self.j).exists())

    def test_post_remote_dedup_and_write_verification(self):
        remote=page(fingerprint=self.hash)
        self.replies=[schema(),listing(),(201,None,remote),listing([remote])]
        self.assertEqual(self.approved()["page_id"],P)
        self.assertEqual([c[1] for c in self.calls].count("/pages"),1)
        self.assertEqual(self.calls[-1][2]["filter"],{"property":"Dedup","rich_text":{"equals":self.hash}})
        self.replies=[schema(),listing([remote])]
        self.assertEqual(self.approved()["state"],"duplicate")
        self.assertEqual([c[1] for c in self.calls].count("/pages"),1)

    def test_post_429_no_retry_or_repeat_and_reconcile_later(self):
        self.replies=[schema(),listing(),(429,"5",None)]
        with self.assertRaisesRegex(n.TransportError,"outcome not verified"):
            self.approved()
        self.replies=[schema(),listing()]
        with self.assertRaisesRegex(n.TransportError,"claim unresolved"):
            self.approved()
        self.assertEqual(self.sleeps,[])
        self.assertEqual([c[1] for c in self.calls].count("/pages"),1)
        self.replies=[schema(),listing([page(fingerprint=self.hash)])]
        self.assertEqual(self.approved()["state"],"duplicate")

    def test_remote_pagination_invalidates_entire_snapshot(self):
        self.replies=[schema(),listing([page()],cursor="a"),listing([page(P2)],cursor="a")]
        with self.assertRaisesRegex(n.TransportError,"invalid Notion pagination cursor"):
            self.a.run(POLL)
        self.replies=[schema(),listing([page(source=X)])]
        with self.assertRaisesRegex(n.TransportError,"outside allowed"):
            self.a.run(STATUS)
        self.replies=[schema(),listing(request_status={"type":"incomplete","incomplete_reason":"query_result_limit_reached"})]
        with self.assertRaisesRegex(n.TransportError,"incomplete"):
            self.a.run(POLL)

    def test_https_mock_pinned_headers_and_no_redirect(self):
        synthetic="ntn_fake_never_live"
        with patch.object(n,"build_opener") as create:
            client=n.HTTPS(synthetic)
            self.assertIsInstance(create.call_args.args[1],n.NoRedirect)
            error=urllib.error.HTTPError(n.ORIGIN+"/pages", 302, "do not follow",
                                         {"Location":"https://example.invalid"}, io.BytesIO(b""))
            create.return_value.open.side_effect=error
            self.assertEqual(client("POST","/pages",{}),(302,None,None))
            request=create.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,"https://api.notion.com/v1/pages")
            self.assertEqual(request.get_header("Authorization"),"Bearer "+synthetic)
            self.assertEqual(request.get_header("Notion-version"),n.VERSION)

    def test_cli_preview_needs_no_token(self):
        env={"NOL_NOTION_ALLOWED_SOURCES":S}
        result=subprocess.run([sys.executable,"src/cli/notion_chat_transport.py","--source",S],cwd=ROOT,
                              input=json.dumps(POST),text=True,env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["dedup_sha256"],self.hash)

if __name__ == "__main__":
    unittest.main()
