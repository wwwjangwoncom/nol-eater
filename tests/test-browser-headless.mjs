import fs from 'node:fs';import path from 'node:path';import os from 'node:os';import http from 'node:http';import crypto from 'node:crypto';import {spawn,execFileSync} from 'node:child_process';import assert from 'node:assert/strict';
const root=process.cwd(),assets=path.join(root,'docs','demo'),profile=fs.mkdtempSync(path.join(os.tmpdir(),'nol-demo-chrome-'));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let tamper=false;const ext=[];
const mime={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json'};
const server=http.createServer((req,res)=>{const pathname=(req.url||'/').split('?')[0];const file=pathname==='/'?'quick-arithmetic.html':pathname.slice(1);if(!/^[a-zA-Z0-9_.-]+$/.test(file)){res.writeHead(404);return res.end()}if(tamper&&file==='registry.json'){res.writeHead(200,{'Content-Type':'application/json'});return res.end('{}')}const f=path.join(assets,file);if(!fs.existsSync(f)){res.writeHead(404);return res.end()}res.writeHead(200,{'Content-Type':mime[path.extname(f)]||'text/plain','Cache-Control':'no-store'});res.end(fs.readFileSync(f))});
await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port+'/';
const chrome=process.env.NOL_CHROMIUM || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const proc=spawn(chrome,['--headless=new','--disable-background-networking','--disable-sync','--no-first-run','--no-default-browser-check','--disable-extensions','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:'ignore'});
let ws,id=0;const pending=new Map(),exceptions=[];
function call(method,params={}){return new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}))})}
const evalJS=async expression=>{const e=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(e.exceptionDetails)throw Error(JSON.stringify(e.exceptionDetails));return e.result.value};
async function waitFor(s){for(let i=0;i<100;i++){if(await evalJS(s))return;await sleep(100)}throw Error('timeout '+s+' status='+await evalJS("document.querySelector('#status')?.textContent"))}
try{
 const dpath=path.join(profile,'DevToolsActivePort');for(let i=0;i<100&&!fs.existsSync(dpath);i++)await sleep(100);
 const port=fs.readFileSync(dpath,'utf8').split('\n')[0];
 const targets=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();const target=targets.find(t=>t.type==='page');
 ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((r,j)=>{ws.addEventListener('open',r,{once:true});ws.addEventListener('error',j,{once:true})});
 ws.onmessage=e=>{const r=JSON.parse(e.data);if(r.id){const x=pending.get(r.id);if(x){pending.delete(r.id);r.error?x.reject(Error(JSON.stringify(r.error))):x.resolve(r.result)}}if(r.method==='Network.requestWillBeSent'&&!r.params.request.url.startsWith(base)&&r.params.request.url!=='about:blank')ext.push(r.params.request.url);if(r.method==='Runtime.exceptionThrown')exceptions.push(r.params.exceptionDetails.text)};
 await call('Page.enable');await call('Network.enable');await call('Runtime.enable');await call('Page.navigate',{url:base});await waitFor("document.querySelector('#run')&&!document.querySelector('#run').disabled");
 let n=0;for(const [node,v,result] of [['demo.double.v1',21,42],['demo.double.v1',-17,-34],['demo.add_one.v1',-17,-16],['demo.add_one.v1',1000000,1000001],['demo.double.v1',21,42]]){
  await evalJS(`document.querySelector('#operation').value=${JSON.stringify(node)};document.querySelector('#operation').dispatchEvent(new Event('change'));document.querySelector('#value').value=${JSON.stringify(String(v))};document.querySelector('#value').dispatchEvent(new Event('input'));document.querySelector('#run').click();true`);
  await waitFor("document.querySelector('#status').dataset.state==='success'");
  const receipt=JSON.parse(await evalJS("document.querySelector('#receipt').textContent"));const hash=crypto.createHash('sha256').update(String(result)).digest('hex');
  assert.equal(receipt.result.value,result);assert.equal(receipt.result_sha256,hash);assert.equal(receipt.runtime_llm_calls,0);assert.equal(receipt.network_compute_calls,0);assert(receipt.vm_steps>0);
  const cli=JSON.parse(execFileSync(process.execPath,[path.join(root,'nol.mjs'),'run',node,'--input',JSON.stringify({version:'1.0.0',value:v})],{encoding:'utf8',windowsHide:true}));assert.deepEqual(cli.result,receipt.result);assert.equal(cli.result_sha256,hash);n++;
 }
 // Delay WebCrypto digest on this isolated test page to deterministically reproduce stale receipt race.
 await evalJS("globalThis.__origDigest=crypto.subtle.digest.bind(crypto.subtle);crypto.subtle.digest=async(...args)=>{await new Promise(r=>setTimeout(r,200));return globalThis.__origDigest(...args)};document.querySelector('#run').click();document.querySelector('#value').value='99';document.querySelector('#value').dispatchEvent(new Event('input'));true");
 await waitFor("!document.querySelector('#run').disabled");
 assert.equal(await evalJS("document.querySelector('#hash').textContent"),'—');assert.equal(await evalJS("document.querySelector('#status').dataset.state"),'ready');
 await evalJS("crypto.subtle.digest=globalThis.__origDigest;document.querySelector('#value').value='21';document.querySelector('#value').dispatchEvent(new Event('input'));document.querySelector('#run').click();true");await waitFor("document.querySelector('#status').dataset.state==='success'");
 await call('Emulation.setDeviceMetricsOverride',{width:1365,height:900,deviceScaleFactor:1,mobile:false});
 let shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync(path.join(root,'desktop-proof.png'),Buffer.from(shot.data,'base64'));
 await evalJS("document.querySelector('#value').value='1000001';document.querySelector('#run').click();true");await waitFor("document.querySelector('#status').dataset.state==='error'");assert.equal(await evalJS("document.querySelector('#hash').textContent"),'—');
 await call('Emulation.setDeviceMetricsOverride',{width:375,height:812,deviceScaleFactor:1,mobile:true});
 await evalJS("document.querySelector('#value').value='21';document.querySelector('#run').click();true");await waitFor("document.querySelector('#status').dataset.state==='success'");
 assert(await evalJS('document.documentElement.scrollWidth<=window.innerWidth'));shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync(path.join(root,'mobile-proof.png'),Buffer.from(shot.data,'base64'));
 tamper=true;await call('Page.navigate',{url:base+'?tamper=1'}); // query handled separately via navigate to root
 await call('Page.navigate',{url:base});await waitFor("document.querySelector('#status')?.dataset.state==='error'");assert(await evalJS("document.querySelector('#run').disabled"));
 assert.deepEqual(ext,[]);assert.deepEqual(exceptions,[]);
 console.log(JSON.stringify({status:'PASS',actual_browser_runs:n+2,stale_receipt_blocked:true,cli_parity_runs:n,invalid_blocked:true,tamper_blocked:true,mobile_overflow:false,external_requests:ext.length,page_errors:exceptions.length,runtime_llm_calls:0}));
}finally{if(ws)ws.close();proc.kill();server.close();}
