"""Run from project root. Receipts exclude nondeterministic wall times."""
import sys,os,json,subprocess,tempfile,hashlib,time,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from v2.host import *
PROOF=ROOT/'verification/v2'
def digest(b):return hashlib.sha256(b).hexdigest()
def invoke(args,data=b'',code=0,backend='python',cwd=ROOT):
    p=subprocess.run([sys.executable,ROOT/'nol_v2.py',*args],input=data,capture_output=True,cwd=cwd,
                     env={**os.environ,'NOL_BACKEND':backend},timeout=180)
    assert p.returncode==code,(args,p.stdout[:200],p.stderr[:300])
    return parse(p.stdout)
def parity(qs):
    payload=b''.join(map(raw,qs))
    results={}
    for k,cmd in commands().items():
        p=subprocess.run(cmd,input=payload,capture_output=True,timeout=180)
        assert not p.returncode,(k,p.stderr[:500])
        results[k]=p.stdout.splitlines(keepends=True)
        assert len(results[k])==len(qs),(k,len(results[k]))
    proofs=[]
    for i,q in enumerate(qs):
        lines={k:v[i] for k,v in results.items()}
        assert len(set(lines.values()))==1,(i,q['op'],[(k,b[:200]) for k,b in lines.items()])
        b=lines['python']
        assert b==raw(parse(b))
        proofs.append(dict(op=q['op'],input_sha256=digest(raw(q)),languages={k:dict(exit_code=0,output_sha256=digest(v)) for k,v in lines.items()},ok=parse(b)['ok']))
    return proofs
def p1(tmp):
    (tmp/'예제.txt').write_text('alpha')
    for k in commands():
        assert invoke(['init',tmp],backend=k)['nodes']==1
        assert invoke(['lock',tmp],backend=k)['lock_sha256']
        assert invoke(['run',tmp],backend=k)['results'][0]['result']==sha(sha('alpha'))
        timing=invoke(['bench',tmp],backend=k)
        assert timing['same'] and timing['reused']==1
        print(k,timing)
    (tmp/'예제.txt').write_text('changed')
    assert invoke(['run',tmp],code=2)['error']=='SOURCE_CHANGED'
    files={'예제.txt':sha('alpha'),'abc.txt':sha('123')}
    rows=call('init',files=files)
    return [dict(op='init',files=files),dict(op='lock',manifest=rows),dict(op='run',node=rows[0]),dict(op='bench',before=rows,after=rows)]

def p2(tmp):
    qs=[dict(op='mcp',text='Hello',expected=sha('Hello')),dict(op='mcp',text='a',expected='0'*64)]
    msgs=[('initialize',{}),('tools/list',{})]+[('tools/call',dict(name='nol_sha',arguments=dict(text=q['text'],expected=q['expected']))) for q in [*qs[:1],*qs]]
    data=b''.join(raw(dict(jsonrpc='2.0',method=m,params=p,id=i)) for i,(m,p) in enumerate(msgs))
    for k in commands():
        proc=subprocess.run([sys.executable,'nol_v2.py','mcp','serve'],input=data,capture_output=True,env={**os.environ,'NOL_BACKEND':k},check=True,timeout=20)
        out=list(map(parse,proc.stdout.splitlines()))
        assert out[1]['result']['tools'][0]['name']=='nol_sha'
        assert [json.loads(o['result']['content'][0]['text'])['cache_hit'] for o in out[2:4]]==[False,True]
        assert out[4]['error']['message']=='HASH_MISMATCH'
    return qs
def node(k,v='',deps=(),op='join'):return dict(id=k,value=v,deps=list(deps),op=op)
def sample():return [node('end','!',['a','b']),node('b','B'),node('a','A')]
def p3(tmp):
    nodes=sample()
    graph=raw(dict(nodes=nodes))
    cyclic=[node('a','',['b']),node('b','',['a'])]
    orphan=[node('a','',['missing'])]
    for k in commands():
        a=invoke(['graph','run'],graph,backend=k,cwd=tmp)
        b=invoke(['graph','run','2'],graph,backend=k,cwd=tmp)
        assert a['values']==b['values'] and a['values']['end']=='!AB' and a['layers']==[['a','b'],['end']]
        assert invoke(['graph','run'],raw(dict(nodes=cyclic)),2,k,tmp)['error']=='CYCLE'
    return [dict(op='plan',nodes=v) for v in (nodes,cyclic,orphan,nodes+nodes)]+[dict(op='eval',kind='join',inputs=['A','B'],value='!')]


