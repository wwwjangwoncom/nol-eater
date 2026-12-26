// Audiovisual (Image/Audio/Video) I/O & Internet-Protocol Detachable Node-Cluster Engine
// - Every I/O capability (media.read, media.write, media.image, media.audio, media.video, net.fetch)
//   is a permission-controlled `bridge(...)` star inside the geometry universe.
// - Even the Internet HTTP/HTTPS protocol itself is decomposed into detachable 1-node-1-role stars:
//   [URL 보안검사] -> [HTTP 요청 조립] -> [HTTPS 전송 브리지] -> [응답·미디어 디코더]
// - Zero external binary dependencies required for real PNG, SVG, 16-bit PCM WAV, and Animated Video packets!
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'
import {spawnSync} from 'node:child_process'
import {assertSafeFetchUrl,normalizeOpenSourceUrl} from './opensource_harvester.mjs'

// ---- CRC32 for valid PNG binary encoding ----
const CRC_TABLE=(()=>{
 const t=new Uint32Array(256)
 for(let n=0;n<256;n++){
  let c=n
  for(let k=0;k<8;k++)c=(c&1)?(0xedb88320^(c>>>1)):(c>>>1)
  t[n]=c>>>0
 }
 return t
})()
function crc32(buf){
 let c=0xffffffff
 for(let i=0;i<buf.length;i++)c=CRC_TABLE[(c^buf[i])&0xff]^(c>>>8)
 return (c^0xffffffff)>>>0
}
function pngChunk(type,data){
 const tBuf=Buffer.from(type,'ascii')
 const len=Buffer.alloc(4);len.writeUInt32BE(data.length,0)
 const body=Buffer.concat([tBuf,data])
 const crc=Buffer.alloc(4);crc.writeUInt32BE(crc32(body),0)
 return Buffer.concat([len,body,crc])
}

/**
 * Encode raw RGBA pixel buffer (width * height * 4) into a 100% valid PNG Buffer.
 */
export function encodePngRGBA(width,height,rgba){
 const w=Math.max(1,Math.min(2048,Math.floor(width)))
 const h=Math.max(1,Math.min(2048,Math.floor(height)))
 const stride=w*4
 const raw=Buffer.alloc((stride+1)*h)
 for(let y=0;y<h;y++){
  raw[y*(stride+1)]=0 // filter type 0 (None)
  rgba.copy(raw,y*(stride+1)+1,y*stride,(y+1)*stride)
 }
 const ihdr=Buffer.alloc(13)
 ihdr.writeUInt32BE(w,0)
 ihdr.writeUInt32BE(h,4)
 ihdr[8]=8  // bit depth
 ihdr[9]=6  // color type RGBA
 ihdr[10]=0;ihdr[11]=0;ihdr[12]=0
 const idat=zlib.deflateSync(raw)
 return Buffer.concat([
  Buffer.from([137,80,78,71,13,10,26,10]),
  pngChunk('IHDR',ihdr),
  pngChunk('IDAT',idat),
  pngChunk('IEND',Buffer.alloc(0)),
 ])
}

/**
 * Decode a PNG buffer (RGBA/RGB 8-bit filter-0) or parse header dimensions for ANY PNG.
 */
export function parsePngInfo(buf){
 if(!Buffer.isBuffer(buf)||buf.length<24||buf.readUInt32BE(0)!==0x89504e47)return null
 const width=buf.readUInt32BE(16)
 const height=buf.readUInt32BE(20)
 const bitDepth=buf[24]
 const colorType=buf[25]
 return {width,height,bitDepth,colorType}
}

