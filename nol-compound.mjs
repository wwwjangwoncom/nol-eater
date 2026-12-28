#!/usr/bin/env node
import {runCompound,compoundError} from './src/cli/compound_history.mjs'
import {parseStrictJson} from './src/cli/nol_core.mjs'
try{
 const args=process.argv.slice(2)
 if(args.length!==3||args[0]!=='run'||args[1]!=='--plan'||args[2].length>1000000)throw Object.assign(Error('Usage: node nol-compound.mjs run --plan <json>'),{code:'USAGE'})
 process.stdout.write(JSON.stringify(await runCompound(parseStrictJson(args[2])))+'\n')
}catch(e){process.stdout.write(JSON.stringify(compoundError(e))+'\n');process.exitCode=1}
