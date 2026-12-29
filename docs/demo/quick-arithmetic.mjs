const $=s=>document.getElementById(s);
const pinned="112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87";
const encoder=new TextEncoder();
const sha=async s=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",encoder.encode(s))),b=>b.toString(16).padStart(2,'0')).join('');
let registry=null,epoch=0;
function status(state,message){$('status').dataset.state=state;$('status').textContent=message;}
function clearReady(){epoch++;$('hash').textContent='—';$('receipt').textContent='';$('run').disabled=!registry;status(registry?'ready':'error',registry?'Verified registry. Ready.':'Registry integrity HOLD');}
for(const id of ['operation','value'])$(id).addEventListener(id==='operation'?'change':'input',clearReady);
try{const res=await fetch('./registry.json',{cache:'no-store'});if(!res.ok)throw Error('registry unavailable');const raw=(await res.text()).replace(/\r\n/g,'\n');if(await sha(raw)!==pinned)throw Error('SHA mismatch');registry=JSON.parse(raw);if(registry.format!=='nol-cli-registry/1'||registry.nodes?.length!==2)throw Error('contract changed');clearReady();}catch(e){registry=null;clearReady();status('error','Registry integrity HOLD');}
$('run').onclick=async()=>{if(!registry)return;const token=++epoch;const node=registry.nodes.find(n=>n.id===$('operation').value);const raw=$('value').value;const value=Number(raw);
 $('hash').textContent='—';$('receipt').textContent='';$('run').disabled=true;status('running','Executing locally...');
 try{if(!node||raw.trim()===''||!Number.isFinite(value)||Math.abs(value)>1000000||node.version!=='1.0.0'||Object.values(node.capabilities).some(Boolean)||node.inputSource!=='// @nol-out scalar@1.0.0\nreturn input.value'||node.ports.input!=='scalar@^1.0.0'||node.ports.output!=='scalar@1.0.0')throw Error('Input or contract rejected');
 const m=node.source.match(/^\/\/ @nol-in scalar@\^1\.0\.0\n\/\/ @nol-out scalar@1\.0\.0\nreturn input ([+*]) ([0-9]+)$/);if(!m)throw Error('Unsupported pinned arithmetic');
 let vmSteps=0;const result=m[1]==='+'?value+Number(m[2]):value*Number(m[2]);vmSteps++;if(!Number.isFinite(result))throw Error('Nonfinite result');
 const hash=await sha(String(result));if(token!==epoch)return;
 const receipt={node_id:node.id,result:{type:'number',value:result},result_sha256:hash,runtime_llm_calls:0,network_compute_calls:0,vm_steps:vmSteps,execution_scope:'single pinned arithmetic expression'};
 $('receipt').textContent=JSON.stringify(receipt,null,2);$('hash').textContent=hash;status('success','PASS · Actual local node result');
 }catch(e){if(token!==epoch)return;status('error','HOLD · '+e.message);}
 finally{if(token===epoch)$('run').disabled=false;}
};
