from .host import *

def run(args):
    project=Project('.')
    k=os.getenv('NOL_BACKEND','python')
    ident='universe.auto_capture.v1'
    cmd={'python':[sys.executable,ROOT/'nol.py',ident],
         'js':['node',ROOT/'nol.mjs',ident],
         'rust':[ROOT/'.git/build/release/nol-capture.exe'],
         'cpp':[ROOT/'.git/bin/capture.exe']}[k]
    if args[0]==ident:args=args[1:]
    check(args in (['status'],['export-graph'],['record','--stdin'],['scan-handoffs']))
    if args==['scan-handoffs']:
        base=safe(project.root,'handoffs')
        for root,ds,files in os.walk(base):
            for name in ds+files:
                item=safe(base,(Path(root)/name).relative_to(base).as_posix())
                if item.suffix.lower()=='.json':parse(item.read_bytes())
    ledger=project.path('capture.json')
    project.dir.mkdir(exist_ok=True)
    if ledger.exists():
        rows=read(ledger)
        for key,r in rows.items():
            check(all(p in rows and p!=key for p in r['parents']),'ORPHAN')
    b=sys.stdin.buffer.read(2000001) if args[0]=='record' else b''
    if args[0]=='record':
        x=parse(b)
        check(len(b)<=2000000 and isinstance(x,dict))
    with tempfile.TemporaryDirectory(dir=project.dir) as d:
        tentative=Path(d)/'trial.json'
        if ledger.exists():tentative.write_bytes(raw(rows))
        p=subprocess.run([*cmd,*args,'--ledger',tentative],input=b,capture_output=True,timeout=120)
        check(p.returncode==0,'CAPTURE_FAILED')
        result=parse(p.stdout)
        if result['ledger_written']:
            rows=read(tentative)
            for key,r in rows.items():
                check(all(p in rows and p!=key for p in r['parents']),'ORPHAN')
            check(result['ledger_sha256']==hashlib.sha256(raw(rows)).hexdigest())
            write(ledger,rows)
        return result
