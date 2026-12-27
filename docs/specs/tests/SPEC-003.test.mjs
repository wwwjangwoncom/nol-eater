import {test} from 'node:test'
import assert from 'node:assert/strict'
import {UniverseStore} from '../../../src/universe/universe.mjs'
import {contract} from '../../../src/universe/unit_contract.mjs'
import {readFileSync} from 'node:fs'
async function connect(producer,consumer,allowed){const u=new UniverseStore({graphMode:'geometry'});const a=await u.createNode({id:'a',name:'a',source:'// @nol-out '+producer+'\nreturn input'}),b=await u.createNode({id:'b',name:'b',source:'// @nol-in '+consumer+'\nreturn input'});if(allowed){await u.connectNodes(a.id,b.id,'pipe',{program:'main'});assert.equal((await u.runGeometry('a',{input:77,useRust:false})).result,77)}else{const before=u.edges.length;await assert.rejects(u.connectNodes(a.id,b.id,'pipe',{program:'main'}),/NOL_UNIT/);assert.equal(u.edges.length,before)}}
const cases=JSON.parse(readFileSync('docs/specs/examples/SPEC-003.json')).cases
for(const c of cases)test(c.producer+' → '+c.consumer+' '+c.allowed,()=>connect(c.producer,c.consumer,c.allowed))
test('invalid leading zero, prerelease and producer caret rejected',()=>{for(const source of ['// @nol-in scalar@01.0.0','// @nol-in scalar@1.0.0-beta','// @nol-out scalar@^1.0.0','// @nol-in scalar@9007199254740992.0.0'])assert.throws(()=>contract({source}),/NOL_UNIT/)})
test('unconnected typed input fails at runtime',async()=>{const u=new UniverseStore({graphMode:'geometry'});await u.createNode({id:'c',source:'// @nol-in scalar@^1.0.0\nreturn input'});await assert.rejects(u.runGeometry('c',{input:77,useRust:false}),/NOL_UNIT/)})
