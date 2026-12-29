"""Explicit UTF-8 framing: two lowercase hex fields separated by one ASCII TAB and LF."""
import pathlib, sys, re
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
NODE='p_bench.patec_3way.v1'
def encode(t,s):
 return t.encode('utf8').hex().encode()+b'\t'+s.encode('utf8').hex().encode()+b'\n'
def decode(raw):
 if raw.endswith(b'\n'):raw=raw[:-1]
 if raw.endswith(b'\r'):raw=raw[:-1]
 fields=raw.split(b'\t')
 if len(fields)!=2 or any(len(x)>32768 or re.fullmatch(rb'(?:[0-9a-f]{2})*',x) is None for x in fields):raise ValueError('invalid frame')
 return tuple(bytes.fromhex(x.decode('ascii')).decode('utf8','strict') for x in fields)
def main():
 mod,_=nol.automation_registry()[NODE]
 for raw in sys.stdin.buffer:
  try:t,s=decode(raw);label=mod.extract(t,s)
  except (UnicodeError,ValueError):label='HOLD'
  print(label)
if __name__=='__main__':main()

