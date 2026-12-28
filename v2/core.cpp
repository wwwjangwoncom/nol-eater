#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <fcntl.h>
#include <io.h>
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
J core(const J& q){
 S op=q.at("op");
 if(op=="init"){J rows=J::array();for(auto& [k,v]:q.at("files").items())rows.push_back({{"id","f"+sha(k).substr(0,16)},{"path",k},{"op","sha"},{"value",v},{"deps",J::array()}});return rows;}
 if(op=="lock")return sha(q.at("manifest").dump());
 if(op=="run"){auto& n=q.at("node");check(n.at("op")=="sha");return {{"id",n.at("id")},{"result",sha(n.at("value"))}};}
 if(op=="bench"){auto& a=q.at("after");check(q.at("before")==a,"DIVERGED");return {{"same",true},{"count",a.size()},{"digest",sha(a.dump())}};}

 if(op=="mcp"){S h=sha(q.at("text"));check(!q.contains("expected")||q.at("expected")==h,"HASH_MISMATCH");return {{"sha256",h}};}

 if(op=="plan"){
  std::map<S,std::set<S>> deps;J layers=J::array();
  for(auto& n:q.at("nodes")){
   S k=n.at("id");check(!deps.count(k),"DUPLICATE");deps[k]=n.at("deps").get<std::set<S>>();
  }
  for(auto& [k,ds]:deps)for(auto& d:ds)check(deps.count(d),"ORPHAN");
  while(!deps.empty()){
   std::set<S> ready;for(auto& [k,ds]:deps)if(ds.empty())ready.insert(k);
   check(!ready.empty(),"CYCLE");layers.push_back(ready);
   for(auto& k:ready)deps.erase(k);
   for(auto& [k,ds]:deps)for(auto it=ds.begin();it!=ds.end();)if(ready.count(*it))it=ds.erase(it);else ++it;
  }
  return layers;
 }
 if(op=="eval"){
  S kind=q.at("kind"),s=q.at("value");
  check(kind!="fail","FAULT");check(kind=="sha"||kind=="join"||kind=="check");
  if(kind=="check")check(q.at("inputs")==J::array({s}),"FAULT");
  for(auto& v:q.at("inputs"))s+=v.get<S>();
  return kind=="sha"?sha(s):s;
 }

 if(op=="trace_localize"){for(auto& r:q.at("steps"))if(r.at("ok")!=true||r.at("expected")!=r.at("actual"))return r.at("id");return nullptr;}
 if(op=="cache_keys"){J keys=J::array();for(auto&r:q.at("rows"))keys.push_back(sha("v2.1:"+r.dump()));return keys;}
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
int main(){
 _setmode(_fileno(stdin),_O_BINARY);_setmode(_fileno(stdout),_O_BINARY);
 S line;while(std::getline(std::cin,line)){
 J r;try{r={{"ok",true},{"value",core(J::parse(line))}};}
 catch(const S& e){r={{"ok",false},{"error",e}};}catch(...){r={{"ok",false},{"error","INVALID"}};}
 std::cout<<r.dump()<<std::endl;
 }
}
