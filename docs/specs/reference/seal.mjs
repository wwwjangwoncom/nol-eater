import {NOL} from '../../../src/engine/runtime.mjs'
import {canonical,digest,sha256,isHash,isAddress,exactKeys} from './canonical.mjs'
const fields=['format','id','version','language','ports','dependencies','source_address','source_sha256']
export async function makeManifest({id,version='1.0.0',source,ports,library={}}){
 const g=await NOL.resolve(source,library)
 const dependencies=[...g.programs.keys()].filter(a=>a!==g.root).sort()
 const body={format:'nol-node-manifest/1',id,version,language:'NOL/0.1',ports,dependencies,source_address:g.root,source_sha256:sha256(source)}
 const manifest={...body,seal_sha256:digest('NOL/node-manifest/1',body)}
 await verifyManifest(manifest,source,library,manifest.seal_sha256)
 return manifest
}
export async function verifyManifest(m,source,library={},expectedSeal){
 exactKeys(m,[...fields,'seal_sha256'])
 if(m.format!=='nol-node-manifest/1'||m.language!=='NOL/0.1'||typeof m.id!=='string'||!/^[A-Za-z0-9._-]{1,128}$/.test(m.id)||typeof m.version!=='string'||!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(m.version))throw Error('Manifest identity')
 exactKeys(m.ports,['input','output'])
 if(typeof m.ports.input!=='string'||typeof m.ports.output!=='string')throw Error('Ports')
 if(!Array.isArray(m.dependencies)||m.dependencies.some(x=>!isAddress(x))||m.dependencies.join()!==[...new Set(m.dependencies)].sort().join())throw Error('Dependencies')
 if(!isAddress(m.source_address)||!isHash(m.source_sha256)||!isHash(m.seal_sha256)||!isHash(expectedSeal))throw Error('Digest shape')
 const {seal_sha256,...body}=m
 if(digest('NOL/node-manifest/1',body)!==seal_sha256||expectedSeal!==seal_sha256)throw Error('Manifest seal mismatch')
 if(typeof source!=='string'||sha256(source)!==m.source_sha256||await NOL.address(source)!==m.source_address)throw Error('Source mismatch')
 const g=await NOL.resolve(source,library)
 const actual=[...g.programs.keys()].filter(a=>a!==g.root).sort()
 if(canonical(actual)!==canonical(m.dependencies))throw Error('Dependency closure mismatch')
 for(const d of actual)if(await NOL.address(library[d])!==d)throw Error('Dependency content mismatch')
 return true
}
