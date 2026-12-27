import {createPublicKey,createHash,sign,verify} from 'node:crypto'
import {canonical,isHash,exactKeys} from './canonical.mjs'
import {verifyManifest} from './seal.mjs'
const fields=['format','node_id','version','name','tags','visibility','manifest_seal_sha256','key_id']
const bytes=body=>Buffer.from('NOL/signed-registry/1\n'+canonical(body),'utf8')
export function publicId(key){const k=key.type==='public'?key:createPublicKey(key);if(k.asymmetricKeyType!=='ed25519')throw Error('Unsupported signing key');return createHash('sha256').update(k.export({type:'spki',format:'der'})).digest('hex')}
function validateBody(b){exactKeys(b,fields);if(b.format!=='nol-signed-registry/1'||b.visibility!=='private'||typeof b.node_id!=='string'||typeof b.version!=='string'||typeof b.name!=='string'||!b.name.trim()||!Array.isArray(b.tags)||b.tags.some(x=>typeof x!=='string')||!isHash(b.manifest_seal_sha256)||!isHash(b.key_id))throw Error('Invalid registry record')}
export function signEntry(manifest,{name,tags=[]},privateKey){
 const body={format:'nol-signed-registry/1',node_id:manifest.id,version:manifest.version,name,tags,visibility:'private',manifest_seal_sha256:manifest.seal_sha256,key_id:publicId(privateKey)}
 validateBody(body)
 return {...body,signature:sign(null,bytes(body),privateKey).toString('base64')}
}
export async function verifyEntry(entry,manifest,source,library,trustedKeys){
 exactKeys(entry,[...fields,'signature']);const {signature,...body}=entry;validateBody(body)
 const k=trustedKeys.get(body.key_id)
 if(!k||publicId(k)!==body.key_id)throw Error('Untrusted key')
 if(typeof signature!=='string'||!/^[A-Za-z0-9+/]{86}==$/.test(signature)||Buffer.from(signature,'base64').toString('base64')!==signature||!verify(null,bytes(body),k,Buffer.from(signature,'base64')))throw Error('Signature mismatch')
 if(body.node_id!==manifest.id||body.version!==manifest.version||body.manifest_seal_sha256!==manifest.seal_sha256)throw Error('Manifest binding mismatch')
 await verifyManifest(manifest,source,library,body.manifest_seal_sha256)
 return true
}
export class SignedLocalIndex{
  #trustedKeys; #entries
 constructor(trustedKeys){this.#trustedKeys=new Map(trustedKeys);this.#entries=new Map()}
 async publish(entry,manifest,source,library={}){
  // Snapshot before async verification; never store shared mutable caller objects.
  const e=structuredClone(entry),m=structuredClone(manifest),l=structuredClone(library)
  await verifyEntry(e,m,source,l,this.#trustedKeys)
  const key=e.node_id+'@'+e.version
  if(this.#entries.has(key)&&canonical(this.#entries.get(key))!==canonical(e))throw Error('Conflicting immutable registry entry')
  this.#entries.set(key,e);return structuredClone(e)
 }
 search(query=''){
  const q=String(query).toLowerCase().trim()
  return [...this.#entries.values()].filter(e=>[e.node_id,e.name,...e.tags].some(s=>s.toLowerCase().includes(q))).sort((a,b)=>{const x=a.node_id+'@'+a.version,y=b.node_id+'@'+b.version;return x<y?-1:x>y?1:0}).map(e=>structuredClone(e))
 }
}
