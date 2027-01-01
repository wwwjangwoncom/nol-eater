"""Common capability boundary. All computation goes to the selected kernel."""
import os,sys,json,time,hashlib,subprocess,tempfile,contextlib,stat,re
from pathlib import Path
from .core import answer,enc,check,sha

ROOT=Path(__file__).resolve().parents[1]
CACHE_SCHEMA="nol-v2-cache-env/1"
def cache_environment():
    from v3.envfp import fingerprint
    return fingerprint()["sha256"]
def cache_receipt(environment):
    """Opt-in operational receipt; default stdout retains cross-backend parity."""
    return dict(cache_schema=CACHE_SCHEMA,environment_sha256=environment) if os.getenv("NOL_CACHE_RECEIPT")=="1" else {}
def commands(root=ROOT):
    return {'python':[sys.executable,'-I',root/'v2/core.py'],'js':['node',root/'v2/core.cjs'],
            'rust':[root/'.git/build/release/nol-v2.exe'],'cpp':[root/'.git/bin/core.exe']}

def raw(x):return (enc(x)+'\n').encode()

def parse(b):
    def unique(pairs):
        d=dict(pairs)
        check(len(d)==len(pairs))
        return d
    check(len(b)<=64000000)
    x=json.loads(b.decode('utf8'),object_pairs_hook=unique,parse_constant=lambda _:check(False))
    raw(x)
    return x

def batch(queries):
    backend=os.getenv('NOL_BACKEND','python')
    if backend=='python': results=list(map(answer,queries))
    else:
        p=subprocess.run(commands()[backend],input=b''.join(map(raw,queries)),capture_output=True,check=True,timeout=180)
        results=[parse(line) for line in p.stdout.splitlines()]
    check(len(results)==len(queries))
    for row in results:
        if not row['ok']:raise ValueError(row['error'])
    return [r['value'] for r in results]

def call(op,**kwargs):return batch([dict(op=op,**kwargs)])[0]

def safe(base,rel):
    check(isinstance(rel,str) and len(rel)<=16000 and '\\' not in rel and ':' not in rel and '\0' not in rel,'PATH')
    p=base
    for token in rel.split('/'):
        check(token not in ('','.','..','.git') and not token.endswith((' ','.')) and not re.fullmatch(r'(?i)(con|aux|nul|prn|com\d|lpt\d)(\..*)?',token),'PATH')
        p=p/token
        if os.path.lexists(p):
            s=p.lstat()
            check(not p.is_symlink() and not getattr(s,'st_file_attributes',0)&1024 and (stat.S_ISDIR(s.st_mode) or (stat.S_ISREG(s.st_mode) and s.st_nlink==1)),'PATH')
    check(p.resolve().is_relative_to(base.resolve()),'PATH')
    return p

def write(path,x):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        try:
            f.write(raw(x));f.flush();os.fsync(f.fileno())
            f.close();os.replace(temp,path)
        finally:temp.unlink(missing_ok=True)

def read(path):
    b=path.read_bytes()
    data=parse(b)
    check(b==raw(data),'CORRUPT')
    return data

