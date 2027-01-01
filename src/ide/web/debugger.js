const TERMINAL=new Set(['exited','terminated','stopped','finished','completed','error','failed','cancelled','timed_out','hold','reject']);
const CMDS=[['continue','Continue'],['step_in','Step in'],['step_over','Step over'],['stop','Stop']];
const MAX_EVENTS=200,MAX_POLLS=1200,POLL_MS=750,MAX_ERRORS=3,MAX_BP=100,MAX_ITEMS=100;
const TRUST='I trust this local script: it runs with my user permissions, may read/write files and use network; process containment is not a sandbox';
let uid=0;
function el(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=String(text);return n;}
function attrs(n,o){for(const k in o)n.setAttribute(k,o[k]);return n;}
function prim(v){if(v===null)return 'null';const t=typeof v;if(t==='string')return JSON.stringify(v.length>200?v.slice(0,200)+'...':v);if(t==='number'||t==='boolean'||t==='bigint')return String(v);if(t==='undefined')return 'undefined';return Array.isArray(v)?'[array]':'['+t+']';}
const posInt=v=>Number.isSafeInteger(v)&&v>0;
const post=(api,path,body)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
function parseBps(s){const out=[];for(const p of s.split(',')){const t=p.trim();if(!t)continue;const n=Number(t);if(!posInt(n)||String(n)!==t)return null;if(!out.includes(n))out.push(n);}return out.length>MAX_BP?null:out;}
function strScope(v){return typeof v==='string'?v:'';}
function msgOf(e){return e&&e.message?String(e.message):String(e);}

