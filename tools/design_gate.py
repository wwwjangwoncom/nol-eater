#!/usr/bin/env python3
"""Opt-in source-bound design gate; proves declared CSS and audit calculations, not browser truth."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import struct
import zlib
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = {"apple-hig","material-3","fluent-2","ibm-carbon","atlassian","ant-design"}
PLAN = "design_plan.json"
AUDIT = "design_audit.json"
SCHEMA = "nol.design-plan.v1"
SCOPE = "declared-css-and-screens"
MAX_FILE=20_000_000
SOURCE_EXTS={".css",".html",".htm",".js",".mjs",".ts",".tsx",".jsx",".vue",".svelte"}
GENERATED_DIRS={".git","node_modules","dist","build",".cache","__pycache__"}

class Hold(ValueError): pass

def require(ok, reason):
    if not ok: raise Hold(reason)
def canonical(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False).encode("utf8")
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(v): return sha(canonical(v))
def read_json(p):
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=MAX_FILE,"missing_or_large_json")
    def unique(rows):
        out={}
        for k,v in rows:
            require(k not in out and k not in {"__proto__","constructor","prototype"},"duplicate_or_forbidden_key")
            out[k]=v
        return out
    return json.loads(p.read_bytes(), object_pairs_hook=unique, parse_constant=lambda _ : (_ for _ in ()).throw(Hold("nonfinite_json")))
def fields(obj,required,optional=()):
    require(type(obj) is dict and set(required)<=set(obj)<=set(required)|set(optional),"unexpected_or_missing_fields")
def safe_path(root, rel):
    require(type(rel) is str and len(rel)<=300 and re.fullmatch(r"[A-Za-z0-9_. /-]+",rel) and not rel.startswith("/") and "\\" not in rel,"unsafe_relative_path")
    parts=Path(rel).parts
    require(parts and Path(rel).as_posix()==rel and all(x not in ("..",".") and not x.startswith(".") and not x.endswith((" ",".")) for x in parts),"unsafe_relative_path")
    p=root.joinpath(*parts)
    require(p.resolve().is_relative_to(root) and p.is_file() and p.stat().st_size<=MAX_FILE,"missing_or_unsafe_file")
    for q in [p,*p.parents]:
        if q==root: break
        require(not q.is_symlink(),"symlink_blocked")
    return p
def node(node_id,payload):
    cmd=[sys.executable,"-X","utf8","-B",str(ROOT/"nol.py"),"run",node_id,"--input","-"]
    p=subprocess.run(cmd,input=canonical(payload),capture_output=True,timeout=40,check=False,cwd=ROOT)
    require(p.returncode==0,"nol_node_failed:"+node_id)
    r=json.loads(p.stdout)
    require(r.get("node_id")==node_id and r.get("extra_llm_calls")==0 and r.get("result",{}).get("type")=="object","invalid_node_receipt")
    value=r["result"]["value"]
    require(r.get("result_sha256")==digest(value),"node_receipt_sha_mismatch")
    return {"node_id":node_id,"result_sha256":r["result_sha256"],"input_sha256":digest(payload),"value":value}
def registry_binding():
    module=ROOT/"src/cli/design_systems_nodes.py"; data=module.with_name("design_systems_data")
    source=module.read_bytes().replace(b"\r\n",b"\n")
    code=(ROOT/"nol.py").read_text(encoding="utf8")
    pin=re.search(r'"design_systems_nodes\.py"\s*:\s*"([0-9a-f]{64})"',code)
    manifest_pin=re.search(rb'MANIFEST_SHA256\s*=\s*"([0-9a-f]{64})"',source)
    raw=(data/"manifest.json").read_bytes()
    require(pin and sha(source)==pin.group(1) and manifest_pin and sha(raw)==manifest_pin.group(1).decode(),"registry_pin_mismatch")
    manifest=json.loads(raw); files=manifest["files"]
    actual={p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file() and p.name!="manifest.json"}
    require(actual==set(files),"bundle_file_inventory_mismatch")
    for rel,m in sorted(files.items()):
        b=safe_path(data.resolve(),rel).read_bytes()
        require(len(b)==m["bytes"] and sha(b)==m["sha256"],"bundle_file_sha_mismatch")
    return {"module_sha256":pin.group(1),"manifest_sha256":sha(raw),"files_sha256":digest(files)}
def png_dimensions(b):
    require(len(b)>=33 and b[:8]==b"\x89PNG\r\n\x1a\n","evidence_png_required")
    pos=8;info=None;idat=[];ended=False
    while pos+12<=len(b):
        n=struct.unpack(">I",b[pos:pos+4])[0];tag=b[pos+4:pos+8];end=pos+12+n
        require(n<=MAX_FILE and end<=len(b),"invalid_png_chunk")
        block=b[pos+8:pos+8+n];crc=struct.unpack(">I",b[pos+8+n:end])[0]
        require(zlib.crc32(tag+block)&0xffffffff==crc,"png_crc_mismatch")
        if pos==8:
            require(tag==b"IHDR" and n==13,"invalid_png_header")
            info=struct.unpack(">IIBBBBB",block)
        elif tag==b"IHDR":raise Hold("duplicate_png_header")
        if tag==b"IDAT":idat.append(block)
        if tag==b"IEND":require(n==0 and end==len(b),"invalid_png_end");ended=True;break
        pos=end
    require(info and ended and idat,"incomplete_png")
    w,h,depth,color,compression,filter_type,interlace=info
    require(0<w<=20000 and 0<h<=20000 and w*h<=20_000_000 and depth==8 and color in (0,2,4,6) and compression==filter_type==interlace==0,"unsupported_png_format")
    channels={0:1,2:3,4:2,6:4}[color]; row=1+w*channels; expected=row*h
    stream=zlib.decompressobj();raw=stream.decompress(b"".join(idat),expected+1)
    require(len(raw)==expected and stream.eof and not stream.unused_data and all(raw[i]<=4 for i in range(0,len(raw),row)),"invalid_png_image_data")
    return w,h

def file_bind(root,paths,kind):
    require(type(paths) is list and 1<=len(paths)<=500 and all(type(x)is str for x in paths) and len(paths)==len(set(x.casefold() for x in paths)),"invalid_"+kind+"_list")
    out=[]
    for rel in sorted(paths):
        p=safe_path(root,rel); b=p.read_bytes(); row={"path":rel,"sha256":sha(b),"bytes":len(b)}
        if kind=="evidence":
            w,h=png_dimensions(b);row.update(width=w,height=h)
        out.append(row)
    return out
def source_inventory(root,scope_roots):
    require(type(scope_roots)is list and 1<=len(scope_roots)<=20 and all(type(x)is str for x in scope_roots) and len(set(scope_roots))==len(scope_roots),"invalid_source_roots")
    found=set();excluded=[];count=0
    for rel in sorted(scope_roots):
        require(rel=="." or (re.fullmatch(r"[A-Za-z0-9_. /-]{1,300}",rel) and not rel.startswith("/") and all(x not in (".","..") and not x.startswith(".") for x in Path(rel).parts)),"unsafe_scope_root")
        d=root if rel=="." else root/rel
        require(d.is_dir() and d.resolve().is_relative_to(root) and not d.is_symlink(),"invalid_scope_directory")
        for here,dirs,files in os.walk(d,followlinks=False):
            here=Path(here);require(not here.is_symlink() and here.resolve().is_relative_to(root),"unsafe_scope_directory")
            for name in list(dirs):
                sub=here/name
                if name in GENERATED_DIRS:dirs.remove(name);excluded.append(sub.relative_to(root).as_posix());continue
                require(not sub.is_symlink() and sub.resolve().is_relative_to(root),"unsafe_scope_directory")
            for name in files:
                count+=1;require(count<=100000,"scope_inventory_too_large")
                path=here/name
                if path.suffix.lower() in SOURCE_EXTS:
                    require(not path.is_symlink() and path.resolve().is_relative_to(root),"unsafe_scope_file")
                    found.add(path.relative_to(root).as_posix())
    require(bool(found),"empty_source_inventory")
    return sorted(found),sorted(set(excluded))
def token_inventory(system,tokens):
    require(type(tokens)is dict and 1<=len(tokens)<=100,"token_mapping_required")
    result={}; values={}
    for key,spec in sorted(tokens.items()):
        require(re.fullmatch(r"--nol-(color|spacing|radius|size|typography)-[a-z0-9-]{1,80}",key) is not None,"invalid_token_alias")
        fields(spec,("kind","name"),("theme",))
        kind=spec["kind"]
        require(kind in {"color","spacing","radius","typography"} and (key.startswith("--nol-"+kind+"-") or (kind=="spacing" and key.startswith("--nol-size-"))),"token_kind_mismatch")
        if key.startswith("--nol-size-"):
            require(type(spec["name"]) is str and spec["name"].startswith("size."),"size_token_name_required")
        require(type(spec["name"])is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,140}",spec["name"]),"invalid_token_name")
        receipt=node("design.token_lookup.v1",{"system":system,**spec,"limit":200})
        v=receipt["value"]; matches=v.get("tokens")
        require(v.get("system")==system and v.get("systemStatus")=="verified" and type(matches)is dict and len(matches)>0,"unknown_or_ambiguous_token")
        eligible=[k for k in matches if k==spec["name"]] or [k for k in matches if k.endswith("."+spec["name"])]
        require(len(eligible)==1,"token_name_not_exact_or_ambiguous")
        actual=eligible[0];value=matches[actual]
        # Numeric typography ratios/weights are canonical CSS numbers, never caller replacements.
        if kind=="typography" and type(value) in (int,float):
            require(math.isfinite(value) and value>0,"unsupported_token_value")
            value=str(value)
        require(type(value)is str and bool(value),"unsupported_token_value")
        if kind=="typography":
            require(re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?(?:px|rem|em|pt|%)?|[A-Za-z][A-Za-z0-9 -]{0,100})",value) is not None,"unsupported_typography_value")
        values[key]=value; result[key]={"kind":kind,"token_name":actual,"value":value,"receipt_sha256":receipt["result_sha256"],"system":system,"license":v.get("license"),"theme":v.get("theme")}
    return result,values

def evaluate(root,plan):
    fields(plan,("schema","baseSystem","sourceFiles","tokens","screens","checks","ui","evidenceScope","evidenceFiles"),("aliases","sourceRoots"))
    require(plan["schema"]==SCHEMA and plan["baseSystem"] in SYSTEMS and plan["evidenceScope"]==SCOPE,"invalid_plan")
    base=plan["baseSystem"];binding=registry_binding()
    sources=file_bind(root,plan["sourceFiles"],"source"); evidence=file_bind(root,plan["evidenceFiles"],"evidence")
    roots=plan.get("sourceRoots",["."]);actual_files,excluded=source_inventory(root,roots)
    require(actual_files==sorted(plan["sourceFiles"]),"scope_source_inventory_mismatch")
    inventory,values=token_inventory(base,plan["tokens"])
    aliases=plan.get("aliases",{});require(type(aliases)is dict and len(aliases)<=100,"invalid_aliases")
    css_values=dict(values)
    for alias,target in sorted(aliases.items()):
        require(type(target)is str and target in values and re.fullmatch(r"--nol-shell-[a-z0-9-]{1,80}",alias) is not None and alias not in values,"invalid_alias")
        css_values[alias]="var("+target+")";inventory[alias]={"alias_of":target,"value":values[target],"system":base}
    from design_gate_css import scan_css, derive_contrast_pairs
    css_text=[]; scan=[]
    for row in sources:
        path=safe_path(root,row["path"])
        require(path.suffix.lower() in SOURCE_EXTS,"unsupported_source_type")
        raw_bytes=path.read_bytes();require(sha(raw_bytes)==row["sha256"],"source_changed_during_audit");raw=raw_bytes.decode("utf8")
        foreign=re.findall(r"--(?:md|m3|ant|fluent|cds|ds|apple|carbon)-[\w-]+",raw,re.I)
        if foreign:scan.append("mixed_namespace:"+row["path"])
        if path.suffix.lower()==".css":css_text.append(raw)
        elif re.search(r'<style\b|\bstyle\s*=|\bstyle\s*:\s*\{|\.style\.|<script\b(?![^>]*\bsrc\s*=)|\.setProperty\(|insertRule\(|cssText|setAttribute\(\s*["\']style|createElement\(\s*["\']style|import\s*["\'][^"\']*\.css',raw,re.I):
            scan.append("inline_or_generated_style_outside_scope:"+row["path"])
        if path.suffix.lower() in {".html",".htm"}:
            class Links(HTMLParser):
                def handle_starttag(self,tag,attrs):
                    attrs=dict(attrs)
                    if tag=="link" and "stylesheet" not in (attrs.get("rel") or "").lower().split():return
                    if tag not in {"link","script"}:return
                    u=attrs.get("href" if tag=="link" else "src")
                    require(type(u)is str and re.fullmatch(r"[A-Za-z0-9_. /-]+",u) is not None and not u.startswith("/"),"external_or_dynamic_asset")
                    asset=(path.parent/u).resolve();require(asset.is_relative_to(root) and asset.relative_to(root).as_posix() in actual_files,"unlisted_linked_asset")
            Links().feed(raw)

    require(css_text,"css_source_required")
    scan.extend(scan_css("\n".join(css_text),css_values))
    require(not scan,"CSS_POLICY:"+",".join(sorted(set(scan))[:30]))
    checks=plan["checks"]
    require(type(checks)is list and len(checks)>0,"contrast_checks_required")
    allowed_colors={v.lower() for k,v in values.items() if k.startswith("--nol-color-")}
    for c in checks:
        require(type(c)is dict and all(type(c.get(k))is str and c[k].lower() in allowed_colors for k in ("foreground","background")),"contrast_color_not_from_approved_tokens")
    ui=plan["ui"]
    fields(ui,("focusVisible","keyboardReachable","ariaLabel","touchTargetPx","platform"))
    derived=derive_contrast_pairs("\n".join(css_text),{**values,**{alias:values[target] for alias,target in aliases.items()}})
    require(bool(derived),"source_contrast_unmeasured")
    require(len(checks)+len(derived)<=200,"too_many_contrast_pairs")
    a11y=node("design.a11y_audit.v1",{"checks":[*checks,*derived],"ui":ui})
    require(a11y["value"].get("overall")=="PASS" and a11y["value"].get("summary",{}).get("failAA")==0,"AA_FAIL")
    screens=plan["screens"]
    require(type(screens)is list and 2<=len(screens)<=20,"two_or_more_screen_observations_required")
    screen_receipts=[]; used=set(); screen_ids=set()
    for s in screens:
        fields(s,("id","viewportWidth","layout"),("evidenceFile",))
        require(type(s["id"])is str and s["id"] not in screen_ids,"duplicate_screen")
        screen_ids.add(s["id"]);width=s["viewportWidth"]
        require(type(width)in (int,float) and math.isfinite(width) and width==int(width) and width>0,"invalid_viewport")
        candidates=[r for r in evidence if r["path"] not in used and r["width"]==width and (not s.get("evidenceFile") or r["path"]==s["evidenceFile"])]
        require(len(candidates)==1,"screen_requires_unique_width_matched_png")
        used.add(candidates[0]["path"])
        layout=s["layout"];fields(layout,("columns","gutterPx","marginPx","touchTargetPx"),("platform",))
        rr=node("design.responsive_audit.v1",{"system":base,"viewportWidth":width,"layout":layout})
        findings=rr["value"].get("findings",[])
        require(rr["value"].get("overall")=="PASS" and findings and all(x.get("status")=="PASS" for x in findings),"LAYOUT_UNVERIFIED_OR_FAIL")
        screen_receipts.append({"id":s["id"],"viewportWidth":width,"evidence":candidates[0]["path"],"responsive":rr})
    require(len(set(s["viewportWidth"] for s in screens))>=2 and len(used)==len(evidence),"breakpoint_or_evidence_scope_mismatch")
    require(sources==file_bind(root,plan["sourceFiles"],"source") and evidence==file_bind(root,plan["evidenceFiles"],"evidence"),"artifact_changed_during_audit")
    out={"schema":"nol.design-audit.v1","status":"PASS_SCOPED","baseSystem":base,"scope":SCOPE,
         "coverage":"Only listed source bytes, static CSS and deterministic checks on declared observations; not live browser or universal UI certification.",
         "plan_sha256":digest(plan),"source_scope":{"roots":roots,"inventory":actual_files,"excluded_generated_dirs":excluded},"browser_certification":"HOLD_UNVERIFIED: screenshots and UI observations are not independently replayed","gate_sha256":sha(Path(__file__).read_bytes().replace(b"\r\n",b"\n")),"scanner_sha256":sha(Path(__file__).with_name("design_gate_css.py").read_bytes().replace(b"\r\n",b"\n")),"registry":binding,"sources":sources,"evidence":evidence,
         "tokens":inventory,"token_inventory_sha256":digest(inventory),"source_contrast_pairs":derived,"a11y":a11y,"screens":screen_receipts,"runtime_llm_calls":0}
    out["browser_probe_sha256"]=sha(Path(__file__).with_name("design_gate_browser.py").read_bytes().replace(b"\r\n",b"\n"))
    out["audit_sha256"]=digest(out)
    return out

def browser_replay(root,plan,actual):
    from design_gate_browser import prove, BrowserHold
    try:
        return prove(root,plan,actual,node,safe_path,digest)
    except BrowserHold as e:
        raise Hold("browser_certification_"+str(e)) from None

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("plan","audit","check","check-projects","check-dynamic"));p.add_argument("--project",required=True);p.add_argument("--require-browser",action="store_true")
    p.add_argument("--out");p.add_argument("--soak-seconds",type=int);p.add_argument("--measure-only",action="store_true")
    args=p.parse_args(argv)
    try:
        root=Path(args.project).resolve(); require(root.is_dir(),"project_not_found")
        if args.command=="check-dynamic":
            require(bool(args.out),"dynamic_output_directory_required")
            from design_dynamic_replay import main as dynamic_main
            command=["--project",str(root),"--out",args.out,"--soak-seconds",str(60 if args.soak_seconds is None else args.soak_seconds)]
            if args.measure_only:command.append("--measure-only")
            return dynamic_main(command)
        require(args.out is None and args.soak_seconds is None and not args.measure_only,"dynamic_only_options")
        if args.command=="check-projects":
            registry=read_json(root/"design_gate_projects.json")
            fields(registry,("schema","projects"));require(registry["schema"]=="nol.design-gate-projects.v1","invalid_project_registry")
            projects=registry["projects"];require(type(projects)is list and len(projects)<=100 and all(type(x)is str for x in projects) and len(projects)==len(set(projects)),"invalid_registered_projects")
            receipts=[]
            for rel in projects:
                require(re.fullmatch(r"[A-Za-z0-9_. /-]{1,300}",rel) and not rel.startswith("/") and all(x not in (".","..") and not x.startswith(".") for x in Path(rel).parts),"unsafe_project_path")
                project=root/rel
                require(project.is_dir() and project.resolve().is_relative_to(root) and all(not x.is_symlink() for x in [project,*project.parents] if x!=root),"unsafe_project")
                project_plan=read_json(project/PLAN)
                result=evaluate(project.resolve(),project_plan);require(canonical(read_json(project/AUDIT))==canonical(result),"registered_audit_missing_stale_or_tampered")
                receipt={"project":rel,"audit_sha256":result["audit_sha256"]}
                if args.require_browser:receipt["browser_proof"]=browser_replay(project.resolve(),project_plan,result)
                receipts.append(receipt)
            print(json.dumps({"status":("PASS_STATIC_BROWSER" if args.require_browser else "PASS_SCOPED") if receipts else "NO_PROJECT_REGISTERED","projects":receipts}));return 0 if receipts else 1
        plan=read_json(root/PLAN)
        if args.command=="plan":
            require(not args.require_browser,"browser_requires_audit_or_check")
            print(json.dumps({"status":"PLAN_PRESENT","plan_sha256":digest(plan),"scope":plan.get("evidenceScope")},ensure_ascii=False));return 0
        actual=evaluate(root,plan)
        proof=None
        if args.command=="audit":
            if args.require_browser:proof=browser_replay(root,plan,actual)
            dst=root/AUDIT;require(not dst.is_symlink(),"audit_symlink")
            tmp=root/(AUDIT+".tmp");require(not tmp.exists(),"audit_tmp_exists")
            with tmp.open("xb") as f:f.write(canonical(actual)+b"\n");f.flush();os.fsync(f.fileno())
            os.replace(tmp,dst)
        else:
            recorded=read_json(root/AUDIT)
            require(canonical(recorded)==canonical(actual),"audit_missing_stale_or_tampered")
            if args.require_browser:proof=browser_replay(root,plan,actual)
        output={"status":"PASS_STATIC_BROWSER" if proof else actual["status"],"audit_sha256":actual["audit_sha256"],"scope":actual["scope"],"browser_certification":"PASS_STATIC_BROWSER" if proof else actual["browser_certification"],"source_count":len(actual["sources"]),"screen_count":len(actual["screens"]),"runtime_llm_calls":0}
        if proof:output["browser_proof"]=proof
        print(json.dumps(output,ensure_ascii=False));return 0
    except (Hold, OSError, ValueError, TypeError, KeyError, zlib.error, subprocess.SubprocessError) as e:
        # Do not echo arbitrary input or subprocess output.
        reason=str(e) if isinstance(e,Hold) else type(e).__name__
        print(json.dumps({"status":"HOLD","reason":reason}),file=sys.stderr);return 1

if __name__=="__main__":raise SystemExit(main())
