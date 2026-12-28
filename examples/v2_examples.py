"""Five reproducible integrations in a disposable workspace. No remote requests."""
from pathlib import Path
import json,sys,tempfile,subprocess,hashlib,shutil,os
ROOT=Path(__file__).resolve().parents[1]
def invoke(cwd,args,data=None):
    p=subprocess.run([sys.executable,ROOT/'nol_v2.py',*args],cwd=cwd,
                     input=json.dumps(data,ensure_ascii=False).encode(),capture_output=True,timeout=60,check=True)
    return json.loads(p.stdout)

def graph(folder,nodes):
    return invoke(folder,['graph','run','2'],dict(nodes=nodes))['values']

def n(name,value,op='join',deps=()):
    return dict(id=name,value=value,op=op,deps=list(deps))

def sha(b):return hashlib.sha256(b).hexdigest()

def run(tmp):
    # 1. CI cache with two tracked inputs and a real lock.
    repo=tmp/'repo';repo.mkdir()
    (repo/'a.py').write_bytes(b'assert 2+2==4\n')
    (repo/'ci.txt').write_bytes(b'ready')
    for action in ('init','lock','run'):invoke(repo,[action])
    ci=invoke(repo,['run'])
    assert ci['cache_hit'] and len(ci['results'])==2
    # 2. Duplicate file quarantine. Only the temporary duplicate moves.
    one=tmp/'one.txt';two=tmp/'two.txt'
    one.write_bytes(b'sample');shutil.copyfile(one,two)
    hashes=graph(tmp,[n(p.stem,p.read_text(),'sha') for p in (one,two)])
    if hashes['one']==hashes['two']:
        quarantine=tmp/'quarantine';quarantine.mkdir()
        two.rename(quarantine/two.name)
    assert one.exists() and (quarantine/two.name).read_bytes()==one.read_bytes()
    # 3. Generate a test video, extract a PNG and bind their digests together.
    sys.path.insert(0,str(ROOT/'tools'))
    from t15_pack import ffmpeg
    clip=tmp/'clip.mp4';card=tmp/'card.png'
    base=[ffmpeg(),'-nostdin','-loglevel','error']
    subprocess.run([*base,'-f','lavfi','-i','testsrc2=size=320x180:rate=5','-t','1','-threads','1',clip],check=True)
    subprocess.run([*base,'-i',clip,'-frames:v','1',card],check=True)
    media=graph(tmp,[n('video',sha(clip.read_bytes())),n('image',sha(card.read_bytes())),n('receipt','','sha',['video','image'])])
    assert media['receipt']==sha((media['video']+media['image']).encode())
    # 4. Local HTTP server with a deliberate 503 and a retry classification.
    from http.server import BaseHTTPRequestHandler,HTTPServer
    from http.client import HTTPConnection
    from threading import Thread
    class Response(BaseHTTPRequestHandler):
        def do_GET(self):self.send_response(503);self.end_headers()
        def log_message(self,*args):pass
    with HTTPServer(('127.0.0.1',0),Response) as http:
        t=Thread(target=http.handle_request,daemon=True);t.start()
        client=HTTPConnection(*http.server_address,timeout=5)
        client.request('GET','/health');status=client.getresponse().status
        client.close();t.join(5)
    route=graph(tmp,[n('http',str(status)),n('decision','retry:' if status>=500 else 'accept:','join',['http'])])
    assert route['decision']=='retry:503'
    # 5. Run the known temporary test only. Graph data cannot launch subprocesses.
    code=subprocess.run([sys.executable,'-I','-S',repo/'a.py'],check=True).returncode
    test=graph(tmp,[n('exit',str(code)),n('verified','0','check',['exit'])])
    assert test['verified']=='00'
    return dict(cache_hit=ci['cache_hit'],quarantined=1,media=media['receipt'],triage=route['decision'],test_exit=code)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(run(Path(d)),sort_keys=True,separators=(',',':')))
