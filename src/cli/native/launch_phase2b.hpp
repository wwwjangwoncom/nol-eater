// Pure independent C++ launch gates. Include after canonical helpers, before dispatcher.
namespace launch_phase2b {
const LS channels={"github","youtube","x","peerlist","dev","hashnode","show_hn","reddit_openai","reddit_claudecode","reddit_localllama"};
S channel(const J&v){ck(v.isString()&&contains(channels,v.asString()));return v.asString();}
S bounded(const J&v,size_t n){ck(v.isString());S x=v.asString();from_utf8(x);ck(!x.empty()&&chars(x)<=n&&x.find(char(0))==S::npos);return x;}
S digest(const J&v){ck(v.isString()&&matches(v.asString(),"[a-f0-9]{64}"));return v.asString();}
J nullable(const J&v){ck(v.isNull()||v.isBool());return v;}
J optional_count(const J&v){return v.isNull()?J():num(integer(v));}
J sealed(J v){v["advisory_only"]=true;v["publication_authorized"]=false;v["external_actions"]=0;v["extra_llm_calls"]=0;return seal(v);}
S newline(S s){S r;for(size_t i=0;i<s.size();i++){if(s[i]=='\r'){r+='\n';if(i+1<s.size()&&s[i+1]=='\n')i++;}else r+=s[i];}return r;}
J preflight(const J&v){
 fields(v,{"channel","draft","logged_in","account_verified","prior_posts"});S ch=channel(v["channel"]),draft=newline(bounded(v["draft"],32768));ck(!normalize(draft,false,false,true).empty());
 J login=nullable(v["logged_in"]),verified=nullable(v["account_verified"]);S h=sha(draft);std::set<std::pair<S,S>> seen;
 for(auto&p:array(v["prior_posts"],1000)){fields(p,{"channel","post_sha256"});ck(seen.insert({channel(p["channel"]),digest(p["post_sha256"])}).second);}
 J reasons=arr();if(ch=="show_hn")reasons.append("show_hn_forbidden");
 if(std::regex_search(lower(draft),std::regex("(^|[^a-z0-9_])patec[ \\t\\n]+co(\\.|$|[^a-z0-9_])")))reasons.append("forbidden_company_reference");
 if(login!=true)reasons.append("login_not_confirmed");if(verified!=true)reasons.append("account_not_confirmed");
 if(seen.count({ch,h}))reasons.append("duplicate_post_hash");
 return sealed(make({{"channel",ch},{"post_sha256",h},{"status",reasons.empty()?"REVIEW_ONLY":"HOLD"},{"reasons",reasons}}));
}
J item(const S&k,const J&v){bool good=v==true;return make({{"check",k},{"status",good?"PASS":"HOLD"},{"reason",good?"confirmed":"unconfirmed_or_unavailable"}});}
J capability(const J&v){
 fields(v,{"channel","http_status","phone_verified","clickable_links","custom_thumbnail","account_age_days","required_age_days","link_count","max_links"});
 S ch=channel(v["channel"]);J http=optional_count(v["http_status"]);ck(http.isNull()||(http.asInt64()>=100&&http.asInt64()<=599));
 J obs=obj(),ns=obj(),checks=arr();for(S k:{"phone_verified","clickable_links","custom_thumbnail"})obs[k]=nullable(v[k]);for(S k:{"account_age_days","required_age_days","link_count","max_links"})ns[k]=optional_count(v[k]);
 J row=item("http_access",!http.isNull()&&http.asInt64()>=200&&http.asInt64()<300);if(!http.isNull()&&http.asInt64()==403)row["reason"]="http_403_access_blocked";checks.append(row);
 if(ch=="youtube")for(S k:{"phone_verified","clickable_links","custom_thumbnail"})checks.append(item(k,obs[k]));
 if(ch=="hashnode"){
  J a=ns["account_age_days"],b=ns["required_age_days"],c=ns["link_count"],d=ns["max_links"];
  checks.append(item("account_age_limit",!a.isNull()&&!b.isNull()&&a.asInt64()>=b.asInt64()));
  checks.append(item("link_limit",!c.isNull()&&!d.isNull()&&c.asInt64()<=d.asInt64()));
 }
 if(ch=="show_hn"){row=item("channel_allowed",false);row["reason"]="show_hn_forbidden";checks.append(row);}
 bool hold=false;for(auto&x:checks)hold|=x["status"]=="HOLD";
 return sealed(make({{"channel",ch},{"status",hold?"HOLD":"REVIEW_ONLY"},{"checks",checks},{"observation_scope","caller_supplied_only"}}));
}
using Comments=std::map<std::pair<S,S>,S>;
struct Snap{I t;J g,y;bool comment_known;Comments c;};
Snap snapshot(const J&v){
 fields(v,{"observed_at_ms","github","youtube_oembed","comments"});
 I t=integer(v["observed_at_ms"]);J g=v["github"],y=nullable(v["youtube_oembed"]);if(!g.isNull()){fields(g,{"stars","forks","issues"});for(S k:{"stars","forks","issues"})g[k]=num(integer(g[k]));}
 bool known=!v["comments"].isNull();Comments c;
 if(known)for(auto&x:array(v["comments"],1000)){fields(x,{"channel","comment_id","content_sha256"});ck(x["channel"].isString());S ch=x["channel"].asString();ck(ch=="peerlist"||ch=="dev"||ch=="hashnode");S id=bounded(x["comment_id"],128);ck(matches(id,"[A-Za-z0-9_.:-]+"));ck(c.emplace(std::make_pair(ch,id),digest(x["content_sha256"])).second);}
 return {t,g,y,known,c};
}
J monitor(const J&v){
 fields(v,{"previous","current"});Snap p=snapshot(v["previous"]),c=snapshot(v["current"]);ck(c.t>=p.t);
 I elapsed=c.t-p.t;bool ready=elapsed>=7200000,any=false;
 J deltas=J(),changes=J();if(!p.g.isNull()&&!c.g.isNull()){deltas=obj();for(S k:{"stars","forks","issues"}){I n=c.g[k].asInt64()-p.g[k].asInt64();deltas[k]=num(n);any|=n!=0;}}
 if(p.comment_known&&c.comment_known){changes=arr();for(auto&x:c.c){auto old=p.c.find(x.first);if(old==p.c.end()||old->second!=x.second)changes.append(make({{"channel",x.first.first},{"comment_id",x.first.second},{"kind",old==p.c.end()?"new":"edited"},{"content_sha256",x.second}}));}}
 bool yc=!p.y.isNull()&&!c.y.isNull()&&p.y!=c.y;
 bool incomplete=p.g.isNull()||c.g.isNull()||p.y.isNull()||c.y.isNull()||!p.comment_known||!c.comment_known;
 return sealed(make({{"status",ready?"READY":"HOLD"},{"elapsed_ms",num(elapsed)},{"interval_ms",num(7200000)},{"github_deltas",deltas},{"youtube_oembed",make({{"previous",p.y},{"current",c.y},{"changed",yc}})},{"comment_changes",changes},{"should_report",ready&&(any||yc||(!changes.isNull()&&!changes.empty()))},{"observations_incomplete",incomplete},{"scheduled",false}}));
}
}
