import hashlib,json,math,re,sys
MAX_SAFE_INT=9007199254740991
def enc(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def check(b,e='INVALID'):
    if not b: raise ValueError(e)
def check_scalar(s):
    check(type(s) is str)
    for ch in s:
        if 0xD800<=ord(ch)<=0xDFFF: raise ValueError('INVALID')
def canon_v1(x):
    if x is None: return 'null'
    if type(x) is bool: return 'true' if x else 'false'
    if type(x) is int:
        check(-MAX_SAFE_INT<=x<=MAX_SAFE_INT)
        return str(x)
    if type(x) is float:
        check(math.isfinite(x) and x.is_integer())
        n=int(x)
        check(-MAX_SAFE_INT<=n<=MAX_SAFE_INT)
        return str(n)
    if type(x) is str:
        check_scalar(x)
        return json.dumps(x,ensure_ascii=False)
    if type(x) is list:
        return '['+','.join(canon_v1(v) for v in x)+']'
    if type(x) is dict:
        items=[]
        for k in sorted(x.keys()):
            check_scalar(k)
            items.append(json.dumps(k,ensure_ascii=False)+':'+canon_v1(x[k]))
        return '{'+','.join(items)+'}'
    raise ValueError('INVALID')
def eval_frame_v1(val,inputs):
    check(type(val) is str and type(inputs) is list and all(type(x) is str for x in inputs))
    vb=val.encode('utf-8')
    parts=[b'NOL-EVAL-SHA-FRAME-V1:',f'{len(vb)}:'.encode('ascii'),vb,f'{len(inputs)}:'.encode('ascii')]
    for x in inputs:
        xb=x.encode('utf-8')
        parts.append(f'{len(xb)}:'.encode('ascii'))
        parts.append(xb)
    return hashlib.sha256(b''.join(parts)).hexdigest()
def core(q):
    op=q['op']
    if op=='init':
        return [{'id':'f'+sha(k)[:16],'path':k,'op':'sha','value':v,'deps':[]} for k,v in sorted(q['files'].items())]
    if op=='canonical.v1':
        check('value' in q)
        c=canon_v1(q['value'])
        return dict(canonical=c,sha256=sha(c))
    if op=='lock':
        if 'canonical_version' in q:
            check(q['canonical_version']=='v1')
            return sha(canon_v1(q['manifest']))
        return sha(enc(q['manifest']))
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
        adj={}
        indeg={}
        for k,ds in deps.items():
            indeg[k]=len(ds)
            for d in ds:
                check(d in deps,'ORPHAN')
                adj.setdefault(d,[]).append(k)
        ready=sorted(k for k,deg in indeg.items() if deg==0)
        layers=[]
        visited=0
        while ready:
            layers.append(ready)
            visited+=len(ready)
            nxt=[]
            for u in ready:
                for v in adj.get(u,()):
                    indeg[v]-=1
                    if indeg[v]==0:
                        nxt.append(v)
            ready=sorted(nxt)
        check(visited==len(deps),'CYCLE')
        return layers
    if op=='eval':
        if 'hash_version' in q:
            check(q['hash_version']=='framed-v1')
            check(type(q.get('value')) is str and type(q.get('inputs')) is list and all(type(x) is str for x in q['inputs']))
            if q['kind']=='fail':raise ValueError('FAULT')
            check(q['kind'] in ('sha','join','check'))
            if q['kind']=='check':check(q['inputs']==[q['value']],'FAULT')
            if q['kind']=='sha':return eval_frame_v1(q['value'],q['inputs'])
            return q['value']+''.join(q['inputs'])
        s=q['value']+''.join(q['inputs'])
        if q['kind']=='fail':raise ValueError('FAULT')
        check(q['kind'] in ('sha','join','check'))
        if q['kind']=='check':check(q['inputs']==[q['value']],'FAULT')
        return sha(s) if q['kind']=='sha' else s

    if op=='trace_localize':
        return next((r['id'] for r in q['steps'] if not r['ok'] or r['expected']!=r['actual']),None)
    if op=='cache_keys':
        if 'canonical_version' in q:
            check(q['canonical_version']=='v1')
            return [sha('v2.1:'+canon_v1(r)) for r in q['rows']]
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

def strict_pairs(pairs):
    obj={}
    for k,v in pairs:
        if k in obj: raise ValueError('INVALID')
        obj[k]=v
    return obj
def reject_constant(_): raise ValueError('INVALID')

def parse_wire(raw):
    q=json.loads(raw,object_pairs_hook=strict_pairs,parse_constant=reject_constant)
    if isinstance(q,dict) and (q.get('op')=='canonical.v1' or 'canonical_version' in q):
        from decimal import Decimal
        def exact(token):
            n=Decimal(token)
            check(n.is_finite() and abs(n)<=MAX_SAFE_INT and n==n.to_integral_value())
            return 0
        json.loads(raw,parse_int=exact,parse_float=exact,object_pairs_hook=strict_pairs,parse_constant=reject_constant)
    return q

if __name__=='__main__':
    for line in sys.stdin.buffer:
        try: out=enc(answer(parse_wire(line.decode()))).encode()
        except Exception: out=b'{"error":"INVALID","ok":false}'
        sys.stdout.buffer.write(out+b'\n')
        sys.stdout.buffer.flush()