def p4(tmp):
    for k in commands():
        invoke(['graph','run'],raw(dict(nodes=sample())),backend=k,cwd=tmp)
        path=tmp/'.nol-v2/graph.json'
        before=path.read_bytes()
        for data,fault in [(dict(nodes=sample()+[node('broken','',['end'],'fail')]),'broken'),
                           (dict(nodes=sample(),expected={'b':'changed','end':'other'}),'b')]:
            result=invoke(['graph','run','2'],raw(data),2,k,tmp)
            assert result['first_fault']==fault and not result['committed'] and before==path.read_bytes()
    steps=[dict(id='a',ok=True,expected='A',actual='A'),dict(id='b',ok=True,expected='B',actual='x')]
    return [dict(op='trace_localize',steps=steps[:i]) for i in (1,2)]+[dict(op='eval',kind='fail',value='',inputs=[])]
def p5(tmp):
    tests=[(['scan-handoffs'],b''),(['scan-handoffs'],b''),(['record','--stdin'],raw({'title':'test'})),(['export-graph'],b''),(['status'],b'')]
    rows=[dict(op=a[0],ok=True,input_sha256=digest(b),languages={}) for a,b in tests]
    for k in commands():
        work=tmp/k
        (work/'handoffs').mkdir(parents=True)
        (work/'handoffs/file.md').write_bytes(b'# Demo\nstatus: done\n')
        for i,(a,b) in enumerate(tests):
            r=invoke(a,b,backend=k,cwd=work)
            if i==0:assert r['added']==1
            if i==1:assert r['added']==0
            if i==3:assert len(r['graph']['nodes'])==2
            if i==4:assert r['total']==2
            rows[i]['languages'][k]=dict(exit_code=0,output_sha256=digest(raw(r)))
    for r in rows:assert len({v['output_sha256'] for v in r['languages'].values()})==1
    return rows
def p6(tmp):
    nodes=[node('a'+str(i),str(i),op='sha') for i in range(999)]+[node('leaf','',['a0'],'sha')]
    for k in commands():
        wd=tmp/k;wd.mkdir()
        def run():return invoke(['graph','run'],raw(dict(nodes=nodes)),backend=k,cwd=wd)
        assert run()['reused']==0 and run()['reused']==1000
        nodes[0]['value']+='!'
        changed=run()
        assert changed['executed']==['a0','leaf'] and changed['reused']==998
        nodes[-1]['deps']=['a1']
        assert run()['reused']==999
        nodes[-1]['deps']=['a0']
        print(k,'998/1000 + 999/1000')
    return [dict(op='cache_keys',rows=[[n,[]] for n in nodes])]
def p7(tmp):
    from v2.gates import IDS
    m=dict(label_overlaps=0,clipping_count=0,console_errors=0,external_requests=0,missing_cta=0)
    v=dict(op=IDS[1],viewports=dict(desktop=m,mobile=m))
    e=dict(op=IDS[2],platform='forum',liked=True,replied=True,followed='not_available')
    d=dict(op=IDS[3],changed_files=['docs/demo/a.html'],allowed_paths=['docs/demo/'],visual_pass=True,status=200,body='v2',expected_marker='v2',live_url='https://wwwjangwoncom.github.io/nol-eater/')
    qs=[dict(op=IDS[0],base='b705c2e',branch='v2',protected=['main','v1.0'],contracts=['one','two'],db='test'),v,e,d]
    for q in qs:
        assert invoke(['gate',q['op']],raw({k:v for k,v in q.items() if k!='op'}))['ok']
    bad=[dict(e,followed=False),dict(d,changed_files=['docs/demo/../a']),dict(d,status=404),dict(d,body='old')]
    bad.extend(dict(v,viewports=dict(desktop=m,mobile={**m,k:1})) for k in m)
    assert all(not answer(q)['ok'] for q in bad)
    return qs+bad
