// Independent phase1 C++ decisions; include after existing canonical/Unicode helpers.
extern "C" const void* unorm2_getNFCInstance_76(int32_t*);
namespace launch_phase1 {
const LS ids={"release.asset_pack.v1","release.facts_verify.v1","social.text_weight_check.v1","social.verify_live.v1"};
const S policy="da2fec7663039fba7841823707057dcc7af8eefb62e47d8b932653778773ee7d";
const S hexpat="[a-f0-9]{64}",commitpat="[a-f0-9]{40}",identpat="[A-Za-z0-9_.-]{1,80}";
const S urlpat=R"(https?://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?)";
const I minms=946684800000LL,maxms=253402300799999LL;
bool in(const LS&a,const S&s){return std::find(a.begin(),a.end(),s)!=a.end();}
S tx(const J&v,size_t n=32768,bool empty=false){ck(v.isString());S s=v.asString();from_utf8(s);ck(chars(s)<=n&&(empty||!s.empty())&&s.find(char(0))==S::npos);return s;}
S pat(const J&v,const S&p){S s=tx(v);ck(matches(s,p));return s;}
I n(const J&v,I a,I b){ck(v.isNumeric());double x=v.asDouble();ck(std::isfinite(x)&&x>=double(a)&&x<=double(b)&&std::floor(x)==x);return I(x);}
S status(const LS&rs){for(const auto&r:rs)if(r.rfind("fail:",0)==0)return "fail";return rs.empty()?"pass":"hold";}
bool hashold(const LS&rs){for(const auto&r:rs)if(r.rfind("hold:",0)==0)return true;return false;}
J done(J o){o["scope"]="supplied_evidence_only";o["advisory_only"]=true;o["external_actions"]=0;o["extra_llm_calls"]=0;return seal(o);}
S dg(const J&v){return pat(v,hexpat);}
S dig(const J&v){return sha(canon(v));}
S path_safe(const J&v){
 S s=tx(v,240);ck(matches(s,"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+){0,20}"));std::stringstream ss(s);S p;
 while(std::getline(ss,p,'/')){S stem=upper(p);stem=stem.substr(0,stem.find('.'));ck(p.front()!='.'&&p.back()!='.'&&!in({"CON","PRN","AUX","NUL"},stem)&&!matches(stem,"(?:COM|LPT)[1-9]"));}return s;
}
J sorted_rows(std::vector<J> rows,const S&k){std::sort(rows.begin(),rows.end(),[&](const J&a,const J&b){return a[k].asString()<b[k].asString();});J result=arr();for(auto&r:rows)result.append(r);return result;}
J assets(const J&d){
 fields(d,{"items"});std::vector<J> rows;std::set<S> seen;LS all;
 for(const auto&a:array(d["items"],100)){
  fields(a,{"path","kind","drive_id","expected_sha256","expected_size","observed"});
  S p=path_safe(a["path"]);ck(seen.insert(lower(p)).second);S kind=tx(a["kind"],16);ck(in({"file","image","video"},kind));S eid=dg(a["expected_sha256"]);I size=n(a["expected_size"],1,1000000000000LL);
  const J&drive=a["drive_id"];if(!drive.isNull())pat(drive,"[A-Za-z0-9_-]{10,128}");
  const J&o=a["observed"];LS rs;J probe,frames=arr(),obs;
  if(o.isNull())rs.push_back("hold:no_observed_bytes");
  else{
   fields(o,{"sha256","size","probe","frames"});S osv=dg(o["sha256"]);obs=osv;
   I actual=n(o["size"],1,1000000000000LL);if(osv!=eid)rs.push_back("fail:sha256_mismatch");if(actual!=size)rs.push_back("fail:size_mismatch");
   const J&pr=o["probe"],&fr=array(o["frames"],32);
   if(kind=="file")ck(pr.isNull()&&fr.empty());
   else if(pr.isNull()){ck(fr.empty());rs.push_back("hold:no_media_probe");}
   else{
    fields(pr,{"source_sha256","width","height","duration_ms","video_streams","audio_streams"});
    S ps=dg(pr["source_sha256"]);I w=n(pr["width"],1,32768),h=n(pr["height"],1,32768),duration=n(pr["duration_ms"],0,604800000),v=n(pr["video_streams"],0,128),au=n(pr["audio_streams"],0,128);
    probe=make({{"source_sha256",ps},{"width",num(w)},{"height",num(h)},{"duration_ms",num(duration)},{"video_streams",num(v)},{"audio_streams",num(au)}});
    if(ps!=osv)rs.push_back("fail:probe_source_mismatch");if(!v||(kind=="video"&&!duration)||(kind=="image"&&duration))rs.push_back("fail:invalid_media");
    if(kind=="image")ck(fr.empty());I last=-1;
    for(const auto&f:fr){fields(f,{"source_sha256","at_ms","sha256"});S fs=dg(f["source_sha256"]),fh=dg(f["sha256"]);I at=n(f["at_ms"],0,604800000);ck(at>last);last=at;if(fs!=osv||at>=duration)rs.push_back("fail:invalid_frame_evidence");frames.append(make({{"source_sha256",fs},{"at_ms",num(at)},{"sha256",fh}}));}
    if(kind=="video"&&frames.empty())rs.push_back("hold:no_frame_evidence");
   }
  }
  all.insert(all.end(),rs.begin(),rs.end());J next;
  if(o.isNull()&&!drive.isNull())next="authorized_read_only_drive_download_and_local_probe";else if(hashold(rs))next="authorized_local_read_and_probe";
  rows.push_back(make({{"path",p},{"kind",kind},{"expected_sha256",eid},{"expected_size",num(size)},{"observed_sha256",obs},{"probe",probe},{"frames",frames},{"status",status(rs)},{"reasons",strs(rs)},{"next_action",next}}));
 }
 ck(!rows.empty());J manifest=sorted_rows(rows,"path");return done(make({{"status",status(all)},{"manifest",manifest},{"manifest_sha256",dig(manifest)},{"downloads_performed",0},{"probes_performed",0}}));
}
J scalar(const J&v){if(v.isString())return tx(v,256);if(v.isBool())return v;return num(n(v,-1000000000000LL,1000000000000LL));}
void clean_keys(const J&v,int depth=0){ck(depth<=100);if(v.isObject()){for(auto&k:v.getMemberNames()){ck(!in({"__proto__","constructor","prototype"},k));clean_keys(v[k],depth+1);}}else if(v.isArray())for(auto&x:v)clean_keys(x,depth+1);}
J parse(const S&raw){
 from_utf8(raw);Json::CharReaderBuilder b;b["collectComments"]=false;b["allowComments"]=false;b["allowTrailingCommas"]=false;b["strictRoot"]=true;b["allowSingleQuotes"]=false;b["failIfExtra"]=true;b["rejectDupKeys"]=true;b["allowSpecialFloats"]=false;b["stackLimit"]=100;
 J d;S err;std::unique_ptr<Json::CharReader>reader(b.newCharReader());ck(reader->parse(raw.data(),raw.data()+raw.size(),&d,&err));clean_keys(d);return d;
}
J facts(const J&d){
 fields(d,{"tag","expected_commit","observed_commit","documents","facts"});S tag=pat(d["tag"],"v[0-9]+(?:\\.[0-9]+){1,2}"),expected=pat(d["expected_commit"],commitpat);const J&actual=d["observed_commit"];
 LS rs;if(actual.isNull())rs.push_back("hold:no_tag_readback");else if(pat(actual,commitpat)!=expected)rs.push_back("fail:tag_commit_mismatch");
 const J&docs=d["documents"];fields(docs,{"readme","status"});J hashes=obj();
 for(S name:{"readme","status"}){const J&x=docs[name];fields(x,{"text","sha256"});S result=sha(tx(x["text"]));if(result!=dg(x["sha256"]))rs.push_back("fail:"+name+"_sha256_mismatch");hashes[name]=result;}
 std::vector<J>rows;std::set<S>seen;
 for(auto&f:array(d["facts"],100)){
  fields(f,{"id","document","statement","state","value","receipt"});S id=pat(f["id"],identpat);ck(seen.insert(id).second);S name=tx(f["document"],32);ck(in({"readme","status"},name));
  S statement=tx(f["statement"],500);ck(statement.find_first_of("\r\n")==S::npos);S state=tx(f["state"],32);ck(in({"verified","hold","unverified"},state));J v=scalar(f["value"]);const J&receipt=f["receipt"];LS rr;
  if(tx(docs[name]["text"]).find(statement)==S::npos)rr.push_back("fail:statement_not_in_document");
  if(state!="verified"){if(!std::regex_search(statement,std::regex(R"(\b(?:hold|unverified|not verified|not independently verified|reported only)\b)",std::regex::icase)))rr.push_back("fail:missing_unverified_wording");ck(receipt.isNull());rr.push_back("hold:unverified_fact");}
  else{
   if(receipt.isNull())rr.push_back("hold:no_fact_receipt");
   else{fields(receipt,{"body","sha256"});S body=tx(receipt["body"],8192);if(sha(body)!=dg(receipt["sha256"]))rr.push_back("fail:receipt_sha256_mismatch");J ev=parse(body);fields(ev,{"fact_id","value","source_commit","measured_at_ms"});J evv=scalar(ev["value"]);S source=pat(ev["source_commit"],commitpat);n(ev["measured_at_ms"],minms,maxms);if(ev["fact_id"]!=id||canon(evv)!=canon(v)||source!=expected)rr.push_back("fail:receipt_fact_mismatch");}
   S spelling=v.isString()?v.asString():canon(v);if(statement.find(spelling)==S::npos)rr.push_back("fail:value_not_in_statement");
  }
  rs.insert(rs.end(),rr.begin(),rr.end());rows.push_back(make({{"id",id},{"document",name},{"state",state},{"value",v},{"status",status(rr)},{"reasons",strs(rr)}}));
 }
 ck(!rows.empty());return done(make({{"status",status(rs)},{"tag",tag},{"expected_commit",expected},{"observed_commit",actual},{"document_sha256",hashes},{"facts",sorted_rows(rows,"id")},{"reasons",strs(rs)},{"independent_source_verified",false}}));
}
bool ws(uint32_t cp){return u_isUWhiteSpace_76(int32_t(cp))||(cp>=0x1c&&cp<=0x1f);}
std::vector<std::pair<uint32_t,std::u16string>> points(const std::u16string&u){std::vector<std::pair<uint32_t,std::u16string>> r;for(size_t i=0;i<u.size();i++){uint32_t cp=u[i];std::u16string sub(1,u[i]);if(cp>=0xd800&&cp<=0xdbff){ck(i+1<u.size()&&u[i+1]>=0xdc00&&u[i+1]<=0xdfff);cp=0x10000+((cp-0xd800)<<10)+(u[i+1]-0xdc00);sub+=u[++i];}else ck(cp<0xdc00||cp>0xdfff);r.push_back({cp,sub});}return r;}
bool blank(const S&s){for(auto&cp:points(from_utf8(s)))if(!ws(cp.first))return false;return true;}
S nfc(const S&s){auto u=from_utf8(s);std::vector<char16_t>b(u.size()*24+64);int32_t st=0;auto inst=unorm2_getNFCInstance_76(&st);ck(st<=0&&inst);auto len=unorm2_normalize_76(inst,u.data(),u.size(),b.data(),b.size(),&st);ck(st<=0);return utf8(std::u16string(b.data(),size_t(len)));}
bool isolated_url(const S&tok){
 if(tok.empty()||!matches(tok,urlpat)||S(".,)]!?;:").find(tok.back())!=S::npos)return false;
 auto pos=tok.find("://");S host=lower(tok.substr(pos+3));host=host.substr(0,host.find('/'));std::stringstream ss(host);LS labels;S part;while(std::getline(ss,part,'.'))labels.push_back(part);
 if(labels.size()<2||!in({"com","org","net","io","dev","co","edu","gov","kr","me","app","ai","tv"},labels.back())||host.back()=='.'||tok.find_first_of("[]()")!=S::npos)return false;
 for(auto&l:labels)if(!matches(l,"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"))return false;
 for(size_t i=0;i<tok.size();i++)if(tok[i]=='%'&&!(i+2<tok.size()&&std::isxdigit((unsigned char)tok[i+1])&&std::isxdigit((unsigned char)tok[i+2])))return false;return true;
}
std::tuple<I,I,bool> x_weight(const S&input){
 auto cps=points(from_utf8(nfc(input)));std::vector<std::u16string>tokens;std::u16string tok;bool initial=true,prev=false;
 for(auto&cp:cps){bool w=ws(cp.first);if(!initial&&w!=prev){tokens.push_back(tok);tok.clear();}tok+=cp.second;prev=w;initial=false;}tokens.push_back(tok);
 I weight=0,urls=0;bool amb=false;
 for(const auto&u:tokens){S v=utf8(u);if(isolated_url(v)){weight+=23;urls++;continue;}if(std::regex_search(v,std::regex(R"(https?://|www\.|[A-Za-z0-9-]+\.[A-Za-z]{2,})",std::regex::icase)))amb=true;
  for(auto&p:points(u)){uint32_t n=p.first;if(n==0x200d||n==0x20e3||n==0xfe0e||n==0xfe0f||(n>=0x1f3fb&&n<=0x1f3ff)||(n>=0x1f1e6&&n<=0x1f1ff)||(n>=0xe0020&&n<=0xe007f))amb=true;
   weight+=(n<=4351||(n>=8192&&n<=8205)||(n>=8208&&n<=8223)||(n>=8242&&n<=8247))?1:2;
  }
 }
 return {weight,urls,amb};
}
LS split_lines(const S&s){LS lines;size_t i=0;for(;;){auto p=s.find('\n',i);if(p==S::npos){lines.push_back(s.substr(i));break;}lines.push_back(s.substr(i,p-i));i=p+1;}return lines;}
J social_text(const J&d){
 fields(d,{"platform","title","body","policy_sha256","ai_assisted","self_promotional"});S p=tx(d["platform"],32);ck(in({"x","peerlist","hashnode","dev","youtube"},p));
 S title=tx(d["title"],1000,true),body=tx(d["body"],32768,true),pin=dg(d["policy_sha256"]);bool ai=flag(d["ai_assisted"]),promo=flag(d["self_promotional"]);LS rs;J m;
 if(nol_launch::draft_residue(title)||nol_launch::draft_residue(body))rs.push_back("hold:forbidden_draft_residue");
 if(pin!=policy)rs.push_back("hold:policy_snapshot_unrecognized");if(p!="youtube"&&blank(body))rs.push_back("fail:empty_body");
 if(p=="x"){auto[w,c,amb]=x_weight(body);m=make({{"weighted_length",num(w)},{"url_count",num(c)},{"limit",280},{"weight_exact",!amb}});if(amb)rs.push_back("hold:official_twitter_text_required");else if(w>280)rs.push_back("fail:x_weighted_length");}
 else if(p=="peerlist"){I len=from_utf8(body).size();m=make({{"utf16_units",num(len)},{"limit",480}});if(len>480)rs.push_back("fail:peerlist_length");}
 else if(p=="hashnode"){S stripped=std::regex_replace(body,std::regex("\\[[^\\]\\n]{1,500}\\]\\("+urlpat+"\\)"),"");std::regex re("https?://",std::regex::icase);I len=std::distance(std::sregex_iterator(stripped.begin(),stripped.end(),re),std::sregex_iterator());m=make({{"raw_url_count",num(len)}});if(len)rs.push_back("fail:hashnode_raw_url");}
 else if(p=="dev"){
  S normalized=std::regex_replace(body,std::regex("\r\n"),"\n");LS lines=split_lines(normalized);bool front=false,disclosed=false,badge=false;
  if(!lines.empty()&&lines[0]=="---"){auto end=std::find(lines.begin()+1,lines.end(),"---");if(end!=lines.end()){
   std::map<S,S> fs;
   for(auto it=lines.begin()+1;it!=end;++it){auto col=it->find(": ");if(col==S::npos){fs.clear();break;}S k=it->substr(0,col),v=it->substr(col+2);if(!matches(k,"[a-z_]+")||v.empty()||chars(v)>1000||v.find('\r')!=S::npos||!fs.emplace(k,v).second){fs.clear();break;}}
   front=fs.count("title")&&fs.count("published")&&fs["published"]=="false"&&fs.count("description")&&fs.count("tags")&&matches(fs["tags"],"[a-z0-9]+(?:, ?[a-z0-9]+){0,3}");for(auto&kv:fs)front=front&&in({"title","published","description","tags","canonical_url"},kv.first);
   S content;for(auto it=end+1;it!=lines.end();++it){if(std::regex_search(*it,std::regex(R"(^\[AI-assisted\](?:\s|$)|^!\[AI-assisted\]\()",std::regex::icase)))badge=true;if(it!=end+1)content+='\n';content+=*it;}
   disclosed=badge&&!std::regex_search(content,std::regex(R"(\b(?:not|never|no)\s+AI[- ]assisted\b)",std::regex::icase));
  }}
  m=make({{"valid_frontmatter",front},{"ai_assisted_disclosed",disclosed},{"ai_assisted_badge",badge}});if(!front)rs.push_back("fail:dev_frontmatter");if(ai&&!disclosed)rs.push_back("fail:dev_disclosure");if(ai&&promo)rs.push_back("hold:dev_ai_self_promotion_prohibited");
 }else{I t=from_utf8(title).size(),len=body.size();m=make({{"title_utf16_units",num(t)},{"title_limit",100},{"description_utf8_bytes",num(len)},{"description_limit",5000}});if(!t||t>100)rs.push_back("fail:youtube_title_length");if(len>5000)rs.push_back("fail:youtube_description_length");if(title.find_first_of("<>")!=S::npos||body.find_first_of("<>")!=S::npos)rs.push_back("fail:youtube_angle_brackets");}
 return done(make({{"platform",p},{"status",status(rs)},{"metrics",m},{"reasons",strs(rs)},{"policy_sha256",pin},{"publication_authorized",false}}));
}
S endpoint(const S&p,const J&url,const J&target){
 S u=tx(url,2048),t=tx(target,128,true);
 if(p=="youtube")ck(matches(t,"[A-Za-z0-9_-]{11}")&&u=="https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D"+t+"&format=json");
 else if(p=="x_status"||p=="x_bio")ck(matches(t,"[0-9]{1,25}")&&u==S("https://api.x.com/2/")+(p=="x_status"?"tweets/":"users/")+t+(p=="x_status"?"?expansions=attachments.media_keys&media.fields=duration_ms,type":"?user.fields=description"));
 else if(p=="dev")ck(matches(u,R"(https://dev\.to/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+)"));
 else if(p=="hashnode")ck(matches(u,R"(https://[A-Za-z0-9-]+\.hashnode\.dev/[A-Za-z0-9_-]+)"));
 else if(p=="github")ck(matches(u,R"(https://(?:github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/releases/tag/[A-Za-z0-9_.-]+|raw\.githubusercontent\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+))"));
 else ck(false);ck(u.find("/../")==S::npos&&u.find("/./")==S::npos&&!(u.size()>=3&&u.substr(u.size()-3)=="/..")&&!(u.size()>=2&&u.substr(u.size()-2)=="/."));return u;
}
J live(const J&d){
 fields(d,{"platform","url","target_id","expected_marker","expected_duration_ms","now_ms","max_age_ms","receipt"});S p=tx(d["platform"],32);ck(in({"youtube","x_status","x_bio","dev","hashnode","github"},p));S url=endpoint(p,d["url"],d["target_id"]),marker=tx(d["expected_marker"],1000);
 const J&du=d["expected_duration_ms"];ck(du.isNull()||p=="x_status");J duration=du.isNull()?J():num(n(du,1,604800000));
 I now=n(d["now_ms"],minms,maxms),max_age=n(d["max_age_ms"],1,86400000);const J&r=d["receipt"];LS rs;J http,bhash,measured;
 if(r.isNull())rs.push_back("hold:no_readback");
 else{
  fields(r,{"method","request_url","final_url","http_status","content_type","body","body_sha256","checked_at_ms","complete"});ck(r["method"]=="GET");I code=n(r["http_status"],100,599);http=num(code);S body=tx(r["body"],32768,true),bh=sha(body);bhash=bh;
  if(r["request_url"]!=url||r["final_url"]!=url)rs.push_back("fail:request_or_redirect_mismatch");if(code!=200)rs.push_back("fail:http_not_200");bool complete=flag(r["complete"]);if(!complete)rs.push_back("hold:incomplete_body");if(bh!=dg(r["body_sha256"]))rs.push_back("fail:body_sha256_mismatch");
  I age=now-n(r["checked_at_ms"],minms,maxms);if(age<0||age>max_age)rs.push_back("hold:stale_or_future_receipt");S ct=tx(r["content_type"],128);ct=lower(trim(ct.substr(0,ct.find(';'))));
  if(in({"youtube","x_status","x_bio"},p)){
   if(ct!="application/json")rs.push_back("fail:content_type");
   else if(code==200&&complete){
    const J ev=parse(body);ck(ev.isObject());
    if(p=="youtube"){S id=pat(d["target_id"],"[A-Za-z0-9_-]{11}");bool matched=ev["html"].isString()&&std::regex_search(ev["html"].asString(),std::regex("\\bsrc=\"https://www\\.youtube\\.com/embed/"+id+"[\"?]"));if(ev["provider_name"]!="YouTube"||ev["type"]!="video"||ev["title"]!=marker||!matched)rs.push_back("fail:youtube_identity");}
    else{const J&v=ev["data"];S field=p=="x_status"?"text":"description";if((ev.isMember("errors")&&ev["errors"]!=arr())||!v.isObject()||v["id"]!=d["target_id"]||v[field]!=marker)rs.push_back("fail:x_identity");
     else if(!duration.isNull()){
      if(v["attachments"].isObject()&&ev["includes"].isObject()){
       const J&keys=v["attachments"]["media_keys"],&media=ev["includes"]["media"];
       if(keys.isArray()&&media.isArray()){std::vector<J> videos;for(auto&x:media)if(x.isObject()&&x["type"]=="video"&&std::find(keys.begin(),keys.end(),x["media_key"])!=keys.end())videos.push_back(x);if(videos.size()==1)try{measured=num(n(videos[0]["duration_ms"],1,604800000));}catch(const std::exception&){}}
      }
      if(measured!=duration)rs.push_back("fail:x_video_duration_mismatch");
     }
    }
   }
  }else{if(!in({"text/html","text/plain","text/markdown","application/octet-stream"},ct))rs.push_back("fail:content_type");if(complete&&body.find(marker)==S::npos)rs.push_back("fail:expected_marker_missing");}
 }
 return done(make({{"platform",p},{"status",status(rs)},{"http_status",http},{"body_sha256",bhash},{"observed_duration_ms",measured},{"reasons",strs(rs)},{"live_fetch_performed",false},{"independent_live_verified",false},{"publication_authorized",false}}));
}
J run(const S&id,const J&d){
 if(id==ids[0])return assets(d);if(id==ids[1])return facts(d);if(id==ids[2])return social_text(d);if(id==ids[3])return live(d);ck(false);return J();
}
}
