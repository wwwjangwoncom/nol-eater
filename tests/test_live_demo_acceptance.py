
#!/usr/bin/env python3
"""Independent browser acceptance for the live graph demo. No remote requests.
Run baseline (reports FAILs honestly): python tests/test_live_demo_acceptance.py
Strict candidate: python tests/test_live_demo_acceptance.py --strict
Optional --repo PATH to inspect integrated source; --out PATH for receipt/screenshots.
Production verification: --base-url https://wwwjangwoncom.github.io/nol-eater/ --strict
Requires existing Playwright + Chrome; not physical-mobile verification.
"""
import argparse, hashlib, json, os, pathlib, re, statistics, subprocess, sys, threading, time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

parser=argparse.ArgumentParser()
parser.add_argument("--repo", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
parser.add_argument("--out", type=pathlib.Path)
parser.add_argument("--strict", action="store_true")
parser.add_argument("--base-url", choices=["https://wwwjangwoncom.github.io/nol-eater/"],
                    help="Explicit read-only published demo verification; compares actual served app source SHA with local reference commit.")
args=parser.parse_args()
root=args.repo.resolve()
cases={}
def check(name, passed, evidence):
    cases[name]={"pass":bool(passed),"evidence":evidence}
def run(page,js):
    return page.evaluate(js)
def sha(raw):
    return hashlib.sha256(raw).hexdigest()
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*unused): pass
server=None
if args.base_url:
    base=args.base_url
else:
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(root/"docs")))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_address[1]}/"
errors=[]
external=[]
browser_version=""
started=time.perf_counter()
if args.out:args.out.mkdir(parents=True,exist_ok=True)
def snapshot(page,name):
    v=run(page,"""() => {
      const svg=document.querySelector('#wireSvg'), body=document.documentElement,
        stage=document.querySelector('#stage'), nodes=[...document.querySelectorAll('#wireSvg .wire-node')],
        rects=nodes.map(n=>({uid:n.getAttribute('data-uid'),x:n.getBoundingClientRect().x,
          y:n.getBoundingClientRect().y,w:n.getBoundingClientRect().width,h:n.getBoundingClientRect().height}));
      const box=svg.getBoundingClientRect(),st=stage.getBoundingClientRect();
      return {screenshot_viewport:[innerWidth,innerHeight],page_scroll:[body.scrollWidth,body.scrollHeight],
        svg:[box.x,box.y,box.width,box.height],stage:[st.x,st.y,st.width,st.height],
        viewBox:svg.getAttribute('viewBox'),node_count:nodes.length,rects,
        svg_visible:box.width>0&&box.height>0,
        horizontal_overflow:body.scrollWidth>innerWidth,
        nodes_viewport_visible:rects.filter(r=>r.x+r.w>0&&r.x<innerWidth&&r.y+r.h>0&&r.y<innerHeight).length,
        node_rect_overlaps:rects.flatMap((a,i)=>rects.slice(i+1).filter(b=>a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y).map(b=>[a.uid,b.uid]))};
    }""")
    if args.out:page.screenshot(path=str(args.out/(name+".png")),full_page=True)
    return v
def reset(page):
    return run(page,"""() => { const r=window.demoV3.liveRunner; r.resetPipeline(); return r.runPipeline(); }""")
def ready(page):
    for _ in range(100):
        if page.evaluate('() => window.demoV2Ready === true'):return
        page.wait_for_timeout(100)
    raise RuntimeError('Application not ready: '+str(errors))
def receipt(page):
    return run(page,"""() => window.demoV3.liveRunner.getState()""")
def step(page,script):
    return run(page,script)
