"""Apply a native source pin plan only after comparing reviewed exact hashes."""
import argparse,ast,hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def sh(p):return hashlib.sha256(p.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument("backend",choices=("rust","cpp"));p.add_argument("--reviewed-json",required=True);p.add_argument("--approve-sha256");a=p.parse_args()
 adapter=ROOT/"src/cli"/("automation_native_"+a.backend+".py");base=ROOT/"src/cli/native"/("automation-rust" if a.backend=="rust" else "")
 content=adapter.read_text(encoding="utf8");m=re.search(r"(?m)^SOURCE_PINS=(.+)$",content);old=ast.literal_eval(m[1])
 reviewed=json.loads(a.reviewed_json)
 if type(reviewed)is not dict or not reviewed or len(reviewed)>128:raise ValueError("Invalid reviewed map")
 rows=[]
 for n,approval in sorted(reviewed.items()):
  # Validate lexical path before filesystem read; no arbitrary path or symlink.
  pattern=r"(Cargo\.(toml|lock)|src/[a-z][a-z0-9_]{0,63}\.rs)" if a.backend=="rust" else r"[a-z][a-z0-9_]{0,63}\.(cpp|hpp|inc)"
  if not re.fullmatch(pattern,n):raise ValueError("Invalid path")
  f=base/n
  if f.is_symlink() or f.parent.is_symlink() or not f.is_file():raise ValueError("Invalid source")
  rows.append({"path":n,"previous":old.get(n),"observed":sh(f),"approved":approval})
 req=json.dumps({"backend":a.backend,"existing":old,"sources":rows},separators=(",",":"))
 out=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run","dev.native_pin_manifest.v1","--input","-"],input=req,encoding="utf8",capture_output=True,check=True,timeout=30)
 result=json.loads(out.stdout);value=result["result"]["value"];digest=result["result_sha256"]
 if a.approve_sha256:
  if a.approve_sha256!=digest or value["state"]!="PASS":raise ValueError("Approval rejected")
  for row in rows:
   if sh(base/row["path"])!=row["observed"]:raise ValueError("Source changed during approval")
  new=content[:m.start(1)]+repr(value["proposed_pins"])+content[m.end(1):]
  q=ROOT/"nol.py";qtext=q.read_text(encoding="utf8");pinh=hashlib.sha256(new.encode()).hexdigest()
  qtext=re.sub(r"(?m)^"+a.backend.upper()+r"_AUTOMATION_PIN = .+$",a.backend.upper()+"_AUTOMATION_PIN = "+repr(pinh),qtext)
  ast.parse(new);ast.parse(qtext)
  orig=adapter.read_bytes();origq=q.read_bytes()
  try:adapter.write_bytes(new.encode());q.write_bytes(qtext.encode())
  except BaseException:adapter.write_bytes(orig);q.write_bytes(origq);raise
 print(json.dumps({"state":value["state"],"result_sha256":digest,"value":value,"applied":bool(a.approve_sha256)},sort_keys=True))
if __name__=="__main__":main()

