import {validateWorkspace,encodeShare,decodeShare} from './workspace_schema.mjs';
import {sha256Hex} from './vendor/sha256_preview.mjs';
const NS='http://www.w3.org/2000/svg',KEY='nol.demo.workspace.v1';
const E=(name,attrs={},text)=>{const n=document.createElementNS(NS,name);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n};
const D=(name,cls,text)=>{const n=document.createElement(name);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const LANG={en:{fit:'Fit graph',undo:'Undo',redo:'Redo',copy:'Copy',paste:'Paste',duplicate:'Duplicate',group:'Group refs',expand:'Expand/collapse',reuse:'Reuse group ref',runRefs:'Run reference subset',remove:'Uninstall selected',repair:'Repair broken link',export:'Export JSON',import:'Import JSON',share:'Copy safe link',clear:'New workspace',help:'Shift+click selects multiple. Port→port connects. Drag stars or pan empty space. Scroll to zoom.',storage:'Saved locally',restore:'Workspace restored',bad:'Rejected: invalid or unsupported workspace',empty:'Select node(s) first',copied:'Copied selected node graph',pasted:'Pasted selected graph with new IDs',grouped:'Reference group created; original nodes preserved',deleted:'Detached selected nodes. Shared dependencies preserved',repair_ok:'Reconnected matching predecessor and successor; running verification',repair_hold:'HOLD: only an isolated one-in/one-out injected fault can be repaired automatically',share_ok:'Safe structural link copied',share_hold:'HOLD: link too large or non-structural data; export JSON instead',saved:'Local graph',selection:'selected',nodes:'nodes',edges:'edges',dormant:'No active run',impact:'Connection change',cache:'Cache/provenance',removed:'removed',added:'added',shared:'shared upstream kept'},kr:{fit:'화면 맞춤',undo:'실행 취소',redo:'다시 실행',copy:'복사',paste:'붙여넣기',duplicate:'복제',group:'참조 그룹',expand:'펼치기/접기',reuse:'그룹 참조 재사용',runRefs:'참조 부분 실행',remove:'선택 해제·삭제',repair:'깨진 연결 수리',export:'JSON 내보내기',import:'JSON 불러오기',share:'안전한 링크 복사',clear:'새 작업 공간',help:'Shift+클릭으로 다중 선택. 포트를 연결하고 노드를 끄세요. 빈 공간 드래그·스크롤로 확대/이동.',storage:'로컬 저장됨',restore:'작업 공간 복구됨',bad:'거부: 잘못되거나 지원하지 않는 작업 공간',empty:'노드를 먼저 선택하세요',copied:'선택 그래프 복사 완료',pasted:'새 ID로 선택 그래프 붙여넣음',grouped:'참조 그룹 생성; 내부 노드 보존',deleted:'선택 노드 연결 해제. 공유 의존성 보존',repair_ok:'앞뒤 노드 재연결; 검증 실행',repair_hold:'보류: 자동 수리는 단일 입력·출력 주입 오류에만 지원',share_ok:'안전한 구조 링크 복사됨',share_hold:'보류: 링크 크기 또는 비구조 데이터; JSON으로 내보내세요',saved:'로컬 그래프',selection:'선택',nodes:'노드',edges:'연결',dormant:'활성 실행 없음',impact:'연결 변화',cache:'캐시·출처',removed:'제거',added:'추가',shared:'공유 의존성 유지'}};
export function createWorkspaceEditor({runner,catalog,svg,host,language,active,onInspect,onStatus,openWire}){
 const toolbar=D('div','workspace-editor-toolbar'),summary=D('div','workspace-editor-summary'),help=D('small','workspace-editor-help'),mini=D('canvas','workspace-minimap');mini.width=260;mini.height=130;mini.setAttribute('aria-label','Workspace minimap');
 const paramPanel=D('section','workspace-param-panel');paramPanel.hidden=true;document.querySelector('.inspector')?.append(paramPanel);
 const notice=D('div','workspace-editor-notice');notice.setAttribute('aria-live','polite');
 const file=D('input');file.type='file';file.accept='.json,application/json';file.hidden=true;
 host.querySelector('.wire-toolbar').after(toolbar,summary,help,notice);host.append(mini,file);
 const buttons=new Map(),selected=new Set();let groups=[],clipboard=null,selectionGroup=null,lastGraph=null,history=[],future=[],locked=false,pending=false,restoreError=false,saved=false,saveTimer=0,fitPending=true,pan=null,manualView=false;
 const dict=()=>LANG[language()]||LANG.en;
 const message=(key,detail='')=>{notice.textContent=(dict()[key]||key)+(detail?' · '+detail:'')};
 const addBtn=(key,fn)=>{const b=D('button','nav-btn');b.type='button';b.id='ws-'+key;b.onclick=fn;toolbar.append(b);buttons.set(key,b)};
 const state=()=>runner.getState();
 const extract=()=>{const s=state();if(!Array.isArray(s.nodes)||!Array.isArray(s.edges))throw Error('GRAPH_STATE_UNAVAILABLE');
 const ids=new Set(s.nodes.map(n=>n.uid));groups=groups.map(g=>({...g,members:g.members.filter(x=>ids.has(x))})).filter(g=>g.members.length>0);
 return {schema:KEY,nodes:s.nodes.map(({uid,defId,x,y,params})=>({uid,defId,x,y,...(params&&Object.keys(params).length?{params}: {})})),edges:s.edges.map(({id,from,to,toPort})=>({id,from,to,...(toPort!==undefined?{toPort}:{})})),groups:groups.map(({id,members,collapsed})=>({id,members,collapsed}))}};
 const valid=raw=>validateWorkspace(raw,catalog);
 const rawGraph=()=>JSON.stringify(extract());
 function snapshot(){let now;try{now=rawGraph()}catch{return}
 if(lastGraph===null){lastGraph=now;return}if(now===lastGraph)return;
 if(!locked){history.push(lastGraph);if(history.length>80)history.shift();future=[]}
 lastGraph=now;saveSoon();
 }
 function applyGraph(raw,{record=true}={}){
   const g=valid(raw),old=lastGraph;locked=true;
   try{const result=runner.replaceGraph?.({nodes:g.nodes,edges:g.edges});if(result===false||result?.status==='INVALID_GRAPH'||!runner.replaceGraph)throw Error('GRAPH_REJECTED');
   groups=g.groups;selected.clear();selectionGroup=null;lastGraph=JSON.stringify(extract());
   if(record&&old!==null&&old!==lastGraph){history.push(old);future=[]}saveSoon();drawDecor();
   }finally{locked=false}
 }
 function saveNow(){try{const g=valid(extract());localStorage.setItem(KEY,JSON.stringify(g));restoreError=false;saved=true}catch{restoreError=true;saved=false}updateSummary()}
 function saveSoon(){saved=false;clearTimeout(saveTimer);saveTimer=setTimeout(saveNow,250)}
 window.addEventListener('pagehide',()=>{if(saveTimer)saveNow()});
 function restore(){
   let raw;try{if(location.hash.startsWith('#nol1.')){raw=decodeShare(location.hash,catalog);openWire?.()}else{const stored=localStorage.getItem(KEY);if(stored)raw=valid(stored)}if(raw){applyGraph(raw,{record:false});message('restore');fitPending=true;}}
   catch{restoreError=true;message('bad')}
 }
 function undo(){try{if(!history.length)return;const prev=history.pop();future.push(rawGraph());applyGraph(prev,{record:false})}catch{message('bad')}}
 function redo(){try{if(!future.length)return;const next=future.pop();history.push(rawGraph());applyGraph(next,{record:false})}catch{message('bad')}}
 function fit(){const g=extract();let minX=-80,maxX=1080,minY=-80,maxY=440;if(g.nodes.length){minX=Infinity;minY=Infinity;maxX=-Infinity;maxY=-Infinity;for(const n of g.nodes){minX=Math.min(minX,n.x-145);maxX=Math.max(maxX,n.x+145);minY=Math.min(minY,n.y-95);maxY=Math.max(maxY,n.y+95)}}setView([minX,minY,Math.max(520,maxX-minX),Math.max(320,maxY-minY)]);manualView=true;fitPending=false}
 function view(){const b=svg.viewBox.baseVal;return [b.x,b.y,b.width,b.height]}
 function setView(v){svg.setAttribute('viewBox',v.join(' '));drawMini()}
 function zoomBy(factor,at){const [x,y,w,h]=view(),px=at?.x??x+w/2,py=at?.y??y+h/2;const f=Math.max(100/w,Math.min(2e7/w,factor));manualView=true;setView([px+(x-px)*f,py+(y-py)*f,w*f,h*f])}
 function point(ev){const p=svg.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;const ctm=svg.getScreenCTM();return ctm?p.matrixTransform(ctm.inverse()):p}
 function getPick(ev){return ev.target.closest?.('.wire-node[data-uid]')}
 svg.addEventListener('wheel',ev=>{if(!active())return;ev.preventDefault();zoomBy(ev.deltaY>0?1.16:.86,point(ev))},{passive:false});
 svg.addEventListener('pointerdown',ev=>{if(!active()||ev.button!==0||getPick(ev)||ev.target.closest?.('.wire-edge,.workspace-group-ref'))return;const m=svg.getScreenCTM();pan={point:point(ev),view:view(),x:ev.clientX,y:ev.clientY,sx:m?.a||1,sy:m?.d||1};svg.setPointerCapture?.(ev.pointerId)});
 svg.addEventListener('pointermove',ev=>{if(!pan)return;const [x,y,w,h]=pan.view,r=svg.getBoundingClientRect();setView([x-(ev.clientX-pan.x)/pan.sx,y-(ev.clientY-pan.y)/pan.sy,w,h]);manualView=true});
 svg.addEventListener('pointerup',()=>{pan=null;snapshot();drawDecor()});svg.addEventListener('pointercancel',()=>{pan=null});
 // Engine claims pointer capture for dragging rectangles, so select at pointerdown before it can retarget the click.
 let pointerSelected=false;
 function selectNode(uid,modified){if(!modified)selected.clear();if(selected.has(uid)&&modified)selected.delete(uid);else selected.add(uid);selectionGroup=null;inspect(uid);drawDecor()}
 svg.addEventListener('pointerdown',ev=>{pointerSelected=false;const n=getPick(ev);if(n&&!ev.target.closest?.('.wire-port,.wn-del')&&ev.button===0){pointerSelected=true;selectNode(n.dataset.uid,ev.shiftKey||ev.ctrlKey||ev.metaKey)}},true);
 svg.addEventListener('click',ev=>{if(pointerSelected){pointerSelected=false;return}const n=getPick(ev);if(n&&!ev.target.closest?.('.wire-port,.wn-del'))selectNode(n.dataset.uid,ev.shiftKey||ev.ctrlKey||ev.metaKey);else if(!n&&!ev.target.closest?.('.wire-edge,.workspace-group-ref')){if(!ev.shiftKey)selected.clear();drawDecor()}});

 function renderParams(n,def){
   paramPanel.replaceChildren();const schema=def?.parameterSchema?.properties??def?.parameterSchema??{};
   const specs=Object.entries(schema).filter(([,spec])=>['number','integer','boolean','enum'].includes(spec?.type));
   paramPanel.hidden=!active()||specs.length===0;if(paramPanel.hidden)return;
   const title=D('strong',null,language()==='kr'?'노드 입력 설정':'Node parameters');paramPanel.append(title);const fields=[];
   for(const [key,spec] of specs){const label=D('label',null,key),input=D(spec.type==='enum'?'select':'input');
     const value=n.params?.[key]??spec.default;input.dataset.param=key;
     if(spec.type==='enum'){for(const v of spec.values??[]){const o=D('option',null,String(v));o.value=String(v);input.append(o)}input.value=String(value??spec.values?.[0]??'')}
     else if(spec.type==='boolean'){input.type='checkbox';input.checked=Boolean(value)}
     else{input.type='number';input.step=spec.type==='integer'?'1':'any';if(spec.minimum!==undefined)input.min=String(spec.minimum);if(spec.maximum!==undefined)input.max=String(spec.maximum);input.value=value===undefined?'':String(value)}
     label.append(input);paramPanel.append(label);fields.push([key,spec,input])
   }
   const apply=D('button','nav-btn',language()==='kr'?'입력 적용 및 실행':'Apply & run');apply.type='button';apply.id='ws-apply-params';paramPanel.append(apply);
   apply.onclick=()=>{try{const params={};for(const [k,spec,i] of fields){if(spec.type==='boolean')params[k]=i.checked;else if(spec.type==='enum')params[k]=spec.values.find(v=>String(v)===i.value);else if(i.value!==''){if(!i.checkValidity())throw Error();params[k]=Number(i.value)}}const g=extract();valid({...g,nodes:g.nodes.map(x=>x.uid===n.uid?{...x,params}:x)});if(!runner.setNodeParams(n.uid,params))throw Error();snapshot();runner.runPipeline();inspect(n.uid)}catch{message('bad')}};
 }
 function inspect(uid){const g=extract(),s=state(),n=g.nodes.find(x=>x.uid===uid);if(!n)return;const def=catalog.find(x=>x.id===n.defId),incoming=g.edges.filter(e=>e.to===uid),outgoing=g.edges.filter(e=>e.from===uid);const receipt=s.lastRun?.trace?.find(t=>t.uid===uid);renderParams(n,def);onInspect?.({node:n,definition:def?{id:def.id,role:def.role,inType:def.inType,outType:def.outType,inputs:def.inPorts??def.inputs??null,parameterSchema:def.parameterSchema??null}:null,incoming,outgoing,receipt:receipt||null,parent_groups:getGroups().filter(g=>g.members.includes(uid)),provenance:'local browser catalog fixture; no extra runtime LLM calls'})}
 function copy(){const g=extract();if(!selected.size){message('empty');return}clipboard={nodes:g.nodes.filter(n=>selected.has(n.uid)),edges:g.edges.filter(e=>selected.has(e.from)&&selected.has(e.to))};message('copied')}
 let serial=0;
 const fresh=(prefix,seen)=>{let id;do{id=prefix+'_'+Date.now().toString(36)+'_'+(++serial).toString(36)}while(seen.has(id));seen.add(id);return id}
 function paste(){if(!clipboard?.nodes.length){message('empty');return}try{const g=extract(),ids=new Set([...g.nodes.map(n=>n.uid),...g.edges.map(e=>e.id)]),map=new Map();for(const n of clipboard.nodes)map.set(n.uid,fresh('n',ids));const copies=clipboard.nodes.map(n=>({...n,uid:map.get(n.uid),x:n.x+35,y:n.y+35}));const wires=clipboard.edges.map(e=>({...e,id:fresh('e',ids),from:map.get(e.from),to:map.get(e.to)}));applyGraph({...g,nodes:[...g.nodes,...copies],edges:[...g.edges,...wires]});copies.forEach(n=>selected.add(n.uid));drawDecor();message('pasted')}catch{message('bad')}}
 function getGroups(){try{return valid(extract()).groups}catch{return structuredClone(groups)}}
 function reuseGroup(){const original=groups.find(g=>g.id===selectionGroup)||groups.find(g=>g.members.some(x=>selected.has(x)));if(!original){message('empty');return}const id='g_'+sha256Hex(JSON.stringify([original.id,Date.now(),++serial])).slice(0,22);groups.push({id,members:[...original.members],collapsed:original.collapsed});selectionGroup=id;snapshot();drawDecor();message('grouped')}
 function group(){if(!selected.size){message('empty');return}const members=[...selected].sort(),g=extract();const id='g_'+sha256Hex(JSON.stringify(members)).slice(0,22);const prior=groups.find(x=>x.id===id);if(prior)prior.collapsed=!prior.collapsed;else groups.push({id,members,collapsed:true});selectionGroup=id;snapshot();drawDecor();message('grouped')}
 function expand(){const g=groups.find(g=>g.id===selectionGroup)||groups.find(g=>g.members.some(x=>selected.has(x)));if(!g){message('empty');return}const next=!g.collapsed,key=g.members.slice().sort().join('|');for(const ref of groups)if(ref.members.slice().sort().join('|')===key)ref.collapsed=next;snapshot();drawDecor()}
 function runRefs(){const g=groups.find(g=>g.id===selectionGroup);const targets=g?.members??[...selected];if(!targets.length||!runner.runSubset){message('empty');return}return runner.runSubset(targets)}
 function remove(){if(!selected.size){message('empty');return}try{const g=extract(),deleted=new Set(selected),impact=g.edges.filter(e=>deleted.has(e.from)||deleted.has(e.to)),shared=new Set(impact.filter(e=>!deleted.has(e.from)&&g.edges.some(q=>q.from===e.from&&!deleted.has(q.to))).map(e=>e.from));const next={...g,nodes:g.nodes.filter(n=>!deleted.has(n.uid)),edges:g.edges.filter(e=>!deleted.has(e.from)&&!deleted.has(e.to)),groups:g.groups.map(x=>({...x,members:x.members.filter(m=>!deleted.has(m))})).filter(x=>x.members.length)};applyGraph(next);message('deleted',impact.length+' '+dict().removed+' · '+shared.size+' '+dict().shared);onStatus?.({removed_edges:impact.length,shared_upstream_retained:shared.size})}catch{message('bad')}}
 function repair(){try{const g=extract(),s=state(),fault=s.lastRun?.fault;const n=g.nodes.find(x=>x.uid===fault?.fault_node_uid&&x.defId==='bug.corrupt_schema.v1');if(!n){message('repair_hold');return}const incoming=g.edges.filter(e=>e.to===n.uid),outgoing=g.edges.filter(e=>e.from===n.uid);if(incoming.length!==1||outgoing.length!==1){message('repair_hold');return}const a=incoming[0],b=outgoing[0],ids=new Set(g.edges.map(e=>e.id));const wire={id:fresh('e',ids),from:a.from,to:b.to,...(b.toPort!==undefined?{toPort:b.toPort}:{})};const next={...g,nodes:g.nodes.filter(x=>x.uid!==n.uid),edges:[...g.edges.filter(e=>e.from!==n.uid&&e.to!==n.uid),wire],groups:g.groups.map(x=>({...x,members:x.members.filter(m=>m!==n.uid)})).filter(x=>x.members.length)};applyGraph(next);message('repair_ok');runner.runPipeline()}catch{message('repair_hold')}}
 function exportJSON(){try{const json=JSON.stringify(valid(extract()),null,2),blob=new Blob([json],{type:'application/json'}),url=URL.createObjectURL(blob),a=D('a');a.href=url;a.download='nol-workspace.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch{message('bad')}}
 file.onchange=async()=>{try{const f=file.files[0];if(!f)return;if(f.size>2*1024*1024)throw Error();applyGraph(await f.text());fit();message('restore')}catch{message('bad')}finally{file.value=''}};
 async function share(){try{const g=valid(extract()); // Share structural IDs only; arbitrary imported IDs can carry private content.
 if(!g.nodes.every(n=>/^n(?:[0-9]+|_[a-z0-9]+_[a-z0-9]+)$/.test(n.uid))||!g.edges.every(e=>/^e(?:[0-9]+|_[A-Za-z0-9_]+)$/.test(e.id))||!g.groups.every(x=>/^g_[a-f0-9]{22}$/.test(x.id)))throw Error();
 const url=location.origin+location.pathname+'?mode=wire#'+encodeShare(g,catalog);if(!navigator.clipboard?.writeText)throw Error();await navigator.clipboard.writeText(url);message('share_ok')}catch{message('share_hold')}}
 let layer=E('g',{id:'workspace-group-layer'});svg.append(layer);
 function drawDecor(){if(!active())return;let g;try{g=extract()}catch{return};const ns=new Map(g.nodes.map(n=>[n.uid,n])),edgeMap=new Map(g.edges.map(e=>[e.id,e])),hidden=new Set(),groupOf=new Map();for(const gr of groups)if(gr.collapsed)for(const id of gr.members){hidden.add(id);groupOf.set(id,gr.id)}
 for(const el of svg.querySelectorAll('.wire-node[data-uid]')){el.dataset.workspaceSelected=String(selected.has(el.dataset.uid));el.style.display=hidden.has(el.dataset.uid)?'none':''}
 for(const el of svg.querySelectorAll('.wire-edge[data-edge-id]')){const e=edgeMap.get(el.dataset.edgeId);el.style.display=e&&groupOf.has(e.from)&&groupOf.get(e.from)===groupOf.get(e.to)?'none':''}
 layer.replaceChildren();const seenRef=new Set();for(const gr of groups){const key=gr.members.slice().sort().join('|');if(seenRef.has(key))continue;seenRef.add(key);const list=gr.members.map(x=>ns.get(x)).filter(Boolean);if(!list.length)continue;const minX=Math.min(...list.map(n=>n.x))-110,maxX=Math.max(...list.map(n=>n.x))+110,minY=Math.min(...list.map(n=>n.y))-55,maxY=Math.max(...list.map(n=>n.y))+55;
 const gg=E('g',{class:'workspace-group-ref','data-group-id':gr.id,role:'button',tabindex:'0',transform:'translate('+((minX+maxX)/2)+' '+((minY+maxY)/2)+')'});const w=gr.collapsed?190:maxX-minX,h=gr.collapsed?70:maxY-minY;
 gg.append(E('rect',{x:-w/2,y:-h/2,width:w,height:h,rx:13,class:gr.collapsed?'group-collapsed':'group-outline'}),E('text',{x:0,y:gr.collapsed?-3:-h/2+13,fill:'#9ae7ef','text-anchor':'middle'},(gr.collapsed?'⟫ ':'')+gr.members.length+' refs · '+gr.id.slice(2,8)));
 function choose(ev){ev.stopPropagation();selectionGroup=gr.id;selected.clear();gr.members.forEach(x=>selected.add(x));expand()}
 gg.addEventListener('click',choose);gg.addEventListener('keydown',ev=>{if(ev.key==='Enter')choose(ev)});layer.append(gg)
 }drawMini();updateSummary()
 }
 function updateSummary(){let g;try{g=extract()}catch{return}const r=state().lastRun;summary.textContent=g.nodes.length+' '+dict().nodes+' · '+g.edges.length+' '+dict().edges+' · '+selected.size+' '+dict().selection+' · '+(restoreError?'HOLD: storage / import':saved?dict().storage:dict().saved)+(r?' · '+r.status+' · run '+(r.nodes_executed??0)+' / cache '+(r.nodes_reused??0)+' · LLM '+(r.runtime_llm_calls??0):'')}
 function drawMini(){if(!active())return;let g;try{g=extract()}catch{return}if(!g.nodes.length)return;const ctx=mini.getContext('2d');if(!ctx)return;let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;for(const n of g.nodes){minX=Math.min(minX,n.x-120);minY=Math.min(minY,n.y-70);maxX=Math.max(maxX,n.x+120);maxY=Math.max(maxY,n.y+70)}const k=Math.min(250/(maxX-minX),120/(maxY-minY)),xy=n=>[5+(n.x-minX)*k,5+(n.y-minY)*k];ctx.clearRect(0,0,260,130);ctx.fillStyle='#071520';ctx.fillRect(0,0,260,130);ctx.fillStyle='#66cce2';for(const n of g.nodes){const [x,y]=xy(n);ctx.fillRect(x-1.5,y-1.5,3,3)}const [x,y,w,h]=view();ctx.strokeStyle='#ffdb86';ctx.strokeRect(5+(x-minX)*k,5+(y-minY)*k,w*k,h*k);mini.onclick=ev=>{const r=mini.getBoundingClientRect(),p=(ev.clientX-r.left)*260/r.width,q=(ev.clientY-r.top)*130/r.height;setView([minX+(p-5)/k-w/2,minY+(q-5)/k-h/2,w,h]);manualView=true}}
 addBtn('fit',fit);addBtn('undo',undo);addBtn('redo',redo);addBtn('copy',copy);addBtn('paste',paste);addBtn('duplicate',()=>{copy();paste()});addBtn('group',group);addBtn('expand',expand);addBtn('reuse',reuseGroup);addBtn('runRefs',runRefs);addBtn('remove',remove);addBtn('repair',repair);addBtn('export',exportJSON);addBtn('import',()=>file.click());addBtn('share',share);addBtn('clear',newWorkspace);
 function newWorkspace(){try{applyGraph({schema:KEY,nodes:[],edges:[],groups:[]});message('saved')}catch{message('bad')}}
 function updateLanguage(){if(selected.size===1)inspect([...selected][0]);for(const [k,b] of buttons){b.textContent=dict()[k];b.title=dict()[k];b.setAttribute('aria-label',dict()[k])}help.textContent=dict().help;updateSummary()}
 const observer=new MutationObserver(()=>{if(pending)return;pending=true;requestAnimationFrame(()=>{pending=false;snapshot();drawDecor()})});for(const id of ['wireNodes','wireEdges']){const el=svg.querySelector('#'+id);if(el)observer.observe(el,{childList:true,subtree:true})}
 window.addEventListener('keydown',e=>{if(!active()||['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName))return;const k=e.key.toLowerCase(),mod=e.ctrlKey||e.metaKey;if(mod&&['z','y','c','v','d'].includes(k)){e.preventDefault();if(k==='z')e.shiftKey?redo():undo();if(k==='y')redo();if(k==='c')copy();if(k==='v')paste();if(k==='d'){copy();paste()}}else if(e.key==='Delete'&&selected.size){e.preventDefault();remove()}});
 function activate(){paramPanel.hidden=true;runner.setAutoFit?.(false);if(fitPending){try{fit()}catch{}}snapshot();drawDecor()}
 updateLanguage();try{lastGraph=rawGraph();restore()}catch{}
 return {activate,deactivate(){paramPanel.hidden=true},newWorkspace,fit,zoomIn:()=>zoomBy(.8),zoomOut:()=>zoomBy(1.25),updateLanguage,repair,undo,redo,copy,paste,group,expand,reuseGroup,runRefs,remove,exportJSON,share,restore,extract:()=>valid(extract()),select(ids){selectionGroup=null;selected.clear();ids.forEach(id=>selected.add(id));drawDecor()},getSelected:()=>[...selected],getGroups}
}