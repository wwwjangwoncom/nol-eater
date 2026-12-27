import {test} from 'node:test'
import assert from 'node:assert/strict'
import {generateKeyPairSync,createPublicKey} from 'node:crypto'
import {mkdtempSync,readFileSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import path from 'node:path'
import {makeManifest} from '../reference/seal.mjs'
import {publicId,signEntry,verifyEntry,SignedLocalIndex} from '../reference/signed-registry.mjs'
import {UniverseStore} from '../../../src/universe/universe.mjs'
import {LocalComponentRegistry} from '../../../src/universe/registry_local.mjs'
const source='return input+1',ports={input:'scalar@^1.0.0',output:'scalar@1.0.0'}
const {privateKey,publicKey}=generateKeyPairSync('ed25519'),trust=new Map([[publicId(publicKey),publicKey]])
const make=async()=>{const m=await makeManifest({id:'example.one',source,ports});return {m,e:signEntry(m,{name:'Add One',tags:['arithmetic']},privateKey)}}
test('valid signature and manifest admitted with trusted key',async()=>{const {m,e}=await make();assert.equal(await verifyEntry(e,m,source,{},trust),true)})
test('signed metadata tamper rejected',async()=>{const {m,e}=await make();for(const x of [{...e,name:'changed'},{...e,tags:['other']},{...e,version:'2.0.0'},{...e,visibility:'public'}])await assert.rejects(verifyEntry(x,m,source,{},trust))})
test('tampered signature rejected',async()=>{const {m,e}=await make();const s=Buffer.from(e.signature,'base64');s[0]^=1;await assert.rejects(verifyEntry({...e,signature:s.toString('base64')},m,source,{},trust),/Signature/ )})
test('untrusted key and forged key id rejected',async()=>{const {m,e}=await make();await assert.rejects(verifyEntry(e,m,source,{},new Map()),/Untrusted/);const other=generateKeyPairSync('ed25519');await assert.rejects(verifyEntry(e,m,source,{},new Map([[e.key_id,other.publicKey]])),/Untrusted/)})
test('changed source or manifest rejected despite genuine signature',async()=>{const {m,e}=await make();await assert.rejects(verifyEntry(e,m,source+' ',{},trust));await assert.rejects(verifyEntry(e,{...m,id:'other'},source,{},trust))})
test('local discovery is verified, deterministic and immutable',async()=>{const {m,e}=await make(),idx=new SignedLocalIndex(trust);await idx.publish(e,m,source);await idx.publish(e,m,source);assert.equal(idx.search('arith').length,1);assert.equal(idx.search('NONE').length,0);const found=idx.search('');found[0].name='poison';assert.equal(idx.search('')[0].name,'Add One');const conflict=signEntry(m,{name:'Different'},privateKey);await assert.rejects(idx.publish(conflict,m,source),/Conflicting/)})
test('rejected record never searchable',async()=>{const {m,e}=await make(),idx=new SignedLocalIndex(trust);await assert.rejects(idx.publish({...e,name:'forge'},m,source));assert.equal(idx.search('').length,0)})
test('frozen example signed with ephemeral key, public fixture only',async()=>{const ex=JSON.parse(readFileSync('docs/specs/examples/SPEC-006.json'));const pub=createPublicKey(ex.public_key_pem);assert.equal(await verifyEntry(ex.entry,ex.manifest,ex.source,ex.library,new Map([[publicId(pub),pub]])),true)})
test('existing private registry publish/install and tamper rejection',async()=>{const dir=mkdtempSync(path.join(tmpdir(),'nol-spec006-'));const u=new UniverseStore({graphMode:'geometry'}),r=new LocalComponentRegistry(dir);const n=await u.createNode({id:'n',name:'One',source});await assert.rejects(r.publish(n,u,{visibility:'public'}));const pub=await r.publish(n,u);assert.equal(pub.created,true);assert.equal(r.search('one').length,1);const dest=new UniverseStore({graphMode:'geometry'});assert.equal((await r.install('One',dest)).installed,true);const pkg=JSON.parse(readFileSync(pub.file));pkg.source+=' ';writeFileSync(pub.file,JSON.stringify(pkg));await assert.rejects(r.install('One',dest),/무결성/)})
