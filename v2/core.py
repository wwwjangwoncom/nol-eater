import hashlib,json,re,sys
def enc(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def check(b,e='INVALID'):
    if not b: raise ValueError(e)
def core(q):
    op=q['op']
    if op=='init':
        return [{'id':'f'+sha(k)[:16],'path':k,'op':'sha','value':v,'deps':[]} for k,v in sorted(q['files'].items())]
    if op=='lock': return sha(enc(q['manifest']))
    if op=='run':
        n=q['node']
        check(n['op']=='sha')
        return dict(id=n['id'],result=sha(n['value']))
    if op=='bench':
        check(q['before']==q['after'],'DIVERGED')
        return dict(same=True,count=len(q['after']),digest=sha(enc(q['after'])))

    if op=='mcp':
        h=sha(q['text'])
        check(q.get('expected',h)==h,'HASH_MISMATCH')
        return dict(sha256=h)

    if op=='plan':
        nodes=q['nodes']
        deps={n['id']:set(n['deps']) for n in nodes}
        check(len(deps)==len(nodes),'DUPLICATE')
        check(all(d<=deps.keys() for d in deps.values()),'ORPHAN')
        layers=[]
        while deps:
            ready=sorted(k for k,v in deps.items() if not v)
            check(ready,'CYCLE')
            layers.append(ready)
            for k in ready:del deps[k]
            for d in deps.values():d.difference_update(ready)
        return layers
    if op=='eval':
        s=q['value']+''.join(q['inputs'])
        if q['kind']=='fail':raise ValueError('FAULT')
        check(q['kind'] in ('sha','join','check'))
        if q['kind']=='check':check(q['inputs']==[q['value']],'FAULT')
        return sha(s) if q['kind']=='sha' else s

    if op=='trace_localize':
        return next((r['id'] for r in q['steps'] if not r['ok'] or r['expected']!=r['actual']),None)
    if op=='cache_keys':
        return [sha('v2.1:'+enc(r)) for r in q['rows']]
    if op=='prompt.codex_4lang_pack.v1':
        text='BASE '+q['base']+'\nBRANCH '+q['branch']+'\nPROTECT '+','.join(q['protected'])+'\n'+'\n'.join(q['contracts'])+'\nPython JS Rust C++ 4/4 SHA-256 or HOLD\nPrivate Drive + verify download + Notion '+q['db']
        return dict(text=text,sha256=sha(text))
    if op=='demo.visual_gate.v1':
        for device in ('desktop','mobile'):
            for k in ('label_overlaps','clipping_count','console_errors','external_requests','missing_cta'):
                v=q['viewports'][device][k]
                check(type(v)==int and v==0,'VISUAL_FAILURE')
        return 'PASS'
    if op=='community.engage_checklist.v1':
        check(q.get('liked') is True and q.get('replied') is True and (q.get('followed') is True or q.get('followed')=='not_available'),'INCOMPLETE_ENGAGEMENT')
        return 'PASS'
    if op=='deploy.pages_safe.v1':
        for path in q['changed_files']:
            check(re.fullmatch('[A-Za-z0-9_./-]+',path) and not any(v in ('','.','..','.git') for v in path.split('/')) and any(path.startswith(d) and d.endswith('/') for d in q['allowed_paths']),'PROTECTED_PATH_TOUCHED')
        check(q['changed_files'] and q.get('visual_pass') is True,'VISUAL_FAILURE')
        check(q['live_url'].startswith('https://') and q['status']==200 and q['expected_marker'] and q['expected_marker'] in q['body'],'ROLLBACK_REQUIRED')
        return 'PASS'

    if op=='verify_pack':
        from cryptography.hazmat.primitives.asymmetric import ec,utils
        from cryptography.hazmat.primitives import hashes
        msg=enc(q['manifest'])
        check(sha(msg)==q['sha256'],'HASH_MISMATCH')
        try:
            pub=ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),bytes.fromhex(q['public']))
            sig=bytes.fromhex(q['signature'])
            check(len(sig)==64)
            der=utils.encode_dss_signature(int.from_bytes(sig[:32],'big'),int.from_bytes(sig[32:],'big'))
            pub.verify(der,msg.encode(),ec.ECDSA(hashes.SHA256()))
        except Exception:raise ValueError('BAD_SIGNATURE')
        return sha(msg)
    if op=='registry':
        entries=dict(q['entries'])
        if q['connect']:entries[q['name']]=q['digest']
        else:entries.pop(q['name'],None)
        return entries

    if op=='guard':
        for p in q['paths']:
            for t in p.split('/'):
                check(re.fullmatch('[A-Za-z0-9_-][A-Za-z0-9_.-]*',t) and not t.endswith('.') and not re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?',t),'PATH')
        check(q['kind'] in ('sha','join','check'),'DENIED')
        return 'PASS'

    raise ValueError('INVALID')

def answer(q):
    try:return dict(ok=True,value=core(q))
    except Exception as e:
        reason=str(e)
        return dict(ok=False,error=reason if re.fullmatch('[A-Z_]+',reason) else 'INVALID')

if __name__=='__main__':
    for line in sys.stdin.buffer:
        try: out=enc(answer(json.loads(line.decode()))).encode()
        except Exception: out=b'{"error":"INVALID","ok":false}'
        sys.stdout.buffer.write(out+b'\n')
        sys.stdout.buffer.flush()
