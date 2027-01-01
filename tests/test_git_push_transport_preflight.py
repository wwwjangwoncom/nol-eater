import json, pathlib, subprocess, sys, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
NODE="git.push_transport_preflight.v1"
FIXTURE={"host":"github.com","owner_approved_one_retry":True,"https_tls_verified":True,"auth_verified":True,"repo_push_permission":True,"workflow_scope_required":True,"workflow_scope_present":True,"read_get_ok":True,"force_requested":False,"last_push_http_status":401,"failure_stage":"send-pack-post","pack_estimated_bytes":2668436,"default_post_buffer_bytes":1048576,"transport_retries_used":0,"target_ref_state":"absent","target_ref":"refs/heads/feat/ide-v1-integration","candidate_commit_sha":"053fc4f140601e76c85da931305d4be591e8a2d9"}
def call(x):
    p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run",NODE,"--input","-"],input=json.dumps(x).encode(),capture_output=True,cwd=ROOT)
    return p.returncode,json.loads(p.stdout)
class Test(unittest.TestCase):
    def test_actual_observation_and_reproducibility(self):
        rc,a=call(FIXTURE);self.assertEqual(rc,0);self.assertEqual(a["result"]["value"]["status"],"PLAN_ONLY");self.assertEqual(a["result"]["value"]["command_scoped_flags"],["-c","http.version=HTTP/1.1","-c","http.postBuffer=5242880"]);self.assertEqual(a["extra_llm_calls"],0);self.assertEqual(a["result"]["value"]["external_actions"],0);self.assertEqual(a["result_sha256"],call(FIXTURE)[1]["result_sha256"])
        print("ACTUAL_TRANSPORT_PLAN",json.dumps({"result_sha256":a["result_sha256"],"value":a["result"]["value"]}))
    def test_fail_closed(self):
        for delta in ({"owner_approved_one_retry":False},{"auth_verified":False},{"repo_push_permission":False},{"https_tls_verified":False},{"workflow_scope_present":False},{"read_get_ok":False},{"last_push_http_status":403},{"failure_stage":"unknown"},{"pack_estimated_bytes":1048576},{"pack_estimated_bytes":5242881},{"default_post_buffer_bytes":0},{"transport_retries_used":1},{"target_ref_state":"conflict"},{"target_ref_state":"unknown"},{"force_requested":True}):
            rc,a=call({**FIXTURE,**delta});self.assertEqual(rc,0,delta);self.assertEqual(a["result"]["value"]["status"],"HOLD",delta);self.assertEqual(a["result"]["value"]["command_scoped_flags"],[])
    def test_invalid_schema_and_protected_ref(self):
        for delta in ({"token":"not-allowed"},{"target_ref":"refs/heads/main"},{"target_ref":"refs/heads/feat/../main"},{"pack_estimated_bytes":True},{"host":"example.org"},{"candidate_commit_sha":"unsupported"}):self.assertNotEqual(call({**FIXTURE,**delta})[0],0)
if __name__=="__main__":unittest.main()