def p8(tmp):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization,hashes
    from cryptography import x509
    from datetime import datetime,timedelta,timezone
    from http.server import HTTPServer,BaseHTTPRequestHandler
    import ssl,threading
    key=ec.generate_private_key(ec.SECP256R1())
    pem=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    manifest={'name':'demo','nodes':sample()}
    (tmp/'m.json').write_bytes(raw(manifest))
    pack=invoke(['sign','m.json'],pem,cwd=tmp)
    (tmp/'pack.json').write_bytes(raw(pack))
    pub=pack['public'];h=pack['sha256']
    assert h==sha(enc(manifest))
    for k in commands():
        assert invoke(['install','pack.json',pub],backend=k,cwd=tmp)['installed']==h
    assert invoke(['connect','demo',h,pub],cwd=tmp)['connected']['demo']==h
    assert invoke(['execute','demo',pub],cwd=tmp)['values']['end']=='!AB'
    assert not invoke(['disconnect','demo'],cwd=tmp)['connected']
    invoke(['execute','demo',pub],code=2,cwd=tmp)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200);self.end_headers();self.wfile.write(raw(pack))
    server=HTTPServer(('127.0.0.1',0),Handler)
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'localhost')])
    now=datetime.now(timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
          .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]),False)
          .add_extension(x509.BasicConstraints(ca=True,path_length=None),True).sign(key,hashes.SHA256()))
    (tmp/'cert').write_bytes(cert.public_bytes(serialization.Encoding.PEM));(tmp/'key').write_bytes(pem)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(tmp/'cert',tmp/'key')
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host='localhost:'+str(server.server_port)
    try:
        p=subprocess.run([sys.executable,ROOT/'nol_v2.py','install','https://'+host+'/demo',pub],cwd=tmp,
                         capture_output=True,env={**os.environ,'NOL_PACK_HOST':host,'SSL_CERT_FILE':str(tmp/'cert')})
        assert parse(p.stdout).get('installed')==h,p.stdout
    finally:server.shutdown();server.server_close()
    q=dict(op='verify_pack',**pack)
    return [q,dict(q,signature='0'*128),dict(q,sha256='0'*64),dict(op='registry',entries={},connect=True,name='demo',digest=h)]
def p9(tmp):
    bad=['../escape','a/../b','/etc/file','C:/Windows/x','a\\b','file:ads','NUL','a//b','.git/config','%2e%2e/x','x.','./x','con.txt']
    qs=[dict(op='guard',paths=['data/safe.json'],kind='sha')]+[dict(op='guard',paths=[p],kind='sha') for p in bad]
    qs.append(dict(op='guard',paths=['file'],kind='exec'))
    assert all(not answer(x)['ok'] for x in qs[1:])
    for p in bad:invoke(['guard'],raw(dict(paths=[p],kind='sha')),2,cwd=tmp)
    for payload in [dict(nodes=[node('x','',['absent'])]),dict(nodes=[node('x',op='shell')]),dict(nodes=[dict(node('a'),command='not allowed')])]:
        invoke(['graph','run'],raw(payload),2,cwd=tmp)
    invoke(['record','--stdin'],raw(dict(title='orphan',parents=['missing'])),2,cwd=tmp)
    ledger=tmp/'.nol-v2/capture.json'
    ledger.write_bytes(b'{"corrupt":1')
    invoke(['status'],code=2,cwd=tmp)
    assert ledger.read_bytes()==b'{"corrupt":1'
    outside=tmp/'private';outside.write_bytes(b'protected')
    os.link(outside,tmp/'pack.json')
    invoke(['install','pack.json','bad'],code=2,cwd=tmp)
    assert outside.read_bytes()==b'protected'
    print(len(bad)+7,'negative cases rejected')
    return qs
