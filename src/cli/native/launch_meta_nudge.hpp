// Deterministic advisory repeat-work gate. Include after shared canonical helpers.
namespace launch_meta_nudge {
S dg(const J&v){ck(v.isString()&&matches(v.asString(),"[a-f0-9]{64}"));return v.asString();}
S id(const J&v){ck(v.isString()&&matches(v.asString(),"[a-z][a-z0-9_.-]{0,127}"));return v.asString();}
J run(const J&v){
 fields(v,{"phase","workflow_signature","completed_runs","manual_steps","existing_node","decision","always_offer"});
 ck(v["phase"]=="before_reply"||v["phase"]=="work_completion");S sig=dg(v["workflow_signature"]);bool always=flag(v["always_offer"]);
 std::set<S>done;std::set<std::pair<S,S>> runs;
 for(auto&r:array(v["completed_runs"],1000)){fields(r,{"workflow_signature","execution_sha256"});S w=dg(r["workflow_signature"]),e=dg(r["execution_sha256"]);ck(runs.insert({w,e}).second);if(w==sig)done.insert(e);}
 std::map<S,std::set<S>> groups;std::set<std::tuple<S,S,S>> seen;
 for(auto&r:array(v["manual_steps"],1000)){fields(r,{"workflow_signature","step_signature","execution_sha256"});S w=dg(r["workflow_signature"]),step=dg(r["step_signature"]),e=dg(r["execution_sha256"]);ck(seen.insert({w,step,e}).second);if(w==sig)groups[step].insert(e);}
 I max_manual=0;for(auto&g:groups)max_manual=std::max(max_manual,I(g.second.size()));
 J reuse=J();const J&ex=v["existing_node"];if(!ex.isNull()){fields(ex,{"node_id","workflow_signature","source_sha256","verified"});S node=id(ex["node_id"]),w=dg(ex["workflow_signature"]);dg(ex["source_sha256"]);bool verified=flag(ex["verified"]);if(w==sig&&verified)reuse=node;}
 const J&d=v["decision"];fields(d,{"workflow_signature","state"});S w=dg(d["workflow_signature"]);ck(d["state"].isString());S state=d["state"].asString();ck(contains({"none","approved","rejected","deferred","pending"},state));if(w!=sig)state="none";
 S route,why;J picker;
 if(!reuse.isNull()){route="VERIFIED_REUSE";why="exact_verified_node_supplied";}
 else if(state=="approved"){route="APPROVED_BUILD_PENDING";why="approval_already_recorded";}
 else if(contains({"rejected","deferred","pending"},state)){route="NO_NUDGE";why="decision_already_recorded";}
 else if(done.size()>=3||max_manual>=2||(always&&(!done.empty()||max_manual>0))){route="OFFER";why=done.size()>=3?"repeated_completed_work":max_manual>=2?"repeated_manual_step":"always_offer_with_observation";J opts=arr();opts.append(make({{"label","놀이터에 추가"},{"value","add"}}));opts.append(make({{"label","이번에는 제외"},{"value","skip"}}));picker=make({{"question","놀이터에 추가할까요?"},{"options",opts}});}
 else{route="NO_NUDGE";why="insufficient_observed_repetition";}
 return seal(make({{"phase",v["phase"]},{"workflow_signature",sig},{"route",route},{"reason",why},{"verified_node_id",reuse},{"completed_run_count",num(done.size())},{"max_manual_step_repeat",num(max_manual)},{"always_offer",always},{"current_decision",state},{"picker",picker},{"observation_scope","caller_supplied_canonical_evidence_only"},{"runtime_interception",false},{"automatic_invocation",false},{"external_actions",0},{"extra_llm_calls",0}}));
}
}
