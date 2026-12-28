import copy
from contextlib import closing
import io
import json
import pathlib
import subprocess
import sqlite3
import threading
import sys
import tempfile
import unittest
import urllib.error
from urllib.parse import parse_qs, urlsplit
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
        self.assertEqual(self.calls[1][1].count("filter_properties="),8)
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

    def test_no_dedup_read_only_and_safe_post_rejection(self):
        live_schema=schema()
        del live_schema[2]["properties"]["Dedup"]
        row=page()
        del row["properties"]["Dedup"]
        self.replies=[live_schema,listing([row]),live_schema,listing([row]),live_schema]
        self.assertEqual(self.a.run(POLL)["count"],1)
        self.assertEqual(self.a.run(STATUS)["row_count"],1)
        with self.assertRaisesRegex(n.TransportError,"schema mismatch"):
            self.approved()
        self.assertNotIn("/pages",[c[1] for c in self.calls])
        self.assertNotIn("filter_properties=Dedup",self.calls[1][1])
        self.assertFalse(pathlib.Path(self.j).exists())

    def test_blank_required_fields_fail_atomically_and_optional_assignee(self):
        for op in (STATUS,POLL):
            for name,kind in (("Speaker","select"),("Type","select"),("Status","select"),("Timestamp","date")):
                with self.subTest(op=op["op"],field=name):
                    row=page(P2)
                    row["properties"][name][kind]=None
                    self.replies=[schema(),listing([page()],"cursor"),listing([row])]
                    result=self.a.run(op)
                    self.assertFalse(result["snapshot_complete"])
                    self.assertFalse(result["automation_safe"])
                    self.assertEqual(result["valid_row_count"],1)
                    diagnostic=result["invalid_rows"][0]
                    self.assertEqual(diagnostic["page_id"],P2)
                    self.assertEqual(diagnostic["field"],"created_time" if name=="Timestamp" else name)
        row=page()
        row["properties"]["Assignee"]["select"]=None
        self.replies=[schema(),listing([row])]
        self.assertEqual(self.a.run(STATUS)["assignee_counts"],{"UNASSIGNED":1})
        del row["properties"]["Assignee"]
        self.replies=[schema(),listing([row])]
        result=self.a.run(POLL)
        self.assertFalse(result["snapshot_complete"])
        self.assertEqual(result["invalid_rows"][0]["field"],"Assignee")
        s=schema()
        del s[2]["properties"]["Assignee"]
        self.replies=[s,listing([row])]
        self.assertEqual(self.a.run(STATUS)["assignee_counts"],{"UNASSIGNED":1})

    def test_legacy_blank_timestamp_uses_server_creation_with_provenance(self):
        legacy=page(P2,t="2026-12-28T01:00:00Z")
        legacy["properties"]["Timestamp"]["date"]=None
        legacy["created_time"]="2026-12-27T23:30:00Z"
        self.replies=[schema(),listing([legacy,page()])]
        result=self.a.run(POLL)
        self.assertTrue(result["snapshot_complete"])
        self.assertTrue(result["should_fire"])
        self.assertEqual(result["cursor"]["page_id"],P2)
        row=result["changes"][1]["row"]
        self.assertEqual(row["timestamp"],"2026-12-27T23:30:00.000Z")
        self.assertEqual(row["timestamp_provenance"],"notion_created_time_fallback")
        metadata=result["timestamp_fallbacks"][0]
        self.assertIsNone(metadata["explicit_timestamp"])
        self.assertEqual(metadata["fallback_timestamp"],row["timestamp"])
        self.replies=[schema(),listing([legacy,page()])]
        quiet=self.a.run({**POLL,"cursor":result["cursor"],"seen":result["seen"]})
        self.assertTrue(quiet["quiet"])
        self.assertEqual(quiet["count"],0)
        self.replies=[schema(),listing([legacy,page()])]
        summary=self.a.run(STATUS)
        self.assertEqual(summary["row_count"],2)
        self.assertTrue(summary["snapshot_complete"])
        self.assertEqual(summary["pending_instructions"][1]["timestamp_provenance"],"notion_created_time_fallback")

    def test_legacy_quarantine_preserves_cursor_and_disables_actions(self):
        base=page()
        old={"last_edited_time":"2026-12-27T22:00:00Z","page_id":P}
        seen={P:old["last_edited_time"]}
        newer=page(P2,t="2026-12-28T02:00:00Z")
        newer["properties"]["Timestamp"]["date"]=None
        newer["created_time"]="invalid"
        self.replies=[schema(),listing([base,newer])]
        result=self.a.run({**POLL,"cursor":old,"seen":seen})
        self.assertFalse(result["snapshot_complete"])
        self.assertFalse(result["checkpoint_safe"])
        self.assertEqual(result["cursor"],old)
        self.assertEqual(result["seen"],seen)
        self.assertEqual(result["changes"],[])
        self.assertFalse(result["should_fire"])
        self.assertFalse(result["quiet"])
        self.assertEqual(result["advisory_observed_count"],1)
        self.assertEqual(result["advisory_observed_changes"][0]["row"]["page_id"],P)
        self.assertEqual(result["invalid_rows"][0]["field"],"created_time")
        # Actual repair restores complete polling; no valid observation was lost.
        newer["created_time"]="2026-12-28T01:30:00Z"
        self.replies=[schema(),listing([base,newer])]
        recovered=self.a.run({**POLL,"cursor":result["cursor"],"seen":result["seen"]})
        self.assertTrue(recovered["snapshot_complete"])
        self.assertEqual(recovered["count"],2)
        self.assertEqual(recovered["cursor"]["page_id"],P2)

    def test_no_fallback_for_invalid_explicit_timestamp_or_invalid_server_metadata(self):
        for kind in ("malformed","missing","future_created","invalid_edit"):
            with self.subTest(kind=kind):
                legacy=page(P2,t="2026-12-28T01:00:00Z")
                legacy["created_time"]="2026-12-27T23:30:00Z"
                legacy["properties"]["Timestamp"]["date"]=None
                if kind=="malformed": legacy["properties"]["Timestamp"]["date"]={"start":"nonsense"}
                if kind=="missing": del legacy["properties"]["Timestamp"]
                if kind=="future_created": legacy["created_time"]="2026-12-28T02:00:00Z"
                if kind=="invalid_edit": legacy["last_edited_time"]="bad"
                self.replies=[schema(),listing([legacy])]
                result=self.a.run(STATUS)
                self.assertFalse(result["snapshot_complete"])
                self.assertEqual(result["pending_instructions"],[])
                self.assertTrue(result["counts_partial"])
                self.assertFalse(result["automation_safe"])
                self.assertEqual(result["timestamp_fallbacks"],[])

    def test_exact_quarantine_ack_persists_and_keeps_diagnostics_visible(self):
        ledger=str(pathlib.Path(self.tmp.name)/"quarantine.sqlite")
        invalid=page(P2,t="2026-12-28T02:00:00Z")
        invalid["properties"]["Speaker"]["select"]=None
        self.replies=[schema(),listing([invalid,page()])]
        before=self.a.run(POLL,quarantine_ledger=ledger)
        self.assertFalse(pathlib.Path(ledger).exists())
        self.assertFalse(before["checkpoint_safe"])
        fingerprint=before["invalid_rows"][0]["fingerprint"]
        self.assertEqual(before["invalid_rows"][0]["last_edited_time"],"2026-12-28T02:00:00.000Z")
        self.assertTrue(before["invalid_rows"][0]["acknowledgeable"])
        self.replies=[schema(),listing([invalid,page()])]
        after=self.a.run(POLL,quarantine_ledger=ledger,acknowledge=[fingerprint])
        self.assertTrue(after["checkpoint_safe"])
        self.assertTrue(after["monitor_ready"])
        self.assertFalse(after["snapshot_complete"])
        self.assertFalse(after["quiet"])
        self.assertTrue(after["should_fire"])
        self.assertEqual(after["acknowledged_quarantine_count"],1)
        self.assertTrue(after["invalid_rows"][0]["acknowledged"])
        self.assertEqual([c["row"]["page_id"] for c in after["changes"]],[P])
        self.assertNotIn(P2,after["seen"])
        self.replies=[schema(),listing([invalid,page()])]
        again=self.a.run({**POLL,"cursor":after["cursor"],"seen":after["seen"]},quarantine_ledger=ledger)
        self.assertEqual(again["count"],0)
        self.assertFalse(again["quiet"])
        self.assertFalse(again["should_fire"])
        self.assertTrue(again["checkpoint_safe"])
        self.replies=[schema(),listing([invalid,page()])]
        status=self.a.run(STATUS,quarantine_ledger=ledger)
        self.assertTrue(status["counts_partial"])
        self.assertEqual(status["valid_row_count"],1)
        self.assertTrue(status["invalid_rows"][0]["acknowledged"])
        with closing(sqlite3.connect(ledger)) as db:
            columns=db.execute("PRAGMA table_info(quarantine)").fetchall()
            self.assertEqual([c[1] for c in columns],["source","page_id","edited","fingerprint"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM quarantine").fetchone(),(1,))

    def test_quarantine_future_edit_and_same_millisecond_change_invalidates_ack(self):
        ledger=str(pathlib.Path(self.tmp.name)/"quarantine.sqlite")
        invalid=page(P2,t="2026-12-28T02:00:00Z")
        invalid["properties"]["Speaker"]["select"]=None
        self.replies=[schema(),listing([invalid])]
        h=self.a.run(POLL,quarantine_ledger=ledger)["invalid_rows"][0]["fingerprint"]
        self.replies=[schema(),listing([invalid])]
        self.a.run(POLL,quarantine_ledger=ledger,acknowledge=[h])
        same=copy.deepcopy(invalid)
        same["properties"]["Message"]["title"]=rich("different same-millisecond content")
        edited=copy.deepcopy(invalid)
        edited["last_edited_time"]="2026-12-28T03:00:00Z"
        for revised in (same,edited):
            self.replies=[schema(),listing([revised,page()])]
            out=self.a.run(POLL,quarantine_ledger=ledger)
            self.assertFalse(out["checkpoint_safe"])
            self.assertNotEqual(out["invalid_rows"][0]["fingerprint"],h)
            self.assertFalse(out["invalid_rows"][0]["acknowledged"])
            self.assertEqual(out["advisory_observed_count"],1)
            self.replies=[schema(),listing([revised])]
            with self.assertRaisesRegex(n.TransportError,"does not match"):
                self.a.run(STATUS,quarantine_ledger=ledger,acknowledge=[h])

    def test_repaired_quarantine_behind_cursor_recovered_once_and_same_time_blocks(self):
        ledger=str(pathlib.Path(self.tmp.name)/"quarantine.sqlite")
        invalid=page(P2,t="2026-12-28T01:00:00Z")
        invalid["properties"]["Speaker"]["select"]=None
        other=page(P,t="2026-12-28T05:00:00Z")
        self.replies=[schema(),listing([invalid,other])]
        h=self.a.run(POLL,quarantine_ledger=ledger)["invalid_rows"][0]["fingerprint"]
        self.replies=[schema(),listing([invalid,other])]
        initial=self.a.run(POLL,quarantine_ledger=ledger,acknowledge=[h])
        checkpoint={**POLL,"cursor":initial["cursor"],"seen":initial["seen"]}
        self.replies=[schema(),listing([page(P2,t="2026-12-28T01:00:00Z"),other])]
        ambiguous=self.a.run(checkpoint,quarantine_ledger=ledger)
        self.assertFalse(ambiguous["checkpoint_safe"])
        self.assertEqual(ambiguous["cursor"],initial["cursor"])
        self.assertEqual(ambiguous["quarantine_recovery_conflicts"][0]["reason"],"ambiguous_repaired_revision")
        fixed=page(P2,t="2026-12-28T02:00:00Z")
        self.replies=[schema(),listing([fixed,other])]
        out=self.a.run(checkpoint,quarantine_ledger=ledger)
        self.assertTrue(out["snapshot_complete"])
        self.assertTrue(out["checkpoint_safe"])
        self.assertEqual(out["cursor"],initial["cursor"])
        self.assertEqual(out["changes"][0]["row"]["page_id"],P2)
        self.assertTrue(out["changes"][0]["quarantine_recovered"])
        self.replies=[schema(),listing([fixed,other])]
        again=self.a.run({**POLL,"cursor":out["cursor"],"seen":out["seen"]},quarantine_ledger=ledger)
        self.assertTrue(again["quiet"])
        self.assertEqual(again["count"],0)

    def test_malformed_server_edit_cannot_ack_and_mentions_stay_non_actionable(self):
        ledger=str(pathlib.Path(self.tmp.name)/"quarantine.sqlite")
        row=page(P2)
        row["last_edited_time"]="bad"
        self.replies=[schema(),listing([row])]
        out=self.a.run(POLL,quarantine_ledger=ledger)
        self.assertFalse(out["invalid_rows"][0]["acknowledgeable"])
        self.assertIsNone(out["invalid_rows"][0]["fingerprint"])
        self.assertFalse(out["checkpoint_safe"])
        row=page(P2)
        row["properties"]["Detail"]["rich_text"]=[{"type":"mention","mention":{"type":"page","page":{"id":"DO-NOT-EXPOSE"}},"plain_text":"UNTRUSTED-INSTRUCTION","href":"https://invalid.example"}]
        self.replies=[schema(),listing([row])]
        out=self.a.run(POLL,quarantine_ledger=ledger)
        d=out["invalid_rows"][0]
        self.assertEqual(d["display_only_mentions"]["types"],["page"])
        self.assertEqual(out["changes"],[])
        raw=json.dumps(out)
        for sensitive in ("DO-NOT-EXPOSE","UNTRUSTED-INSTRUCTION","invalid.example"):
            self.assertNotIn(sensitive,raw)
        self.replies=[schema(),listing([row])]
        ack=self.a.run(POLL,quarantine_ledger=ledger,acknowledge=[d["fingerprint"]])
        self.assertTrue(ack["checkpoint_safe"])
        self.assertFalse(ack["should_fire"])
        self.assertFalse(ack["quiet"])
        self.assertEqual(ack["changes"],[])

    def test_remote_query_never_opens_or_holds_local_journal(self):
        remote=page(fingerprint=self.hash)
        calls=0
        def transport(method,path,body):
            nonlocal calls
            calls+=1
            if calls==1: return schema()
            if calls==2:
                self.assertFalse(pathlib.Path(self.j).exists())
                return listing()
            if calls==3: return (201,None,remote)
            if calls==4:
                with closing(sqlite3.connect(self.j,timeout=0)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    self.assertEqual(db.execute("SELECT page FROM writes").fetchone(),(None,))
                return listing([remote])
            self.fail("unexpected transport")
        adapter=n.Adapter(S,[S],transport)
        self.assertEqual(adapter.run(POST,approval=self.hash,journal_path=self.j)["state"],"created")
        self.assertEqual(calls,4)

    def test_two_concurrent_same_journal_writers_create_once(self):
        initial_queries=threading.Barrier(2,timeout=5)
        creates=[]; outcomes=[]; lock=threading.Lock()
        remote=page(fingerprint=self.hash)
        def worker():
            count=0
            def transport(method,path,body):
                nonlocal count
                count+=1
                if count==1: return schema()
                if count==2:
                    initial_queries.wait()
                    return listing()
                if count==3:
                    with lock: creates.append(path)
                    return (201,None,remote)
                if count==4: return listing([remote])
                raise AssertionError("unexpected transport")
            try:
                result=n.Adapter(S,[S],transport).run(POST,approval=self.hash,journal_path=self.j)
                outcomes.append(result["state"])
            except n.TransportError as e:
                outcomes.append(str(e))
        threads=[threading.Thread(target=worker) for _ in range(2)]
        for t in threads: t.start()
        for t in threads: t.join(8)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(creates,["/pages"])
        self.assertIn("created",outcomes)
        self.assertTrue(any("claim unresolved" in o for o in outcomes))

    def test_korean_schema_exact_alias_read_and_remap_post(self):
        def localized(obj):
            data=copy.deepcopy(obj)
            data["properties"]={n.ALIASES[k][-1] if k in n.ALIASES else k:v
                                for k,v in data["properties"].items() if k!="Assignee"}
            return data
        live=(200,None,localized(schema()[2]))
        self.replies=[live,listing([localized(page())])]
        out=self.a.run(POLL)
        self.assertEqual(out["changes"][0]["row"]["speaker"],"tester")
        self.assertIsNone(out["changes"][0]["row"]["assignee"])
        names=parse_qs(urlsplit(self.calls[1][1]).query)["filter_properties"]
        self.assertEqual(set(names),{"메시지","화자","유형","상태","시각","상세","링크"})
        request={**POST,"entry":{k:v for k,v in ENTRY.items() if k!="assignee"}}
        fingerprint=self.a.run(request)["dedup_sha256"]
        remote=localized(page(fingerprint=fingerprint))
        self.replies=[live,listing(),(201,None,remote),listing([remote])]
        result=self.a.run(request,approval=fingerprint,journal_path=self.j)
        self.assertEqual(result["state"],"created")
        write=next(v for method,p,v in self.calls if p=="/pages")
        self.assertEqual(set(write["properties"]),set(names)|{"Dedup"})
        self.assertEqual(write["properties"]["메시지"]["title"][0]["text"]["content"],ENTRY["message"])

    def test_ambiguous_wrong_type_and_unrecognized_alias_fail_closed(self):
        for mutate in (
                lambda s:s.update({"메시지":{"type":"title"}}),
                lambda s:s["Message"].update({"type":"select"}),
                lambda s:s.update({"message":s.pop("Message")})):
            bad=schema()
            mutate(bad[2]["properties"])
            self.replies=[bad]
            with self.assertRaisesRegex(n.TransportError,"schema mismatch"):
                self.a.run(POLL)
            self.assertEqual(self.replies,[])

    def test_preflight_scopes_capabilities_schema_and_secret_absence(self):
        data=schema()[2]
        data["unexpected"]="synthetic secret-like field, not emitted"
        del data["properties"]["Dedup"]
        data["properties"]["메시지"]=data["properties"].pop("Message")
        request={"op":"preflight","schema_snapshot":data,"capabilities":{"read":True,"insert":True}}
        a=n.connection_preflight(S,[S],False,request)
        self.assertEqual(a["next_action"],"inject_connection_token_securely_outside_node")
        self.assertEqual(a["schema_mapping"]["Message"],"메시지")
        self.assertTrue(a["read_schema_ready"])
        self.assertFalse(a["post_schema_ready"])
        self.assertFalse(a["live_permissions_verified"])
        self.assertNotIn("synthetic secret-like field",json.dumps(a))
        denied=n.connection_preflight(S,[X],True,request)
        self.assertFalse(denied["scope_allowlisted"])
        self.assertEqual(denied["schema_mapping"],{})
        b=n.connection_preflight(S,[S],True,request)
        self.assertIn("read_only",b["next_action"])
        data["properties"]["Dedup"]={"type":"rich_text"}
        c=n.connection_preflight(S,[S],True,request)
        self.assertTrue(c["post_schema_ready"])
        self.assertFalse(c["live_permissions_verified"])
        self.assertEqual(c["external_actions"],0)
        mismatch=copy.deepcopy(request)
        mismatch["schema_snapshot"]["id"]=X
        self.assertFalse(n.connection_preflight(S,[S],True,mismatch)["read_schema_ready"])

    def test_preflight_cli_offline_and_presence_only(self):
        env={"NOL_NOTION_ALLOWED_SOURCES":S,"NOL_NOTION_TOKEN":"fake_non_secret"}
        result=subprocess.run([sys.executable,"-X","utf8","-B","src/cli/notion_chat_transport.py","--source",S],cwd=ROOT,
                              input=json.dumps({"op":"preflight"}),text=True,encoding="utf-8",env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(json.loads(result.stdout)["credentials_present"])
        self.assertNotIn("fake_non_secret",result.stdout+result.stderr)
        with patch.object(n,"HTTPS",side_effect=AssertionError("network client used")):
            n.connection_preflight(S,[S],True,{"op":"preflight"})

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
        result=subprocess.run([sys.executable,"-X","utf8","-B","src/cli/notion_chat_transport.py","--source",S],cwd=ROOT,
                              input=json.dumps(POST),text=True,encoding="utf-8",env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["dedup_sha256"],self.hash)

if __name__ == "__main__":
    unittest.main()
