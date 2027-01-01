import hashlib,json,subprocess,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HOST=ROOT/'tools/wave1_capture_reuse.py'
def run(state,cmd,data=None,ok=True):
    start=time.perf_counter_ns()
    p=subprocess.run([sys.executable,'-B',str(HOST),'--state-dir',str(state),cmd],input=json.dumps(data) if data is not None else '',text=True,capture_output=True,encoding='utf8',timeout=40)
    elapsed=(time.perf_counter_ns()-start)/1e6
    if (p.returncode==0)!=ok:raise AssertionError((cmd,p.returncode,p.stdout,p.stderr))
    return json.loads(p.stdout or p.stderr),elapsed

class Proof(unittest.TestCase):
    def test_synthetic_capture_and_links(self):
        with tempfile.TemporaryDirectory() as d:
            state=Path(d)
            plans=[{'node_id':'demo.add_one.v1','input':{'version':'1.0.0','value':41},'expected':42},
                   {'node_id':'demo.double.v1','input':{'version':'1.0.0','value':7},'expected':14},
                   {'node_id':'demo.add_one.v1','input':{'version':'1.0.0','value':-4},'expected':-3}]
            rows=[]
            for p in plans:
                c,cm=run(state,'capture',p);r,rm=run(state,'reuse',p)
                rows.append({'capture':c,'reuse':r,'capture_wall_ms':round(cm,3),'reuse_wall_ms':round(rm,3)})
            wrong=dict(plans[0],expected=99);run(state,'capture',wrong,ok=False)
            g={'group':'sample','nodes':['demo.add_one.v1','demo.double.v1'],'edges':[['demo.add_one.v1','demo.double.v1']]}
            a,_=run(state,'link',dict(g,project='alpha'));b,_=run(state,'link',dict(g,project='beta'))
            print(json.dumps({'capture_rows':rows,'link_a':a,'link_b':b},sort_keys=True))
            self.assertEqual(a["version_sha256"],b["version_sha256"])
            self.assertEqual((a["refcount"],b["refcount"]),(1,2))
            self.assertEqual(len(json.loads((state/"capture.json").read_text("utf8"))),3)
            for row in rows:
                self.assertEqual(row["capture"]["result_sha256"],row["reuse"]["result_sha256"])
                self.assertEqual(row["reuse"]["extra_llm_calls"],0)
            state_file=state/"state.json"; original=state_file.read_bytes()
            store=json.loads(original); graph=store["body"]["graphs"][a["version_sha256"]]
            self.assertEqual(len(graph["nodes"]),2)
            self.assertEqual({n["node_id"] for n in graph["nodes"]},set(g["nodes"]))
            for n in graph["nodes"]:self.assertRegex(n["source_sha256"],r"^[a-f0-9]{64}$")
            run(state,"link",dict(g,project="alpha",edges=[["demo.double.v1","demo.add_one.v1"]]),ok=False)
            run(state,"link",dict(g,project="gamma",edges=g["edges"]+[["demo.double.v1","demo.add_one.v1"]]),ok=False)
            self.assertEqual(state_file.read_bytes(),original)
            # A genuine synthetic host fixture remains in place; no client artifact created.
            host=state/"mock-host";host.mkdir();marker=host/"fixture.txt";marker.write_bytes(b"synthetic remote fixture")
            req={"project":"alpha","group":"sample","plan":plans[0],"approved":True,"version_sha256":a["version_sha256"]}
            remote,ms=run(state,"remote",req)
            self.assertEqual(remote["status"],"LOCAL_MOCK_REMOTE");self.assertEqual(remote["external_remote"],"HOLD_EXTERNAL")
            self.assertEqual(remote["result_sha256"],rows[0]["capture"]["result_sha256"])
            self.assertEqual(remote["materialized_bytes"],0);self.assertEqual(remote["extra_llm_calls"],0)
            self.assertEqual(remote["host_fixture_sha256"],hashlib.sha256(marker.read_bytes()).hexdigest())
            run(state,"remote",dict(req,approved=False),ok=False)
            run(state,"remote",dict(req,version_sha256="0"*64),ok=False)
            d1,_=run(state,"detach",{"project":"alpha","group":"sample"});self.assertEqual(d1["refcount"],1)
            run(state,"remote",req,ok=False)
            r2,_=run(state,"remote",dict(req,project="beta"));self.assertEqual(r2["result_sha256"],remote["result_sha256"])
            d2,_=run(state,"detach",{"project":"beta","group":"sample"});self.assertEqual(d2["refcount"],0)
            retained=json.loads(state_file.read_bytes());self.assertEqual(retained["body"]["graphs"][a["version_sha256"]],graph)
            self.assertEqual(marker.read_bytes(),b"synthetic remote fixture")
            self.assertFalse((state/"fixture.txt").exists())
            # Cache corruption, even with recalculated state envelope, cannot override oracle.
            def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
            def sha(x):return hashlib.sha256(x).hexdigest()
            good=state_file.read_bytes()
            tampered=json.loads(good);tampered["body"]["receipts"]["demo.add_one.v1:41"]["expected"]=43
            tampered["sha256"]=sha(canon(tampered["body"]));state_file.write_bytes(canon(tampered))
            run(state,"reuse",plans[0],ok=False)
            state_file.write_bytes(good);tampered=json.loads(good);r=tampered["body"]["receipts"]["demo.add_one.v1:41"]
            r["source_sha256"]="0"*64;r["evidence_sha256"]=sha(canon({k:v for k,v in r.items() if k!="evidence_sha256"}))
            tampered["sha256"]=sha(canon(tampered["body"]));state_file.write_bytes(canon(tampered))
            run(state,"reuse",plans[0],ok=False)
            state_file.write_bytes(good);run(state,"reuse",plans[0])
            print(json.dumps({"remote":remote,"remote_wall_ms":round(ms,3),"detach":[d1,d2],"negative_cases":8,"fixture_unchanged":True,"graph_retained":True},sort_keys=True))

    def test_explicit_version_upgrade(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);host=root/"mock-host";host.mkdir();(host/"fixture.txt").write_text("synthetic",encoding="utf8")
            g={"group":"shared","nodes":["demo.add_one.v1","demo.double.v1"],"edges":[["demo.add_one.v1","demo.double.v1"]]}
            a,_=run(root,"link",dict(g,project="A"));b,_=run(root,"link",dict(g,project="B"))
            old=a["version_sha256"];self.assertEqual(old,b["version_sha256"])
            update=dict(g,project="B",edges=[["demo.double.v1","demo.add_one.v1"]],expected_version_sha256=old)
            up,_=run(root,"upgrade",update);new=up["version_sha256"]
            self.assertNotEqual(old,new);self.assertEqual((up["previous_refcount"],up["refcount"]),(1,1))
            initial,_=run(root,"status")
            self.assertEqual([x["refcount"] for x in initial["member_refcounts"].values()],[2,2])
            run(root,"upgrade",update,ok=False)
            plan={"node_id":"demo.add_one.v1","input":{"version":"1.0.0","value":41},"expected":42}
            req={"project":"A","group":"shared","plan":plan,"approved":True,"version_sha256":old}
            ar,_=run(root,"remote",req);br,_=run(root,"remote",dict(req,project="B",version_sha256=new))
            self.assertEqual(ar["result_sha256"],br["result_sha256"])
            run(root,"remote",dict(req,project="B"),ok=False)
            d1,_=run(root,"detach",{"project":"B","group":"shared"});self.assertEqual(d1["refcount"],0)
            status,_=run(root,"status")
            self.assertEqual(status["graph_refcounts"],{old:1,new:0})
            self.assertEqual([x["refcount"] for x in status["member_refcounts"].values()],[1,1])
            self.assertEqual(ar["result_sha256"],run(root,"remote",req)[0]["result_sha256"])
            d2,_=run(root,"detach",{"project":"A","group":"shared"});self.assertEqual(d2["refcount"],0)
            final,_=run(root,"status")
            self.assertEqual([x["refcount"] for x in final["member_refcounts"].values()],[0,0])
            state=json.loads((root/"state.json").read_bytes())["body"]
            self.assertEqual(set(state["graphs"]),{old,new})
            self.assertEqual({n["node_id"]:n for n in state["graphs"][old]["nodes"]},{n["node_id"]:n for n in state["graphs"][new]["nodes"]})
            print(json.dumps({"upgrade":up,"old_ref_before":2,"old_and_new_results_match":True,"final_refcounts":{old:0,new:0},"member_identity_preserved":True,"member_refcount_sequence":[2,1,0],"negative_cases":2}))
if __name__=='__main__':unittest.main()
