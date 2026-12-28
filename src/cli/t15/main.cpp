#define NOMINMAX
#include <windows.h>
#include <wincrypt.h>
#include <io.h>
#include <fcntl.h>
#include <iostream>
#include <regex>
#include <set>
#include <nlohmann/json.hpp>
#include "policy.hpp"
#pragma comment(lib, "crypt32.lib")
using J=nlohmann::json;
using S=std::string;
const J policy=J::parse(policy_text);
const S bad="INVALID_INPUT";

J fail(const S& reason) {
    return {{"error",reason},{"ok",false},{"status","HOLD"}};
}
bool yes(const J& x,const S& k) {return x.contains(k)&&x.at(k)==true;}
bool blank(const S& s) {return s.find_first_not_of(" \t\r\n\f\v")==S::npos;}
std::wstring wide(const S& s) {
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.data(),int(s.size()),nullptr,0);
    std::wstring w(n,0);
    if(n)MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.data(),int(s.size()),w.data(),n);
    return w;
}
S utf8(const wchar_t* w) {
    int n=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,nullptr,0,nullptr,nullptr);
    if(!n)throw std::runtime_error("encoding");
    S s(n,0);
    WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,s.data(),n,nullptr,nullptr);
    s.pop_back();
    return s;
}
S base64(const S& s) {
    DWORD n=0,flags=CRYPT_STRING_BASE64|CRYPT_STRING_NOCRLF;
    auto data=reinterpret_cast<const BYTE*>(s.data());
    if(!CryptBinaryToStringA(data,DWORD(s.size()),flags,nullptr,&n))throw std::runtime_error("base64");
    S out(n,0);
    if(!CryptBinaryToStringA(data,DWORD(s.size()),flags,out.data(),&n))throw std::runtime_error("base64");
    out.resize(n);
    return out;
}
J parity(const J& x) {
    auto missing=fail("MISSING_LANGUAGE_PARITY");
    if(!x.contains("languages"))return missing;
    auto& langs=x.at("languages");
    std::set<S> hashes;
    for(S k:{"python","js","rust","cpp"}) {
        if(!langs.contains(k))return missing;
        auto& r=langs.at(k);
        if(!r.contains("exit_code")||!r.at("exit_code").is_number_integer()||r.at("exit_code")!=0 ||
           !r.contains("output_sha256")||!r.at("output_sha256").is_string()||r.at("output_sha256")=="")return missing;
        hashes.insert(r.at("output_sha256").get<S>());
    }
    if(hashes.size()!=1||!std::regex_match(*hashes.begin(),std::regex("[a-f0-9]{64}")))return fail("HASH_MISMATCH");
    return {{"ok",true},{"status","PASS"},{"verified",4},{"output_sha256",*hashes.begin()}};
}
J offer(const J& x) {
    for(S k:{"repeated_action","manual_rule","new_gate","already_nol","small_talk","has_nol_offer_button"})
        if(x.contains(k)&&!x.at(k).is_boolean())return fail(bad);
    if((yes(x,"repeated_action")||yes(x,"manual_rule")||yes(x,"new_gate")) &&
       !yes(x,"already_nol")&&!yes(x,"small_talk")&&!yes(x,"has_nol_offer_button"))return fail("MISSING_NOL_OFFER");
    return {{"ok",true},{"status","PASS"}};
}
int raw_urls(const S& s) {
    const std::regex link(R"(\[([^\]\n]+)\]\(https?://[^()\s]+\))",std::regex::icase);
    const std::regex url("https?://",std::regex::icase);
    S clean=std::regex_replace(s,link,"$1");
    return int(std::distance(std::sregex_iterator(clean.begin(),clean.end(),url),std::sregex_iterator()));
}
int weight(const S& body) {
    S text=std::regex_replace(body,std::regex(R"(https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[A-Za-z0-9_./~%?&=+#-]*)?)"),S(23,'x'));
    if(std::regex_search(text,std::regex(R"(https?://|www\.)")))return -1;
    auto w=wide(text);
    int count=0;
    for(size_t i=0;i<w.size();i++) {
        int n=w[i];
        if(n>=0xd800&&n<=0xdbff)n=0x10000+((n-0xd800)<<10)+(w.at(++i)-0xdc00);
        if(n==0x200d||n==0xfe0e||n==0xfe0f||n==0x20e3||(n>=0x1f3fb&&n<=0x1f3ff)||(n>=0x1f1e6&&n<=0x1f1ff))return -1;
        count+=n<=4351||(8192<=n&&n<=8205)||(8208<=n&&n<=8223)||(8242<=n&&n<=8247)?1:2;
    }
    return count;
}
J media(const J& x,bool pack) {
    S c=x.at("channel"),body=x.value("body",""),fmt=x.at("format");
    auto& limits=policy.at("channels").at(c);
    S target=c=="peerlist"&&fmt=="mp4"?"png":fmt;
    auto& formats=limits.at(4);
    if(std::find(formats.begin(),formats.end(),target)==formats.end())return fail("UNSUPPORTED_FORMAT");
    int raw=raw_urls(body);
    if(c=="hashnode"&&raw)return fail("RAW_URL");
    bool warn=c=="youtube"&&!yes(x,"phone_verified");
    J out={{"ok",true},{"status","PASS"},{"channel",c},{"format",target},{"raw_url_count",raw},
           {"action",target==fmt?"KEEP":"PNG_CARD"},{"thumbnail",warn?"AUTO":"DEFAULT"},
           {"warnings",warn?J::array({"PHONE_UNVERIFIED_LINKS_NOT_CLICKABLE"}):J::array()}};
    if(!pack)return out;
    S alt=x.value("alt","");
    if(blank(body)||blank(alt))return fail("MISSING_TEXT");
    for(S k:{"width","height","bytes"}) {
        auto& v=x.at(k);
        if(!v.is_number_integer()||v<=0||v>9007199254740991LL)return fail(bad);
    }
    int count=c=="x"?weight(body):int(wide(body).size());
    if(count<0)return fail("WEIGHT_REVIEW");
    if(limits[3]!=0&&count>limits[3])return fail("TEXT_LIMIT");
    if(target==fmt&&x.at("bytes")>limits[2])return fail("SIZE_LIMIT");
    if(target==fmt&&(x.at("width")>limits[0]||x.at("height")>limits[1]))out["action"]="RESIZE";
    out.update(J{{"body",body},{"alt",alt},{"count",count},{"limit",limits[3]},
                 {"max_width",limits[0]},{"max_height",limits[1]},{"max_bytes",limits[2]},
                 {"status",out["action"]=="KEEP"?"READY":"CONVERT"}});
    return out;
}
J publish(const J& x) {
    S c=x.at("channel");
    if(c=="x"||!x.contains("metered")||x.at("metered")!=false)return fail("METERED_OR_UNKNOWN");
    if(c!="github_discussions"&&c!="github_profile_readme"&&c!="hashnode")return fail("NO_API");
    for(S k:{"api_available","authenticated","token_available","write_scope"})
        if(!yes(x,k))return fail("UNVERIFIED_ACCESS");
    if(c=="hashnode"&&!yes(x,"pro"))return fail("PRO_REQUIRED");
    S body=x.at("body"),title=x.at("title"),url;
    if(blank(body)||blank(title))return fail("MISSING_TEXT");
    J payload;
    if(c=="github_profile_readme") {
        S owner=x.at("owner"),sha=x.at("sha");
        if(!std::regex_match(owner,std::regex("[a-zA-Z0-9-]{1,39}"))||
           !std::regex_match(sha,std::regex("[a-f0-9]{40}")))return fail(bad);
        url="https://api.github.com/repos/"+owner+"/"+owner+"/contents/README.md";
        payload={{"message",title},{"content",base64(body)},{"sha",sha}};
    } else {
        J input;
        if(c=="hashnode") {
            if(raw_urls(body))return fail("RAW_URL");
            url="https://gql.hashnode.com";
            input={{"publicationId",x.at("publication_id")},{"title",title},{"contentMarkdown",body}};
        } else {
            url="https://api.github.com/graphql";
            input={{"repositoryId",x.at("repository_id")},{"categoryId",x.at("category_id")},{"body",body},{"title",title}};
        }
        for(auto& v:input)if(!v.is_string()||blank(v.get<S>()))return fail(bad);
        payload={{"query",policy.at(c=="hashnode"?"hashnode":"github")},{"variables",{{"input",input}}}};
    }
    return {{"ok",true},{"status","READY"},{"method",c=="github_profile_readme"?"PUT":"POST"},
            {"url",url},{"payload",payload},{"published",false}};
}
J run(int argc,wchar_t** argv) {
    if(argc!=5||utf8(argv[1])!="run"||utf8(argv[3])!="--input")return fail(bad);
    S id=utf8(argv[2]),data=utf8(argv[4]);
    if(data=="-") {
        data.resize(2000001);
        std::cin.read(data.data(),data.size());
        data.resize(std::cin.gcount());
    }
    if(data.size()>2000000)return fail(bad);
    auto x=J::parse(data);
    if(!x.is_object())return fail(bad);
    auto& ids=policy.at("nodes");
    if(id==ids[0])return parity(x);
    if(id==ids[1])return offer(x);
    if(id==ids[2]||id==ids[3])return media(x,id==ids[3]);
    if(id==ids[4])return publish(x);
    return fail(bad);
}
int wmain(int argc,wchar_t** argv) {
    _setmode(_fileno(stdin),_O_BINARY);
    _setmode(_fileno(stdout),_O_BINARY);
    J out;
    try {out=run(argc,argv);} catch(...) {out=fail(bad);}
    std::cout<<out.dump()<<"\n";
    return out.at("ok")==true?0:2;
}
