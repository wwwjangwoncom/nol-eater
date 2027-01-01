"""Actual NOLG binary graph transport acceptance, no embedded executable source."""
import gzip,hashlib,json,random,statistics,subprocess,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import nol
from src.cli.nol_ref_artifact import pack_graph,unpack_graph,_Reader,_enc_varint
SAMPLE=ROOT/"examples/nol-ref/selfhost.nol";INPUT=ROOT/"examples/nol-ref/selfhost-input.synthetic.json"
def invoke(args,data=None):
    p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref",*args],input=data,capture_output=True,timeout=30)
    return p.returncode,json.loads(p.stdout)
def reseal(payload):return bytes(payload)+hashlib.sha256(payload).digest()
class ArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules=nol.ref_modules();cls.p=cls.modules["nol_ref_parser"]
        cls.loaded=nol.automation_registry();cls.cat=cls.modules["nol_ref_catalog"].catalog(cls.loaded)
        cls.runner,cls.verify=nol.ref_session_runner(cls.loaded,cls.cat)
        cls.source=SAMPLE.read_text(encoding="utf8");cls.graph=cls.p.compile_source(cls.source,cls.cat)
    def pack(self,g=None,cat=None,proof=None,version=2):
        return pack_graph(g or self.graph,cat or self.cat,self.p.compile_source,self.p.format_graph,proof,artifact_version=version)
    def unpack(self,b,cat=None):
        return unpack_graph(b,self.cat if cat is None else cat,self.p.compile_source,self.p.format_graph)
    def test_actual_cli_roundtrip_runtime_and_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();artifact=root/"selfhost.nolg"
            proof=hashlib.sha256(b"synthetic external certificate reference, not a verified certificate").hexdigest()
            code,packed=invoke(["pack","--source",str(SAMPLE),"--artifact",str(artifact),"--proof-sha",proof])
            self.assertEqual(code,0,packed);self.assertEqual(packed["status"],"PACKED")
            self.assertEqual(artifact.stat().st_size,packed["metrics"]["artifact_bytes"]);self.assertEqual(packed["artifact_format"],"NOLG/2")
            self.assertEqual(packed["proof_certificate_sha256"],proof);self.assertFalse(packed["proof_verified"])
            raw=artifact.read_bytes();self.assertNotIn(b"def build",raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),packed["artifact_sha256"])
            code,u=invoke(["unpack","--artifact",str(artifact),"--expected-graph-sha",packed["graph_sha256"],"--expected-artifact-sha",packed["artifact_sha256"]])
            self.assertEqual(code,0,u);self.assertEqual(u["graph"],self.graph);self.assertFalse(u["proof_verified"])
            code,a=invoke(["run-packed","--artifact",str(artifact),"--input","-","--expected-graph-sha",packed["graph_sha256"]],INPUT.read_bytes())
            self.assertEqual(code,0,a);self.assertEqual(a["status"],"EXECUTED")
            code,b=invoke(["run","--source",str(SAMPLE),"--input","-"],INPUT.read_bytes())
            self.assertEqual(code,0,b)
            self.assertEqual(a["execution"]["outputs"],b["outputs"]);self.assertEqual(a["execution"]["output_sha256"],b["output_sha256"])
            self.assertEqual(a["graph_sha256"],b["graph_sha256"]);self.assertEqual(a["execution"]["runtime_llm_calls"],0)
            code,x=invoke(["pack","--source",str(SAMPLE),"--artifact",str(artifact)])
            self.assertEqual(code,2,x);self.assertEqual(artifact.read_bytes(),raw)
            code,x=invoke(["unpack","--artifact",str(artifact),"--expected-graph-sha","0"*64])
            self.assertEqual(code,2,x)
            # Changing only the optional proof address while recomputing checksum
            # creates another valid artifact, but must fail an independently expected artifact hash.
            changed=bytearray(raw[:-32]);changed[70]^=1
            other=root/"other.nolg";other.write_bytes(reseal(changed))
            code,x=invoke(["unpack","--artifact",str(other),"--expected-artifact-sha",packed["artifact_sha256"]])
            self.assertEqual(code,2,x)
            print(json.dumps({"test":"packed_cli","metrics":packed["metrics"],"artifact_sha256":packed["artifact_sha256"],"graph_sha256":packed["graph_sha256"],"output_sha256":a["execution"]["output_sha256"],"pack_ms":packed["pack_ms"],"unpack_ms":u["unpack_ms"],"proof_reference_only":True,"runtime_llm_calls":0}))
    def test_100_permutations_deterministic_and_sizes(self):
        baseline=self.pack();rng=random.Random(20270102);lines=self.source.strip().splitlines()
        pack_ms=[];unpack_ms=[];gzip_ms=[]
        j=self.p.canonical(self.graph).encode()
        for _ in range(100):
            body=lines[1:].copy();rng.shuffle(body)
            g=self.p.compile_source("\n".join([lines[0],*body])+"\n",self.cat)
            self.assertEqual(g,self.graph)
            t=time.perf_counter();b=self.pack(g);pack_ms.append((time.perf_counter()-t)*1000)
            self.assertEqual(b,baseline)
            t=time.perf_counter();u=self.unpack(b);unpack_ms.append((time.perf_counter()-t)*1000)
            self.assertEqual(u["graph"],g)
            t=time.perf_counter();gzip.compress(j,mtime=0);gzip_ms.append((time.perf_counter()-t)*1000)
        pin=self.cat["repo.graph_index.v1"]["source_sha256"]
        sizes=[]
        for n in (1,100):
            lines=["@R 1 many","in prior:array"]
            lines += [f"node n{i}=repo.graph_index.v1@1.0.0#{pin}" for i in range(n)]
            lines += [f"$prior>n{i}.files" for i in range(n)]+["emit graph=n0.graph_sha256"]
            g=self.p.compile_source("\n".join(lines)+"\n",self.cat);b=self.pack(g)
            self.assertEqual(self.unpack(b)["graph"],g)
            jj=self.p.canonical(g).encode()
            sizes.append({"nodes":n,"artifact":len(b),"canonical_json":len(jj),"gzip":len(gzip.compress(jj,mtime=0))})
        # Large repetitive geometry must use the run representation and
        # reject malicious expansion counts even with recomputed checksum.
        self.assertTrue(b[5]&4)
        v2=b
        v1=self.pack(g,version=1);self.assertEqual(self.unpack(v1)["graph"],g)
        self.assertEqual(self.unpack(v2)["graph"],g)
        self.assertLessEqual(len(v2)*100,len(self.p.canonical(g).encode()))
        # All 100 declared aliases survive; actual runtime demands only n0,
        # and 99 disconnected-to-emit aliases remain dormant in both versions.
        values={"prior":[{"path":"leaf.py","source":"# NOL-DEPS: []\ndef build(deps):\n    return (3+sum(deps)) % 1000000007\n"}]}
        registry=self.modules["nol_ref_registry"].GraphRegistry(self.cat,type(self).runner,verify_sources=type(self).verify)
        r1=registry.run(self.unpack(v1)["graph"],values)
        registry2=self.modules["nol_ref_registry"].GraphRegistry(self.cat,type(self).runner,verify_sources=type(self).verify)
        r2=registry2.run(self.unpack(v2)["graph"],values)
        self.assertEqual(r1["output_sha256"],r2["output_sha256"])
        self.assertEqual(len(r2["dormant_aliases"]),99);self.assertEqual(len(r2["executed_aliases"]),1)
        p_times=[];u_times=[]
        for _ in range(100):
            body=lines[1:].copy();rng.shuffle(body)
            gp=self.p.compile_source("\n".join([lines[0],*body])+"\n",self.cat)
            t=time.perf_counter();encoded=self.pack(gp);p_times.append((time.perf_counter()-t)*1000)
            self.assertEqual(encoded,v2)
            t=time.perf_counter();self.assertEqual(self.unpack(encoded)["graph"],g);u_times.append((time.perf_counter()-t)*1000)
        print(json.dumps({"test":"pattern_runtime_and_permutations","N":100,"declared_aliases":100,"dormant_aliases":99,"executed_aliases":1,"output_sha256":r2["output_sha256"],"pack_p50_ms":statistics.median(p_times),"unpack_p50_ms":statistics.median(u_times),"runtime_llm_calls":0}))

        self.assertTrue(v1[5]&2)
        b=v1
        r=_Reader(b[:-32]);r.take(70);count=r.varint()
        for _ in range(count):r.take(r.varint())
        r.varint()
        for _ in range(r.varint()):r.varint();r.u8()
        for _ in range(r.varint()):r.varint();r.varint()
        total=r.varint();self.assertEqual(total,100);tag_at=r.pos;self.assertEqual(r.u8(),1);run_at=r.pos;self.assertEqual(r.varint(),100);run_end=r.pos
        for wrong in (1,101,0xffffffff):
            broken=reseal(b[:run_at]+_enc_varint(wrong)+b[run_end:-32])
            with self.assertRaises(ValueError):self.unpack(broken)
        changed=bytearray(b[:-32]);changed[tag_at]=9
        with self.assertRaises(ValueError):self.unpack(reseal(changed))
        # V1 byte compatibility, actual V2 pattern bounded decode, and
        # malformed full-column expansion checks with recomputed checksum.
        self.assertEqual(hashlib.sha256(self.pack(version=1)).hexdigest(),"695aa1420dc3c5d54d7e64e7b8285b15870446f8e9a8dcfc4ef247fa210f5cd4")
        r=_Reader(v2[:-32]);r.take(70);r.take(r.varint())  # graph name
        for _ in range(r.varint()):r.take(r.varint());r.u8()
        r.take(r.varint());r.varint();count_at=r.pos;self.assertEqual(r.varint(),100);count_end=r.pos
        for wrong in (1,4097,0xffffffff):
            with self.assertRaises(ValueError):self.unpack(reseal(v2[:count_at]+_enc_varint(wrong)+v2[count_end:-32]))
        node_len=r.varint();r.take(node_len);groups_at=r.pos;self.assertEqual(r.varint(),1);groups_end=r.pos
        for wrong in (4097,0xffffffff):
            with self.assertRaises(ValueError):self.unpack(reseal(v2[:groups_at]+_enc_varint(wrong)+v2[groups_end:-32]))
        # An overlapping duplicate full-column group must fail even when checksummed.
        group_start=r.pos;r.u8();r.varint();r.take(r.varint());r.u8();group_end=r.pos
        with self.assertRaises(ValueError):self.unpack(reseal(v2[:groups_at]+b"\x02"+v2[group_start:group_end]*2+v2[group_end:-32]))
        print(json.dumps({"test":"v2_pattern_target","v1_bytes":len(v1),"v2_bytes":len(v2),"canonical_json_bytes":len(self.p.canonical(g).encode()),"gzip_bytes":len(gzip.compress(self.p.canonical(g).encode(),mtime=0)),"graph_sha256":g["graph_sha256"],"artifact_sha256":hashlib.sha256(v2).hexdigest(),"target_1over100_pass":True,"malformed_pattern_rejected":6}))
        print(json.dumps({"test":"100_permutations","N":100,"selfhost6":{"artifact":len(baseline),"canonical_json":len(j),"gzip":len(gzip.compress(j,mtime=0))},"pack_p50_ms":statistics.median(pack_ms),"unpack_p50_ms":statistics.median(unpack_ms),"gzip_p50_ms":statistics.median(gzip_ms),"additional_fixtures":sizes,"artifact_sha256":hashlib.sha256(baseline).hexdigest()}))
    def test_zero_padded_and_mixed_alias_identity(self):
        pin=self.cat["repo.graph_index.v1"]["source_sha256"]
        for aliases in (["n01","n02"],["n01","n2"],["n00","n01","n02"]):
            lines=["@R 1 aliases","in prior:array"]+[f"node {a}=repo.graph_index.v1@1.0.0#{pin}" for a in aliases]
            lines += [f"$prior>{a}.files" for a in aliases]+[f"emit graph={aliases[0]}.graph_sha256"]
            g=self.p.compile_source("\n".join(lines)+"\n",self.cat)
            b=self.pack(g);u=self.unpack(b)
            self.assertEqual(u["graph"],g);self.assertEqual(set(u["graph"]["nodes"]),set(aliases))
    def test_explicit_proof_address_lookup(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();artifact=root/"proof.nolg";cert=root/"certificate.json"
            prop="selected_cases_exact_finite.v1"
            if hasattr(nol,"ref_proof_module"):
                code,proof=invoke(["prove","--source",str(SAMPLE),"--input","-","--property",prop],INPUT.read_bytes())
                self.assertEqual(code,0,proof);self.assertEqual(proof["status"],"PROVED_BOUNDED")
                address=proof["certificate_sha256"];cert.write_text(json.dumps(proof["certificate"]),encoding="utf8")
                expected="VERIFIED_BOUNDED"
            else:
                address="a"*64;cert.write_text(json.dumps({"certificate_sha256":address}),encoding="utf8")
                expected="HOLD"
            code,packed=invoke(["pack","--source",str(SAMPLE),"--artifact",str(artifact),"--proof-sha",address])
            self.assertEqual(code,0,packed);self.assertFalse(packed["proof_verified"])
            code,result=invoke(["verify-packed","--artifact",str(artifact),"--source",str(SAMPLE),"--input","-","--certificate",str(cert),"--property",prop],INPUT.read_bytes())
            self.assertEqual(result["status"],expected,result)
            self.assertEqual(result["proof_verified"],expected=="VERIFIED_BOUNDED")
            self.assertEqual(code,0 if expected=="VERIFIED_BOUNDED" else 2,result)
            if expected=="VERIFIED_BOUNDED":
                self.assertEqual(result["verification"]["certificate_sha256"],address)
                self.assertEqual(result["verification"]["output_sha256"],proof["certificate"]["output_sha256"])
            print(json.dumps({"test":"proof_address_lookup","actual_status":expected,"certificate_sha256":address,"artifact_bytes":packed["metrics"]["artifact_bytes"],"proof_verified":result["proof_verified"]}))
    def test_verify_packed_binds_exact_parent_bytes_and_graph(self):
        # Real A/B certificates: identical outputs, different graph names and SHA.
        # The old host passed mutable paths to a child verifier; replacing A
        # with B immediately before spawn falsely marked the A artifact proved.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve(strict=True);src=root/"race.nol";cert=root/"race.json";artifact=root/"race.nolg"
            raw=INPUT.read_bytes();text_a=self.source
            text_b=text_a.replace(text_a.splitlines()[0],"@R 1 race_other",1)
            ga=self.p.compile_source(text_a,self.cat);gb=self.p.compile_source(text_b,self.cat)
            self.assertNotEqual(ga["graph_sha256"],gb["graph_sha256"])
            def issue(text):
                src.write_bytes(text.encode("utf8"))
                code,r=invoke(["prove","--source",str(src),"--input","-"],raw)
                self.assertEqual(code,0,r);return r["certificate"]
            a=issue(text_a);b=issue(text_b)
            self.assertEqual(a["output_sha256"],b["output_sha256"])
            self.assertNotEqual(a["certificate_sha256"],b["certificate_sha256"])
            loaded,check=nol.ref_artifact_modules();host=loaded["nol_ref_artifact_host"];codec=loaded["nol_ref_artifact"]
            pmod=nol.ref_proof_module()
            paths=[ROOT/"nol.py",ROOT/"src/cli/nol_ref_artifact_host.py"]
            registry=self.modules["nol_ref_registry"].GraphRegistry(self.cat,type(self).runner,verify_sources=type(self).verify)
            opts={"--artifact":str(artifact),"--source":str(src),"--certificate":str(cert),"--input":raw.decode()}
            src.write_bytes(text_a.encode());cert.write_text(json.dumps(b),encoding="utf8")
            artifact.write_bytes(self.pack(ga,proof=b["certificate_sha256"]))
            calls=[]
            def swap_and_verify(certificate,text,payload,reg,**kwargs):
                calls.append(text)
                # Swap BOTH externally visible paths after the host has read
                # them. Actual pinned verification receives the captured values.
                src.write_bytes(text_b.encode());cert.write_text(json.dumps(b),encoding="utf8")
                return pmod.verify_certificate(certificate,text,payload,reg,**kwargs)
            def execute(verifier):
                return host.execute("verify-packed",opts,lambda path:Path(path).read_bytes().decode(),registry,self.p,self.modules["nol_ref_runtime"],codec,self.loaded,{},paths,check,native_verify=verifier)
            with self.assertRaises(ValueError):execute(swap_and_verify)
            self.assertEqual(calls,[])
            # Normal A certificate/graph continues to verify A from its
            # captured bytes even when the original source and certificate race.
            src.write_bytes(text_a.encode());cert.write_text(json.dumps(a),encoding="utf8")
            artifact.write_bytes(self.pack(ga,proof=a["certificate_sha256"]))
            r=execute(swap_and_verify)
            self.assertEqual(calls,[text_a]);self.assertTrue(r["proof_verified"],r)
            self.assertEqual(r["verification"]["graph_sha256"],ga["graph_sha256"])
            self.assertEqual(r["verification"]["source_sha256"],a["source_sha256"])
            self.assertEqual(r["verification"]["input_sha256"],a["input_sha256"])
            self.assertEqual(r["verification"]["output_sha256"],a["output_sha256"])
            self.assertEqual(r["verification"]["certificate_sha256"],a["certificate_sha256"])
            self.assertEqual(src.read_bytes().decode(),text_b)
            # Corrupt trusted verifier receipt in the test harness, ensuring
            # host-side explicit binding rejects inconsistent output/graph.
            for field in ("graph_sha256","contract_sha256","source_sha256","input_sha256","output_sha256","certificate_sha256"):
                src.write_bytes(text_a.encode());cert.write_text(json.dumps(a),encoding="utf8")
                def wrong(certificate,text,payload,reg,**kwargs):
                    verified=pmod.verify_certificate(certificate,text,payload,reg,**kwargs)
                    return {**verified,field:"0"*64}
                rejected=execute(wrong)
                self.assertEqual(rejected["status"],"HOLD");self.assertFalse(rejected["proof_verified"])
            print(json.dumps({"test":"proof_race_binding","artifact_graph_A":ga["graph_sha256"],"certificate_graph_B":gb["graph_sha256"],"wrong_B_rejected_before_verifier":True,"captured_A_verified_after_path_swap":True,"mismatched_verifier_fields_rejected":6,"certificate_sha256":r["verification"]["certificate_sha256"],"output_sha256":r["verification"]["output_sha256"]}))
    def test_malformed_and_detached(self):
        good=self.pack();body=good[:-32];bad=[good[:-1],good+b"x",b"",b"x"*262145]
        # Corrected checksum mutations exercise parser, not just checksum gate.
        for index,value in ((0,ord("X")),(5,8),(6,body[6]^1),(38,body[38]^1)):
            m=bytearray(body);m[index]=value;bad.append(reseal(m))
        pos=70;bad.append(reseal(body[:pos]+b"\xff\xff\xff\xff\x80"+body[pos+1:]))
        self.assertLess(body[pos],128);bad.append(reseal(body[:pos]+bytes([body[pos]|0x80,0])+body[pos+1:]))
        r=_Reader(body);r.take(pos);count=r.varint();slen=r.varint();first=r.take(slen);second_start=r.pos;second_len=r.varint();r.take(second_len);second_end=r.pos
        bad.append(reseal(body[:second_start]+_enc_varint(len(first))+first+body[second_end:]))
        for _ in range(count-2):r.take(r.varint())
        name_offset=r.pos
        bad.append(reseal(body[:name_offset]+_enc_varint(count)+body[name_offset+1:]))
        for b in bad:
            with self.assertRaises(ValueError):self.unpack(b)
        cat=json.loads(json.dumps(self.cat));cat["repo.graph_index.v1"]["effect"]="network"
        with self.assertRaises(ValueError):self.unpack(good,cat)
        cat=json.loads(json.dumps(self.cat));cat["repo.graph_index.v1"]["source_sha256"]="0"*64
        with self.assertRaises(ValueError):self.unpack(good,cat)
        registry=self.modules["nol_ref_registry"].GraphRegistry(self.cat,type(self).runner,verify_sources=type(self).verify)
        child=registry.attach(self.graph)
        parent_lines=["@R 1 parent"]+[f"in {k}:{v}" for k,v in sorted(self.graph["inputs"].items())]
        parent_lines += [f"node child={child['node_id']}@{child['version']}#{child['source_sha256']}"]
        parent_lines += [f"${k}>child.{k}" for k in sorted(self.graph["inputs"])]
        parent_lines += [f"emit {k}=child.{k}" for k in sorted(self.graph["outputs"])]
        parent=self.p.compile_source("\n".join(parent_lines)+"\n",registry.catalog())
        packed=self.pack(parent,registry.catalog());self.assertEqual(self.unpack(packed,registry.catalog())["graph"],parent)
        other=self.p.compile_source(self.source.replace("@R 1 selfhost","@R 1 other",1),self.cat);ref=registry.attach(other)
        registry.detach(ref["node_id"]);self.assertEqual(self.unpack(packed,registry.catalog())["graph"],parent)
        registry.detach(child["node_id"])
        with self.assertRaises(ValueError):self.unpack(packed,registry.catalog())
        print(json.dumps({"test":"fail_closed","invalid_artifacts":len(bad),"catalog_effect_pin_rejections":2,"unrelated_detach_survives":True,"required_child_detach_rejected":True}))
if __name__=="__main__":unittest.main()
