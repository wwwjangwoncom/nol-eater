import random,json,pathlib,hashlib
R=random.Random(20261229)
ROOT=pathlib.Path(__file__).resolve().parents[1]
F=ROOT/'fixtures'
F.mkdir(exist_ok=True)
def dump(path,rows):
 path.write_bytes(b''.join((json.dumps(r,sort_keys=True,separators=(',',':'))+'\n').encode() for r in rows))
tasks=['lead','notice','mail','quote']
drift_counts=[38,38,37,37]
cases=[];gold=[]
for ti,task in enumerate(tasks):
 positions=set(R.sample(range(250),drift_counts[ti]))
 for i in range(250):
  uid=f'SYN-{ti}-{i:03d}'
  if task=='lead':
   a=R.choice(['buy','sell']);b=R.choice(['rolling_mill','press','slitter']);c=str(R.choice([0,1]))
   fields={'intent':a,'machine':b,'verified':c}; label='qualified' if a=='buy' and b=='rolling_mill' and c=='1' else 'other'
  elif task=='notice':
   a=R.choice(['buy','sell','award']);b=R.choice(['open','closed']);c=R.choice(['rolling_mill','press'])
   fields={'action':a,'state':b,'machine':c};label=a if a in ['buy','sell'] and b=='open' and c=='rolling_mill' else 'other'
  elif task=='mail':
   a=R.choice(['rfq','followup','spam','receipt']);b=R.choice(['rolling_mill','press']);c=str(R.choice([0,1]))
   fields={'purpose':a,'machine':b,'attachment':c};label='opportunity' if a in ['rfq','followup'] and b=='rolling_mill' else 'other'
  else:
   a=R.choice(['USD','EUR']);b=str(R.randint(1,9));c=str(R.randint(10,99)*100)
   fields={'currency':a,'qty':b,'unit':c};label=f'{a}:{int(b)*int(c)}'
  raw=';'.join(k+'='+v for k,v in fields.items()); variant='normal'; expected=label
  if i in positions:
   kind=R.choice(['spacing','reorder','missing','duplicate','bad_enum'])
   variant=kind
   if kind=='spacing':raw=' ; '.join(k.upper()+' = '+v for k,v in fields.items())
   if kind=='reorder':raw=';'.join(k+'='+v for k,v in reversed(list(fields.items())))
   if kind=='missing':raw=';'.join(k+'='+v for k,v in list(fields.items())[:-1]);expected='HOLD'
   if kind=='duplicate':raw+=';'+next(iter(fields))+'=invalid';expected='HOLD'
   if kind=='bad_enum':raw=';'.join(k+'='+('invalid' if k==next(iter(fields)) else v) for k,v in fields.items());expected='HOLD'
  cases.append({'id':uid,'task':task,'text':raw,'variant':variant})
  gold.append({'id':uid,'label':expected})
dump(F/'patec_1000.jsonl',cases);dump(F/'gold.jsonl',gold)
for name in ['patec_1000.jsonl','gold.jsonl']:
 print(name,hashlib.sha256((F/name).read_bytes()).hexdigest())

