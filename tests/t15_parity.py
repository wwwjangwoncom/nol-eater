"""End-to-end T15 evidence. Only successful positive fixtures qualify for PASS."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from t15_pack import materialize,ffmpeg

IDS=json.loads((ROOT/"src/cli/t15/policy.json").read_bytes())["nodes"]
QA,OFFER,CAPS,PACK,API=IDS


def encode(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok,detail):
    if not ok:
        raise RuntimeError(detail)


def fixtures():
    same={k:dict(exit_code=0,output_sha256="b"*64) for k in ("python","js","rust","cpp")}
    yield QA,dict(languages=same),dict(status="PASS",verified=4)
    yield QA,dict(languages={k:v for k,v in same.items() if k!="cpp"}),"MISSING_LANGUAGE_PARITY"
    yield QA,dict(languages={**same,"cpp":None}),"MISSING_LANGUAGE_PARITY"
    yield QA,dict(languages={**same,"rust":dict(same["rust"],exit_code=1)}),"MISSING_LANGUAGE_PARITY"
    yield QA,dict(languages={**same,"js":dict(same["js"],output_sha256="a"+"b"*63)}),"HASH_MISMATCH"
    yield QA,dict(languages={k:dict(exit_code=0,output_sha256="bad") for k in same}),"HASH_MISMATCH"
    yield QA,{},"MISSING_LANGUAGE_PARITY"
    yield OFFER,dict(repeated_action=True,has_nol_offer_button=True),dict(status="PASS")
    for flag in ["manual_rule","repeated_action","new_gate"]:
        yield OFFER,{flag:True},"MISSING_NOL_OFFER"
    yield OFFER,dict(manual_rule=True,already_nol=True),dict(status="PASS")
    yield OFFER,dict(small_talk=True),dict(status="PASS")
    yield OFFER,dict(repeated_action=True,has_nol_offer_button="true"),"INVALID_INPUT"
    yield CAPS,dict(channel="peerlist",format="mp4"),dict(format="png",action="PNG_CARD")
    yield CAPS,dict(channel="hashnode",format="png",body="[글](https://example.com/post)"),dict(raw_url_count=0)
    yield CAPS,dict(channel="hashnode",format="png",body="https://example.com/raw"),"RAW_URL"
    yield CAPS,dict(channel="hashnode",format="png",body="[https://example.org](https://example.org)"),"RAW_URL"
    yield CAPS,dict(channel="youtube",format="mp4",phone_verified=False),dict(
        thumbnail="AUTO",warnings=["PHONE_UNVERIFIED_LINKS_NOT_CLICKABLE"])
    yield CAPS,dict(channel="youtube",format="mp4",phone_verified=True),dict(warnings=[])
    yield CAPS,dict(channel="youtube",format="gif"),"UNSUPPORTED_FORMAT"
    m=dict(channel="x",format="png",width=600,height=400,bytes=1000,body="한"*140,alt="설명")
    yield PACK,m,dict(status="READY",count=280,limit=280)
    yield PACK,dict(m,body="한"*140+"a"),"TEXT_LIMIT"
    yield PACK,dict(m,body="a"*256+" https://example.com/a"),dict(count=280)
    yield PACK,dict(m,body="👩‍💻"),"WEIGHT_REVIEW"
    yield PACK,dict(m,channel="peerlist",body="🙂"*240),dict(count=480)
    yield PACK,dict(m,channel="peerlist",body="a"*481),"TEXT_LIMIT"
    yield PACK,dict(m,channel="peerlist",format="mp4"),dict(action="PNG_CARD",status="CONVERT")
    yield PACK,dict(m,format="gif",width=4000),dict(action="RESIZE")
    yield PACK,dict(m,channel="github_profile_readme"),dict(status="READY")
    yield PACK,dict(m,channel="github_discussions"),dict(status="READY")
    yield PACK,dict(m,channel="youtube",format="mp4"),dict(thumbnail="AUTO")
    yield PACK,dict(m,channel="hashnode",body="http://example.com"),"RAW_URL"
    yield PACK,dict(m,alt=" "),"MISSING_TEXT"
    yield PACK,dict(m,bytes=5242881),"SIZE_LIMIT"
    yield PACK,dict(m,height=0),"INVALID_INPUT"
    auth=dict(channel="github_discussions",authenticated=True,api_available=True,write_scope=True,
              token_available=True,metered=False,repository_id="R_mock",category_id="D_mock",
              body="본문🙂",title="테스트")
    yield API,auth,dict(method="POST",url="https://api.github.com/graphql",published=False)
    yield API,dict(auth,channel="github_profile_readme",owner="demo",sha="1"*40),dict(
        method="PUT",payload=dict(content=base64.b64encode(auth["body"].encode()).decode(),
                                  message=auth["title"],sha="1"*40))
    yield API,dict(auth,channel="hashnode",pro=True,publication_id="mock"),dict(url="https://gql.hashnode.com")
    yield API,dict(auth,channel="hashnode"),"PRO_REQUIRED"
    yield API,dict(auth,channel="x"),"METERED_OR_UNKNOWN"
    yield API,dict(auth,metered=True),"METERED_OR_UNKNOWN"
    yield API,dict(auth,channel="youtube"),"NO_API"
    yield API,dict(auth,channel="peerlist"),"NO_API"
    for key in ["authenticated","token_available","write_scope","api_available"]:
        yield API,dict(auth,**{key:False}),"UNVERIFIED_ACCESS"
    yield API,dict(auth,channel="hashnode",pro=True,publication_id="mock",body="https://example.org"),"RAW_URL"


def exercise(commands):
    def compare(node,x,expected):
        raw=encode(x)
        def invoke(item):
            lang,cmd=item
            p=subprocess.run([*cmd,"run",node,"--input","-"],cwd=ROOT,input=raw,capture_output=True,timeout=25)
            return lang,p.returncode,p.stdout,p.stderr
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(invoke,commands.items()))
        negative=isinstance(expected,str)
        require(len(results)==4 and len({r[2] for r in results})==1 and
                all(r[1]==(2 if negative else 0) for r in results),(node,x,results))
        out=json.loads(results[0][2])
        require(encode(out)==results[0][2] and out["ok"] is not negative, (node,out))
        if negative:
            require(out==dict(error=expected,ok=False,status="HOLD"),out)
        else:
            require(all(out.get(k)==v for k,v in expected.items()),(out,expected))
        return dict(node=node,input_sha256=sha(raw),output=out,
                    languages={lang:dict(exit_code=code,output_sha256=sha(stdout))
                               for lang,code,stdout,_ in results})
    cases=[]
    gates={}
    for node,x,expected in fixtures():
        item=compare(node,x,expected)
        cases.append(item)
        if item["output"]["ok"]:
            gate=compare(QA,dict(languages=item["languages"]),dict(status="PASS",verified=4,
                         output_sha256=item["languages"]["python"]["output_sha256"]))
            item["gate"]=gate
            gates.setdefault(node,item["languages"])
        print(len(cases),node,item["output"].get("error","PASS"),flush=True)
    require(set(gates)==set(IDS),"HOLD incomplete coverage")
    with tempfile.TemporaryDirectory() as folder:
        src=Path(folder)/"sample.mp4"
        subprocess.run([ffmpeg(),"-nostdin","-loglevel","error","-f","lavfi","-i",
                        "testsrc2=size=1280x720:rate=3","-t","1",src],check=True,timeout=60)
        rendered={}
        for lang,cmd in commands.items():
            dest=src.with_name(lang+".png")
            result=materialize(cmd,dict(channel="peerlist",body="test",alt="card"),src,dest)
            require(dest.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") and result["pack"]["status"]=="READY"
                    and result["action"]=="PNG_CARD" and result["media"]["height"]<=630,result)
            rendered[lang]=result
        require(len({encode(v) for v in rendered.values()})==1,"PNG mismatch")
    return dict(status="PASS",synthetic=True,positive=sum(r["output"]["ok"] for r in cases),
                negative=sum(not r["output"]["ok"] for r in cases),qualified=gates,
                cases=cases,rendered=rendered)


if __name__=="__main__":
    rust,cpp,dest=map(lambda s:Path(s).resolve(),sys.argv[1:])
    commands={"python":[sys.executable,"-I","-S",ROOT/"nol.py"],"js":["node",ROOT/"nol.mjs"],
              "rust":[rust],"cpp":[cpp]}
    dest.write_bytes(encode(dict(status="HOLD")))
    report=exercise(commands)
    dest.write_bytes(encode(report))
    print("PASS",len(report["qualified"]),"nodes",report["positive"],"positive",report["negative"],
          "expected rejections, sha256",sha(dest.read_bytes()))
