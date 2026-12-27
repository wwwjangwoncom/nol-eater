function localHost(vm){
 return {
  scalar:vm.scalar,
  table(csv,recipe){
   const d=NolTable.parse(csv),p=NolTable.compile(recipe,d.names)
   const {rows,names}=NolTable.execute(d,p).at(-1)
   return rows.map(row=>Object.fromEntries(names.map((k,j)=>[k,row[j]])))
  },
  mail(code,q,rows){
   if(!/^U?S?Q?L?T?$/.test(code))throw Error('메일 조합은 USQLT 순서입니다.')
   if(rows.some(r=>typeof r?.title!=='string'||!Number.isFinite(r.t)||typeof r.star!=='boolean'||typeof r.read!=='boolean'))throw Error('메일 필드 title, t, read, star 필요')
   return mailRows(code,q,rows)
  }
 }
}
async function pool(list,fn){
 const out=[];let cursor=0
 async function lane(){while(cursor<list.length){let i=cursor++;out[i]=await fn(list[i])}}
 await Promise.all(Array.from({length:Math.min(4,list.length)},lane))
 return out
}
