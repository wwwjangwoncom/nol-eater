import {pyHash as sha} from './automation_js_canonical.mjs';
export const NODE='repo.checkout_integrity.v1';
export const IDS={[NODE]:'Verify pinned Git raw blob and checkout bytes; classify CRLF-only mismatch'};
const req=x=>{if(!x)throw Error('Invalid bounded checkout receipt')};
function exact(x,k){req(x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.split(' ').length&&k.split(' ').every(y=>Object.hasOwn(x,y)))}
function arr(x,n){req(Array.isArray(x)&&x.length<=n);return x}
function num(x,l=0,h=Number.MAX_SAFE_INTEGER){req(Number.isSafeInteger(x)&&x>=l&&x<=h);return x}
function mat(x,p){req(typeof x==='string'&&new RegExp('^(?:'+p+')$').exec(x)?.[0]===x);return x}
const dig=(x,n=64)=>mat(x,'[0-9a-f]{'+n+'}');
function en(x,a){req(typeof x==='string'&&a.includes(x));return x}
function bool(x){req(typeof x==='boolean');return x}
const opt=(x,f)=>x===null?null:f(x);
function path(x){
 mat(x,'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*');req(x.length<=512&&x.split('/').every(s=>!['.','..'].includes(s)&&s.toLowerCase()!=='.git'&&!s.endsWith('.')&&!/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$/i.test(s)));return x;
}
export function run(id,d){
 req(id===NODE);exact(d,'expected_commit actual_commit core_autocrlf core_eol source_verified entries');
 const want=dig(d.expected_commit,40),actual=opt(d.actual_commit,x=>dig(x,40)),autocrlf=en(d.core_autocrlf,['false','true','input','unknown']),eol=en(d.core_eol,['lf','crlf','native','unknown']),source=bool(d.source_verified),rows=[],seen=new Set();
 for(const x of arr(d.entries,128)){
  exact(x,'path expected_sha256 git_blob_sha256 git_mode git_size worktree_kind worktree_sha256 worktree_size lf_normalized_sha256 lf_normalized_size crlf_count bare_cr_count utf8_text receipt_sha256');
  const p=path(x.path);req(!seen.has(p.toLowerCase()));seen.add(p.toLowerCase());
  const expected=dig(x.expected_sha256),gitsha=opt(x.git_blob_sha256,dig),mode=opt(x.git_mode,z=>en(z,['100644','100755','120000','160000','040000'])),gs=opt(x.git_size,num),kind=en(x.worktree_kind,['regular','missing','symlink','other']),ws=opt(x.worktree_sha256,dig),size=opt(x.worktree_size,num),lf=opt(x.lf_normalized_sha256,dig),ls=opt(x.lf_normalized_size,num),crlf=opt(x.crlf_count,num),bare=opt(x.bare_cr_count,num),utf=x.utf8_text;req(utf===null||typeof utf==='boolean');
  req((gitsha===null)===(gs===null));req(mode!==null||gitsha===null);req(kind==='regular'||[ws,size,lf,ls,crlf,bare,utf].every(v=>v===null));req(kind!=='regular'||ws!==null&&size!==null&&utf!==null);req(utf===true||[lf,ls,crlf,bare].every(v=>v===null));
  if(utf===true)req([lf,ls,crlf,bare].every(v=>v!==null)&&ls===size-crlf&&crlf*2+bare<=size);
  const rec={path:p,expected_sha256:expected,git_blob_sha256:gitsha,git_mode:mode,git_size:gs,worktree_kind:kind,worktree_sha256:ws,worktree_size:size,lf_normalized_sha256:lf,lf_normalized_size:ls,crlf_count:crlf,bare_cr_count:bare,utf8_text:utf},valid=dig(x.receipt_sha256)===sha(rec);
  let st='HOLD',reason;
  if(!valid||!source||actual!==want)reason='receipt_source_or_commit_unverified';
  else if(!['100644','100755'].includes(mode))reason='git_path_not_regular_blob';
  else if(gitsha!==expected)reason='git_raw_blob_pin_mismatch';
  else if(kind!=='regular')reason='worktree_missing_symlink_or_nonregular';
  else if(ws===expected&&size===gs){st='RAW_MATCH';reason='supplied_raw_git_and_worktree_hashes_equal_pin'}
  else if(utf===true&&lf===expected&&ls===gs&&crlf>0&&bare===0&&size===gs+crlf){st='LINE_ENDING_ONLY';reason='supplied_crlf_to_lf_normalized_hash_equals_pin'}
  else reason='worktree_raw_mismatch_not_proven_crlf_only';
  rows.push({path:p,expected_sha256:expected,git_blob_sha256:gitsha,worktree_sha256:ws,status:st,reason,receipt_matched:valid});
 }
 req(rows.length>0);rows.sort((a,b)=>a.path<b.path?-1:a.path>b.path?1:0);const raw=rows.every(r=>r.status==='RAW_MATCH'),ready=raw&&autocrlf==='false'&&['lf','native'].includes(eol);
 const out={node:NODE,expected_commit:want,actual_commit:actual,core_autocrlf:autocrlf,core_eol:eol,source_verified:source,entries:rows,raw_integrity_ok:raw,checkout_ready:ready,remedy:{operation:'fresh_isolated_clone_review_only',git_clone_config:['-c','core.autocrlf=false','clone','--config','core.autocrlf=false','--no-hardlinks','--no-checkout'],checkout_exact_commit:want,check_attributes:true,reverify_raw_pins:true,modify_existing_protected_files:false},evidence_scope:'caller supplied raw byte observations; no automatic checkout or file repair',advisory_only:true,external_actions:0,extra_llm_calls:0};out.result_sha256=sha(out);return out;
}
export function describe(id){req(id===NODE);return {id:NODE,description:IDS[NODE],advisory_only:true}}