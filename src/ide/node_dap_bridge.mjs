// JS only, for trusted local programs. Neither a sandbox nor a full VS Code
// adapter. The manager must contain this process and descendants before launch.
import fs from 'node:fs';
import path from 'node:path';
import {spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';

const MAX = 128 * 1024, decoder = new TextDecoder('utf8', {fatal:true, ignoreBOM:true});
const hash = data => createHash('sha256').update(data).digest('hex');
const check = ok => { if (!ok) throw Error(); };
const integer = n => Number.isSafeInteger(n) && n > 0;
function fields(obj, keys) {
  check(obj && typeof obj === 'object' && !Array.isArray(obj) &&
    Object.keys(obj).every(k => keys.includes(k)));
}
let seq=0, state='new', child, socket, timer, closed=false, program, pin;
let input=Buffer.alloc(0), queue=Promise.resolve(), queued=0, requests=0;
let rpcId=0, script, lines=[], frames=[], ref=100, stderr='', bytes=0;
const pending=new Map(), scripts=new Map(), refs=new Map();
let rejectStart;
const bound=new Map();
function finish(code=1) {
  if (closed) return;
  closed=true;
  process.exitCode=code;
  rejectStart?.(Error());
  clearTimeout(timer);
  child?.kill();
  socket?.close();
  process.stdin.destroy();
  for (const p of pending.values()) p.reject(Error());
  pending.clear();
  setTimeout(()=>process.exit(code),300).unref();
}
function deadline(ms=30000) {
  clearTimeout(timer);
  timer=setTimeout(fail,ms);
}
function send(message) {
  if (closed) return;
  const data=Buffer.from(JSON.stringify({seq:++seq,...message}));
  if (data.length>MAX || process.stdout.writableLength>MAX*2 || seq>4096) return finish();
  process.stdout.write(Buffer.concat([Buffer.from('Content-Length: '+data.length+'\r\n\r\n'),data]));
}
const event=(event,body={})=>send({type:'event',event,body});
function end(code,reason) {
  if (closed) return;
  if (reason) event('output',{category:'console',output:reason+'\n'});
  event('exited',{exitCode:code});
  event('terminated');
  finish(code);
}
function fail() {
  end(1,'Debug session failed or cancelled');
}
function enqueue(fn) {
  if (++queued>64) return fail();
  queue=queue.then(async()=>{
    if (!closed) await fn();
    queued--;
  }).catch(fail);
}
function rpc(method,params={}) {
  return new Promise((resolve,reject)=>{
    check(!closed && ++rpcId<=8192);
    pending.set(rpcId,{resolve,reject});
    socket.send(JSON.stringify({id:rpcId,method,params}));
  });
}
function validate(a) {
  fields(a,['cwd','program','sourceSha256']);
  const {cwd,program:p,sourceSha256:h}=a;
  for (const name of [cwd,p]) {
    check(path.isAbsolute(name) && path.resolve(name)===name);
    if (process.platform==='win32') check(/^[a-z]:\\/i.test(name) && !name.slice(2).includes(':'));
  }
  const rel=path.relative(cwd,p);
  check(rel && !path.isAbsolute(rel) && rel.split(path.sep)[0]!=='..' && /\.(?:js|cjs)$/.test(p));
  let checkPackage=p.endsWith('.js');
  for (let name=p; ; name=path.dirname(name)) {
    const stat=fs.lstatSync(name);
    check(name===p ? stat.isFile() && stat.nlink===1 && stat.size<=MAX : stat.isDirectory());
    if (checkPackage && name!==p) {
      const pkg=path.join(name,'package.json');
      const info=fs.lstatSync(pkg,{throwIfNoEntry:false});
      if (info) {
        check(info.isFile() && info.size<=MAX);
        check(JSON.parse(fs.readFileSync(pkg,'utf8')).type!=='module');
        checkPackage=false;
      }
    }
    if (name===path.dirname(name)) break;
  }
  check(fs.realpathSync.native(p)===p && typeof h==='string' && /^[a-f0-9]{64}$/i.test(h));
  const data=fs.readFileSync(p);
  check(data.length<=MAX && hash(data)===h.toLowerCase());
  decoder.decode(data);
  program=p;
  pin=h.toLowerCase();
}
async function pause(params) {
  const top=params.callFrames[0].location;
  const entry=!script;
  if (scripts.get(top.scriptId)!==program || (script && script!==top.scriptId))
    return end(1,'HOLD: only entry script pauses are supported');
  if (!script) {
    check(state==='starting' && scripts.get(top.scriptId)===program);
    script=top.scriptId;
    const {scriptSource}=await rpc('Debugger.getScriptSource',{scriptId:script});
    check(typeof scriptSource==='string' && hash(scriptSource)===pin);
    for (const line of lines) {
      const bp={id:line,line,source:{path:program}};
      try {
        const {actualLocation:l,breakpointId:id}=await rpc('Debugger.setBreakpoint',{
          location:{scriptId:script,lineNumber:line-1,columnNumber:0}
        });
        check(id && l.scriptId===script && l.lineNumber===line-1);
        bound.set(id,line);
        event('breakpoint',{reason:'changed',breakpoint:{...bp,verified:true,column:l.columnNumber+1}});
      } catch {
        const message='Cannot bind exact breakpoint at line '+line;
        event('breakpoint',{reason:'changed',breakpoint:{...bp,verified:false,message}});
        return end(1,message);
      }
    }
    if (!lines.includes(top.lineNumber+1)) {
      state='running';
      await rpc('Debugger.resume');
      return;
    }
  }
  check(top.scriptId===script);
  frames=params.callFrames.filter(f=>f.location.scriptId===script).slice(0,32);
  state='paused';
  deadline(60000);
  const hits=entry?[top.lineNumber+1]:(params.hitBreakpoints??[]).map(id=>bound.get(id))
    .filter(line=>line===top.lineNumber+1);
  event('stopped',{threadId:1,allThreadsStopped:true,...(hits.length?
    {reason:'breakpoint',hitBreakpointIds:hits}:{reason:'step'})});
}
function message({data}) {
  try {
    check(typeof data==='string' && data.length<=MAX*8);
    const {id,method,params,result,error}=JSON.parse(data);
    if (id) {
      const p=pending.get(id);
      pending.delete(id);
      if (error) p.reject(Error()); else p.resolve(result);
    } else if (method==='Debugger.scriptParsed' && params.url.startsWith('file:')) {
      if (fileURLToPath(params.url)===program) scripts.set(params.scriptId,program);
      check(scripts.size<=8);
    } else if (method==='Debugger.paused') enqueue(()=>pause(params));
    else if (method==='NodeRuntime.waitingForDisconnect') {
      check(state==='running' && script && !pending.size);
      state='detaching';
      socket.close();
    }
  } catch { fail(); }
}
function start(cwd) {
  return new Promise((resolve,reject)=>{
    rejectStart=reject;
    child=spawn(process.execPath,['--inspect-brk=127.0.0.1:0','--inspect-publish-uid=stderr',
      '--no-experimental-detect-module','--no-experimental-require-module',program],{
      cwd,shell:false,windowsHide:true,env:{},stdio:['ignore','ignore','pipe']
    });
    child.once('error',fail);
    child.once('exit',code=>{
      if (state==='detaching' && code===0) end(0);
      else end(code && code>0 && code<256 ? code : 1,'Debuggee failed or exited early');
    });
    child.stderr.on('data',chunk=>{
      if ((bytes+=chunk.length)>MAX) return fail();
      if (socket) return;
      stderr+=chunk.toString();
      while (stderr.includes('\n')) {
        const i=stderr.indexOf('\n'), line=stderr.slice(0,i).trimEnd();
        stderr=stderr.slice(i+1);
        if (!socket) {
          const m=/^Debugger listening on (ws:\/\/127\.0\.0\.1:([1-9]\d{0,4})\/[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/.exec(line);
          if (!m || +m[2]>65535) return reject(Error());
          socket=new WebSocket(m[1]);
          socket.onmessage=message;
          socket.onerror=fail;
          socket.onclose=()=>{ if (state!=='detaching') fail(); };
          socket.onopen=async()=>{
            try {
              await rpc('NodeRuntime.notifyWhenWaitingForDisconnect',{enabled:true});
              await rpc('Runtime.enable');
              await rpc('Debugger.enable');
              await rpc('Debugger.setBlackboxPatterns',{patterns:['^node:']});
              resolve();
            } catch { reject(Error()); }
          };
          stderr='';
          return;
        }
      }
    });
  });
}
async function variables(id) {
  check(refs.has(id));
  const {result}=await rpc('Runtime.getProperties',{objectId:refs.get(id),ownProperties:true});
  const out=[];
  for (const {name,value:v} of result) {
    if (!v || !/^[a-zA-Z_$][\w$]{0,63}$/.test(name) ||
      /pass|pwd|secret|token|key|auth|cred|cookie|session|private|bearer|salt|pin/i.test(name)) continue;
    let value;
    if (v.type==='string') value='[redacted]';
    else if (v.subtype==='null') value='null';
    else if (typeof v.value==='boolean' || Number.isFinite(v.value)) value=String(v.value);
    else continue;
    out.push({name,value,type:v.type,variablesReference:0});
    if (out.length===128) break;
  }
  return out;
}
async function request(r) {
  const {command:c,arguments:a={}}=r;
  check(r.type==='request' && integer(r.seq) && typeof c==='string' && /^[A-Za-z]{1,40}$/.test(c));
  const reply=(body={},success=true)=>send({type:'response',request_seq:r.seq,command:c,success,body});
  try {
    fields(r,['type','seq','command','arguments']);
    if (c==='initialize' && state==='new') {
      fields(a,['adapterID','clientID','clientName','locale','linesStartAt1','columnsStartAt1','pathFormat',
        'supportsVariableType','supportsVariablePaging','supportsRunInTerminalRequest','supportsProgressReporting']);
      for (const [key,value] of Object.entries(a)) {
        if (key.startsWith('supports')) check(typeof value==='boolean');
        else if (key.endsWith('StartAt1')) check(value===true);
        else check(typeof value==='string' && value.length<=256);
      }
      check((a.pathFormat??'path')==='path');
      state='ready';
      return reply({supportsConfigurationDoneRequest:true,supportsTerminateRequest:true});
    }
    if (c==='launch' && state==='ready') {
      validate(a);
      deadline(10000);
      await start(a.cwd);
      state='config';
      reply();
      return event('initialized');
    }
    if (c==='setBreakpoints' && state==='config') {
      fields(a,['source','breakpoints']);
      fields(a.source,['path']);
      check(a.source.path===program && Array.isArray(a.breakpoints) && a.breakpoints.length<=64);
      lines=a.breakpoints.map(b=>{
        fields(b,['line']);
        check(integer(b.line) && b.line<=MAX);
        return b.line;
      });
      check(new Set(lines).size===lines.length);
      return reply({breakpoints:lines.map(line=>({id:line,line,verified:false}))});
    }
    if (c==='configurationDone' && state==='config') {
      fields(a,[]);
      state='starting';
      deadline();
      await rpc('Runtime.runIfWaitingForDebugger');
      return reply();
    }
    if (c==='disconnect' || c==='terminate') {
      fields(a,['terminateDebuggee','restart']);
      check((a.terminateDebuggee===undefined || a.terminateDebuggee===true) &&
        (a.restart===undefined || a.restart===false));
      reply();
      return fail();
    }
    check(state==='paused');
    if (c==='threads') {
      fields(a,[]);
      return reply({threads:[{id:1,name:'main'}]});
    }
    if (c==='scopes') {
      fields(a,['frameId']);
      check(integer(a.frameId) && refs.size<128);
      const local=frames[a.frameId-1].scopeChain.find(s=>s.type==='local');
      if (local) refs.set(++ref,local.object.objectId);
      return reply({scopes:local?[{name:'Locals',variablesReference:ref,expensive:false}]:[]});
    }
    if (c==='variables') {
      fields(a,['variablesReference']);
      return reply({variables:await variables(a.variablesReference)});
    }
    check(a.threadId===1);
    if (c==='stackTrace') {
      fields(a,['threadId','startFrame','levels']);
      const {startFrame:s=0,levels:n=0}=a;
      check((s===0 || integer(s)) && (n===0 || integer(n)));
      return reply({totalFrames:frames.length,stackFrames:frames.slice(s,s+(n||32)).map(({location:l},i)=>({
        id:s+i+1,name:'JavaScript',source:{path:program,name:path.basename(program)},
        line:l.lineNumber+1,column:l.columnNumber+1
      }))});
    }
    fields(a,['threadId']);
    check(['continue','next','stepIn'].includes(c));
    state='running';
    refs.clear();
    deadline();
    await rpc('Debugger.'+({continue:'resume',next:'stepOver',stepIn:'stepInto'})[c]);
    reply(c==='continue'?{allThreadsContinued:true}:{});
  } catch {
    reply({},false);
    fail();
  }
}
process.stdin.on('data',chunk=>{
  try {
    input=Buffer.concat([input,chunk]);
    while (input.length) {
      const i=input.indexOf('\r\n\r\n');
      if (i<0) { check(input.length<=64); break; }
      const m=/^Content-Length: ([1-9]\d{0,5})$/i.exec(input.toString('latin1',0,i));
      check(i<=64 && m && +m[1]<=MAX);
      const end=i+4+Number(m[1]);
      if (input.length<end) break;
      check(++requests<=1024);
      const r=JSON.parse(decoder.decode(input.subarray(i+4,end)));
      input=input.subarray(end);
      enqueue(()=>request(r));
    }
  } catch { fail(); }
});
process.stdin.on('end',fail).on('error',fail);
process.stdout.on('error',()=>finish());
process.on('SIGTERM',fail).on('SIGINT',fail);
deadline();