class Project:
    def __init__(self,root):
        self.root=Path(root).resolve(strict=True)
        check(self.root.is_dir() and self.root!=Path(self.root.anchor),'PATH')
        self.dir=safe(self.root,'.nol-v2')
    def path(self,name):return safe(self.dir,name)
    def snapshot(self):
        files={}
        for base,dirs,names in os.walk(self.root):
            dirs[:]=[d for d in dirs if d not in ('.git','.nol-v2','node_modules','target','__pycache__')]
            for d in dirs:safe(self.root,(Path(base)/d).relative_to(self.root).as_posix())
            for name in names:
                rel=(Path(base)/name).relative_to(self.root).as_posix()
                if name.lower().endswith(('.pem','.key','.pfx')) or name.startswith('.env') or name=='.git':continue
                with safe(self.root,rel).open('rb') as f:files[rel]=hashlib.file_digest(f,'sha256').hexdigest()
        return call('init',files=files)
    def execute(self,cmd):
        if cmd=='init':
            rows=self.snapshot()
            check(rows,'EMPTY_REPO')
            write(self.path('manifest.json'),rows)
            return dict(nodes=len(rows),manifest_sha256=sha(enc(rows)))
        rows=read(self.path('manifest.json'))
        check(rows==self.snapshot(),'SOURCE_CHANGED')
        digest=call('lock',manifest=rows)
        lock=self.path('lock.json')
        if cmd=='lock':
            write(lock,digest)
            return dict(lock_sha256=digest)
        check(read(lock)==digest,'UNLOCKED')
        cache=self.path('run.json')
        def run(cold=False):
            t=time.perf_counter_ns()
            environment=cache_environment()
            if not cold and cache.exists():
                record=read(cache)
                if record.get('cache_schema')==CACHE_SCHEMA and record.get('environment_sha256')==environment and record['lock']==digest:
                    check(sha(enc(record['rows']))==record['sha'],'CORRUPT')
                    check(record['cache_integrity_sha256']==sha(enc([CACHE_SCHEMA,environment,digest,record['sha']])),'CORRUPT')
                    check(cache_environment()==environment,'ENVIRONMENT_CHANGED')
                    return record['rows'],time.perf_counter_ns()-t,True,environment
            values=batch([dict(op='run',node=n) for n in rows])
            check(cache_environment()==environment,'ENVIRONMENT_CHANGED')
            result_sha=sha(enc(values))
            write(cache,dict(lock=digest,rows=values,sha=result_sha,cache_schema=CACHE_SCHEMA,environment_sha256=environment,cache_integrity_sha256=sha(enc([CACHE_SCHEMA,environment,digest,result_sha]))))
            return values,time.perf_counter_ns()-t,False,environment
        if cmd=='run':
            values,ns,hit,environment=run()
            return dict(results=values,cache_hit=hit,elapsed_ns=ns,**cache_receipt(environment))
        a,t,_,environment=run(True)
        b,u,hit,warm_environment=run()
        check(environment==warm_environment,'ENVIRONMENT_CHANGED')
        return dict(before_ns=t,after_ns=u,reused=len(b) if hit else 0,**cache_receipt(environment),**call('bench',before=a,after=b))

@contextlib.contextmanager
def exclusive(project):
    project.dir.mkdir(exist_ok=True)
    path=project.path('writer.lock')
    with path.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        yield

def dispatch(args):
    check(args)
    if args==['guard']:
        q=parse(sys.stdin.buffer.read(2000001))
        return dict(ok=True,value=call('guard',paths=q['paths'],kind=q['kind']))
    if args[0] in ('gate','trace_localize','mcp') or (args[0]=='run' and len(args)==2 and args[1].endswith('.v1')):
        return unlocked(args)
    root=args[1] if args[0] in ('init','lock','run','bench') and len(args)==2 else '.'
    with exclusive(Project(root)):return unlocked(args)

def unlocked(args):
    if args[0] in ('connect','disconnect','install','sign','execute'):
        from .packs import run;return run(args)
    if args[0] in ('gate','trace_localize') or (args[0]=='run' and len(args)==2 and args[1].endswith('.v1')):
        from .gates import run;return dict(ok=True,value=call('trace_localize',**parse(sys.stdin.buffer.read()))) if args[0]=='trace_localize' else run(args[1:])
    if args[0] in ('universe.auto_capture.v1','scan-handoffs','record','export-graph','status'):
        from .capture import run;return run(args)
    if args[:2]==['graph','run']:
        from .graph import run;return run(args[2:])
    if args==['mcp','serve']:
        from .mcp import serve;return serve()
    if args[0] in ('init','lock','run','bench') and len(args)<=2:
        return Project(args[1] if len(args)>1 else '.').execute(args[0])
    raise ValueError('USAGE')

def main():
    try:
        result=dispatch(sys.argv[1:])
        if result is not None:sys.stdout.buffer.write(raw(result))
        return 2 if isinstance(result,dict) and result.get('ok')==False else 0
    except Exception as e:
        reason=str(e)
        sys.stdout.buffer.write(raw(dict(ok=False,error=reason if re.fullmatch('[A-Z_]+',reason) else 'INVALID')))
        return 2
