// Standalone common-vector test. No shared registry or runner change.
#define main previous_automation_main
#include "automation_cpp.cpp"
#undef main
#include "launch_qa_aggregate.hpp"
#include <fstream>
int main(int argc,char**argv){if(argc!=2)return 2;std::ifstream in(argv[1]);Json::CharReaderBuilder b; b["rejectDupKeys"]=true;J vectors;S err;if(!Json::parseFromStream(b,in,&vectors,&err)||!vectors.isArray())return 2;int passed=0;
 for(auto&v:vectors){bool ok=false;try{J result=launch_qa_aggregate::run(v["input"]);ok=!v["expected"].isNull()&&canon(result)==canon(v["expected"]);}catch(const std::exception&){ok=v["expected"].isNull();}if(!ok){std::cerr<<v["name"].asString()<<" mismatch\n";return 1;}passed++;}
 std::cout<<"C++ QA aggregate common vectors: "<<passed<<"/"<<passed<<" PASS\n";return 0;}
