import {test} from 'node:test';
import assert from 'node:assert/strict';
import {UniverseStore} from '../src/universe/universe.mjs';
test('physical units reject mismatch; explicit conversion calculates real value',async()=>{
 const u=new UniverseStore({graphMode:'geometry'});
 const a=await u.createNode({id:'a',name:'a',source:'// @nol-out meters@1.0.0\nreturn input'});
 const c=await u.createNode({id:'c',name:'c',source:'// @nol-in meters@1.0.0\n// @nol-out centimeters@1.0.0\nreturn input * 100'});
 const b=await u.createNode({id:'b',name:'b',source:'// @nol-in centimeters@^1.0.0\nreturn input'});
 const before=u.edges.length;
 await assert.rejects(u.connectNodes(a.id,b.id,'pipe',{program:'main'}),/NOL_UNIT/);
 assert.equal(u.edges.length,before);
 await u.connectNodes(a.id,c.id,'pipe',{program:'main'});await u.connectNodes(c.id,b.id,'pipe',{program:'main'});
 assert.equal(u.edges.length,before+2);assert.equal((await u.runGeometry('a',{input:77,useRust:false})).result,7700);
});