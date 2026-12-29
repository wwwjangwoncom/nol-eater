// After JSON.parse validates grammar, scan literal object keys before information is lost.
function uniqueJSON(raw){
 const stack=[];let i=0;
 while(i<raw.length){const c=raw[i];
  if(c==='{'){stack.push(new Set());i++;continue}
  if(c==='}'){stack.pop();i++;continue}
  if(c!=='"'){i++;continue}
  const start=i++;while(i<raw.length){const c=raw[i++];if(c==='\\'){i++;continue}if(c==='"')break}
  let j=i;while(/[ \n\r\t]/.test(raw[j]||''))j++;
  if(raw[j]===':'){const k=JSON.parse(raw.slice(start,i));const keys=stack.at(-1);if(!keys||keys.has(k))throw Error('INVALID');keys.add(k)}
 }
}
function parseUnique(raw){const q=JSON.parse(raw);uniqueJSON(raw);return q}

function core({op,a,b}){
 if(op==='diff'){let i=0;while(i<a.length&&a[i]===b[i])i++;return a===b?-1:Math.floor(i/2)}
 if(op==='limit')return a.findIndex((x,i)=>x>b[i])
 const hits=f=>a.flatMap((x,i)=>f(x)?[i]:[])
 switch(op){
 case 'logs':{let r=[];for(const x of a){if(r.at(-1)?.[0]===x)r.at(-1)[1]++;else r.push([x,1])}return r}
 case 'etl':return a.map(row=>b.map(i=>row[i]))
 case 'images':return a.map(([n,w,h])=>[n,w,h,w*h])
 case 'qa':return hits(x=>/[ \t]$/.test(x)||/^(<<<<<<<|>>>>>>>)/.test(x))
 case 'sql':return hits(x=>b.includes(x))
 case 'api':return [a.filter(x=>!b.includes(x)),b.filter(x=>!a.includes(x))]
 case 'index':return b.map(w=>[w,hits(row=>row.includes(w))])
 case 'release':return a.filter(x=>!x.startsWith('Merge ')).map(x=>'- '+x)
 case 'secrets':return hits(x=>b.some(k=>x.includes(k)))
 case 'flaky':return hits(x=>x.includes('pass')&&x.includes('fail'))
 }
 if(op==='migrate'){
 if(!Array.isArray(b)||b.length!==2||!Number.isInteger(b[0])||!Number.isInteger(b[1])||b[0]<1||b[0]>3||b[1]<1||b[1]>3)throw Error('INVALID_MIGRATION')
 const [src,dst]=b,step=src<dst?1:-1,fields=['','text','value','payload'],out=[]
 if(a===null||typeof a!=='object'||Array.isArray(a))throw Error('INVALID_MIGRATION')
 const ks=Object.keys(a)
 if(ks.length!==1||ks[0]!==fields[src]||typeof a[fields[src]]!=='string')throw Error('INVALID_MIGRATION')
 for(const ch of a[fields[src]]){const cp=ch.codePointAt(0);if(cp>=0xd800&&cp<=0xdfff)throw Error('INVALID_MIGRATION')}
 for(let i=src;i!==dst;i+=step){a={[fields[i+step]]:a[fields[i]]};out.push(a)}
 return out
 }
 throw Error(op)
}
require('node:readline').createInterface({input:process.stdin}).on('line',line=>{
 try{console.log(JSON.stringify(core(parseUnique(line))))}
 catch(e){console.log(JSON.stringify({error:e&&e.message==='INVALID_MIGRATION'?'INVALID_MIGRATION':'INVALID',ok:false}))}
})
