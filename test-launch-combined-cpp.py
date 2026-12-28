#!/usr/bin/env python3
"""Verify native pinned dispatch against release and three frozen launch oracle roots."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src/cli"))
import automation_native_cpp as cpp
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def sha(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def check(node,d,a,ok=True):
    try:r=cpp.run(node,d)
    except cpp.CppAutomationError as ex:
        assert not ok and ex.code=="SCHEMA",(node,ex.code);return
    assert ok and r["result"]["value"]==a and r["result_sha256"]==sha(a) and r["backend"]=="cpp-automation" and r["extra_llm_calls"]==0,(node,r)
def main():
    p=argparse.ArgumentParser();p.add_argument("--phase2a",type=Path,required=True);p.add_argument("--phase2b",type=Path,required=True);p.add_argument("--publish",type=Path,required=True);p.add_argument("--meta",type=Path,required=True);p.add_argument("--phase1",type=Path,required=True);args=p.parse_args()
    a,b,c=[i.resolve() for i in (args.phase2a,args.phase2b,args.publish)]
    fixtures={k:ROOT/"fixtures/automation_priority"/(f+".json") for k,f in {"notion.poll_diff.v1":"notion","radar.metrics_diff.v1":"radar","mail.triage_filter.v1":"mail","slack.thread_diff.v1":"slack"}.items()}
    fixtures.update({p.stem:p for p in (ROOT/"fixtures/automation_secondary").glob("*.json")});fixtures["notion.chat_room.v1"]=ROOT/"fixtures/notion_chat_room/poll.json";fixtures["promo.idea_capture.v1"]=ROOT/"fixtures/promo_idea_capture/synthetic.json"
    tested=set(fixtures)
    for node,f in fixtures.items():
        d=json.loads(f.read_text())
        r=subprocess.run([sys.executable,str(ROOT/"nol.py"),"run",node,"--input",f.read_text()],capture_output=True,text=True,timeout=20,check=True)
        check(node,d,json.loads(r.stdout)["result"]["value"]);check(node,[],None,False)
    quiet=cpp.run("notion.chat_room.v1",json.loads((ROOT/"fixtures/notion_chat_room/quiet.json").read_text()));assert quiet["result"]["value"]["quiet"]
    phase_a=load(a/"src/cli/launch_phase2a.py","a")
    afiles=sorted((a/"fixtures/launch_phase2a").glob("*.json"))
    for f in afiles:
        node=f.stem;d=json.loads(f.read_text());check(node,d,phase_a.run(node,d));check(node,[],None,False);tested.add(node)
    # Reuse the exact phase2b oracle's case construction, without executing its test runner.
    script=b/"src/tests/test_launch_phase2b.py"
    namespace={"__file__":str(script)}
    exec(compile(script.read_text().split("assert nodes.run(nodes.MONITOR,t)")[0],str(script),"exec"),namespace)
    mod=namespace["nodes"];bcases=namespace["cases"]
    for node,d,status,ok in bcases:
        try:r=mod.run(node,d)
        except ValueError:r=None
        assert (r is not None)==ok
        check(node,d,r,ok);tested.add(node)
    phase_c=load(c/"src/cli/launch_publish.py","c")
    cv=json.loads((c/"fixtures/launch_publish/vectors.json").read_text())
    known={r["name"]:r["sha256"] for r in json.loads((c/"fixtures/launch_publish/results.json").read_text())["cases"]}
    for case in cv:
        node,d=case["node"],case["data"];known_hash=known[case["name"]]
        try:r=phase_c.run(node,d)
        except ValueError:r=None
        assert (None if r is None else r["result_sha256"])==known_hash
        check(node,d,r,r is not None);tested.add(node)
    # ETA original suite, replace only transport with pinned native adapter.
    eta=load(a/"src/tests/test_launch_eta_progress.py","eta_tests")
    import unittest
    class PinnedETA(eta.ETA):
        count=0
        def parity(self,v,valid=True):
            PinnedETA.count+=1
            try:r=eta.eta.run(eta.NODE,v)
            except ValueError:r=None
            assert (r is not None)==valid
            check(eta.NODE,v,r,valid)
            return r
    result=unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(PinnedETA))
    assert result.wasSuccessful()
    tested.add(eta.NODE)
    # Meta original case definitions, using pinned adapter not separate compiled transport.
    script=args.meta.resolve()/"src/tests/test_launch_meta_nudge.py"
    scope={"__file__":str(script)}
    exec(compile(script.read_text().split("runner=")[0],str(script),"exec"),scope)
    for patch,route in scope["cases"]:
        data={**scope["base"],**patch}
        try:r=scope["n"].run(scope["n"].NODE,data)
        except ValueError:r=None
        assert (r is not None)==(route is not None)
        if r is not None:assert r["route"]==route
        check(scope["n"].NODE,data,r,r is not None)
    tested.add(scope["n"].NODE)
    phase1=args.phase1.resolve()
    mod=load(phase1/"src/cli/launch_phase1.py","phase1_oracle")
    vectors=json.loads((phase1/"src/tests/launch_phase1_vectors.json").read_text())
    for case in vectors:
        node,data=case["node_id"],case["input"]
        try:r=mod.run(node,data)
        except (ValueError,TypeError):r=None
        assert (r is None)==(case["expected_status"]=="reject")
        if r is not None:
            assert r["status"]==case["expected_status"]
            assert all(r[k]==v for k,v in case["expected_fields"].items())
        check(node,data,r,r is not None);tested.add(node)
    assert tested==cpp.SUPPORTED_IDS
    print(canon({"status":"PASS","legacy_nodes":len(fixtures),"legacy_positive":len(fixtures),"legacy_negative":len(fixtures),"legacy_quiet":True,"phase2a_cases":len(afiles)*2,"phase2b_cases":len(bcases),"publish_cases":len(cv),"eta_cases":PinnedETA.count,"meta_cases":len(scope["cases"]),"phase1_cases":len(vectors),"total_nodes":len(tested),"source_pin_count":len(cpp.SOURCE_PINS),"source_sha256":cpp.source_digest(),"binary_sha256":hashlib.sha256(cpp.paths()[0].read_bytes()).hexdigest(),"external_actions":0,"extra_llm_calls":0}))
if __name__=="__main__":main()
