"""Build offline Windows x64 archives from release binaries, including their Python runtime modules."""
from pathlib import Path
import base64,hashlib,importlib.util,json,sys,zipfile

root=Path(__file__).resolve().parents[1]
out=root/'.git/offline'
out.mkdir(exist_ok=True)
files={}
def include(path,name=None):
    files[name or path.relative_to(root).as_posix()]=path.read_bytes()
for name in ('core.py','core.cjs','host.py','capture.py','graph.py','packs.py','mcp.py','gates.py','__init__.py'):
    include(root/'v2'/name)
for name in ('__init__.py','envfp.py'):
    include(root/'v3'/name)
for name in ('nol-v2','nol-capture'):
    include(root/f'.git/build/release/{name}.exe')
for name in ('core','capture'):
    include(root/f'.git/bin/{name}.exe')
for name in ('capture.py','capture.mjs'):
    include(root/'src/cli/auto_capture'/name)
files['nol.py']=b'from src.cli.auto_capture.capture import cli\nimport sys\ncli(sys.argv[2:])\n'
files['nol.mjs']=b"""import {capture} from './src/cli/auto_capture/capture.mjs'
try{console.log(JSON.stringify(capture(process.argv.slice(3))))}catch{process.exitCode=2}
"""
for module in ('cryptography','cffi','_cffi_backend','typing_extensions'):
    p=Path(importlib.util.find_spec(module).origin)
    if p.name=='__init__.py':
        for f in p.parent.rglob('*'):
            if f.suffix in ('.py','.pyd','.dll'):include(f,f.relative_to(p.parent.parent).as_posix())
    else:include(p,p.name)
    dist={'_cffi_backend':'cffi'}.get(module,module)
    for license in p.parent.parent.glob(dist+'-*.dist-info/**/LICENSE*') if p.name=='__init__.py' else p.parent.glob(dist+'-*.dist-info/**/LICENSE*'):
        if license.is_file():include(license,'licenses/'+dist+'/'+license.name)
include(root/'LICENSE')
files['__main__.py']=b"""import zipfile,tempfile,sys,subprocess
with tempfile.TemporaryDirectory() as d:
    with zipfile.ZipFile(sys.argv[0]) as z:z.extractall(d)
    code="import sys;sys.path.insert(0,sys.argv.pop(1));from v2.host import main;raise SystemExit(main())"
    raise SystemExit(subprocess.call([sys.executable,'-I','-S','-c',code,d,*sys.argv[1:]]))
"""
pyz=out/'nol.pyz'
with zipfile.ZipFile(pyz,'w') as z:
    for name,data in sorted(files.items()):
        z.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED)
wrapper="""const fs=require('node:fs'),path=require('node:path'),os=require('node:os')
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'nol-'))
try{
 const p=path.join(dir,'nol.pyz')
 fs.writeFileSync(p,Buffer.from('DATA','base64'),{flag:'wx'})
 const r=require('node:child_process').spawnSync('python',['-I','-S',p,...process.argv.slice(2)],{stdio:'inherit',env:{...process.env,NOL_BACKEND:'js'}})
 process.exitCode=r.status??2
}finally{fs.rmSync(dir,{recursive:true,force:true})}
"""
bundle=out/'nol.cjs'
bundle.write_bytes(b"if(process.argv.length===2){\n"+files['v2/core.cjs']+b"\n}else{\n"+wrapper.replace("DATA",base64.b64encode(pyz.read_bytes()).decode()).encode()+b"}\n")
for f in (pyz,bundle):print(f.name,f.stat().st_size,hashlib.sha256(f.read_bytes()).hexdigest())
