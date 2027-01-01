from pathlib import Path
import json,hashlib
base=Path('src/ide/editor-vendor')
lock=json.loads((base/'package-lock.json').read_text('utf-8'))
out=Path('src/ide/web/vendor')
license_items=[]
for relative,d in lock['packages'].items():
 if not relative or d.get('dev') or relative.startswith('node_modules/@esbuild'):continue
 pkg=base/relative
 if not pkg.is_dir():continue
 candidates=sorted(p for p in pkg.iterdir() if p.is_file() and p.name.upper().startswith(('LICENSE','LICENCE','COPYING')))
 if not candidates:raise RuntimeError(relative+' license missing')
 for p in candidates:
  name=d.get('name') or relative.removeprefix('node_modules/')
  license_items.append((name,d['version'],p.read_text('utf-8',errors='strict'),d.get('integrity')))
text='NOL IDE CodeMirror distributable - bundled MIT license notices\n\n'+''.join(f'==== {n}@{v} ====\n{t.rstrip()}\n\n' for n,v,t,i in license_items)
(out/'LICENSES.txt').write_bytes(text.encode('utf-8'))
m={'source':'npm lockfile with pinned exact versions and package integrity values','licenseNotices':len(license_items),'packages':[{'name':n,'version':v,'integrity':i} for n,v,t,i in license_items],'artifacts':{}}
for p in [base/'package.json',base/'package-lock.json',base/'editor-source.mjs',out/'editor.bundle.js',out/'LICENSES.txt']:
 b=p.read_bytes().replace(b'\r\n',b'\n');m['artifacts'][p.as_posix()]={'bytes_lf':len(b),'sha256_lf':hashlib.sha256(b).hexdigest()}
(out/'manifest.json').write_bytes((json.dumps(m,indent=2,ensure_ascii=False)+'\n').encode())
print(json.dumps({'packages':len(license_items),'manifestSha':hashlib.sha256((out/'manifest.json').read_bytes()).hexdigest(),'bundleSha':m['artifacts'][(out/'editor.bundle.js').as_posix()]['sha256_lf']}))

