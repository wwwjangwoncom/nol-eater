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
 const [src,dst]=b,step=src<dst?1:-1,fields=['','text','value','payload'],out=[]
 for(let i=src;i!==dst;i+=step){a={[fields[i+step]]:a[fields[i]]};out.push(a)}
 return out
 }
 throw Error(op)
}
require('node:readline').createInterface({input:process.stdin}).on('line',line=>console.log(JSON.stringify(core(JSON.parse(line)))))
