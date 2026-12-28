export const IDS={"dev.source_pin_manifest.v1":"Validate reviewed source pairs and immutable registry pins"};
export function describe(i){return {id:i,description:IDS[i],version:"1.0.0",capabilities:{file:false,network:false,llm:false,state:false}}}
const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x), exact=(x,k)=>obj(x)&&Object.keys(x).length===k.length&&k.every(i=>Object.hasOwn(x,i)), hash=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x), name=x=>typeof x==="string"&&/^[a-z][a-z0-9_]{0,63}\.(py|mjs)$/.test(x);
export function run(i,x){
 if(!Object.hasOwn(IDS,i)||!exact(x,["pairs","existing"])||!Array.isArray(x.pairs)||x.pairs.length<1||x.pairs.length>128||!obj(x.existing)||Object.keys(x.existing).length>512||!Object.entries(x.existing).every(([k,v])=>name(k)&&hash(v)))throw Error("SCHEMA");
 const proposed={},seen=new Set(),holds=[];
 for(const item of x.pairs){
  if(!exact(item,["stem","python_sha256","javascript_sha256","reviewed"])||typeof item.stem!=="string"||!/^[a-z][a-z0-9_]{0,63}$/.test(item.stem)||seen.has(item.stem)||!hash(item.python_sha256)||!hash(item.javascript_sha256)||typeof item.reviewed!=="boolean")throw Error("SCHEMA");
  const s=item.stem;seen.add(s);if(!item.reviewed){holds.push(s+":REVIEW_REQUIRED");continue}
  const ps={[s+".py"]:item.python_sha256,[s+".mjs"]:item.javascript_sha256};
  if(Object.entries(ps).some(([k,v])=>Object.hasOwn(x.existing,k)&&x.existing[k]!==v)){holds.push(s+":PIN_MISMATCH");continue}
  Object.assign(proposed,ps);
 }
 return {state:holds.length?"HOLD":"PASS",proposed_pins:holds.length?{}:proposed,holds:holds.sort(),external_actions:0,extra_llm_calls:0};
}

