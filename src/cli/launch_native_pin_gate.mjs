export const IDS={"dev.native_pin_manifest.v1":"Validate approved native source pin changes"};
export function describe(i){return {id:i,description:IDS[i],version:"1.0.0",capabilities:{file:false,network:false,llm:false,state:false}}}
const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x),exact=(x,k)=>obj(x)&&Object.keys(x).length===k.length&&k.every(i=>Object.hasOwn(x,i)),digest=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
export function run(i,x){
 if(!Object.hasOwn(IDS,i)||!exact(x,["backend","existing","sources"])||!["rust","cpp"].includes(x.backend)||!obj(x.existing)||Object.keys(x.existing).length>128||!Array.isArray(x.sources)||x.sources.length<1||x.sources.length>128)throw Error("SCHEMA");
 const b=x.backend,e=x.existing,allowed=n=>typeof n==="string"&&(b==="rust"?/^(Cargo\.(toml|lock)|src\/[a-z][a-z0-9_]{0,63}\.rs)$/:/^[a-z][a-z0-9_]{0,63}\.(cpp|hpp|inc)$/).test(n);
 if(!Object.entries(e).every(([k,v])=>allowed(k)&&digest(v)))throw Error("SCHEMA");
 const out={...e},seen=new Set(),holds=[];
 for(const row of x.sources){
  if(!exact(row,["path","previous","observed","approved"])||!allowed(row.path)||seen.has(row.path)||!(row.previous===null||digest(row.previous))||!digest(row.observed)||!(row.approved===null||digest(row.approved)))throw Error("SCHEMA");
  const n=row.path;seen.add(n);
  if((Object.hasOwn(e,n)?e[n]:null)!==row.previous)holds.push(n+":PREVIOUS_PIN_MISMATCH");else if(row.approved!==row.observed)holds.push(n+":APPROVAL_HASH_MISSING_OR_MISMATCH");else out[n]=row.observed;
 }
 return {state:holds.length?"HOLD":"PASS",proposed_pins:holds.length?null:out,holds:holds.sort(),external_actions:0,extra_llm_calls:0};
}

