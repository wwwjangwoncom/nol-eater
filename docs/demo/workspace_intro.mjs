const copy={en:{start:"Start with a broken workflow",sub:"Run a real local deterministic graph. Repair one node, then build your own.",fix:"Open and diagnose",own:"Build your own",step:"1 Inspect · 2 Repair · 3 Reuse",wire:"Click either port first; choose its matching partner. Drag nodes, or pan empty canvas."},kr:{start:"고장 난 워크플로부터 시작",sub:"실제 로컬 결정론 그래프를 실행합니다. 노드 하나를 고친 뒤 직접 조립해 보세요.",fix:"열어서 원인 찾기",own:"나만의 워크플로",step:"1 진단 · 2 수리 · 3 재사용",wire:"입력·출력 포트 중 어느 쪽부터 눌러도 됩니다. 노드를 끌거나 빈 공간을 움직이세요."}};
export function createWorkspaceIntro({host,openWire,getLanguage}){
 const root=document.createElement("section");root.className="workspace-intro";root.setAttribute("aria-label","Interactive onboarding");
 const title=document.createElement("strong"),detail=document.createElement("p"),step=document.createElement("small"),buttons=document.createElement("div");
 function button(id,fn){const b=document.createElement("button");b.id=id;b.type="button";b.className="nav-btn";b.onclick=fn;buttons.append(b);return b}
 const a=button("btnOpenBroken",()=>openWire("broken")),b=button("btnOpenOwn",()=>openWire("own"));root.append(title,detail,step,buttons);host.prepend(root);
 function update(){const d=copy[getLanguage()]||copy.en; title.textContent=d.start;detail.textContent=d.sub;step.textContent=d.step;a.textContent=d.fix;b.textContent=d.own;a.title=d.fix;b.title=d.own}
 update();return {update,dict:()=>copy[getLanguage()]||copy.en}
}