def p10(tmp):
    subprocess.run([sys.executable,'v2/package.py'],check=True)
    package=ROOT/'.git/offline'
    results={}
    for k in commands():
        cmd=['node',package/'nol.cjs'] if k=='js' else [sys.executable,'-I','-S',package/'nol.pyz']
        wd=tmp/k;wd.mkdir()
        def go(args,data):
            p=subprocess.run([*cmd,*args],input=raw(data),capture_output=True,cwd=wd,env={**os.environ,'NOL_BACKEND':k},timeout=60)
            assert p.returncode==0,(p.stdout[:250],p.stderr[:500])
            return p.stdout
        b=go(['graph','run'],dict(nodes=sample()))
        assert parse(b)['values']['end']=='!AB'
        assert parse(go(['record','--stdin'],dict(title='offline')))['total']==1
        results[k]=dict(exit_code=0,output_sha256=digest(b))
    assert len({v['output_sha256'] for v in results.values()})==1
    return [dict(op='offline',languages=results,ok=True,input_sha256=digest(raw(dict(nodes=sample()))))]
def p11(tmp):
    import math,statistics
    roots=[node('s'+str(i),str(i),op='sha') for i in range(500)]
    sinks=[node('t'+str(i),'v',[roots[(i*13+j)%500]['id'] for j in range(20)],'sha') for i in range(500)]
    nodes=roots+sinks
    assert len(nodes)==1000 and sum(len(n['deps']) for n in nodes)==10000
    payload=raw(dict(nodes=nodes))
    def stats(a):
        return dict(mean=statistics.mean(a),minimum=min(a),maximum=max(a),p50=statistics.median(a),
                    p95=sorted(a)[math.ceil(.95*len(a))-1],stddev=statistics.pstdev(a),raw_ms=a)
    report=dict(input_sha256=digest(payload),nodes=1000,edges=10000,pairs=30,unit='ms',workers=1,
                method='CLI wall time with process startup. Cold removes graph state only. Warm reuses it. Two layers of 500. p95 nearest rank. Population standard deviation.',backends={})
    languages={}
    for k in commands():
        wd=tmp/k;wd.mkdir()
        cold=[];warm=[]
        for i in range(30):
            (wd/'.nol-v2/graph.json').unlink(missing_ok=True)
            for hit,a in [(0,cold),(1000,warm)]:
                start=time.perf_counter_ns()
                b=invoke(['graph','run'],payload,backend=k,cwd=wd)
                a.append((time.perf_counter_ns()-start)/1e6)
                assert b['reused']==hit and len(b['values'])==1000
                h=digest(raw(b['values']))
                if not languages or k not in languages:languages[k]=dict(exit_code=0,output_sha256=h)
                assert h==languages[k]['output_sha256']
            if i%5==4:print(k,i+1,flush=True)
        report['backends'][k]=dict(cold=stats(cold),warm=stats(warm),warm_reused=1000)
        write(PROOF/'bench.json',report)
    assert len({r['output_sha256'] for r in languages.values()})==1
    return [dict(op='bench1000',languages=languages,ok=True,input_sha256=digest(payload))]