export function decodeSimplePngRGBA(buf){
 const info=parsePngInfo(buf)
 if(!info||info.bitDepth!==8||(info.colorType!==6&&info.colorType!==2))return null
 const idatChunks=[]
 let off=8
 while(off+8<=buf.length){
  const len=buf.readUInt32BE(off)
  const type=buf.slice(off+4,off+8).toString('ascii')
  if(type==='IDAT')idatChunks.push(buf.slice(off+8,off+8+len))
  if(type==='IEND')break
  off+=12+len
 }
 const raw=zlib.inflateSync(Buffer.concat(idatChunks))
 const bpp=info.colorType===6?4:3
 const stride=info.width*bpp
 const rgba=Buffer.alloc(info.width*info.height*4)
 for(let y=0;y<info.height;y++){
  const rowStart=y*(stride+1)
  if(raw[rowStart]!==0)return null // Only filter-0 decoded in fast pure-JS path
  for(let x=0;x<info.width;x++){
   const si=rowStart+1+x*bpp
   const di=(y*info.width+x)*4
   rgba[di]=raw[si]
   rgba[di+1]=raw[si+1]
   rgba[di+2]=raw[si+2]
   rgba[di+3]=bpp===4?raw[si+3]:255
  }
 }
 return {width:info.width,height:info.height,rgba}
}

