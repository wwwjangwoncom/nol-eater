const nodes=new Map()
exports.register=(name,fn)=>{if(nodes.has(name))throw Error(name);nodes.set(name,fn)}
exports.run=(name,value)=>nodes.get(name)(value)
