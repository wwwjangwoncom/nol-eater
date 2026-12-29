#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <fcntl.h>
#include <io.h>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <regex>
#include <set>
#include <map>
#include <nlohmann/json.hpp>
#pragma comment(lib,"bcrypt.lib")
using J=nlohmann::json;
using S=std::string;
void check(bool b,S e="INVALID"){if(!b)throw e;}
S sha(const S& s){
 unsigned char buf[32];
 check(BCryptHash(BCRYPT_SHA256_ALG_HANDLE,nullptr,0,(PUCHAR)s.data(),ULONG(s.size()),buf,32)==0);
 S out;for(auto c:buf){const char* h="0123456789abcdef";out+=h[c>>4];out+=h[c&15];}return out;
}
static constexpr int64_t MAX_SAFE_INT=9007199254740991LL;
S canon_v1(const J& x){
 if(x.is_null())return "null";
 if(x.is_boolean())return x.get<bool>()?"true":"false";
 if(x.is_number_unsigned()){
  uint64_t u=x.get<uint64_t>();
  check(u<=uint64_t(MAX_SAFE_INT));
  return std::to_string(u);
 }
 if(x.is_number_integer()){
  int64_t i=x.get<int64_t>();
  check(i>=-MAX_SAFE_INT&&i<=MAX_SAFE_INT);
  return std::to_string(i);
 }
 if(x.is_number_float()){
  double d=x.get<double>();
  check(std::isfinite(d)&&std::trunc(d)==d&&d>=-double(MAX_SAFE_INT)&&d<=double(MAX_SAFE_INT));
  return std::to_string(int64_t(d));
 }
 if(x.is_string())return x.dump();
 if(x.is_array()){
  S out="[";
  for(size_t i=0;i<x.size();++i){if(i)out+=",";out+=canon_v1(x[i]);}
  return out+"]";
 }
 if(x.is_object()){
  S out="{";bool first=true;
  for(auto& [k,v]:x.items()){
   if(!first)out+=",";first=false;
   out+=J(k).dump()+":"+canon_v1(v);
  }
  return out+"}";
 }
 throw S("INVALID");
}
S eval_frame_v1(const S& val,const J& inputs){
 check(inputs.is_array());
 S buf="NOL-EVAL-SHA-FRAME-V1:";
 buf+=std::to_string(val.size())+":"+val;
 buf+=std::to_string(inputs.size())+":";
 for(auto& v:inputs){
  check(v.is_string());
  S s=v.get<S>();
  buf+=std::to_string(s.size())+":"+s;
 }
 return sha(buf);
}
J core(const J& q){
 S op=q.at("op");
 if(op=="init"){J rows=J::array();for(auto& [k,v]:q.at("files").items())rows.push_back({{"id","f"+sha(k).substr(0,16)},{"path",k},{"op","sha"},{"value",v},{"deps",J::array()}});return rows;}
 if(op=="canonical.v1"){check(q.contains("value"));S c=canon_v1(q.at("value"));return {{"canonical",c},{"sha256",sha(c)}};}
 if(op=="lock"){
  if(q.contains("canonical_version")){check(q.at("canonical_version")=="v1");return sha(canon_v1(q.at("manifest")));}
  return sha(q.at("manifest").dump());
 }
 if(op=="run"){auto& n=q.at("node");check(n.at("op")=="sha");return {{"id",n.at("id")},{"result",sha(n.at("value"))}};}
 if(op=="bench"){auto& a=q.at("after");check(q.at("before")==a,"DIVERGED");return {{"same",true},{"count",a.size()},{"digest",sha(a.dump())}};}

 if(op=="mcp"){S h=sha(q.at("text"));check(!q.contains("expected")||q.at("expected")==h,"HASH_MISMATCH");return {{"sha256",h}};}

 if(op=="plan"){
  std::map<S,std::set<S>> deps;J layers=J::array();
  for(auto& n:q.at("nodes")){
   S k=n.at("id");check(!deps.count(k),"DUPLICATE");deps[k]=n.at("deps").get<std::set<S>>();
  }
  size_t n_nodes=deps.size();
  std::vector<S> ids;ids.reserve(n_nodes);
  std::map<S,size_t> id_to_idx;
  for(auto& [k,ds]:deps){id_to_idx[k]=ids.size();ids.push_back(k);}
  std::vector<std::vector<size_t>> adj(n_nodes);
  std::vector<size_t> indeg(n_nodes,0);
  size_t i=0;
  for(auto& [k,ds]:deps){
   indeg[i]=ds.size();
   for(auto& d:ds){
    auto it=id_to_idx.find(d);
    check(it!=id_to_idx.end(),"ORPHAN");
    adj[it->second].push_back(i);
   }
   ++i;
  }
  std::vector<size_t> ready;
  for(size_t u=0;u<n_nodes;++u)if(indeg[u]==0)ready.push_back(u);
  size_t visited=0;
  while(!ready.empty()){
   J layer=J::array();
   for(size_t u:ready)layer.push_back(ids[u]);
   layers.push_back(std::move(layer));
   visited+=ready.size();
   std::set<size_t> next_ready;
   for(size_t u:ready)for(size_t v:adj[u])if(--indeg[v]==0)next_ready.insert(v);
   ready.assign(next_ready.begin(),next_ready.end());
  }
  check(visited==n_nodes,"CYCLE");
  return layers;
 }
 if(op=="eval"){
  if(q.contains("hash_version")){
   check(q.at("hash_version").is_string()&&q.at("hash_version")=="framed-v1");
   check(q.contains("value")&&q.at("value").is_string()&&q.contains("inputs")&&q.at("inputs").is_array());
   for(auto& v:q.at("inputs"))check(v.is_string());
   S kind=q.at("kind"),val=q.at("value");
   check(kind!="fail","FAULT");check(kind=="sha"||kind=="join"||kind=="check");
   if(kind=="check")check(q.at("inputs")==J::array({val}),"FAULT");
   if(kind=="sha")return eval_frame_v1(val,q.at("inputs"));
   S s=val;for(auto& v:q.at("inputs"))s+=v.get<S>();
   return s;
  }
  S kind=q.at("kind"),s=q.at("value");
  check(kind!="fail","FAULT");check(kind=="sha"||kind=="join"||kind=="check");
  if(kind=="check")check(q.at("inputs")==J::array({s}),"FAULT");
  for(auto& v:q.at("inputs"))s+=v.get<S>();
  return kind=="sha"?sha(s):s;
 }

 if(op=="trace_localize"){for(auto& r:q.at("steps"))if(r.at("ok")!=true||r.at("expected")!=r.at("actual"))return r.at("id");return nullptr;}
 if(op=="cache_keys"){
  if(q.contains("canonical_version")){
   check(q.at("canonical_version")=="v1");
   J keys=J::array();for(auto& r:q.at("rows"))keys.push_back(sha("v2.1:"+canon_v1(r)));return keys;
  }
  J keys=J::array();for(auto&r:q.at("rows"))keys.push_back(sha("v2.1:"+r.dump()));return keys;
 }
 if(op=="prompt.codex_4lang_pack.v1"){
  auto join=[](const J& a,S sep){S s;for(auto&v:a){if(!s.empty())s+=sep;s+=v.get<S>();}return s;};
  S text="BASE "+q.at("base").get<S>()+"\nBRANCH "+q.at("branch").get<S>()+"\nPROTECT "+join(q.at("protected"),",")+"\n"+join(q.at("contracts"),"\n")+"\nPython JS Rust C++ 4/4 SHA-256 or HOLD\nPrivate Drive + verify download + Notion "+q.at("db").get<S>();
  return {{"text",text},{"sha256",sha(text)}};
 }
 if(op=="demo.visual_gate.v1"){
  for(S d:{"desktop","mobile"})for(S k:{"label_overlaps","clipping_count","console_errors","external_requests","missing_cta"})check(q.at("viewports").at(d).at(k)==0,"VISUAL_FAILURE");
  return "PASS";
 }
 if(op=="community.engage_checklist.v1"){
  check(q.at("liked")==true&&q.at("replied")==true&&(q.at("followed")==true||q.at("followed")=="not_available"),"INCOMPLETE_ENGAGEMENT");return "PASS";
 }
 if(op=="deploy.pages_safe.v1"){
  for(S p:q.at("changed_files")){
   bool ok=false;for(S d:q.at("allowed_paths"))if(!d.empty()&&d.back()=='/'&&p.find(d)==0)ok=true;
   check(ok&&std::regex_match(p,std::regex("[A-Za-z0-9_./-]+"))&&!std::regex_search("/"+p+"/",std::regex(R"(/(\.|\.\.|\.git|)/)")),"PROTECTED_PATH_TOUCHED");
  }
  check(!q.at("changed_files").empty()&&q.at("visual_pass")==true,"VISUAL_FAILURE");
  S marker=q.at("expected_marker");
  check(q.at("live_url").get<S>().find("https://")==0&&q.at("status")==200&&!marker.empty()&&q.at("body").get<S>().find(marker)!=S::npos,"ROLLBACK_REQUIRED");
  return "PASS";
 }

 if(op=="verify_pack"){
  S h=sha(q.at("manifest").dump());check(q.at("sha256")==h,"HASH_MISMATCH");
  auto decode=[](S s){
   std::vector<UCHAR> out;check(s.size()%2==0&&s.find_first_not_of("0123456789abcdef")==S::npos,"BAD_SIGNATURE");
   for(size_t i=0;i<s.size();i+=2)out.push_back(UCHAR(std::stoi(s.substr(i,2),nullptr,16)));return out;};
  auto pub=decode(q.at("public")),sig=decode(q.at("signature")),hash=decode(h);
  check(pub.size()==65&&pub[0]==4&&sig.size()==64,"BAD_SIGNATURE");
  BCRYPT_ECCKEY_BLOB header={BCRYPT_ECDSA_PUBLIC_P256_MAGIC,32};
  std::vector<UCHAR> blob(sizeof(header));memcpy(blob.data(),&header,sizeof(header));blob.insert(blob.end(),pub.begin()+1,pub.end());
  BCRYPT_KEY_HANDLE key=nullptr;
  check(BCryptImportKeyPair(BCRYPT_ECDSA_P256_ALG_HANDLE,nullptr,BCRYPT_ECCPUBLIC_BLOB,&key,blob.data(),ULONG(blob.size()),0)==0,"BAD_SIGNATURE");
  auto verified=BCryptVerifySignature(key,nullptr,hash.data(),32,sig.data(),64,0);
  BCryptDestroyKey(key);check(verified==0,"BAD_SIGNATURE");return h;
 }
 if(op=="registry"){
  J m=q.at("entries");S name=q.at("name");if(q.at("connect")==true)m[name]=q.at("digest");else m.erase(name);return m;
 }

 if(op=="guard"){
  static const std::regex token("[A-Za-z0-9_-][A-Za-z0-9_.-]*"),dev(R"((con|prn|aux|nul|com\d|lpt\d)(\..*)?)",std::regex::icase);
  for(S p:q.at("paths")){
   size_t i=0;
   while(true){
    size_t j=p.find('/',i);auto t=p.substr(i,j-i);
    check(std::regex_match(t,token)&&t.back()!='.'&&!std::regex_match(t,dev),"PATH");
    if(j==S::npos)break;i=j+1;
   }
  }
  auto k=q.at("kind");check(k=="sha"||k=="join"||k=="check","DENIED");
  return "PASS";
 }

 throw S("INVALID");
}
// JSON grammar validated by nlohmann; scan literal object keys before canonical hashing.
bool exact_integer_token(S tok){
 size_t ep=tok.find_first_of("eE");S mant=tok.substr(0,ep), exp=ep==S::npos?"0":tok.substr(ep+1);if(mant[0]=='-')mant.erase(0,1);
 size_t dot=mant.find('.');S frac=dot==S::npos?"":mant.substr(dot+1), d=mant.substr(0,dot)+frac;
 size_t a=d.find_first_not_of('0');if(a==S::npos)return true;d.erase(0,a);
 long long e;try{e=std::stoll(exp);}catch(...){return false;}if(e< -1000000000LL||e>1000000000LL)return false;long long shift=e-(long long)frac.size();
 if(shift<0){size_t n=(size_t)(-shift);if(n>d.size()||d.find_first_not_of('0',d.size()-n)!=S::npos)return false;d.resize(d.size()-n);}
 else{if(shift>16||d.size()+(size_t)shift>16)return false;d.append((size_t)shift,'0');}
 return d.size()<16||(d.size()==16&&d<="9007199254740991");
}
void check_exact_numbers(const S& raw){
 for(size_t i=0;i<raw.size();){char c=raw[i];if(c=='"'){++i;while(i<raw.size()){char ch=raw[i++];if(ch=='\\'){++i;continue;}if(ch=='"')break;}}
 else if(c=='-'||(c>='0'&&c<='9')){size_t a=i++;while(i<raw.size()&&S("0123456789.eE+-").find(raw[i])!=S::npos)++i;check(exact_integer_token(raw.substr(a,i-a)));}else ++i;}
}
J parse_unique(const S& raw){
  std::vector<std::set<S>> stack;
  auto cb=[&](int, J::parse_event_t event, J& parsed){
    if(event==J::parse_event_t::object_start)stack.emplace_back();
    else if(event==J::parse_event_t::object_end)stack.pop_back();
    else if(event==J::parse_event_t::key){if(stack.empty()||!stack.back().insert(parsed.get<S>()).second)throw std::runtime_error("INVALID");}
    return true;
  };
  J q=J::parse(raw,cb);if(q.is_object()&&(q.value("op",S())=="canonical.v1"||q.contains("canonical_version")))check_exact_numbers(raw);return q;
}

int main(){
 _setmode(_fileno(stdin),_O_BINARY);_setmode(_fileno(stdout),_O_BINARY);
 S line;while(std::getline(std::cin,line)){
 J r;try{r={{"ok",true},{"value",core(parse_unique(line))}};}
 catch(const S& e){r={{"ok",false},{"error",e}};}catch(...){r={{"ok",false},{"error","INVALID"}};}
 std::cout<<r.dump()<<std::endl;
 }
}