def p12(tmp):
    import random
    from concurrent.futures import ThreadPoolExecutor
    rng=random.Random(120015)
    queries=[]
    for i in range(5000):
        s=''.join(rng.choice('abZ 한🚀\r\n\t"\\/._012') for _ in range(rng.randrange(1,60)))
        choice=rng.randrange(7)
        if choice==0:q=dict(op='mcp',text=s)
        elif choice==1:q=dict(op='guard',paths=[s],kind=rng.choice(['sha','exec']))
        elif choice==2:q=dict(op='lock',manifest=[{'k':s,'value':rng.randrange(1000000)}])
        elif choice==3:q=dict(op='eval',kind=rng.choice(['sha','join','fail']),inputs=[s[::-1]],value=s)
        elif choice==4:
            count=rng.randrange(1,12)
            q=dict(op='plan',nodes=[node(str(j),s,[str(rng.randrange(count+1))] if rng.random()<0.6 else []) for j in range(count)])
        elif choice==5:q=dict(op='init',files={s:sha(s)})
        else:q=dict(op='cache_keys',rows=[[s,sha(s)]])
        queries.append(q)
    good=raw(dict(op='mcp',text='CRLF')).replace(b'\n',b'\r\n')
    data=b'{"op":"mcp","text":"\xff"}\n{]\n'+good+b''.join(map(raw,queries))
    results={}
    for k,cmd in commands().items():
        p=subprocess.run(cmd,input=data,capture_output=True,timeout=120)
        assert not p.returncode,(k,p.stderr[:150])
        lines=p.stdout.splitlines(keepends=True)
        assert len(lines)==5003 and not parse(lines[0])['ok'] and not parse(lines[1])['ok']
        assert parse(lines[2])['value']['sha256']==sha('CRLF')
        results[k]=dict(exit_code=0,output_sha256=digest(p.stdout))
        if k=='python':
            ref=lines
            assert sum(not parse(b)['ok'] for b in lines)>500
        else:
            for i,b in enumerate(lines):assert ref[i]==b,(i,k,b[:150],ref[i][:150])
    deep=tmp.joinpath(*['long-folder-0123456789']*16)
    deep.mkdir(parents=True)
    assert len(str(deep))>300
    (deep/'파일.txt').write_bytes(b'line\r\n')
    for k in commands():assert invoke(['init',deep],backend=k)['nodes']==1
    wd=tmp/'write';wd.mkdir()
    def add(i):
        return invoke(['record','--stdin'],raw(dict(title='job '+str(i%5))),backend=list(commands())[i%4],cwd=wd)
    with ThreadPoolExecutor(6) as pool:receipts=list(pool.map(add,range(24)))
    assert sum(x['added'] for x in receipts)==5 and invoke(['status'],cwd=wd)['total']==5
    assert not list(wd.rglob('*.tmp'))
    report=dict(op='fuzz',languages=results,ok=True,input_sha256=digest(data),seed=120015,random=5000,
                malformed=2,crlf=1,invalid=sum(not parse(b)['ok'] for b in ref),path_chars=len(str(deep)),
                writers=6,writes=24,unique=5)
    print(report)
    return [report]
def p13(tmp):
    # Re-run earlier tests against final kernels. Keep per-phase historical receipts intact.
    replay=[]
    for number in (1,2,3,4,5,6,7,8,9,10,12):
        with tempfile.TemporaryDirectory(dir=tmp) as d:
            print('replay',number,flush=True)
            qs=globals()['p'+str(number)](Path(d))
            replay.extend(qs if 'languages' in qs[0] else parity(qs))
    replay.extend(read(PROOF/'phase11.json')['receipts'])
    t15=tmp/'legacy.json'
    rust=ROOT/'.git/build/release'
    cpp=ROOT/'.git/bin'
    subprocess.run([sys.executable,'tests/t14_parity.py',rust/'nol-capture.exe',cpp/'capture.exe'],check=True,stdout=subprocess.DEVNULL,timeout=180)
    subprocess.run([sys.executable,'tests/t15_parity.py',rust/'nol-t15.exe',cpp/'t15.exe',t15],check=True,stdout=subprocess.DEVNULL,timeout=180)
    earlier=read(t15)
    assert earlier['status']=='PASS' and len(earlier['qualified'])==5
    for name,langs in earlier['qualified'].items():
        replay.append(dict(op=name,languages=langs,ok=True,input_sha256=next(r['input_sha256'] for r in earlier['cases'] if r['node']==name and r['languages']==langs)))
    seen=set()
    for row in replay:
        if not row['ok']:continue
        expected=row['languages']['python']['output_sha256']
        gate={}
        for k,cmd in dict(python=[sys.executable,'nol.py'],js=['node','nol.mjs'],rust=[rust/'nol-t15.exe'],cpp=[cpp/'t15.exe']).items():
            p=subprocess.run([*cmd,'run','qa.require_4lang_parity.v1','--input','-'],input=raw(dict(languages=row['languages'])),capture_output=True,timeout=30,check=True)
            assert parse(p.stdout)==dict(ok=True,status='PASS',verified=4,output_sha256=expected)
            gate[k]=dict(exit_code=0,output_sha256=digest(p.stdout))
        assert len({v['output_sha256'] for v in gate.values()})==1
        row['gate']=gate
        seen.add(row['op'])
    from v2.gates import IDS
    assert set(IDS+['plan','eval','cache_keys','trace_localize','verify_pack','registry','guard','init','lock','run','bench','mcp','scan-handoffs','record','export-graph','status','offline','bench1000','fuzz'])<=seen
    print('PASS gated',len(seen),'operations',sum(r['ok'] for r in replay),'positive results')
    return replay
