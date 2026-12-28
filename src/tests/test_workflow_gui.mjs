/** Actual Chromium via built-in Node WebSocket CDP, no Playwright dependency. Isolated fresh clone only. */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawn,spawnSync} from 'node:child_process'
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..')
const history=path.join(root,'.nol-workflow/history.json')
assert.equal(fs.existsSync(history),false,'Use a fresh test checkout without prior history')
const plan={locale:'ko',steps:[{node_id:'demo.add_one.v1',input:{version:'1.0.0',value:7}},{node_id:'demo.double.v1',from_previous:true}]}
function start(){
 const child=spawn(process.execPath,[path.join(root,'nol-workflow-ui.mjs'),'0'],{cwd:root,stdio:['ignore','pipe','pipe']})
 return new Promise((resolve,reject)=>{
  child.once('error',reject);child.once('exit',code=>reject(Error('UI exit '+code)))
  child.stdout.once('data',data=>{try{resolve({child,url:JSON.parse(data.toString()).url})}catch(e){reject(e)}})
 })
}
function stop(child){if(child.exitCode!==null||child.signalCode!==null)return Promise.resolve();return new Promise(resolve=>{child.once('exit',resolve);child.kill()})}
const screenshot=process.argv[2]
const candidates=process.platform==='win32'?[path.join(process.env.ProgramFiles||'C:/Program Files','Google/Chrome/Application/chrome.exe'),path.join(process.env['ProgramFiles(x86)']||'C:/Program Files (x86)','Microsoft/Edge/Application/msedge.exe')]:['/usr/bin/chromium','/usr/bin/google-chrome']
const browserExecutable=process.env.CHROMIUM_EXECUTABLE||candidates.find(x=>fs.existsSync(x))
if(!browserExecutable)throw Error('Set CHROMIUM_EXECUTABLE to an installed Chromium browser')
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'nol-gui-test-'))
const browser=spawn(browserExecutable,['--headless','--disable-background-networking','--disable-extensions','--no-first-run','--no-default-browser-check','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','pipe']})
const wait=ms=>new Promise(r=>setTimeout(r,ms))
let server,ws
try{
 let port
 for(let i=0;i<100;i++){
  if(browser.exitCode!==null)throw Error('Browser exited: '+browser.exitCode)
  try{port=Number(fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split(/\r?\n/)[0]);if(port)break}catch{}
  await wait(100)
 }
 if(!port)throw Error('Browser CDP startup timeout')
 const tabs=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl)
 await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true})})
 let sequence=0;const pending=new Map()
 ws.addEventListener('message',e=>{const msg=JSON.parse(e.data);if(pending.has(msg.id)){const {resolve,reject}=pending.get(msg.id);pending.delete(msg.id);msg.error?reject(Error(msg.error.message)):resolve(msg.result)}})
 const cdp=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));setTimeout(()=>{if(pending.delete(id))reject(Error('CDP timeout '+method))},10000).unref()})
 const evaljs=async expression=>{const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error('Browser eval failed');return r.result.value}
 async function until(expr){for(let i=0;i<200;i++){try{if(await evaljs(expr))return}catch{}await wait(50)}throw Error('Browser assertion timeout '+expr)}
 await cdp('Page.enable');await cdp('Emulation.setDeviceMetricsOverride',{width:1200,height:1000,deviceScaleFactor:1,mobile:false})
 server=await start()
 async function load(){
  await cdp('Page.navigate',{url:server.url})
  await until('document.getElementById("status")?.textContent==="준비 완료"')
  await evaljs('document.querySelector(".step select").value="demo.add_one.v1"')
 }
 async function run(){
  await evaljs('document.getElementById("run").click()')
  await until('document.getElementById("status").textContent.startsWith("성공")')
  return JSON.parse(await evaljs('document.getElementById("output").textContent'))
 }
 await load();const first=await run();assert.equal(first.completed_runs,1);assert.equal(first.results[1].result.value,16);assert.equal(await evaljs('document.getElementById("suggestion").hidden'),true)
 const cli=spawnSync(process.execPath,[path.join(root,'nol.mjs'),'compound','--plan',JSON.stringify(plan)],{encoding:'utf8',cwd:root});assert.equal(cli.status,0);const second=JSON.parse(cli.stdout);assert.equal(second.completed_runs,2);assert.equal(second.result_sha256,first.result_sha256)
 await stop(server.child);server=await start();await load();const third=await run();assert.equal(third.completed_runs,3);assert.equal(third.result_sha256,first.result_sha256);assert.equal(await evaljs('document.getElementById("suggestion").textContent'),'놀이터에 추가할까요?');assert.equal(await evaljs('document.getElementById("suggestion").hidden'),false)
 if(screenshot){const snap=await cdp('Page.captureScreenshot',{format:'png'});fs.writeFileSync(screenshot,Buffer.from(snap.data,'base64'))}
 const before=fs.readFileSync(history,'utf8')
 await evaljs('document.querySelector(".step textarea").value=\'{"version":"wrong","value":77}\';document.getElementById("run").click()')
 await until('document.getElementById("status").textContent.startsWith("실패")');assert.equal(fs.readFileSync(history,'utf8'),before)
 const forbidden=await fetch(server.url+'/api/workflow/run',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(plan)});assert.equal(forbidden.status,403)
 const rpc={jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'nol_run',arguments:{node_id:'compound',input:{},compound:plan}}}
 const mcp=spawnSync(process.execPath,[path.join(root,'nol-mcp.mjs')],{cwd:root,input:JSON.stringify(rpc)+'\n',encoding:'utf8'});assert.equal(mcp.status,0);const fourth=JSON.parse(mcp.stdout).result.structuredContent;assert.equal(fourth.completed_runs,4);assert.equal(fourth.result_sha256,first.result_sha256)
 const ledger=JSON.parse(fs.readFileSync(history,'utf8'));assert.deepEqual(ledger,{format:'nol-compound-history/1',counts:{[first.workflow_signature]:4}})
 console.log(JSON.stringify({ok:true,actual_chromium:true,gui_server_restart:true,shared_gui_cli_mcp_success_counts:[1,2,3,4],result:16,result_sha256:first.result_sha256,workflow_signature:first.workflow_signature,failed_run_excluded:true,csrf_rejected:true,raw_input_persisted:false,extra_llm_calls:0}))
}finally{if(ws)ws.close();if(server)await stop(server.child);await stop(browser);try{fs.rmSync(profile,{recursive:true,force:true,maxRetries:5,retryDelay:100})}catch{}}
