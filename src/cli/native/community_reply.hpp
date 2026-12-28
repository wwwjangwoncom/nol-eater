// Pure independent community reply gates. Include after shared canonical helpers.
namespace community_reply {
const LS platforms={"itch","dev","hashnode","github","peerlist","x","youtube","reddit","discord"};
S clean(const J&v,size_t n,bool empty=false){ck(v.isString());S x=v.asString();from_utf8(x);ck(chars(x)<=n&&(empty||!normalize(x,false,false,true).empty())&&x.find(char(0))==S::npos);S r;for(size_t i=0;i<x.size();i++){if(x[i]=='\r'){r+='\n';if(i+1<x.size()&&x[i+1]=='\n')i++;}else r+=x[i];}return r;}
S digest(const J&v){ck(v.isString()&&matches(v.asString(),"[a-f0-9]{64}"));return v.asString();}
J nullable(const J&v){ck(v.isNull()||v.isBool());return v;}
J sealed(J x){x["advisory_only"]=true;x["publication_authorized"]=false;x["external_actions"]=0;x["extra_llm_calls"]=0;return seal(x);}
std::pair<J,J> sender(const J&v){
 S x=trim(clean(v,512));ck(x.find('\n')==S::npos);std::smatch m;
 if(x.find_first_of("<>")!=S::npos){if(!std::regex_match(x,m,std::regex("[^<>]*<([^<>]+)>")))return {J(),J()};x=m[1].str();}
 if(!std::regex_match(x,m,std::regex("[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@([A-Za-z0-9.-]+)")))return {J(),J()};
 S d=lower(m[1].str());J p;
 if(d=="itch.io"||d=="updates.itch.io")p="itch";else if(d=="dev.to")p="dev";else if(d=="hashnode.com"||d=="mail.hashnode.com")p="hashnode";else if(d=="github.com")p="github";else if(d=="peerlist.io")p="peerlist";else if(d=="x.com"||d=="twitter.com")p="x";else if(d=="youtube.com")p="youtube";else if(d=="reddit.com"||d=="redditmail.com")p="reddit";else if(d=="discord.com"||d=="discordapp.com")p="discord";
 return {J(d),p};
}
struct U{S h,p,f;std::map<S,S> q;bool ok=false;};
U spliturl(const S&v){
 if(v.size()>2048||v.find_first_of("%\\")!=S::npos)return {};
 std::smatch m;if(!std::regex_match(v,m,std::regex(R"(https://([A-Za-z0-9.-]+)(/[A-Za-z0-9_./~-]*)?(?:\?([A-Za-z0-9_.=&-]+))?(?:#([A-Za-z0-9_.:-]+))?)")))return {};
 S h=lower(m[1]),p=m[2].matched?m[2].str():"/",raw=m[3],f=m[4];if(p.find("//")!=S::npos)return {};
 std::istringstream pi(p);S segment;while(std::getline(pi,segment,'/'))if(segment=="."||segment=="..")return {};
 while(p.size()>1&&p.back()=='/')p.pop_back();
 std::map<S,S>q;if(!raw.empty()){std::istringstream qs(raw);S item;while(std::getline(qs,item,'&')){auto i=item.find('=');if(i==S::npos||i==0||!q.emplace(item.substr(0,i),item.substr(i+1)).second)return {};}if(raw.back()=='&')return {};}
 return {h,p,f,q,true};
}
J direct(const J&platform,const S&url){
 if(!platform.isString())return J();U u=spliturl(url);if(!u.ok)return J();S h=u.h,p=u.p,f=u.f,plat=platform.asString(),rid,can;J tid;std::smatch m,a;
 auto match=[&](const S&rx){return std::regex_match(p,m,std::regex(rx));};
 if(plat=="itch"&&h=="itch.io"&&f.empty()&&match("/post/([0-9]{1,20})")){rid=m[1];can="https://itch.io"+p;}
 else if(plat=="dev"&&h=="dev.to"&&f.empty()&&match("/([A-Za-z0-9_-]{1,64})/comment/([A-Za-z0-9]{1,32})")){rid=m[2];can="https://dev.to"+p;}
 else if(plat=="github"&&h=="github.com"&&match("/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})/(issues|pull|discussions)/([0-9]{1,20})")&&std::regex_match(f,a,std::regex("(?:issuecomment-|discussion_r|discussioncomment-)([0-9]{1,20})"))){rid=a[1];S t=lower(m[1])+ "/"+lower(m[2])+"/"+m[3].str()+"/"+m[4].str();tid=t;can="https://github.com/"+t+"#"+f;}
 else if(plat=="hashnode"&&matches(h,"[A-Za-z0-9-]+\\.hashnode\\.dev")&&match("/[A-Za-z0-9_-]{1,200}")&&std::regex_match(f,a,std::regex("comment-([A-Za-z0-9_-]{1,100})"))){rid=a[1];tid=h+p;can="https://"+h+p+"#"+f;}
 else if(plat=="peerlist"&&h=="peerlist.io"&&match("/[A-Za-z0-9_-]{1,80}/project/[A-Za-z0-9_-]{1,200}")&&std::regex_match(f,a,std::regex("comment-([A-Za-z0-9_-]{1,100})"))){rid=a[1];tid=p;can="https://peerlist.io"+p+"#"+f;}
 else if(plat=="x"&&(h=="x.com"||h=="twitter.com")&&f.empty()&&match("/([A-Za-z0-9_]{1,64})/status/([0-9]{1,20})")){rid=m[2];can="https://x.com"+p;}
 else if(plat=="youtube"&&(h=="youtube.com"||h=="www.youtube.com")&&p=="/watch"&&f.empty()&&matches(u.q["v"],"[A-Za-z0-9_-]{11}")&&matches(u.q["lc"],"[A-Za-z0-9_.-]{1,160}")){rid=u.q["lc"];tid=u.q["v"];can="https://www.youtube.com/watch?v="+u.q["v"]+"&lc="+rid;}
 else if(plat=="reddit"&&contains({"reddit.com","www.reddit.com","old.reddit.com"},h)&&f.empty()&&match("/r/([A-Za-z0-9_]{1,50})/comments/([A-Za-z0-9]{1,20})/([A-Za-z0-9_-]{1,200})/([A-Za-z0-9]{1,20})")){rid=m[4];tid=m[2].str();can="https://www.reddit.com"+p+"/";}
 else if(plat=="discord"&&contains({"discord.com","discordapp.com"},h)&&f.empty()&&match("/channels/([0-9]{1,20})/([0-9]{1,20})/([0-9]{1,20})")){rid=m[3];tid=m[1].str()+"/"+m[2].str();can="https://discord.com"+p;}
 return can.empty()?J():make({{"reply_url",can},{"thread_id",tid},{"reply_id",rid}});
}
void replace_all(S&v,const S&from,const S&to){size_t pos=0;while((pos=v.find(from,pos))!=S::npos){v.replace(pos,from.size(),to);pos+=to.size();}}
S hash(const J&v){return sha(canon(v));}
J extract(const J&v){
 fields(v,{"mailbox","sender","subject","text","html","sender_authenticated","prior_dedup_sha256"});ck(v["mailbox"]=="gmail"||v["mailbox"]=="naver");
 auto [domain,platform]=sender(v["sender"]);S title=trim(clean(v["subject"],512));ck(title.find('\n')==S::npos);
 S a=clean(v["text"],65536,true),b=clean(v["html"],131072,true),all=a+"\n"+b;J auth=nullable(v["sender_authenticated"]);std::set<S> prior,threads,explicit_links;std::map<S,J> found;bool tracking=false;
 for(auto&x:array(v["prior_dedup_sha256"],1000))ck(prior.insert(digest(x)).second);
 std::regex url(R"(https://[^\s<>"'()]+)"),tr("https://(?:url[0-9]+\\.dev\\.to|cio\\.dev\\.to)/"),th("https://itch\\.io/t/([0-9]{1,20})/[A-Za-z0-9_-]{1,200}/?");
 for(std::sregex_iterator i(all.begin(),all.end(),url),end;i!=end;++i){S u=i->str();replace_all(u,"&amp;","&");replace_all(u,"&#38;","&");while(!u.empty()&&S(".,;!?").find(u.back())!=S::npos)u.pop_back();
 if(platform=="dev"&&std::regex_search(u,tr,std::regex_constants::match_continuous))tracking=true;
 if(platform=="itch"){std::smatch t;if(std::regex_match(u,t,th))threads.insert(t[1]);}
 J row=direct(platform,u);if(!row.isNull()){found[row["reply_url"].asString()]=row;ck(found.size()<=100);}}
 if(platform=="itch"){std::regex anchor(R"(<a\b[^>]{0,2048}href\s*=\s*["'](https://itch\.io/post/[0-9]{1,20})["'][^>]{0,2048}>([\s\S]{0,1024}?)</a>)",std::regex::icase);for(std::sregex_iterator i(b.begin(),b.end(),anchor),end;i!=end;++i){S label=trim(std::regex_replace((*i)[2].str(),std::regex("<[^>]*>"),""));if(std::regex_search(label,std::regex("^Reply by\\s+\\S",std::regex::icase)))explicit_links.insert((*i)[1]);}}
 bool grouped=platform=="itch"&&found.size()>1&&found.size()==explicit_links.size()&&threads.size()==1;for(auto&x:found)grouped=grouped&&explicit_links.count(x.first);
 J candidates=arr(),candidate,urls=arr();bool all_dup=true;
 if(found.size()==1||grouped)for(auto&item:found){J x=item.second;if(platform=="itch"&&threads.size()==1)x["thread_id"]=*threads.begin();S dg=hash(make({{"platform",platform},{"reply_url",x["reply_url"]}}));bool dup=prior.count(dg);all_dup&=dup;x["dedup_sha256"]=dg;x["duplicate"]=dup;candidates.append(x);urls.append(x["reply_url"]);}
 if(candidates.size()==1){candidate=candidates[0];candidate.removeMember("dedup_sha256");candidate.removeMember("duplicate");}
 J texts=arr();texts.append(a);texts.append(b);S key=!candidate.isNull()?hash(make({{"platform",platform},{"reply_url",candidate["reply_url"]}})):grouped?hash(make({{"platform",platform},{"reply_urls",urls}})):hash(make({{"platform",platform},{"sender_domain",domain},{"title",title},{"content_sha256",hash(texts)}}));
 J reasons=arr();if(platform.isNull())reasons.append("unknown_sender_domain");if(auth!=true)reasons.append("sender_authentication_unconfirmed");if(found.size()>1&&!grouped)reasons.append("ambiguous_direct_reply_links");else if(candidates.empty())reasons.append(tracking?"opaque_tracking_link":"no_direct_reply_url");if(threads.size()>1&&platform=="itch")reasons.append("ambiguous_thread_links");if(prior.count(key)||(!candidates.empty()&&all_dup))reasons.append("duplicate_notification");
 return sealed(make({{"mailbox",v["mailbox"]},{"sender_domain",domain},{"platform",platform},{"title",title},{"candidate",candidate},{"candidates",candidates},{"candidate_count",num(found.size())},{"dedup_sha256",key},{"status",reasons.empty()?"LINK_CANDIDATE":"HOLD"},{"reasons",reasons},{"reply_identity_verified",false}}));
}
J fetch(const J&v){
 fields(v,{"platform","reply_url","source_url","source_kind","http_status","public_observation","reply"});ck(v["platform"].isString());S p=v["platform"].asString();ck(contains(platforms,p));
 J req=direct(v["platform"],clean(v["reply_url"],2048));S src=clean(v["source_url"],2048);ck(v["source_kind"].isString());S kind=v["source_kind"].asString();ck(kind=="public_api"||kind=="public_html");
 J status=v["http_status"];if(!status.isNull()){I st=integer(status);ck(st>=100&&st<=599);status=num(st);}J pub=nullable(v["public_observation"]),reasons=arr();
 if(p!="github"&&p!="dev")reasons.append("unverified_public_read_path");if(req.isNull())reasons.append("invalid_direct_reply_url");if(pub!=true)reasons.append("public_observation_unconfirmed");if(status!=num(200))reasons.append("http_read_unconfirmed");
 bool verified=false;if(!req.isNull()){
 if(kind=="public_html"){J x=direct(v["platform"],src);verified=!x.isNull()&&x["reply_url"]==req["reply_url"];}
 else if(p=="github"){S t=req["thread_id"].asString();std::smatch m;if(std::regex_match(src,m,std::regex("https://api\\.github\\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/comments/([0-9]{1,20})"))){verified=t.rfind(lower(m[1])+"/"+lower(m[2])+"/",0)==0&&req["reply_id"]==m[3].str()&&t.find("/discussions/")==S::npos;}if(std::regex_match(src,m,std::regex("https://api\\.github\\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([0-9]{1,20})/comments"))){verified|=t==lower(m[1])+"/"+lower(m[2])+"/issues/"+m[3].str();}}
 else if(p=="dev")verified=src=="https://dev.to/api/comments/"+req["reply_id"].asString();
 }
 if(!verified)reasons.append("source_reply_link_mismatch");
 J out;const J&r=v["reply"];
 if(r.isNull())reasons.append("reply_content_unavailable");else{
 fields(r,{"reply_id","author","content","created_at","parent_title","parent_url"});S rid=clean(r["reply_id"],160),author=clean(r["author"],128),content=clean(r["content"],32768),pt=clean(r["parent_title"],512),pu=clean(r["parent_url"],2048);
 if(req.isNull()||req["reply_id"]!=rid)reasons.append("reply_id_mismatch");U u=spliturl(pu);
 bool po=u.ok&&u.q.empty()&&u.f.empty()&&((p=="github"&&!req.isNull()&&u.h=="github.com"&&lower(u.p)=="/"+req["thread_id"].asString())||(p=="dev"&&u.h=="dev.to"&&matches(u.p,"/[A-Za-z0-9_-]{1,64}/[A-Za-z0-9_-]{1,200}")));
 if(!po)reasons.append("parent_context_unconfirmed");
 J at=r["created_at"];if(at.isNull())reasons.append("exact_timestamp_unavailable");else{ck(at.isString());S t=at.asString();ck(t>="1900-01-01"&&matches(t,"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]{1,3})?Z"));stamp(at);}
 bool good=status.isNull()||status==num(200);for(auto&x:reasons)if(x!="exact_timestamp_unavailable"&&x!="http_read_unconfirmed")good=false;if(good)out=make({{"reply_id",rid},{"author",author},{"content",content},{"created_at",at},{"parent_title",pt},{"parent_url",pu}});
 }
 return sealed(make({{"platform",p},{"status",reasons.empty()?"OBSERVATION_READY":"HOLD"},{"reasons",reasons},{"reply",out},{"reply_url",req.isNull()?J():req["reply_url"]},{"source_scope","caller_supplied_public_observation_only"},{"network_fetch_performed",false}}));
}
}
