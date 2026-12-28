#pragma once
// Ticket #11: deterministic supplied receipts and channel drafts only. No transport.
#include <json/json.h>
#include <openssl/sha.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <regex>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace nol_launch {
using J=Json::Value; using S=std::string; using I=long long;
inline void req(bool v){if(!v)throw std::runtime_error("Invalid launch planner input");}
inline J obj(){return J(Json::objectValue);} inline J arr(){return J(Json::arrayValue);}
inline J n(I x){return J(Json::Int64(x));}
inline void exact(const J&v,std::initializer_list<const char*> keys){req(v.isObject()&&v.size()==keys.size());for(auto k:keys)req(v.isMember(k));}
inline J make(std::initializer_list<std::pair<const S,J>> kv){J x=obj();for(auto const& p:kv)x[p.first]=p.second;return x;}
inline bool flag(const J&v){req(v.isBool());return v.asBool();}
inline S str(const J&v){req(v.isString());return v.asString();}
inline I num(const J&v,I lo=0,I hi=9007199254740991LL){req(v.isNumeric());double d=v.asDouble();req(std::isfinite(d)&&d>=double(lo)&&d<=double(hi)&&std::floor(d)==d);return static_cast<I>(d);}
inline const J& array(const J&v,size_t lim){req(v.isArray()&&v.size()<=lim);return v;}
inline S match(const J&v,const char*r){S x=str(v);req(std::regex_match(x,std::regex(r)));return x;}
inline bool digits(const S&s){return !s.empty()&&std::all_of(s.begin(),s.end(),[](unsigned char c){return c>='0'&&c<='9';});}
inline S digest(const J&v,size_t size=64){S x=str(v);req(x.size()==size&&std::all_of(x.begin(),x.end(),[](unsigned char c){return (c>='0'&&c<='9')||(c>='a'&&c<='f');}));return x;}
inline S lower(S s){for(char&c:s)if(c>='A'&&c<='Z')c+=32;return s;}
inline bool space(unsigned c){return (c>=9&&c<=13)||(c>=28&&c<=32)||c==0x85||c==0xa0||c==0x1680||(c>=0x2000&&c<=0x200a)||c==0x2028||c==0x2029||c==0x202f||c==0x205f||c==0x3000;}
inline unsigned next(const S&s,size_t& i){
    req(i<s.size());unsigned c=(unsigned char)s[i++];if(c<128)return c;
    unsigned len,min;if(c>=0xc2&&c<=0xdf){len=1;min=0x80;c&=31;}else if(c>=0xe0&&c<=0xef){len=2;min=0x800;c&=15;}else if(c>=0xf0&&c<=0xf4){len=3;min=0x10000;c&=7;}else{req(false);return 0;}
    while(len--){req(i<s.size());unsigned t=(unsigned char)s[i++];req((t&0xc0)==0x80);c=(c<<6)|(t&63);}
    req(c>=min&&c<=0x10ffff&&!(c>=0xd800&&c<=0xdfff));return c;
}
inline size_t length(const S&s){size_t c=0;for(size_t i=0;i<s.size();++c)next(s,i);return c;}
inline S txt(const J&v,size_t lim=125000){S s=str(v);size_t count=0;for(size_t i=0;i<s.size();++count){unsigned c=next(s,i);req((c>=32||c==9||c==10)&&c!=127);req(count<lim);}return s;}
inline bool nonblank(const S&s){for(size_t i=0;i<s.size();)if(!space(next(s,i)))return true;return false;}
inline S quote(const S&s){S o="\"";static const char*h="0123456789abcdef";for(unsigned char c:s){switch(c){case '"':o+="\\\"";break;case '\\':o+="\\\\";break;case '\n':o+="\\n";break;case '\r':o+="\\r";break;case '\t':o+="\\t";break;case '\b':o+="\\b";break;case '\f':o+="\\f";break;default:if(c<32){o+="\\u00";o+=h[c>>4];o+=h[c&15];}else o+=char(c);}}return o+"\"";}
inline S canon(const J&x){if(x.isNull())return "null";if(x.isBool())return x.asBool()?"true":"false";if(x.isString())return quote(x.asString());if(x.type()==Json::intValue||x.type()==Json::uintValue){req(x.isInt64());return std::to_string(x.asInt64());} S o;bool first=true;if(x.isArray()){o="[";for(auto const&v:x){if(!first)o+=",";first=false;o+=canon(v);}return o+"]";}req(x.isObject());o="{";for(auto const&k:x.getMemberNames()){if(!first)o+=",";first=false;o+=quote(k)+":"+canon(x[k]);}return o+"}";}
inline S text_sha(const S&s){unsigned char d[SHA256_DIGEST_LENGTH];SHA256(reinterpret_cast<const unsigned char*>(s.data()),s.size(),d);static const char*h="0123456789abcdef";S out;for(auto c:d){out+=h[c>>4];out+=h[c&15];}return out;}
inline S sha(const J&v){return text_sha(canon(v));}
inline J result(J x){x["publication_authorized"]=false;x["execution_mode"]="plan_only";x["runtime_llm_calls"]=0;x["external_calls"]=0;x["result_sha256"]=sha(x);return x;}
inline bool alpha(unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z');} inline bool digit(unsigned char c){return c>='0'&&c<='9';}
inline bool small_alnum(unsigned char c){return (c>='a'&&c<='z')||digit(c);}
inline S url(const J&v){S s=str(v);req(s.rfind("https://",0)==0);size_t slash=s.find('/',8);req(slash!=S::npos&&slash>8);bool sep=false,previous=false;for(size_t i=8;i<slash;++i){unsigned char c=s[i];if(small_alnum(c)){previous=true;}else{req((c=='.'||c=='-')&&previous);sep=true;previous=false;}}req(previous&&sep);for(size_t i=slash+1;i<s.size();++i){unsigned char c=s[i];req(alpha(c)||digit(c)||S("_./~%-").find(char(c))!=S::npos);}return s;}
inline S trim_tail(S s,const S&chars){auto last=s.find_last_not_of(chars);return last==S::npos?"":s.substr(0,last+1);}
inline S norm_url(const J&v){return trim_tail(url(v),"/");}
inline I day(const J&v){S s=match(v,"[0-9]{4}-[0-9]{2}-[0-9]{2}");I y=std::stoi(s.substr(0,4)),m=std::stoi(s.substr(5,2)),d=std::stoi(s.substr(8,2));req(y>=1900&&m>=1&&m<=12);static const std::array<int,12> monthdays={31,28,31,30,31,30,31,31,30,31,30,31};req(d>=1&&d<=monthdays.at(size_t(m-1))+(m==2&&y%4==0&&(y%100!=0||y%400==0)));y-=m<=2;I era=y/400,yoe=y-era*400,doy=(153*(m+(m>2?-3:9))+2)/5+d-1;return era*146097+yoe*365+yoe/4-yoe/100+doy;}
inline J asset(const J&v){exact(v,{"name","sha256","size_bytes"});return make({{"name",match(v["name"],"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")},{"sha256",digest(v["sha256"])},{"size_bytes",n(num(v["size_bytes"],1,2147483647))}});}
inline S tag(const J&v){S s=str(v);req(s.size()>=6&&s[0]=='v');size_t i=1;for(int part=0;part<3;++part){size_t start=i;while(i<s.size()&&digit(s[i]))i++;req(i>start);if(part<2){req(i<s.size()&&s[i]=='.');i++;}}if(i<s.size()){req(s[i]=='-'&&i+1<s.size());for(++i;i<s.size();++i)req(alpha(s[i])||digit(s[i])||s[i]=='.'||s[i]=='-');}return s;}
inline J nullable_digest(const J&v,size_t len=64){return v.isNull()?J():J(digest(v,len));}
inline J nullable_num(const J&v,I lo,I hi){return v.isNull()?J():n(num(v,lo,hi));}
struct Target{S key,url,hash;J size;};
inline J release(const J&d){
    exact(d,{"repo","tag","commit","title","body","discussion","assets","source_sha256","source_approved","observed"});
    S repo=match(d["repo"],"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}");auto slash=repo.find('/');req(repo.substr(slash+1)!="."&&repo.substr(slash+1)!="..");S t=tag(d["tag"]),commit=digest(d["commit"],40),title=txt(d["title"],256),body=txt(d["body"]),discussion=txt(d["discussion"],65000);
    req(nonblank(title)&&nonblank(body));J assets=arr();std::set<S>names;
    for(auto const&v:array(d["assets"],20)){J a=asset(v);req(names.insert(lower(a["name"].asString())).second);assets.append(a);}
    bool approval=flag(d["source_approved"]);J spec=make({{"repo",repo},{"tag",t},{"commit",commit},{"title",title},{"body",body},{"discussion",discussion},{"assets",assets}});approval=digest(d["source_sha256"])==sha(spec)&&approval;
    S origin="https://github.com/"+repo;std::vector<Target> targets={{"release",origin+"/releases/tag/"+t,sha(make({{"title",title},{"body",body}})),J()}};
    for(auto const&a:assets){S name=a["name"].asString();targets.push_back({"asset:"+name,origin+"/releases/download/"+t+"/"+name,a["sha256"].asString(),a["size_bytes"]});}if(!discussion.empty())targets.push_back({"discussion",origin+"/discussions/",text_sha(discussion),J()});
    std::map<S,std::pair<J,bool>> observed;
    for(auto const&x:array(d["observed"],100)){
        exact(x,{"target","url","http_status","anonymous","observed_sha256","observed_size_bytes","observed_commit","attempts","rate_limited","retry_after_seconds","receipt_sha256"});
        S k=txt(x["target"],140);req(!observed.count(k)&&std::any_of(targets.begin(),targets.end(),[&](auto const&v){return v.key==k;}));
        J r=make({{"target",k},{"url",url(x["url"])},{"http_status",n(num(x["http_status"],100,599))},{"anonymous",flag(x["anonymous"])},{"observed_sha256",nullable_digest(x["observed_sha256"])},{"observed_size_bytes",nullable_num(x["observed_size_bytes"],0,2147483647)},{"observed_commit",nullable_digest(x["observed_commit"],40)},{"attempts",n(num(x["attempts"],1,100))},{"rate_limited",flag(x["rate_limited"])},{"retry_after_seconds",nullable_num(x["retry_after_seconds"],1,3600)}});
        observed.emplace(k,std::make_pair(r,digest(x["receipt_sha256"])==sha(r)));
    }
    J items=arr();bool all=true;
    for(auto const&v:targets){S st="HOLD",reason="source_not_approved_or_hash_mismatch";
        if(approval){if(!observed.count(v.key))reason="no_anonymous_readback_receipt";else{
            auto const&pair=observed.at(v.key);auto const&o=pair.first;S u=o["url"].asString();bool url_ok=u==v.url;if(v.key=="discussion"){S tail=u.rfind(v.url,0)==0?u.substr(v.url.size()):"";url_ok=digits(tail)&&tail[0]!='0';}I code=o["http_status"].asInt64();
            if(!pair.second||!url_ok)reason="receipt_or_target_mismatch";
            else if(!o["anonymous"].asBool())reason="anonymous_readback_required";
            else if(code==200&&o["observed_sha256"]==v.hash&&o["observed_size_bytes"]==v.size&&(v.key!="release"||o["observed_commit"]==commit)){st="SUPPLIED_READBACK_MATCH";reason="caller_receipt_only_not_fetched";}
            else if(code==403){if(o["attempts"].asInt64()==1&&o["rate_limited"].asBool()&&!o["retry_after_seconds"].isNull()){st="MANUAL_RETRY_REVIEW";reason="single_rate_limit_retry_may_be_reviewed_after_wait";}else reason="403_manual_review_no_automatic_retry";}
            else if(code==404)reason="not_found_check_visibility_and_permissions_manually";
            else reason="readback_mismatch_or_http_error";
        }}all=all&&st=="SUPPLIED_READBACK_MATCH";items.append(make({{"target",v.key},{"expected_url",v.url},{"expected_sha256",v.hash},{"expected_size_bytes",v.size},{"status",st},{"reason",reason},{"remaining_manual_retry_budget",st=="MANUAL_RETRY_REVIEW"?1:0}}));
    }
    return result(make({{"node","release.github_publish.v1"},{"source_approved",approval},{"repo",repo},{"tag",t},{"commit",commit},{"items",items},{"all_supplied_readbacks_match",all},{"verification_scope","caller supplied receipt; no independent network verification"}}));
}
inline bool valid_links(const S&s,const std::set<S>&links){
    for(size_t i=0;i<s.size();){unsigned c=next(s,i);if(c==0x85||c==0xfeff)return false;}
    S folded=lower(s);for(auto p:{"javascript:","data:","file:","www."})if(folded.find(p)!=S::npos)return false;
    size_t scan=0;while(scan<s.size()){
        auto a=s.find("http://",scan),b=s.find("https://",scan);size_t start=std::min(a,b);if(start==S::npos)break;
        size_t begin=start+(start==a?7:8),i=begin,end=begin;
        while(i<s.size()){size_t old=i;unsigned c=next(s,i);if(space(c)||c=='<'||c=='>'||c=='"'||c=='\''){end=old;break;}end=i;}
        if(end>begin&&!links.count(trim_tail(s.substr(start,end-start),"/.,);]")))return false;
        scan=end>begin?end:begin;
    }return true;
}
inline bool img_type(const S&s){S x=lower(s);for(auto ext:{".png",".jpg",".jpeg",".webp"})if(x.size()>=S(ext).size()&&x.compare(x.size()-S(ext).size(),S(ext).size(),ext)==0)return true;return false;}
inline bool draft_residue(const std::string& value){
 std::string named=std::regex_replace(value,std::regex("&(?:nbsp|ensp|emsp);",std::regex::icase)," "),decoded;
 std::regex er("&#([xX][0-9a-fA-F]{1,6}|[0-9]{1,7});");size_t pos=0;
 for(auto i=std::sregex_iterator(named.begin(),named.end(),er);i!=std::sregex_iterator();++i){decoded+=named.substr(pos,i->position()-pos);auto x=(*i)[1].str();unsigned long n=std::stoul(x[0]=='x'||x[0]=='X'?x.substr(1):x,nullptr,x[0]=='x'||x[0]=='X'?16:10);
  if((n>=32&&n<=126)||n==9||n==10||n==13||n==160||n==8194||n==8195||n==12288)decoded+=utf8(std::u16string(1,char16_t(n)));else decoded+=i->str();pos=i->position()+i->length();}
 decoded+=named.substr(pos);std::u16string out;
 for(auto ch:from_utf8(normalize(decoded,true,false,false))){unsigned n=ch;
  if(n==0xad||n==0x34f||n==0x61c||n==0xfeff||(n>=0x200b&&n<=0x200f)||(n>=0x202a&&n<=0x202e)||(n>=0x2060&&n<=0x206f)||(n>=0xfe00&&n<=0xfe0f)||ch=='*'||ch=='`')continue;
  if((n>=9&&n<=13)||(n>=0x1c&&n<=0x20)||n==0x85||n==0xa0||n==0x1680||(n>=0x2000&&n<=0x200a)||n==0x2028||n==0x2029||n==0x202f||n==0x205f||n==0x3000)out+=u' ';
  else if(ch>='A'&&ch<='Z')out+=char16_t(ch+32);
  else if((n>=0xc0&&n<=0x52f)||(n>=0x1e00&&n<=0x1eff))out+=u'a';else out+=ch;
 }
 auto masked=std::regex_replace(utf8(out),std::regex(R"(https?://[^\s<>"'()\[\]]+)")," ");
 std::replace(masked.begin(),masked.end(),'_',' ');
 return std::regex_search(masked,std::regex(R"((?:^|[^a-z0-9])(?:pending +owner +review|owner +review +required|private +human +writing +brief|do +not +post|todo|tbd)(?:$|[^a-z0-9])|\[ *placeholder *\])"));
}

inline J pack(const J&d){
    exact(d,{"as_of","drafts","previous_content_sha256"});I asof=day(d["as_of"]);
    static const std::vector<S> channels={"github_release","github_discussions","youtube","x","peerlist","dev","hashnode"};
    struct Limits{size_t title,body,links,images;};static const std::map<S,Limits> limits={{"github_release",{256,125000,20,0}},{"github_discussions",{256,65000,20,10}},{"youtube",{100,5000,5,1}},{"x",{0,140,1,4}},{"peerlist",{100,2000,3,4}},{"dev",{128,50000,10,4}},{"hashnode",{120,50000,10,4}}};
    static const std::map<S,std::set<S>> rule_hosts={{"github_release",{"docs.github.com","github.com"}},{"github_discussions",{"docs.github.com","github.com"}},{"youtube",{"support.google.com","www.youtube.com"}},{"x",{"help.x.com"}},{"peerlist",{"help.peerlist.io","peerlist.io"}},{"dev",{"dev.to"}},{"hashnode",{"hashnode.com"}}};
    std::set<S> seen;for(auto const&x:array(d["previous_content_sha256"],1000))seen.insert(digest(x));std::map<S,J> by;
    for(auto const&x:array(d["drafts"],7)){
        exact(x,{"channel","title","body","links","images","author","source_sha256","source_approved","rules"});S c=str(x["channel"]);req(limits.count(c)&&!by.count(c));S title=txt(x["title"]),body=txt(x["body"]),author=match(x["author"],"human|ai_assisted|ai_generated");J links=arr(),images=arr();std::set<S> linkset,imghashes;bool image_ok=true;
        for(auto const&v:array(x["links"],40)){S u=norm_url(v);links.append(u);linkset.insert(u);}for(auto const&v:array(x["images"],20)){J a=asset(v);if(!imghashes.insert(a["sha256"].asString()).second||a["size_bytes"].asInt64()>3000000||!img_type(a["name"].asString()))image_ok=false;images.append(a);}
        J source=make({{"channel",c},{"title",title},{"body",body},{"links",links},{"images",images},{"author",author}});bool approval=flag(x["source_approved"]);S source_hash=sha(source);approval=digest(x["source_sha256"])==source_hash&&approval;
        const J&r=x["rules"];exact(r,{"checked_on","rules_sha256","source_url","promotion_allowed","author_allowed","source_verified"});I checked=day(r["checked_on"]);digest(r["rules_sha256"]);S rule_url=url(r["source_url"]),host=rule_url.substr(8,rule_url.find('/',8)-8);bool perm=flag(r["promotion_allowed"]),auth=flag(r["author_allowed"]),verified=flag(r["source_verified"])&&rule_hosts.at(c).count(host);bool fresh=asof>=checked&&asof-checked<=7;
        S content=sha(make({{"title",title},{"body",body},{"links",links},{"images",images}}));auto l=limits.at(c);size_t tl=length(title),bl=length(body);J reasons=arr();
        if(!approval)reasons.append("source_not_approved_or_hash_mismatch");
        if(!fresh||!perm||!auth||!verified)reasons.append("rules_unknown_stale_or_not_permitted");
        if(draft_residue(title)||draft_residue(body))reasons.append("forbidden_draft_residue");
        if(c=="dev"&&author!="human")reasons.append("dev_promotion_human_written_only");
        if(!nonblank(body)||tl>l.title||bl>l.body)reasons.append("text_limit_or_empty");
        if(c=="x"&&bl*2>280)reasons.append("conservative_x_weight_limit");
        if(links.size()>l.links||linkset.size()!=links.size()||!valid_links(title+" "+body,linkset))reasons.append("link_limit_or_duplicate");
        if(images.size()>l.images||!image_ok)reasons.append("image_limit_type_or_duplicate");
        if(seen.count(content))reasons.append("duplicate_content");
        if(reasons.empty())seen.insert(content);
        by[c]=make({{"channel",c},{"status",reasons.empty()?"REVIEW_ONLY":"HOLD"},{"reasons",reasons},{"content_sha256",content},{"source_sha256",source_hash},{"title_length",n(tl)},{"body_length",n(bl)},{"link_count",n(links.size())},{"image_count",n(images.size())},{"draft",reasons.empty()?source:J()}});
    }
    J out=arr();for(auto const&c:channels){if(by.count(c))out.append(by.at(c));else{J rs=arr();rs.append("missing_draft");out.append(make({{"channel",c},{"status","HOLD"},{"reasons",rs}}));}}
    return result(make({{"node","promo.publish_pack.v1"},{"as_of",d["as_of"]},{"channels",out},{"policy_scope","caller supplied rules attestation; conservative planner limits, not official platform maxima"}}));
}
inline J run(const S&id,const J&d){if(id=="release.github_publish.v1")return release(d);if(id=="promo.publish_pack.v1")return pack(d);req(false);return J();}
} // namespace nol_launch
