// Native finite IEEE-754 binary64 arithmetic; no external dependencies.
#include <cstdint>
#include <cstring>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
static_assert(sizeof(double)==8 && std::numeric_limits<double>::is_iec559, "binary64 required");
double decode(const std::string& arg) {
    if(arg.size()!=16 || arg.find_first_not_of("0123456789abcdefABCDEF")!=std::string::npos)
        throw std::runtime_error("invalid protocol");
    auto bits=static_cast<std::uint64_t>(std::stoull(arg,nullptr,16));
    double v; std::memcpy(&v,&bits,sizeof(v));
    if(!std::isfinite(v)) throw std::runtime_error("non-finite input");
    return v;
}
int main(int argc,char** argv) {
    try {
        if(argc!=4) throw std::runtime_error("invalid protocol");
        const double value=decode(argv[2]), operand=decode(argv[3]);
        const std::string op=argv[1];
        double result;
        if(op=="+") result=value+operand;
        else if(op=="*") result=value*operand;
        else throw std::runtime_error("unsupported operation");
        if(!std::isfinite(result)) throw std::runtime_error("non-finite result");
        std::uint64_t bits; std::memcpy(&bits,&result,sizeof(bits));
        std::cout<<std::hex<<std::setw(16)<<std::setfill('0')<<bits<<"\n";
        return 0;
    } catch(const std::exception& e) { std::cerr<<e.what()<<"\n"; return 1; }
}
