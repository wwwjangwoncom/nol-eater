#!/usr/bin/env node
import http from 'node:http'
import crypto from 'node:crypto'
import fs from 'node:fs'
import {runCompound,compoundError} from './src/cli/compound_history.mjs'
import {parseStrictJson,nolList,nolAutomationList} from './src/cli/nol_core.mjs'
const token=crypto.randomBytes(32).toString('hex')
const html=fs.readFileSync(new URL('./src/ui/workflow.html',import.meta.url),'utf8').replace('__CSRF_TOKEN__',token)
const js=fs.readFileSync(new URL('./src/ui/workflow.js',import.meta.url))
const css=fs.readFileSync(new URL('./src/ui/workflow.css',import.meta.url))
const host='127.0.0.1'
const port=process.argv[2]===undefined?8765:Number(process.argv[2])
if(!Number.isSafeInteger(port)||port<0||port>65535)throw Error('Invalid port')
const server=http.createServer(async(req,res)=>{
 const origin='http://'+host+':'+server.address().port
 const send=(status,data,type='application/json; charset=utf-8')=>{
  if(res.writableEnded)return
  res.writeHead(status,{'content-type':type,'cache-control':'no-store','x-content-type-options':'nosniff','content-security-policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",'referrer-policy':'no-referrer'})
  res.end(type.startsWith('application/json')?JSON.stringify(data):data)
 }
 try{
  if(req.headers.host!==origin.slice(7)||req.headers.origin&&req.headers.origin!==origin)return send(403,{error:{code:'ORIGIN'}})
  if(req.method==='GET'&&req.url==='/')return send(200,html,'text/html; charset=utf-8')
  if(req.method==='GET'&&req.url==='/workflow.js')return send(200,js,'text/javascript; charset=utf-8')
  if(req.method==='GET'&&req.url==='/workflow.css')return send(200,css,'text/css; charset=utf-8')
  if(req.method==='GET'&&req.url==='/api/workflow/nodes')return send(200,{nodes:[...nolList().nodes,...(await nolAutomationList()).nodes].filter(n=>n.id!=='notion.chat_room.v1').map(n=>({id:n.id}))})
  if(req.method==='POST'&&req.url==='/api/workflow/run'){
   if(req.headers['x-nol-csrf']!==token||req.headers.origin!==origin||req.headers['content-type']!=='application/json')return send(403,{error:{code:'ORIGIN'}})
   let count=0,buf=[]
   for await(const chunk of req){count+=chunk.length;if(count>1000000)return send(413,{error:{code:'TOO_LARGE'}});buf.push(chunk)}
   return send(200,await runCompound(parseStrictJson(Buffer.concat(buf).toString('utf8'))))
  }
  send(404,{error:{code:'NOT_FOUND'}})
 }catch(e){send(400,compoundError(e))}
})
server.listen(port,host,()=>console.log(JSON.stringify({url:'http://'+host+':'+server.address().port})))
