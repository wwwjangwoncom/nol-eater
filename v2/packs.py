"""Signed data-only node packs. Trusted key is supplied independently of the transport."""
from .host import *
from urllib.parse import urlsplit
from urllib.request import ProxyHandler,HTTPRedirectHandler,build_opener

def sign(manifest,key):
    from cryptography.hazmat.primitives.asymmetric import ec,utils
    from cryptography.hazmat.primitives import hashes,serialization
    private=serialization.load_pem_private_key(key,password=None)
    check(isinstance(private.curve,ec.SECP256R1))
    msg=enc(manifest)
    r,s=utils.decode_dss_signature(private.sign(msg.encode(),ec.ECDSA(hashes.SHA256())))
    public=private.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    return dict(manifest=manifest,public=public.hex(),sha256=sha(msg),signature=f'{r:064x}{s:064x}')

def download(url):
    u=urlsplit(url)
    check(u.scheme=='https' and u.netloc==os.environ.get('NOL_PACK_HOST') and not u.username and not u.password,'ORIGIN')
    class Direct(HTTPRedirectHandler):
        def redirect_request(self,*a):return None
    with build_opener(ProxyHandler({}),Direct()).open(url,timeout=15) as r:
        b=r.read(2000001)
        check(len(b)<=2000000)
        return parse(b)

def verify(pack,public):
    check(set(pack)=={'manifest','signature','sha256','public'})
    check(public==pack['public'] and re.fullmatch('[a-f0-9]{130}',public) and re.fullmatch('[a-f0-9]{128}',pack['signature']),'BAD_SIGNATURE')
    digest=call('verify_pack',**pack)
    m=pack['manifest']
    check(set(m)=={'name','nodes'} and re.fullmatch('[a-z][a-z0-9_-]{0,63}',m['name']))
    check(isinstance(m['nodes'],list) and 0<len(m['nodes'])<=20000)
    for n in m['nodes']:
        check(isinstance(n['deps'],list) and len(n['deps'])==len(set(n['deps'])) and re.fullmatch('[A-Za-z0-9_-]{1,96}',n['id']))
        check(set(n)=={'id','value','deps','op'} and n['op'] in ('sha','join','check') and isinstance(n['value'],str))
    call('plan',nodes=m['nodes'])
    return digest

def run(args):
    project=Project('.')
    op=args[0]
    if op in ('install','sign') and not args[1].startswith('https://'):
        call('guard',kind='sha',paths=[args[1]])
    if op=='sign':
        return sign(parse(safe(project.root,args[1]).read_bytes()),sys.stdin.buffer.read(65536))
    reg=project.path('registry.json')
    state=read(reg) if reg.exists() else {}
    if op=='install':
        src,key=args[1:]
        pack=download(src) if src.startswith('https://') else parse(safe(project.root,src).read_bytes())
        digest=verify(pack,key)
        write(project.path('packs/'+digest+'.json'),pack)
        return dict(installed=digest)
    name=args[1]
    check(re.fullmatch('[a-z][a-z0-9_-]{0,63}',name))
    if op=='disconnect':
        return update(reg,state,name,'')
    if op=='connect':digest,key=args[2:]
    else:digest,key=state[name],args[2]
    check(re.fullmatch('[0-9a-f]{64}',digest))
    pack=read(project.path('packs/'+digest+'.json'))
    check(verify(pack,key)==digest and pack['manifest']['name']==name)
    if op=='connect':return update(reg,state,name,digest)
    check(op=='execute')
    from .graph import execute
    return execute(dict(nodes=pack['manifest']['nodes']),project)

def update(reg,state,name,digest):
    result=call('registry',entries=state,name=name,digest=digest,connect=bool(digest))
    write(reg,result)
    return dict(connected=result)
