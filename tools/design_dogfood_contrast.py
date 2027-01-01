import collections,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/"reports/design-dogfood"
def main():
    phase=sys.argv[1] if len(sys.argv)>1 else "after"
    assert phase in ("after","nav-after")
    rows=json.loads((REPORT/phase/"browser_receipts.json").read_text(encoding="utf-8"))["rows"]
    samples=collections.defaultdict(list)
    unknown=0
    for row in rows:
        for kind,v in (("dark",row),("light",row.get("light",{}))):
            if not v:continue
            for c in v.get("sampledTextColors",[]):
                key=(c["foreground"],c["background"],c["textSize"])
                samples[key].append({"surface":row["surface"],"width":row["width"],"theme":kind,"label":c["label"]})
            unknown+=v.get("skippedTextColors",0)
    keys=sorted(samples)
    outcomes={}
    receipts=[]
    for i in range(0,len(keys),200):
        batch=keys[i:i+200]
        inp={"checks":[{"id":str(j),"foreground":fg,"background":bg,"textSize":size} for j,(fg,bg,size) in enumerate(batch)]}
        p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run","design.a11y_audit.v1","--input",json.dumps(inp)],cwd=ROOT,capture_output=True,encoding="utf-8")
        assert p.returncode==0,p.stderr
        r=json.loads(p.stdout)
        assert r["extra_llm_calls"]==0
        receipts.append({"result_sha256":r["result_sha256"],"exit":p.returncode,"checks":len(batch)})
        for k,v in zip(batch,r["result"]["value"]["colorPairs"]): outcomes[k]=v
    results=[]
    for k,v in outcomes.items():
        results.append({"pair":list(k),"passAA":v["passAA"],"ratio":v["ratioExact"],"occurrences":len(samples[k]),"examples":samples[k][:8]})
    fail=sum(r["occurrences"] for r in results if not r["passAA"])
    total=sum(r["occurrences"] for r in results)
    out={"unique_pairs":len(keys),"measured_occurrences":total,"passAA_occurrences":total-fail,"failAA_occurrences":fail,"unknown_background_samples":unknown,"results":results,"receipts":receipts}
    (REPORT/("actual_contrast.json" if phase=="after" else "nav_contrast.json")).write_bytes(json.dumps(out,ensure_ascii=True,indent=2).encode("utf-8"))
    print(json.dumps({k:v for k,v in out.items() if k not in ("results","receipts")}))
    for f in sorted((r for r in results if not r["passAA"]),key=lambda r:-r["occurrences"]):
        print(json.dumps(f,ensure_ascii=True)[:700])
if __name__=="__main__":main()