def attach_watch(page):
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:external.append(r.url) if not r.url.startswith(base) and r.url!="about:blank" else None)
try:
    with sync_playwright() as pw:
        chrome=os.environ.get("NOL_CHROMIUM",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        opts={"headless":True,"args":["--disable-background-networking","--disable-sync","--disable-extensions"]}
        if pathlib.Path(chrome).exists():opts["executable_path"]=chrome
        browser=pw.chromium.launch(**opts)
        browser_version=browser.version
        page=browser.new_page(viewport={"width":1920,"height":1080})
        attach_watch(page)
        initial_response=page.goto(base+"demo/index.html")
        ready(page)
        if args.base_url:
            checked=[]
            for asset in ("live_runner.mjs","demo_v2.mjs","workspace_editor.mjs","workspace_schema.mjs","lod_100k_canvas.mjs","demo.css"):
                expected=subprocess.check_output(["git","-C",str(root),"show","HEAD:docs/demo/"+asset])
                response=page.request.get(base+"demo/"+asset)
                actual=response.body()
                checked.append({"asset":asset,"http_status":response.status,"served_sha256":sha(actual),"expected_git_sha256":sha(expected),
                                "match":response.status==200 and actual==expected})
            check("production_asset_sha_parity",initial_response.status==200 and all(x["match"] for x in checked),
                  {"page_http":initial_response.status,"assets":checked,"note":"Reference Git tree parity verifies these served assets; does not infer whole deployed commit identity."})
        page.locator("#btnLiveWire").click()
        default=reset(page)
        desktop=snapshot(page,"desktop_baseline")
        check("desktop_layout",not desktop["horizontal_overflow"] and desktop["node_count"]==4,desktop)
        raw=run(page,"""() => Array.from({length:100},()=>window.demoV3.liveRunner.runPipeline())""")
        hashes=[r.get("result_sha256") for r in raw]
        times=[r.get("elapsed_ms",0) for r in raw]
        trace_output_hashes=[[t.get("output_sha256") for t in r.get("trace",[])] for r in raw]
        check("100_run_determinism",len(set(hashes))==1 and all(r["status"]=="PASS" and r.get("runtime_llm_calls")==0 for r in raw),
              {"run_count":len(raw),"unique_result_hashes":len(set(hashes)),
               "unique_trace_output_hashes":len({tuple(x) for x in trace_output_hashes}),
               "median_ms":statistics.median(times),"min_ms":min(times),"max_ms":max(times),
               "hashes":hashes,"elapsed_ms":times,"first_receipt":raw[0]})
        # Cut middle edge. Detached branch must not produce verified output.
        severed=step(page,"""() => {
          const r=window.demoV3.liveRunner;r.resetPipeline();r.detach('e2');return r.runPipeline();
        }""")
        executed=[x.get("uid") for x in severed.get("trace",[]) if x.get("status") in ("OK","REUSED")]
        check("disconnected_middle_wire",severed.get("status")!="PASS" or ("n3" not in executed and "n4" not in executed),
              {"executed_uids":executed,"receipt":severed})
        # Multi-input single-port sink: second edge must safely reject OR deterministic explicit semantics.
        # Same graph built in opposite edge insertion order must never produce different completed outputs.
        multi=step(page,"""() => {
          const r=window.demoV3.liveRunner;
          function trial(reverse) {
            r.resetPipeline();r.detach('e2');
            const choices=reverse?[['n2','n3'],['n1','n3']]:[['n1','n3'],['n2','n3']];
            const connections=choices.map(([a,b])=>r.connect(a,b));
            const receipt=r.runPipeline();
            return {connections,receipt,hash_output:receipt.trace.find(t=>t.uid==='n3')?.output_sha256};
          }
          return {forward:trial(false),reverse:trial(true)};
        }""")
        f,rv=multi["forward"],multi["reverse"]
        safe_rejected=(not all(f["connections"]) and not all(rv["connections"]))
        explicit=f["receipt"].get("status")!="PASS" and rv["receipt"].get("status")!="PASS"
        stable=bool(f.get("hash_output")) and f["hash_output"]==rv.get("hash_output")
        check("multiple_inputs_no_last_edge_wins",safe_rejected or explicit or stable,multi)
        cap=step(page,"""() => {
          const r=window.demoV3.liveRunner; r.resetPipeline(); const attempts=[];
          for(let i=0;i<8;i++) { const n=r.addNode('hash.sha256.v1');attempts.push({accepted:!!n,count:r.getState().nodeCount}); }
          return {attempts,state:r.getState(),toast:document.querySelector('#wireToast').textContent};
        }""")
        check("capacity_beyond_six",cap["state"]["nodeCount"]>=12,cap)
        crowded=snapshot(page,"expanded_baseline")
        check("expanded_nodes_nonoverlap",not crowded["node_rect_overlaps"],crowded)
        # Clicking a truly empty zoom region must not strand the user at zero nodes without usable recovery.
        reset(page)
        zoom=step(page,"""() => {
          const svg=document.querySelector('#wireSvg');
          const before=svg.getAttribute('viewBox');
          const box=svg.getBoundingClientRect();
          let evt=new WheelEvent('wheel',{deltaY:-1100,clientX:box.right-10,clientY:box.bottom-10,bubbles:true,cancelable:true});
          svg.dispatchEvent(evt);
          return {before,after:svg.getAttribute('viewBox'),count:window.demoV3.liveRunner.getState().nodeCount,
             nodeDOM:document.querySelectorAll('#wireSvg .wire-node').length,
             stageLegend:document.querySelector('#stageLegend')?.textContent,
             zoomResetExists:!!document.querySelector('#btnZoomReset')};
        }""")
        # Workbench baseline has no wheel zoom; user report also applies universe/Lod mode.
        page.locator("#btnOverview").click()
        initial=run(page,"""() => ({view:document.querySelector('#graph').getAttribute('viewBox'),visible:document.querySelector('#kpiCount').textContent})""")
        box=page.locator("#graph").bounding_box()
        if box:
            page.mouse.move(box["x"]+box["width"]-10,box["y"]+box["height"]-10)
            for i in range(16):page.mouse.wheel(0,-600)
            page.wait_for_timeout(150)
        universe=run(page,"""() => ({view:document.querySelector('#graph').getAttribute('viewBox'),visible:document.querySelector('#kpiCount').textContent,status:document.querySelector('#status').textContent,metrics:document.querySelector('#metrics').textContent,graphNodes:document.querySelector('#graph').childElementCount})""")
        page.locator("#btnLod100k").click()
        initial_lod=run(page,"""() => ({stats:window.demoV3.lod100k.getStats(),hud:document.querySelector('#lodHud').textContent})""")
        box=page.locator("#lodCanvas").bounding_box()
        if box:
            page.mouse.move(box["x"]+box["width"]-2,box["y"]+box["height"]-2)
            for i in range(24):page.mouse.wheel(0,-600)
            page.wait_for_timeout(150)
        final_lod=run(page,"""() => ({stats:window.demoV3.lod100k.getStats(),hud:document.querySelector('#lodHud').textContent})""")
        if args.out:page.screenshot(path=str(args.out/"lod_zoom.png"),full_page=True)
        # Zero visible nodes (if reported by app) may be valid spatially but must offer recovery status/navigation.
        visible_val=final_lod["stats"].get("visibleNodes",final_lod["stats"].get("visibleRendered",final_lod["stats"].get("renderedNodes",None)))
        if visible_val is None:
            match=re.search(r'drawn ([\d,]+) pts',final_lod['hud'])
            if match:visible_val=int(match.group(1).replace(',',''))
        recovery_ui=run(page,"""() => {const r=document.querySelector('[data-testid=lod-empty-recovery]');return r&&!r.hidden?{text:r.textContent,reset:!!r.querySelector('button')}:null}""")
        recovery=bool(recovery_ui and recovery_ui.get('reset')) or bool(final_lod["hud"] and any(word in final_lod["hud"].lower() for word in ("empty","reset","zoom out","navigate","no nodes")))
        recovered=None
        if visible_val==0 and recovery_ui and recovery_ui.get("reset"):
            page.locator("[data-testid=lod-empty-reset]").click(timeout=4000)
            page.wait_for_timeout(150)
            recovered=run(page,"""() => ({stats:window.demoV3.lod100k.getStats(),hidden:document.querySelector('[data-testid=lod-empty-recovery]')?.hidden})""")
            if args.out:page.screenshot(path=str(args.out/"lod_recovered.png"),full_page=True)
        reset_proven=bool(recovered and recovered.get("stats",{}).get("visibleRendered",0)>0 and recovered.get("hidden"))
        check("empty_space_zoom_recovery",visible_val is not None and (visible_val>0 or (recovery and reset_proven)),
              {"wire_zoom":zoom,"universe_before":initial,"universe_after":universe,
               "lod_before":initial_lod,"lod_after":final_lod,"visible_value":visible_val,"recovery_text":recovery,"recovery_ui":recovery_ui,"actual_reset":recovered})

        # A presentation group is a nondestructive reusable reference, not a new flattened program.
        superinfo=step(page,"""() => {
          const r=window.demoV3.liveRunner;r.resetPipeline();const beforeRun=r.runPipeline();
          const w=window.demoV3.workspaceEditor;
          if(!w||typeof w.extract!=='function')return {status:'HOLD',reason:'workspace editor API absent',runner_api:Object.keys(r).sort()};
          const before=JSON.parse(JSON.stringify(w.extract()));
          const ids=['n2','n3'];
          w.select(ids); const created=w.group();
          const grouped=JSON.parse(JSON.stringify(w.extract()));
          const groups=JSON.parse(JSON.stringify(w.getGroups()));
          const afterGroupRun=r.runPipeline();
          const expandedResult=w.expand();
          const expanded=JSON.parse(JSON.stringify(w.extract()));
          const afterExpandRun=r.runPipeline();
          const reuseResult=w.reuseGroup?.();
          const reused=JSON.parse(JSON.stringify(w.extract()));
          const refs=JSON.parse(JSON.stringify(w.getGroups()));
          const subset=w.runRefs?.();
          return {status:'OBSERVED',ids,created,groups,before,grouped,expanded,expandedResult,
             beforeRun,afterGroupRun,afterExpandRun,reuseResult,reused,refs,subset};
        }""")
        def topology(doc):
            return (sorted(doc.get("nodes",[]),key=lambda n:n["uid"]),sorted(doc.get("edges",[]),key=lambda e:e["id"]))
        preserved=False
        if superinfo.get("status")=="OBSERVED":
            b,g,e=(superinfo[x] for x in ("before","grouped","expanded"))
            member_match=[x for x in superinfo["groups"] if sorted(x.get("members",[]))==sorted(superinfo["ids"])]
            observed_hashes=[superinfo[x].get("result_sha256") for x in ("beforeRun","afterGroupRun","afterExpandRun")]
            observed_outputs=[[t.get("output_sha256") for t in superinfo[x].get("trace",[])] for x in ("beforeRun","afterGroupRun","afterExpandRun")]
            preserved=bool(member_match and topology(b)==topology(g)==topology(e) and
              len(set(observed_hashes))==1 and len({tuple(x) for x in observed_outputs})==1 and
              all(superinfo[x].get("status")=="PASS" for x in ("beforeRun","afterGroupRun","afterExpandRun")))
            group=member_match[0] if member_match else {}
            group_version=group.get("version_sha256","")
            aliases=[x for x in superinfo.get("refs",[]) if sorted(x.get("members",[]))==sorted(superinfo["ids"])]
            subset=superinfo.get("subset") or {}
            subset_active={t.get("uid") for t in subset.get("trace",[]) if t.get("status") in ("OK","REUSED")}
            identity_match=(len(aliases)==2 and len({a.get("id") for a in aliases})==2 and all(a.get("version_sha256")==group_version for a in aliases))
            preserved=bool(preserved and re.fullmatch("[a-f0-9]{64}",group_version) and identity_match and topology(b)==topology(superinfo.get("reused",{})) and subset.get("status")=="PASS" and subset_active=={"n1","n2","n3"})
            superinfo["group_address_version_present"]=bool(re.fullmatch("[a-f0-9]{64}",group_version))
            superinfo["alias_identity_match"]=identity_match
            superinfo["subset_active_uids"]=sorted(subset_active)
            superinfo["group_member_dependency_edges"]=len([ed for ed in g.get("edges",[]) if ed["from"] in superinfo["ids"] or ed["to"] in superinfo["ids"]])
            superinfo["registry_limit"]="Browser workspace reference group, not a separate packaged executable registry."
        check("supernode_reusable_reference",preserved,superinfo)

        # 1,000 actual executable nodes, not the unrelated synthetic LOD point fixture.
        large=step(page,"""() => {
          const r=window.demoV3.liveRunner;
          if(typeof r.replaceGraph!=='function')return {status:'HOLD',reason:'bounded graph import API absent'};
          const nodes=[],edges=[],defs=['ingest.ci_log.v1','json.normalize.v1','hash.sha256.v1','report.receipt.v1'];
          for(let row=0;row<250;row++) for(let col=0;col<4;col++){
            const uid='qa'+row+'_'+col;
            nodes.push({uid,defId:defs[col],x:120+260*col,y:100+100*row});
            if(col)edges.push({id:'qaedge'+row+'_'+col,from:'qa'+row+'_'+(col-1),to:uid});
          }
          r.clearCache?.();
          const t0=performance.now(),accepted=r.replaceGraph({nodes,edges}),import_ms=performance.now()-t0;
          if(!accepted)return {status:'REJECTED',accepted,import_ms};
          const a=performance.now(),first=r.runPipeline(),first_wall_ms=performance.now()-a;
          const b=performance.now(),second=r.runPipeline(),second_wall_ms=performance.now()-b;
          const summary=v=>({status:v.status,nodes_executed:v.nodes_executed,nodes_reused:v.nodes_reused,nodes_dormant:v.nodes_dormant,
            edges_active:v.edges_active,elapsed_ms:v.elapsed_ms,result_sha256:v.result_sha256,topology_sha256:v.topology_sha256,
            runtime_llm_calls:v.runtime_llm_calls,trace_count:v.trace.length});
          return {accepted,import_ms,first_wall_ms,second_wall_ms,first:summary(first),second:summary(second),state:{nodes:r.getState().nodeCount,edges:r.getState().edgeCount}};
        }""")
        first,second=large.get("first",{}),large.get("second",{})
        check("1000_node_import_and_replay",large.get("accepted") and large.get("state")=={"nodes":1000,"edges":750} and
              first.get("status")==second.get("status")=="PASS" and first.get("nodes_executed")==1000 and
              second.get("nodes_reused")==1000 and second.get("nodes_executed")==0 and first.get("result_sha256")==second.get("result_sha256") and
              first.get("runtime_llm_calls")==second.get("runtime_llm_calls")==0,large)
        reset(page)
        mob=browser.new_page(viewport={"width":390,"height":844},device_scale_factor=2,is_mobile=True,has_touch=True)
        attach_watch(mob);mob.goto(base+"demo/index.html");ready(mob)
        mob.locator("#btnLiveWire").tap()
        mobile=snapshot(mob,"mobile_emulated")
        check("mobile_layout_emulation",not mobile["horizontal_overflow"] and mobile["node_count"]==4 and mobile["svg_visible"],
              dict(mobile,physical_device=False))
        touch={"physical_device":False}
        try:
            # Interact through real Playwright mobile-emulated taps, never dispatch synthetic click.
            mob.locator("#btnResetWire").tap(timeout=4000)
            mob.locator("#btnRunWire").tap(timeout=4000)
            touch["run_status"]=receipt(mob)["lastRun"]["status"]
            # A straight SVG path has a zero-height CSS bounding box, yet its stroke is clickable.
            # Use its actual midpoint in CSS screen coordinates and a real browser touchscreen tap.
            mob.locator("#wireSvg").scroll_into_view_if_needed()
            point=run(mob,"""() => {const p=document.querySelector('#wireSvg .wire-edge');
              const xy=p.getPointAtLength(p.getTotalLength()/2).matrixTransform(p.getScreenCTM());
              const target=document.elementFromPoint(xy.x,xy.y);
              return {x:xy.x,y:xy.y,hit:target?.getAttribute('data-edge-id')||null,
                stroke_width:getComputedStyle(p).strokeWidth}}""")
            touch["wire_midpoint"]=point
            mob.touchscreen.tap(point["x"],point["y"])
            touch["after_detach_edges"]=receipt(mob)["edgeCount"]
            mob.locator('#wireSvg .wire-port.port-out[data-uid="n1"]').tap(timeout=4000)
            mob.locator('#wireSvg .wire-port.port-in[data-uid="n2"]').tap(timeout=4000)
            touch["after_attach_edges"]=receipt(mob)["edgeCount"]
            mob.locator("#btnRunWire").tap(timeout=4000)
            touch["reconnected_status"]=receipt(mob)["lastRun"]["status"]
            touch["port_css_px"]=run(mob,"""() => [...document.querySelectorAll('#wireSvg .wire-port')].map(x=>{const b=x.getBoundingClientRect();return {width:b.width,height:b.height}})""")
        except Exception as e:touch["error"]=str(e)[:1500]
        check("mobile_touch_wire_interaction",touch.get("run_status")=="PASS" and touch.get("after_detach_edges")==2 and touch.get("after_attach_edges")==3 and touch.get("reconnected_status")=="PASS",touch)

        browser.close()
finally:
    if server:server.shutdown()
check("network_console_clean",not errors and not external,{"external_requests":external,"page_errors":errors})
commit=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
report={"commit":None if args.base_url else commit,"reference_commit":commit,"target":args.base_url or "local-loopback","browser_version":browser_version,"elapsed_s":round(time.perf_counter()-started,3),"test_mode":"strict" if args.strict else "diagnostic",
        "cases":cases,"passed":sum(c["pass"] for c in cases.values()),"failed":sum(not c["pass"] for c in cases.values()),"physical_mobile":False,
        "note":"Browser instrumentation executes actual application; no LLM or external service. Timings depend on machine and browser; no universal claim."}
result=json.dumps(report,ensure_ascii=False,indent=2)
if args.out:(args.out/"receipt.json").write_text(result+"\n",encoding="utf8")
print(json.dumps(report,ensure_ascii=True,indent=2))
if args.strict and report["failed"]:sys.exit(1)
