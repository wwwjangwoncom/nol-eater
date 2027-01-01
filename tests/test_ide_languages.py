import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'/'ide'))
from languages import analyze,definition,format_text
cases=[
 ('a.py','def f(:\n pass',True,[]),
 ('a.py','def foo():\n    return 1\n# def Ghost(): pass\ns="def fake():"',False,['foo']),
 ('a.js','function main(){ const x=1;',True,['main']),
 ('a.js','const s="function ghost() {"; // function phantom(){}\nfunction main(){}',False,['main']),
 ('a.ts','interface User { id: number; }\nconst thing: User = { id: 1 };',False,['User']),
 ('a.rs','fn main(){ let s = r#"fn fake() {"#; /* outer /* nested */ still */ }',False,['main']),
 ('a.html','<div><span>x</div>',True,[]),
 ('a.html','<!-- <bad> --><div id="root"><img src="a"></div>',False,[]),
 ('a.css','a { color: red;',True,[]),
 ('a.css','/* .fake { */ a::before { content: "} .ghost {"; }',False,[]),
]
for path,src,err,names in cases:
 r=analyze(path,src)
 syms=[x['name'] for x in r['symbols']]
 assert bool(r['diagnostics'])==err,(path,src,r)
 assert all(n in syms for n in names),(path,syms,names)
 assert not any(n in {'ghost','phantom','fake','Ghost'} for n in syms),(path,syms)
 assert all(d['line']>=1 and d['column']>=1 for d in r['diagnostics'])
 print(path,r.get('engine'),len(r['diagnostics']),syms[:8])
unknown=analyze('test.bin','data')
assert 'HOLD' in str(unknown).upper(),unknown
a='def f():\n    return 1  \n'
r=format_text('a.py',a)
assert 'return 1' in r['text']
assert not format_text('a.py','def f(:\n pass')['changed']
print('PASS: adversarial 10 cases, unknown HOLD, safe formatting')

# Additional independent Helium High plan: slash, raw/nested comments, ambiguity, formatting invariants.
js='const re = /function ghost(){/; function f() {}\nf();'
r=analyze('x.js',js)
assert r['status']=='OK' and 'ghost' not in [x['name'] for x in r['symbols']],r
assert definition('x.js',js,2,1)['definitions'][0]['name']=='f'
assert not definition('x.js','function f(){}\nfunction f(){}\nf();',3,1)['definitions']
assert not definition('x.js','function f(){}\n// f',2,4)['definitions']
rs='fn main(){ let s=r##"fn ghost() { /*"##; /* nested /* fn fake() {} */ end */ }'
r=analyze('x.rs',rs)
assert r['status']=='OK' and [x['name'] for x in r['symbols']]==['main'],r
assert analyze('x.ts','const t=`Hello ${name}`;')['status']=='HOLD'
assert analyze('x.rs','fn f<'+"'a"+'>() {}')['status']=='OK'
py='def f():\r\n    return 1  \r\n'
f=format_text('x.py',py)
assert f['changed'] and f['text']=='def f():\r\n    return 1\r\n',f
py='s="""a  \nb  """\n# Comment  \n'
assert format_text('x.py',py)['text']==py
assert not format_text('x.ts','const a = 1;   ')['changed']
assert analyze('big.js','('*1048577)['status']=='HOLD'
assert len(analyze('deep.js','('*10000)['diagnostics'])<=2000
assert len(analyze('many.js','function a(){}\n'*10000)['symbols'])<=2000
print('PASS: lexical shielding, exact unique definition, CRLF/string preservation, and caps')

# Exact source review: ambiguity is HOLD, formatting is bounded, HTML caps are pre-append.
assert analyze('x.js','if (ok) /}/g.test(s)')['status']=='HOLD'
assert analyze('x.js','(a.return / b) / c')['status']=='HOLD'
assert len(analyze('x.html','<br>'*40000)['symbols'])<=2000
assert analyze('x.html','<div>'*3000)['status']=='HOLD'
assert not definition('x.py','😀'*300000,1,1)['definitions']
assert not definition(None,'def f(): pass',1,1)['definitions']
import time
start=time.perf_counter()
f=format_text('x.py','if True:\n'+' '*100000+'pass\n')
assert time.perf_counter()-start<3
print('PASS: independent source review regression guards')
