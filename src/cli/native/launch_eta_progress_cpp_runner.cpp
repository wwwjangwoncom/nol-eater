#include "launch_eta_progress_cpp.inc"
#include <iostream>
#include <memory>
int main(int argc,char**argv){using namespace launch_phase2a;try{ck(argc==2);std::ostringstream input;input<<std::cin.rdbuf();S s=input.str();ck(s.size()<=2097152);cps(s);Json::CharReaderBuilder b;b["collectComments"]=false;b["allowComments"]=false;b["allowTrailingCommas"]=false;b["strictRoot"]=true;b["allowSingleQuotes"]=false;b["failIfExtra"]=true;b["rejectDupKeys"]=true;b["allowSpecialFloats"]=false;b["stackLimit"]=100;J v;S err;std::unique_ptr<Json::CharReader>reader(b.newCharReader());ck(reader->parse(s.data(),s.data()+s.size(),&v,&err));std::cout<<canon(launch_eta_progress::run(argv[1],v))<<"\n";return 0;}catch(const std::exception&){std::cerr<<"Invalid bounded launch input\n";return 2;}}