export function mountDebugger(container,api){
  const id='nol-dbg-'+(++uid);
  let gen=0,timer=null,session=null,desc=null,busy=false,polls=0,errors=0,events=[],status='idle',mounted=true;

  const root=attrs(el('section','nol-panel nol-debugger'),{'aria-label':'Debugger'});
  const pathLabel=attrs(el('label','nol-label','Script path'),{for:id+'-path'});
  const pathInput=attrs(el('input','nol-input'),{id:id+'-path',type:'text',autocomplete:'off',spellcheck:'false'});
  const describeBtn=attrs(el('button','nol-btn','Describe'),{type:'button'});
  const pin=attrs(el('div','nol-pin'),{role:'group','aria-label':'Source pin'});
  const trust=attrs(el('input','nol-checkbox'),{id:id+'-trust',type:'checkbox'});
  trust.checked=false;
  const trustLabel=attrs(el('label','nol-label nol-consent',TRUST+'; locals are displayed locally and can contain sensitive values.'),{for:id+'-trust'});
  const bpLabel=attrs(el('label','nol-label','Breakpoint lines (comma separated positive integers)'),{for:id+'-bp'});
  const bpInput=attrs(el('input','nol-input'),{id:id+'-bp',type:'text',inputmode:'numeric',autocomplete:'off'});
  const launchBtn=attrs(el('button','nol-btn nol-btn-primary','Launch with approval'),{type:'button'});
  const cmdBar=attrs(el('div','nol-toolbar'),{role:'group','aria-label':'Debugger commands'});
  const statusEl=attrs(el('p','nol-status'),{role:'status','aria-live':'polite'});
  const errEl=attrs(el('p','nol-error'),{role:'alert'});
  const heading=el('h3','nol-heading','Events');
  const list=attrs(el('ol','nol-list'),{'aria-label':'Debugger events'});
  const cmdBtns=new Map();
  for(const [cmd,label] of CMDS){const b=attrs(el('button','nol-btn',label),{type:'button'});b.addEventListener('click',()=>sendCommand(cmd));cmdBtns.set(cmd,b);cmdBar.append(b);}
  const consent=el('div','nol-check');consent.append(trust,trustLabel);
  root.append(el('h2','','Debugger'),pathLabel,pathInput,describeBtn,pin,consent,bpLabel,bpInput,launchBtn,cmdBar,statusEl,errEl,heading,list);
  container.replaceChildren(root);

  const active=()=>!!session&&!TERMINAL.has(status);
  function setStatus(t){statusEl.textContent=t;}
  function setError(t){errEl.textContent=t||'';}
  function stopTimers(){gen++;if(timer!==null){clearTimeout(timer);timer=null;}}
  function update(){
    const cur=pathInput.value.trim();
    const ok=!!desc&&desc.req===cur&&desc.ready;
    pathInput.disabled=busy||active();
    describeBtn.disabled=busy||active();
    trust.disabled=!ok||busy||active();
    bpInput.disabled=busy||active();
    launchBtn.disabled=!ok||!trust.checked||busy||active();
    for(const [cmd,b] of cmdBtns)b.disabled=!active()||busy||(cmd!=='stop'&&status!=='paused');
  }
  function renderPin(){
    pin.replaceChildren();
    if(!desc){pin.append(el('p','nol-muted','No source pinned. Describe the script first.'));return;}
    const rows=[['Backend',desc.backend],['Entry script',desc.path],['SHA-256',desc.sha],['Status',desc.status]];
    for(const [k,v] of rows){const row=el('div','nol-pin-row');row.append(el('span','nol-muted',k+': '),el('code','nol-code',v));pin.append(row);}
    pin.append(el('p','nol-note','Only saved entry script bytes are pinned. Unsaved edits, imports and other files are not pinned.'));
    if(desc.warning){const det=el('details');det.append(el('summary','','Execution safety'),el('p','nol-note',desc.warning));pin.append(det);}
  }
  function locBtn(path,line){
    const b=attrs(el('button','nol-btn nol-link',path+':'+line),{type:'button','aria-label':'Open '+path+' at line '+line});
    b.addEventListener('click',()=>{try{Promise.resolve(api.openFile(path,{line:line,column:1})).catch(e=>setError(msgOf(e)));}catch(e){setError(msgOf(e));}});
    return b;
  }
  function renderEvent(ev){
    const li=el('li','nol-event');
    const head=el('div','nol-event-head');
    head.append(el('strong','',String(ev.type==null?'event':ev.type).slice(0,40)));
    const p=typeof ev.path==='string'&&ev.path?ev.path:(desc&&desc.path);
    if(p&&posInt(ev.line))head.append(' ',locBtn(p,ev.line));
    li.append(head);
    if(typeof ev.cleanup_confirmed==='boolean')li.append(el('p','nol-note',(ev.cleanup_confirmed?'Cleanup confirmed: ':'Cleanup HOLD: ')+strScope(ev.cleanup_scope)));
    if(ev.error!=null&&ev.error!==''){li.append(el('p','nol-error',prim(ev.error&&typeof ev.error==='object'?ev.error.message:ev.error)));}
    if(typeof ev.reason==='string'&&ev.reason)li.append(el('p','nol-note',ev.reason.slice(0,120)));
    if(Array.isArray(ev.stack)&&ev.stack.length){
      const ul=attrs(el('ul','nol-list'),{'aria-label':'Stack'});
      for(const f of ev.stack.slice(0,MAX_ITEMS)){
        const fi=el('li','nol-frame');
        if(f&&typeof f==='object'){
          const name=f.name||f.function;
          if(name!=null)fi.append(String(name).slice(0,120)+' ');
          const fp=typeof f.path==='string'&&f.path?f.path:(desc&&desc.path);
          if(fp&&posInt(f.line))fi.append(locBtn(fp,f.line));
        }else fi.textContent=prim(f);
        ul.append(fi);
      }
      li.append(ul);
    }
    const loc=ev.locals;
    if(loc&&typeof loc==='object'){
      const entries=Array.isArray(loc)?loc.map(x=>[x&&x.name,x&&x.value]):Object.entries(loc);
      if(entries.length){
        const dl=attrs(el('dl','nol-locals'),{'aria-label':'Local variables'});
        for(const [k,v] of entries.slice(0,MAX_ITEMS)){dl.append(el('dt','nol-muted',String(k).slice(0,80)),el('dd','nol-code',prim(v)));}
        li.append(dl);
      }
    }
    return li;
  }
  function renderEvents(){
    list.replaceChildren();
    for(const ev of events.slice().reverse())list.append(renderEvent(ev));
  }

  pathInput.addEventListener('input',()=>{desc=null;trust.checked=false;renderPin();setError('');update();});
  trust.addEventListener('change',update);

  describeBtn.addEventListener('click',async()=>{
    const path=pathInput.value.trim();
    if(!path){setError('Enter a script path.');return;}
    busy=true;desc=null;trust.checked=false;setError('');setStatus('Describing...');renderPin();update();
    try{
      const r=await post(api,'/api/debugger/describe',{path:path});
      if(!mounted)return;
      if(pathInput.value.trim()!==path)return;
      if(!r||typeof r.source_sha256!=='string'||!r.source_sha256||typeof r.path!=='string'||!r.path)throw new Error('Invalid describe response.');
      desc={req:path,path:r.path,sha:r.source_sha256,status:String(r.status==null?'unknown':r.status),warning:String(r.warning||''),backend:String(r.backend==='external'?'CodeLLDB (operator configured)':r.backend==='node'?'Node Inspector DAP':r.backend||'python'),ready:r.provider_ready!==false,hold:String(r.provider_hold||'provider_unavailable')};
      await api.openFile(r.path,{line:1,column:1});
      setStatus(desc.ready?'Source pinned. Review it, confirm trust, then launch.':'HOLD: '+desc.hold);
    }catch(e){if(!mounted)return;desc=null;setError('Describe failed: '+msgOf(e));setStatus('');}
    finally{if(mounted){busy=false;renderPin();update();}}
  });

  launchBtn.addEventListener('click',async()=>{
    if(busy||active()||!desc||!desc.ready||!trust.checked||desc.req!==pathInput.value.trim())return;
    const bps=parseBps(bpInput.value);
    if(!bps){setError('Breakpoints must be unique positive integers (max '+MAX_BP+').');return;}
    const d=desc;
    busy=true;setError('');setStatus('Launching...');update();
    try{
      const r=await post(api,'/api/debugger/launch',{path:d.path,source_sha256:d.sha,approved:true,breakpoints:bps});
      if(!mounted)return;
      if(r&&r.ok===false)throw new Error(String(r.error||'Launch rejected'));
      if(!r||r.session_id==null||r.session_id==='')throw new Error('Launch returned no session.');
      session=r.session_id;status=String(r.status||'running').toLowerCase();
      events=[];polls=0;errors=0;trust.checked=false;
      renderEvents();setStatus('Debugger: '+status);
      busy=false;update();
      if(!TERMINAL.has(status))startPolling();
    }catch(e){if(!mounted)return;setError('Launch failed: '+msgOf(e));setStatus('');}
    finally{if(mounted){busy=false;update();}}
  });

  function startPolling(){
    stopTimers();
    const g=gen;
    timer=setTimeout(()=>tick(g),0);
  }
  async function tick(g){
    if(g!==gen||!mounted||!session)return;
    timer=null;
    polls++;
    const sid=session;let failed=false;
    try{
      const r=await post(api,'/api/debugger/poll',{session_id:sid});
      if(!mounted||session!==sid)return;
      if(r&&r.ok===false)throw new Error(String(r.error||'Debugger request rejected'));
      if(g===gen){errors=0;if(r&&r.status!=null)status=String(r.status).toLowerCase();}
      if(r&&Array.isArray(r.events)){
        for(const ev of r.events)if(ev&&typeof ev==='object')events.push(ev);
        const paused=r.events.filter(e=>e?.type==='paused'&&typeof e.path==='string'&&posInt(e.line)).at(-1);
        if(paused&&g===gen&&!busy)Promise.resolve(api.openFile(paused.path,{line:paused.line,column:1})).catch(e=>setError(msgOf(e)));
        events.sort((a,b)=>(a.seq||0)-(b.seq||0));
        if(events.length>MAX_EVENTS)events=events.slice(events.length-MAX_EVENTS);
        renderEvents();
      }
      if(g!==gen)return;
      setStatus('Debugger: '+status);
    }catch(e){
      if(g!==gen||!mounted)return;
      errors++;failed=true;
      setError('Poll failed: '+msgOf(e));
    }
    if(failed&&errors>=MAX_ERRORS){stopTimers();setStatus('Polling stopped after repeated errors. You can still send Stop.');update();return;}
    if(TERMINAL.has(status)){stopTimers();update();return;}
    if(polls>=MAX_POLLS){stopTimers();setStatus('Polling limit reached. You can still send a command or Stop.');update();return;}
    update();
    timer=setTimeout(()=>tick(g),POLL_MS);
  }

  async function sendCommand(cmd){
    if(!active()||busy||(cmd!=='stop'&&status!=='paused'))return;
    busy=true;setError('');update();
    stopTimers();
    try{
      const r=await post(api,'/api/debugger/command',{session_id:session,command:cmd});
      if(!mounted)return;
      if(r&&r.ok===false)throw new Error(String(r.error||'Debugger command rejected'));
      if(cmd==='stop'){
        status=String(r&&r.status?r.status:'stopping').toLowerCase();
        setStatus('Debugger: '+status);
        startPolling();
      }else{
        if(r&&r.ok===false)throw new Error(String(r.error||'Debugger request rejected'));
      if(r&&r.status!=null)status=String(r.status).toLowerCase();
        setStatus('Command sent: '+cmd);
        polls=0;errors=0;
        if(!TERMINAL.has(status))startPolling();
      }
    }catch(e){
      if(!mounted)return;
      setError('Command failed: '+msgOf(e));
      if(active())startPolling();
    }finally{if(mounted){busy=false;update();}}
  }

  renderPin();
  setStatus('Idle. Nothing runs until you describe, consent, and launch.');
  update();

  return function unmount(){
    mounted=false;
    stopTimers();
    container.replaceChildren();
  };
}
