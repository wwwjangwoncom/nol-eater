#pragma once
// Pure standalone module; include after automation_cpp.cpp canonical helpers.
namespace launch_qa_aggregate {
using Key=std::tuple<S,S,S>;
Key key(const J&r,bool observed){
 fields(r,observed?LS{"node_id","backend","case_id","status","evidence_sha256"}:LS{"node_id","backend","case_id"});
 ck(r["node_id"].isString()&&r["backend"].isString()&&r["case_id"].isString());
 S n=r["node_id"].asString(),b=r["backend"].asString(),c=r["case_id"].asString();
 ck(matches(n,"[a-z][a-z0-9_.-]{1,120}\\.v1")&&std::set<S>{"python","javascript","rust","cpp"}.count(b)&&matches(c,"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}"));
 if(observed){ck(r["status"].isString()&&r["evidence_sha256"].isString());ck(std::set<S>{"PASS","FAIL","HOLD"}.count(r["status"].asString())&&matches(r["evidence_sha256"].asString(),"[0-9a-f]{64}"));}
 return {n,b,c};
}
J counts(const J&rows){I p=0,f=0,h=0,m=0;for(auto&r:rows){S s=r["status"].asString();p+=s=="PASS";f+=s=="FAIL";h+=s=="HOLD";m+=!r["observed"].asBool();}
 return make({{"expected",num(rows.size())},{"observed",num(I(rows.size())-m)},{"passed",num(p)},{"failed",num(f)},{"held",num(h)},{"missing",num(m)},{"status",f?"FAIL":h?"HOLD":"PASS"}});}
J group(const J&rows,const S&field){std::set<S> ks;for(auto&r:rows)ks.insert(r[field].asString());J out=arr();for(auto&k:ks){J subset=arr();for(auto&r:rows)if(r[field].asString()==k)subset.append(r);J row=counts(subset);row[field]=k;out.append(row);}return out;}
J run(const J&data){fields(data,{"expected","observed"});const J&expected=array(data["expected"],2000);const J&observed=array(data["observed"],expected.size());ck(expected.size()>0);
 std::map<Key,J> want,got;for(auto&r:expected){ck(want.emplace(key(r,false),r).second);}for(auto&r:observed){Key k=key(r,true);ck(want.count(k)&&got.emplace(k,r).second);}
 J rows=arr();for(auto&item:want){J r=item.second;auto it=got.find(item.first);bool exists=it!=got.end();r["status"]=exists?it->second["status"]:J("HOLD");r["evidence_sha256"]=exists?it->second["evidence_sha256"]:J(Json::nullValue);r["observed"]=exists;rows.append(r);}
 return seal(make({{"totals",counts(rows)},{"by_backend",group(rows,"backend")},{"by_node",group(rows,"node_id")},{"cases",rows},{"evidence_summary_sha256",sha(canon(rows))},{"advisory_only",true},{"actual_tests_performed",num(0)},{"external_actions",num(0)},{"extra_llm_calls",num(0)},{"evidence_scope","caller-supplied receipts; hashes checked for syntax, not source authenticity"}}));}
}