def p14(tmp):
    results={}
    for k in commands():
        p=subprocess.run([sys.executable,'examples/v2_examples.py'],capture_output=True,env={**os.environ,'NOL_BACKEND':k},timeout=180)
        assert p.returncode==0,(k,p.stderr[:600])
        report=parse(p.stdout)
        assert report['test_exit']==0 and report['cache_hit'] and report['quarantined']==1 and report['triage']=='retry:503'
        results[k]=dict(exit_code=0,output_sha256=digest(p.stdout))
    assert len({v['output_sha256'] for v in results.values()})==1,results
    return [dict(op='examples',languages=results,ok=True,input_sha256=digest((ROOT/'examples/v2_examples.py').read_bytes()),report=report)]
def p15(tmp):
    from v2.gates import IDS
    p2(tmp)
    standalone=p10(tmp)
    p14(tmp)
    p=ROOT/'.git/offline'
    data=dict(liked=True,replied=True,followed='not_available',platform='test')
    args=dict(node_id=IDS[2],input=data,expected=sha(enc('PASS')))
    requests=[('initialize',{}),('tools/list',{})]+[('tools/call',dict(name='nol_run',arguments=a)) for a in [args,args,dict(args,expected='0'*64)]]
    payload=b''.join(raw(dict(jsonrpc='2.0',id=i,method=m,params=a)) for i,(m,a) in enumerate(requests))
    langs={}
    for k in commands():
        cmd=['node',p/'nol.cjs'] if k=='js' else [sys.executable,'-I','-S',p/'nol.pyz']
        proc=subprocess.run([*cmd,'mcp','serve'],input=payload,capture_output=True,timeout=45,cwd=tmp,
                            env={**os.environ,'NOL_BACKEND':k},check=True)
        out=list(map(parse,proc.stdout.splitlines()))
        assert len(out)==5 and out[-1]['error']['message']=='HASH_MISMATCH'
        assert [json.loads(o['result']['content'][0]['text'])['cache_hit'] for o in out[2:4]]==[False,True]
        langs[k]=dict(exit_code=0,output_sha256=digest(proc.stdout))
    assert len({v['output_sha256'] for v in langs.values()})==1
    report=read(PROOF/'phase13.json')
    assert all('gate' in r for r in report['receipts'] if r['ok'])
    assert digest((ROOT/'src/grader/grader_worker.mjs').read_bytes())=='16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208'
    subprocess.run(['git','diff','--exit-code','b705c2e','--','src/grader','NOL_TASK','docs/demo','frontend'],check=True)
    standalone.append(dict(op='mcp_release',input_sha256=digest(payload),languages=langs,ok=True))
    for r in standalone+read(PROOF/'phase14.json')['receipts']:
        gates={}
        for k,cmd in dict(python=[sys.executable,'nol.py'],js=['node','nol.mjs'],rust=[ROOT/'.git/build/release/nol-t15.exe'],cpp=[ROOT/'.git/bin/t15.exe']).items():
            proc=subprocess.run([*cmd,'run','qa.require_4lang_parity.v1','--input','-'],input=raw(dict(languages=r['languages'])),capture_output=True,check=True)
            assert parse(proc.stdout)['verified']==4
            gates[k]=dict(output_sha256=digest(proc.stdout),exit_code=0)
        assert len({v['output_sha256'] for v in gates.values()})==1
        r['gate']=gates
        if r['op']=='examples':standalone.append(r)
    return standalone

def verify(i):
    with tempfile.TemporaryDirectory() as d:
        qs=globals()['p'+str(i)](Path(d))
        proofs=qs if 'languages' in qs[0] else parity(qs)
        assert any(t['ok'] for t in proofs)
        write(PROOF/f'phase{i:02}.json',dict(status='PASS',phase=i,receipts=proofs))
        print('PASS phase',i,len(qs),'cases x 4')
if __name__=='__main__':
    assert __debug__
    for i in sys.argv[1:]:verify(int(i))
