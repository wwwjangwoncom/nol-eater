// Whole-Internet Autonomous Tool Discovery & Instant Node-Cluster Harvesting
// - Treats the ENTIRE open internet as NOL-EATER's library (ZERO API keys!):
//   1. Direct arbitrary HTTPS URLs (any website/raw file on the internet)
//   2. GitHub Public Repositories (all languages: JS, Python, Rust, C, C++, NOL)
//   3. crates.io (Rust ecosystem)
//   4. PyPI (Python ecosystem)
//   5. npm + jsDelivr/unpkg (raw unminified source preferred so stars are immediately executable!)
// - Every downloaded file passes SSRF-safe HTTPS validation, 512KB byte cap, SHA-256 & license audit,
//   and is decomposed into 1-node-1-role detachable stars inside `UniverseStore`.
import {assertSafeFetchUrl,harvestOpenSourceIntoUniverse} from './opensource_harvester.mjs'

const NPM_SEARCH_API='https://registry.npmjs.org/-/v1/search'
const GITHUB_REPO_SEARCH_API='https://api.github.com/search/repositories'
const CRATES_SEARCH_API='https://crates.io/api/v1/crates'
const PYPI_JSON_API='https://pypi.org/pypi'

function githubRawCandidates(repoUrl){
 const m=/https?:\/\/github\.com\/([^/]+)\/([^/#?]+)/i.exec(String(repoUrl||''))
 if(!m)return []
 const owner=m[1],repo=m[2].replace(/\.git$/i,'')
 const base=`https://raw.githubusercontent.com/${owner}/${repo}/HEAD`
 return [
  `${base}/index.js`,
  `${base}/src/index.js`,
  `${base}/src/lib.rs`,
  `${base}/src/main.rs`,
  `${base}/${repo.replace(/-/g,'_')}.py`,
  `${base}/src/${repo.replace(/-/g,'_')}/__init__.py`,
 ]
}

async function fetchJsonSafe(urlStr,{timeoutMs=8000,allowLocalhost=false,headers={}}={}){
 const u=new URL(urlStr)
 assertSafeFetchUrl(u,{allowLocalhost})
 const res=await fetch(u.toString(),{
  method:'GET',
  headers:{'User-Agent':'NOL-EATER-WholeInternet/0.3',accept:'application/json',...headers},
  signal:AbortSignal.timeout(timeoutMs),
 })
 if(!res.ok)return null
 return await res.json()
}

/**
 * Search across the ENTIRE open internet (npm, GitHub, crates.io, PyPI, or direct URL)
 * for open-source tools matching `query`.
 */
export async function searchInternetTools(query,{limit=5,timeoutMs=10000,sources=null,searchApiUrl=null,allowLocalhost=false}={}){
 const q=String(query||'').trim()
 if(!q)throw Error('인터넷에서 찾을 도구 검색어를 입력하세요.')

 // Direct URL anywhere on the internet!
 if(/^https?:\/\//i.test(q)){
  const u=new URL(q)
  assertSafeFetchUrl(u,{allowLocalhost})
  return [{
   name:u.pathname.split('/').filter(Boolean).pop()||'web-tool',
   version:'live',
   source:'web-url',
   description:`Direct internet URL (${u.hostname})`,
   score:1,
   candidateUrls:[q],
  }]
 }

 // Custom test mirror override (offline unit tests)
 if(searchApiUrl){
  const u=new URL(searchApiUrl)
  u.searchParams.set('text',q)
  u.searchParams.set('size',String(Math.max(1,Math.min(10,limit))))
  const j=await fetchJsonSafe(u.toString(),{timeoutMs,allowLocalhost})
  const objs=Array.isArray(j?.objects)?j.objects:[]
  return objs.map(o=>{
   const pkg=o?.package||o||{}
   return {
    name:String(pkg.name||'').trim(),
    version:String(pkg.version||'latest').trim(),
    source:'custom',
    description:String(pkg.description||'').slice(0,180),
    score:Number(o?.score?.final??0),
    candidateUrls:pkg.downloadUrl?[pkg.downloadUrl]:[],
   }
  }).filter(x=>x.name)
 }

 const activeSources=new Set(Array.isArray(sources)&&sources.length?sources:['npm','github','crates','pypi'])
 const jobs=[]

 // 1. npm (prefer raw unminified index.js FIRST so functions decompose into executable stars!)
 if(activeSources.has('npm')){
  jobs.push((async()=>{
   try{
    const u=new URL(NPM_SEARCH_API)
    u.searchParams.set('text',q);u.searchParams.set('size',String(Math.min(5,limit)))
    const j=await fetchJsonSafe(u.toString(),{timeoutMs})
    return (j?.objects||[]).map(o=>{
     const pkg=o?.package||{}
     const name=String(pkg.name||'').trim(),ver=String(pkg.version||'latest').trim()
     return {
      name,version:ver,source:'npm',
      description:String(pkg.description||'').slice(0,180),
      score:Number(o?.score?.final??0.5),
      candidateUrls:[
       `https://cdn.jsdelivr.net/npm/${name}@${ver}/index.js`,
       `https://cdn.jsdelivr.net/npm/${name}@${ver}/lib/index.js`,
       `https://cdn.jsdelivr.net/npm/${name}@${ver}/+esm`,
      ],
     }
    }).filter(x=>x.name)
   }catch{return []}
  })())
 }

 // 2. GitHub (entire open-source web across JS, Python, Rust, C, C++!)
 if(activeSources.has('github')){
  jobs.push((async()=>{
   try{
    const u=new URL(GITHUB_REPO_SEARCH_API)
    u.searchParams.set('q',q);u.searchParams.set('sort','stars');u.searchParams.set('per_page',String(Math.min(4,limit)))
    const j=await fetchJsonSafe(u.toString(),{timeoutMs,headers:{accept:'application/vnd.github+json'}})
    return (j?.items||[]).map(r=>({
     name:r.full_name||r.name,
     version:r.default_branch||'main',
     source:'github',
     language:r.language||'',
     description:String(r.description||'').slice(0,180),
     score:Math.min(0.95,0.4+Math.log10(Math.max(10,r.stargazers_count||10))/10),
     candidateUrls:githubRawCandidates(r.html_url),
    }))
   }catch{return []}
  })())
 }

 // 3. crates.io (Rust ecosystem!)
 if(activeSources.has('crates')){
  jobs.push((async()=>{
   try{
    const u=new URL(CRATES_SEARCH_API)
    u.searchParams.set('q',q);u.searchParams.set('per_page',String(Math.min(3,limit)))
    const j=await fetchJsonSafe(u.toString(),{timeoutMs})
    return (j?.crates||[]).map(c=>({
     name:c.id||c.name,
     version:c.max_version||'latest',
     source:'crates.io',
     language:'Rust',
     description:String(c.description||'').slice(0,180),
     score:0.6,
     candidateUrls:githubRawCandidates(c.repository),
    })).filter(x=>x.candidateUrls.length>0)
   }catch{return []}
  })())
 }

 // 4. PyPI (Python ecosystem!)
 if(activeSources.has('pypi')){
  jobs.push((async()=>{
   try{
    const slug=q.toLowerCase().replace(/[^a-z0-9_-]/g,'')
    if(!slug)return []
    const j=await fetchJsonSafe(`${PYPI_JSON_API}/${encodeURIComponent(slug)}/json`,{timeoutMs})
    if(!j?.info)return []
    const urls=Object.values(j.info.project_urls||{}).concat([j.info.home_page||''])
    const ghUrl=urls.find(u=>/github\.com\/[^/]+\/[^/]+/i.test(String(u||'')))
    const cands=githubRawCandidates(ghUrl)
    if(!cands.length)return []
    return [{
     name:j.info.name,
     version:j.info.version||'latest',
     source:'pypi',
     language:'Python',
     description:String(j.info.summary||'').slice(0,180),
     score:0.65,
     candidateUrls:cands,
    }]
   }catch{return []}
  })())
 }

 const settled=await Promise.all(jobs)
 const merged=settled.flat()
 // Rank: executable-friendly sources & higher scores first
 merged.sort((a,b)=>(b.score||0)-(a.score||0))
 return merged.slice(0,Math.max(limit*2,8))
}

/**
 * Autonomously discover the best open-source tool anywhere on the open internet for `query`,
 * download it safely, and harvest it directly into detachable stars in `universe`!
 * Prefers candidates that yield >= 1 immediately executable star.
 */
export async function discoverAndHarvestTool(universe,{query,actor='ai',limit=5,sources=null,searchApiUrl=null,allowLocalhost=false}={}){
 const candidates=await searchInternetTools(query,{limit,sources,searchApiUrl,allowLocalhost})
 if(!candidates.length){
  throw Object.assign(Error(`인터넷 전체에서 "${query}" 관련 오픈소스 도구를 찾지 못했습니다.`),{status:404})
 }

 const errors=[]
 let fallbackHit=null
 for(const cand of candidates){
  for(const url of cand.candidateUrls){
   try{
    const harvested=await harvestOpenSourceIntoUniverse(universe,{url,allowLocalhost,actor})
    if(harvested&&harvested.parts&&harvested.parts.length>0){
     const result={
      ok:true,
      query,
      sourceRegistry:cand.source||'web',
      package:{name:cand.name,version:cand.version,description:cand.description,url,language:cand.language||''},
      cluster:harvested.cluster,
      parts:harvested.parts,
      executableCount:harvested.executableCount,
      license:harvested.license||'unknown',
      sha256:harvested.sha256||'',
     }
     if(harvested.executableCount>0)return result
     if(!fallbackHit)fallbackHit=result
    }
   }catch(e){
    errors.push(`${cand.name}(${url}): ${e.message}`)
   }
  }
 }
 if(fallbackHit)return fallbackHit
 throw Object.assign(Error(`인터넷 후보 ${candidates.length}개를 시도했지만 별로 분해하지 못했습니다: ${errors.slice(0,2).join(' | ')}`),{status:502})
}