function parseHexColor(hex,fallback=[30,41,59,255]){
 const s=String(hex||'').replace(/^#/,'').trim()
 if(s.length===6&&/^[0-9a-f]{6}$/i.test(s)){
  return [parseInt(s.slice(0,2),16),parseInt(s.slice(2,4),16),parseInt(s.slice(4,6),16),255]
 }
 return fallback
}

// ---- Real 16-bit PCM WAV Encoder & Decoder ----
export function encodeWavPCM16(samples,sampleRate=22050,channels=1){
 const sr=Math.max(8000,Math.min(48000,Math.floor(sampleRate)))
 const ch=Math.max(1,Math.min(2,Math.floor(channels)))
 const dataLen=samples.length*2
 const buf=Buffer.alloc(44+dataLen)
 buf.write('RIFF',0,'ascii')
 buf.writeUInt32LE(36+dataLen,4)
 buf.write('WAVE',8,'ascii')
 buf.write('fmt ',12,'ascii')
 buf.writeUInt32LE(16,16)
 buf.writeUInt16LE(1,20) // PCM
 buf.writeUInt16LE(ch,22)
 buf.writeUInt32LE(sr,24)
 buf.writeUInt32LE(sr*ch*2,28)
 buf.writeUInt16LE(ch*2,32)
 buf.writeUInt16LE(16,34)
 buf.write('data',36,'ascii')
 buf.writeUInt32LE(dataLen,40)
 for(let i=0;i<samples.length;i++){
  const clamped=Math.max(-1,Math.min(1,samples[i]))
  buf.writeInt16LE(Math.round(clamped*32767),44+i*2)
 }
 return buf
}

export function decodeWavPCM16(buf){
 if(!Buffer.isBuffer(buf)||buf.length<44||buf.slice(0,4).toString('ascii')!=='RIFF'||buf.slice(8,12).toString('ascii')!=='WAVE')return null
 const channels=buf.readUInt16LE(22)
 const sampleRate=buf.readUInt32LE(24)
 const bitsPerSample=buf.readUInt16LE(34)
 let off=12,dataOff=-1,dataLen=0
 while(off+8<=buf.length){
  const id=buf.slice(off,off+4).toString('ascii')
  const sz=buf.readUInt32LE(off+4)
  if(id==='data'){dataOff=off+8;dataLen=Math.min(sz,buf.length-dataOff);break}
  off+=8+sz+(sz%2)
 }
 if(dataOff<0||bitsPerSample!==16)return null
 const count=Math.floor(dataLen/2)
 const samples=new Float32Array(count)
 let sumSq=0,peak=0
 for(let i=0;i<count;i++){
  const v=buf.readInt16LE(dataOff+i*2)/32768
  samples[i]=v
  sumSq+=v*v
  const a=Math.abs(v)
  if(a>peak)peak=a
 }
 const durationSec=Math.round((count/(sampleRate*channels))*1000)/1000
 const rms=Math.round(Math.sqrt(sumSq/Math.max(1,count))*10000)/10000
 return {channels,sampleRate,bitsPerSample,durationSec,rms,peak:Math.round(peak*10000)/10000,samples}
}

function bufferFromMediaInput(inp){
 if(!inp)throw Error('미디어 입력이 비어 있습니다.')
 if(typeof inp==='string'){
  const m=/^data:([^;]+);base64,(.+)$/i.exec(inp)
  if(m)return {buf:Buffer.from(m[2],'base64'),mime:m[1]}
  throw Error('지원하지 않는 문자열 미디어 입력입니다 (dataUrl 또는 파일 경로 객체 필요).')
 }
 if(typeof inp.dataUrl==='string'){
  const m=/^data:([^;]+);base64,(.+)$/i.exec(inp.dataUrl)
  if(m)return {buf:Buffer.from(m[2],'base64'),mime:m[1]}
 }
 if(typeof inp.base64==='string'){
  return {buf:Buffer.from(inp.base64,'base64'),mime:inp.mime||'application/octet-stream'}
 }
 throw Error('미디어 패킷에 dataUrl 또는 base64 데이터가 필요합니다.')
}

function inferMimeFromExt(filePath){
 const ext=path.extname(String(filePath||'')).toLowerCase()
 const map={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.svg':'image/svg+xml','.webp':'image/webp','.wav':'audio/wav','.mp3':'audio/mpeg','.mp4':'video/mp4','.webm':'video/webm'}
 return map[ext]||'application/octet-stream'
}

function makeMediaPacket({kind,mime,buf,extra={}}){
 return {
  __media:true,
  kind,
  mime,
  bytes:buf.length,
  dataUrl:`data:${mime};base64,${buf.toString('base64')}`,
  ...extra,
 }
}

function assertSandboxPath(targetPath,allowedRoots){
 const resolved=path.resolve(String(targetPath||''))
 for(const root of allowedRoots){
  const r=path.resolve(root)
  if(resolved===r||resolved.startsWith(r+path.sep))return resolved
 }
 throw Object.assign(Error(`보안 정책상 허용된 작업 폴더 외부 경로는 접근할 수 없습니다: ${targetPath}`),{status:403})
}

/**
 * Execute any audiovisual or protocol bridge call safely.
 */
export async function handleMediaBridge(cap,arg,{allowedRoots=[],allowLocalhost=false}={}){
 const roots=allowedRoots.length?allowedRoots:[process.cwd()]

 if(cap==='net.fetch'){
  const urlStr=typeof arg==='string'?arg:(arg?.url||'')
  const parsed=normalizeOpenSourceUrl(urlStr)
  assertSafeFetchUrl(parsed,{allowLocalhost})
  const method=String(arg?.method||'GET').toUpperCase()
  const headers={'User-Agent':'NOL-EATER-Protocol/0.3',...(arg?.headers||{})}
  const res=await fetch(parsed.toString(),{method,headers,body:arg?.body,redirect:'manual',signal:AbortSignal.timeout(15000)})
  const ct=res.headers.get('content-type')||'application/octet-stream'
  const ab=await res.arrayBuffer()
  const buf=Buffer.from(ab)
  if(buf.length>4*1024*1024)throw Error('응답 크기 제한(4MB) 초과')
  if(/^(image|audio|video)\//i.test(ct)){
   const kind=ct.split('/')[0].toLowerCase()
   const extra={}
   if(ct.includes('png')){const pi=parsePngInfo(buf);if(pi)Object.assign(extra,pi)}
   if(ct.includes('wav')){const wi=decodeWavPCM16(buf);if(wi)Object.assign(extra,{sampleRate:wi.sampleRate,channels:wi.channels,durationSec:wi.durationSec})}
   return makeMediaPacket({kind,mime:ct.split(';')[0].trim(),buf,extra:{status:res.status,url:parsed.toString(),...extra}})
  }
  const text=buf.toString('utf8')
  let json=null
  if(ct.includes('json')){try{json=JSON.parse(text)}catch{}}
  return {status:res.status,contentType:ct,url:parsed.toString(),text,json,bytes:buf.length}
 }

 if(cap==='media.read'){
  const rawPath=typeof arg==='string'?arg:arg?.path
  if(rawPath&&!/^data:/i.test(rawPath)){
   const safePath=assertSandboxPath(rawPath,roots)
   const buf=fs.readFileSync(safePath)
   const mime=inferMimeFromExt(safePath)
   const kind=mime.startsWith('image/')?'image':mime.startsWith('audio/')?'audio':mime.startsWith('video/')?'video':'binary'
   const extra={path:safePath}
   if(mime==='image/png'){const pi=parsePngInfo(buf);if(pi)Object.assign(extra,pi)}
   if(mime==='audio/wav'){const wi=decodeWavPCM16(buf);if(wi)Object.assign(extra,{sampleRate:wi.sampleRate,channels:wi.channels,durationSec:wi.durationSec,rms:wi.rms,peak:wi.peak})}
   return makeMediaPacket({kind,mime,buf,extra})
  }
  const {buf,mime}=bufferFromMediaInput(arg)
  const kind=mime.startsWith('image/')?'image':mime.startsWith('audio/')?'audio':mime.startsWith('video/')?'video':'binary'
  const extra={}
  if(mime==='image/png'){const pi=parsePngInfo(buf);if(pi)Object.assign(extra,pi)}
  if(mime==='audio/wav'){const wi=decodeWavPCM16(buf);if(wi)Object.assign(extra,{sampleRate:wi.sampleRate,channels:wi.channels,durationSec:wi.durationSec,rms:wi.rms,peak:wi.peak})}
  return makeMediaPacket({kind,mime,buf,extra})
 }

 if(cap==='media.write'){
  const outPath=arg?.path
  if(!outPath)throw Error('media.write에는 저장할 path가 필요합니다.')
  let safePath=assertSandboxPath(arg.unique===true?path.resolve(roots[0],outPath):outPath,roots)
  const mediaSrc=arg?.media||arg
  const {buf,mime}=bufferFromMediaInput(mediaSrc)
  fs.mkdirSync(path.dirname(safePath),{recursive:true})
  // Opt-in atomic reservation. Keep both files on repeated or concurrent renders.
  if(arg.unique===true){
   const original=safePath, ext=path.extname(original)
   for(let i=0;;i++){
    try{fs.writeFileSync(safePath,buf,{flag:'wx'});break}
    catch(e){
     if(e.code!=='EEXIST'||i>=1000)throw e
     safePath=assertSandboxPath(original.slice(0,original.length-ext.length)+'-'+(i+1)+ext,roots)
    }
   }
  }else fs.writeFileSync(safePath,buf)
  return {ok:true,path:safePath,bytes:buf.length,mime,dataUrl:`data:${mime};base64,${buf.toString('base64')}`}
 }

 if(cap==='media.image'){
  const op=String(arg?.op||'generate').toLowerCase()
  if(op==='generate'){
   const w=Math.max(4,Math.min(1024,Number(arg?.width||64)))
   const h=Math.max(4,Math.min(1024,Number(arg?.height||64)))
   const bg=parseHexColor(arg?.bg||'#0f172a')
   const rgba=Buffer.alloc(w*h*4)
   for(let i=0;i<w*h;i++){
    rgba[i*4]=bg[0];rgba[i*4+1]=bg[1];rgba[i*4+2]=bg[2];rgba[i*4+3]=bg[3]
   }
   for(const sh of Array.isArray(arg?.shapes)?arg.shapes:[]){
    const col=parseHexColor(sh.color||'#38bdf8')
    if(sh.type==='rect'){
     const x0=Math.max(0,Math.floor(sh.x||0)),y0=Math.max(0,Math.floor(sh.y||0))
     const x1=Math.min(w,Math.floor((sh.x||0)+(sh.w||10))),y1=Math.min(h,Math.floor((sh.y||0)+(sh.h||10)))
     for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
      const o=(y*w+x)*4;rgba[o]=col[0];rgba[o+1]=col[1];rgba[o+2]=col[2];rgba[o+3]=col[3]
     }
    }else if(sh.type==='circle'){
     const cx=Number(sh.cx??w/2),cy=Number(sh.cy??h/2),r=Number(sh.r??Math.min(w,h)/4),r2=r*r
     for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      if((x-cx)**2+(y-cy)**2<=r2){const o=(y*w+x)*4;rgba[o]=col[0];rgba[o+1]=col[1];rgba[o+2]=col[2];rgba[o+3]=col[3]}
     }
    }
   }
   const png=encodePngRGBA(w,h,rgba)
   return makeMediaPacket({kind:'image',mime:'image/png',buf:png,extra:{width:w,height:h}})
  }
  if(op==='info'){
   const {buf,mime}=bufferFromMediaInput(arg?.media||arg?.image||arg)
   const pi=mime==='image/png'?parsePngInfo(buf):null
   return {kind:'image',mime,bytes:buf.length,...(pi||{})}
  }
  if(op==='filter'){
   const {buf}=bufferFromMediaInput(arg?.media||arg?.image||arg)
   const dec=decodeSimplePngRGBA(buf)
   if(!dec)throw Error('PNG 픽셀 디코딩에 실패했습니다 (8비트 RGB/RGBA PNG 지원).')
   const mode=String(arg?.mode||'grayscale').toLowerCase()
   const factor=Number(arg?.factor??1.2)
   const {width,height,rgba}=dec
   for(let i=0;i<width*height;i++){
    const o=i*4
    if(mode==='grayscale'){
     const g=Math.round(0.299*rgba[o]+0.587*rgba[o+1]+0.114*rgba[o+2])
     rgba[o]=g;rgba[o+1]=g;rgba[o+2]=g
    }else if(mode==='invert'){
     rgba[o]=255-rgba[o];rgba[o+1]=255-rgba[o+1];rgba[o+2]=255-rgba[o+2]
    }else if(mode==='brighten'){
     rgba[o]=Math.min(255,Math.round(rgba[o]*factor))
     rgba[o+1]=Math.min(255,Math.round(rgba[o+1]*factor))
     rgba[o+2]=Math.min(255,Math.round(rgba[o+2]*factor))
    }
   }
   const outPng=encodePngRGBA(width,height,rgba)
   return makeMediaPacket({kind:'image',mime:'image/png',buf:outPng,extra:{width,height,filter:mode}})
  }
  throw Error(`알 수 없는 media.image 연산: ${op}`)
 }

 if(cap==='media.audio'){
  const op=String(arg?.op||'tone').toLowerCase()
  const sr=Math.max(8000,Math.min(48000,Number(arg?.sampleRate||22050)))
  if(op==='tone'||op==='melody'){
   const notes=op==='melody'&&Array.isArray(arg?.notes)&&arg.notes.length
    ?arg.notes
    :[{freq:Number(arg?.freq||440),dur:Number(arg?.dur||0.25)}]
   const wave=String(arg?.wave||'sine').toLowerCase()
   const amp=Math.max(0.01,Math.min(1,Number(arg?.amp??0.5)))
   const totalSamples=notes.reduce((a,n)=>a+Math.max(1,Math.floor(sr*Math.min(5,Number(n.dur||0.2)))),0)
   const samples=new Float32Array(totalSamples)
   let pos=0
   for(const n of notes){
    const count=Math.max(1,Math.floor(sr*Math.min(5,Number(n.dur||0.2))))
    const f=Number(n.freq||0)
    for(let i=0;i<count;i++){
     const ph=(2*Math.PI*f*i)/sr
     let v=0
     if(f>0){
      if(wave==='square')v=Math.sin(ph)>=0?1:-1
      else if(wave==='triangle')v=(2/Math.PI)*Math.asin(Math.sin(ph))
      else v=Math.sin(ph)
     }
     samples[pos++]=v*amp
    }
   }
   const wav=encodeWavPCM16(samples,sr,1)
   const durationSec=Math.round((samples.length/sr)*1000)/1000
   return makeMediaPacket({kind:'audio',mime:'audio/wav',buf:wav,extra:{sampleRate:sr,channels:1,durationSec,wave}})
  }
  if(op==='info'){
   const {buf}=bufferFromMediaInput(arg?.media||arg?.audio||arg)
   const dec=decodeWavPCM16(buf)
   if(!dec)throw Error('WAV 오디오 헤더를 해석할 수 없습니다.')
   return {kind:'audio',mime:'audio/wav',bytes:buf.length,sampleRate:dec.sampleRate,channels:dec.channels,bitsPerSample:dec.bitsPerSample,durationSec:dec.durationSec,rms:dec.rms,peak:dec.peak}
  }
  if(op==='gain'||op==='fade'){
   const {buf}=bufferFromMediaInput(arg?.media||arg?.audio||arg)
   const dec=decodeWavPCM16(buf)
   if(!dec)throw Error('WAV 오디오를 디코딩할 수 없습니다.')
   const samples=new Float32Array(dec.samples)
   if(op==='gain'){
    const g=Number(arg?.gain??1.5)
    for(let i=0;i<samples.length;i++)samples[i]=Math.max(-1,Math.min(1,samples[i]*g))
   }else{
    const fadeLen=Math.min(samples.length,Math.floor(dec.sampleRate*Number(arg?.fadeSec??0.1)))
    for(let i=0;i<fadeLen;i++)samples[samples.length-fadeLen+i]*=(1-i/Math.max(1,fadeLen))
   }
   const outWav=encodeWavPCM16(samples,dec.sampleRate,dec.channels)
   return makeMediaPacket({kind:'audio',mime:'audio/wav',buf:outWav,extra:{sampleRate:dec.sampleRate,channels:dec.channels,durationSec:dec.durationSec,op}})
  }
  throw Error(`알 수 없는 media.audio 연산: ${op}`)
 }

 if(cap==='media.video'){
  const op=String(arg?.op||'animate_svg').toLowerCase()
  if(op==='animate_svg'||op==='storyboard'){
   const frames=Array.isArray(arg?.frames)?arg.frames:[]
   if(!frames.length)throw Error('media.video에는 최소 1개의 frames 이미지가 필요합니다.')
   const fps=Math.max(1,Math.min(60,Number(arg?.fps||4)))
   const w=Number(arg?.width||frames[0]?.width||64)
   const h=Number(arg?.height||frames[0]?.height||64)
   const dur=Math.round((frames.length/fps)*1000)/1000
   // Build a self-contained animated SVG video container embedding each frame with keyframe opacity timing!
   const frameEls=frames.map((f,idx)=>{
    const href=f.dataUrl||''
    const vals=frames.map((_,j)=>j===idx?'1':'0').join(';')
    return `<image href="${href}" x="0" y="0" width="${w}" height="${h}" opacity="0"><animate attributeName="opacity" values="${vals}" dur="${dur}s" calcMode="discrete" repeatCount="indefinite"/></image>`
   }).join('')
   const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${frameEls}</svg>`
   const buf=Buffer.from(svg,'utf8')
   return makeMediaPacket({
    kind:'video',mime:'image/svg+xml',buf,
    extra:{width:w,height:h,fps,frameCount:frames.length,durationSec:dur,hasAudio:!!arg?.audio,audioDataUrl:arg?.audio?.dataUrl||null}
   })
  }
  if(op==='info'){
   const m=arg?.media||arg
   return {kind:'video',mime:m?.mime||'video/unknown',width:m?.width||0,height:m?.height||0,fps:m?.fps||0,frameCount:m?.frameCount||0,durationSec:m?.durationSec||0,hasAudio:!!m?.hasAudio,bytes:m?.bytes||0}
  }
  throw Error(`알 수 없는 media.video 연산: ${op}`)
 }

 throw Error(`알 수 없는 브리지 권한: ${cap}`)
}

/**
 * Wrap any NOL host (e.g. localHost(nolVM)) with audiovisual + internet protocol bridges.
 */
export function createMediaHost(baseHost,options={}){
 return {
  ...baseHost,
  async bridge(cap,arg){
   if(cap==='net.fetch'||cap.startsWith('media.')){
    return await handleMediaBridge(cap,arg,options)
   }
   if(typeof baseHost?.bridge==='function')return await baseHost.bridge(cap,arg)
   throw Error(`지원하지 않는 브리지: ${cap}`)
  }
 }
}

/**
 * Install the Internet Protocol itself as a detachable 4-node geometry cluster!
 * [URL 보안검사] -> [HTTP 요청 조립] -> [HTTPS 전송 브리지] -> [응답·미디어 디코더]
 * Any node can be detached, swapped, or have middleware (auth/cache/transform) attached before/after it.
 */
export async function installProtocolCluster(universe,{actor='user'}={}){
 const n1=await universe.createNode({
  name:'URL 보안검사',kind:'program',tags:['protocol-cluster','internet','1node1role'],
  source:'let u = type(input) == "string" ? input : input.url\nlet m = type(input) == "object" ? (input?.method ?? "GET") : "GET"\nlet h = type(input) == "object" ? (input?.headers ?? {}) : {}\nreturn {url: trim(u), method: upper(m), headers: h}',
  input:'https://example.com',x:-300,y:0,z:0
 },{actor})
 const n2=await universe.createNode({
  name:'HTTP 요청 조립',kind:'part',tags:['protocol-cluster','internet','1node1role'],
  source:'let h = set(input.headers, "Accept", get(input.headers, "Accept", "*/*"))\nreturn {url: input.url, method: input.method, headers: h}',
  x:-100,y:0,z:0
 },{actor})
 const n3=await universe.createNode({
  name:'HTTPS 전송 브리지',kind:'bridge',tags:['protocol-cluster','internet','system-bridge'],
  source:'// 권한: net.fetch\nreturn bridge("net.fetch", input)',
  x:100,y:0,z:0
 },{actor})
 const n4=await universe.createNode({
  name:'응답·미디어 디코더',kind:'part',tags:['protocol-cluster','internet','media'],
  source:'if input?.__media == true { return input }\nif input?.json != null { return input.json }\nreturn input?.text ?? input',
  x:300,y:0,z:0
 },{actor})
 await universe.connectNodes(n1.id,n2.id,'pipe',{refMode:'live',actor})
 await universe.connectNodes(n2.id,n3.id,'pipe',{refMode:'live',actor})
 await universe.connectNodes(n3.id,n4.id,'pipe',{refMode:'live',actor})
 return {entry:n1,nodes:[n1,n2,n3,n4]}
}

/**
 * Install standard detachable Audiovisual I/O atomic stars into the universe.
 */
export async function installAudiovisualStars(universe,{actor='user'}={}){
 const specs=[
  {name:'미디어 읽기',kind:'bridge',tags:['media','io','image','audio','video'],source:'return bridge("media.read", input)'},
  {name:'미디어 저장',kind:'bridge',tags:['media','io','image','audio','video'],source:'return bridge("media.write", input)'},
  {name:'이미지 생성·편집',kind:'bridge',tags:['media','image'],source:'return bridge("media.image", input)'},
  {name:'오디오 합성·편집',kind:'bridge',tags:['media','audio'],source:'return bridge("media.audio", input)'},
  {name:'비디오 조립',kind:'bridge',tags:['media','video'],source:'return bridge("media.video", input)'},
 ]
 const out=[]
 for(let i=0;i<specs.length;i++){
  out.push(await universe.createNode({...specs[i],x:-300+i*150,y:160,z:0},{actor}))
 }
 return out
}
