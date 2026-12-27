import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {makeManifest,verifyManifest} from '../reference/seal.mjs'
import {digest} from '../reference/canonical.mjs'
import {NOL} from '../../../src/engine/runtime.mjs'
const source='// @nol-in scalar@^1.0.0\n// @nol-out scalar@1.0.0\nreturn input + 1'
const ports={input:'scalar@^1.0.0',output:'scalar@1.0.0'}
const mk=()=>makeManifest({id:'test.node',source,ports})
test('source and seal re-compute independently; same logical node re-seals identically',async()=>{const a=await mk(),b=await mk();assert.deepEqual(a,b);assert.equal(a.source_address,'@'+createHash('sha256').update('NOL/0.1\n'+source).digest('hex'));assert.equal(await verifyManifest(a,source,{},a.seal_sha256),true)})
test('manifest field change rejected',async()=>{const a=await mk();await assert.rejects(verifyManifest({...a,id:'other'},source,{},a.seal_sha256),/seal/ )})
test('source whitespace change rejected',async()=>{const a=await mk();await assert.rejects(verifyManifest(a,source+' ',{},a.seal_sha256),/Source/ )})
test('attacker re-sealing metadata cannot replace trusted anchor',async()=>{const a=await mk();const {seal_sha256,...body}=a;body.id='other';await assert.rejects(verifyManifest({...body,seal_sha256:digest('NOL/node-manifest/1',body)},source,{},seal_sha256),/seal/)})
test('missing trusted expected seal is rejected',async()=>{const a=await mk();await assert.rejects(verifyManifest(a,source,{}),/Digest/)})
test('transitive dependency closure validated by real NOL resolver',async()=>{const child='return input + 3',d=await NOL.address(child),middle='use add "'+d+'"\nreturn add(input)',mid=await NOL.address(middle),root='use middle "'+mid+'"\nreturn middle(input)',lib={[d]:child,[mid]:middle};const a=await makeManifest({id:'closure',source:root,ports,library:lib});assert.deepEqual(a.dependencies,[d,mid].sort());assert.equal(await verifyManifest(a,root,lib,a.seal_sha256),true);await assert.rejects(verifyManifest(a,root,{[mid]:middle},a.seal_sha256));await assert.rejects(verifyManifest(a,root,{...lib,[d]:'return input + 4'},a.seal_sha256))})
test('unknown fields rejected',async()=>{const a=await mk();await assert.rejects(verifyManifest({...a,extra:1},source,{},a.seal_sha256),/fields/)})
test('frozen example validates',async()=>{const a=JSON.parse(readFileSync('docs/specs/examples/SPEC-002.json'));assert.equal(await verifyManifest(a.manifest,a.source,a.library,a.trusted_seal_sha256),true)})
