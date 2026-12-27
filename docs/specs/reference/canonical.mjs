// Narrow, deterministic JSON canonical form: sorted UTF-16 keys, ECMAScript JSON number/string encoding.
import {createHash} from 'node:crypto'
export function canonical(v){
 if(v===null||typeof v==='boolean')return JSON.stringify(v)
 if(typeof v==='string'){if(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(v))throw Error('Invalid Unicode');return JSON.stringify(v)}
 if(typeof v==='number'){if(!Number.isFinite(v))throw Error('Non-finite number');return JSON.stringify(v)}
 if(Array.isArray(v))return '['+v.map(canonical).join(',')+']'
 if(typeof v!=='object'||(Object.getPrototypeOf(v)!==Object.prototype&&Object.getPrototypeOf(v)!==null))throw Error('Not a JSON object')
 return '{'+Object.keys(v).sort().map(k=>{if(['__proto__','constructor','prototype'].includes(k))throw Error('Unsafe key');return canonical(k)+':'+canonical(v[k])}).join(',')+'}'
}
export const sha256=s=>createHash('sha256').update(s,'utf8').digest('hex')
export const digest=(domain,value)=>sha256(domain+'\n'+canonical(value))
export const isHash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
export const isAddress=x=>typeof x==='string'&&/^@[0-9a-f]{64}$/.test(x)
export function exactKeys(v,names){if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join('\0')!==names.slice().sort().join('\0'))throw Error('Unexpected fields')}
