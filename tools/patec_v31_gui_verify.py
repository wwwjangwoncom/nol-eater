"""Actual local workflow GUI functional test, synthetic plan only."""
import json,re,subprocess,pathlib,urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1]
def test():
 p=subprocess.Popen(['node','nol-workflow-ui.mjs','0'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  origin=json.loads(p.stdout.readline())['url']
  html=urllib.request.urlopen(origin,timeout=10).read().decode()
  csrf=re.search(r'name="nol-csrf" content="([a-f0-9]+)"',html).group(1)
  nodes=json.load(urllib.request.urlopen(origin+'/api/workflow/nodes',timeout=10))
  assert any(x['id']=='p_bench.patec_3way.v1' for x in nodes['nodes'])
  plan={'locale':'en','steps':[{'node_id':'p_bench.patec_3way.v1','input':{'task':'quote','text':'currency=USD;qty=2;unit=1000'}},{'node_id':'p_bench.lead_extract.v1','input':{'text':'intent=buy;machine=rolling_mill;verified=1'}}]}
  req=urllib.request.Request(origin+'/api/workflow/run',data=json.dumps(plan).encode(),headers={'Origin':origin,'Content-Type':'application/json','x-nol-csrf':csrf})
  result=json.load(urllib.request.urlopen(req,timeout=120))
  assert result['status']=='COMPLETED' and len(result['results'])==2 and all(x['backend']=='rust-ffi' for x in result['results'])
  return {'local_gui_http':'PASS','nodes':len(nodes['nodes']),'actual_backend':[x['backend'] for x in result['results']],'labels':[x['result']['value']['label'] for x in result['results']],'sha256':result['result_sha256']}
 finally:p.terminate();p.wait(timeout=10)
if __name__=='__main__':print(json.dumps(test()))

