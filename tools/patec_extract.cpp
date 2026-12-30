#include <iostream>
#include <sstream>
#include <string>
#include <map>
#include <vector>
#include <algorithm>
#include <cctype>
using namespace std;
#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

bool utf8_decode(const std::string& s, std::vector<std::pair<std::size_t, std::uint32_t>>& out) {
    out.clear();
    out.reserve(s.size());

    const std::size_t n = s.size();
    std::size_t i = 0;

    while (i < n) {
        const std::size_t start = i;
        const std::uint32_t b0 = static_cast<unsigned char>(s[i]);
        std::uint32_t cp = 0;

        if (b0 < 0x80u) {
            cp = b0;
            i += 1;
        } else if (b0 >= 0xC2u && b0 <= 0xDFu) {
            if (i + 1 >= n) {
                out.clear();
                return false;
            }
            const std::uint32_t b1 = static_cast<unsigned char>(s[i + 1]);
            if ((b1 & 0xC0u) != 0x80u) {
                out.clear();
                return false;
            }
            cp = ((b0 & 0x1Fu) << 6) | (b1 & 0x3Fu);
            i += 2;
        } else if (b0 >= 0xE0u && b0 <= 0xEFu) {
            if (i + 2 >= n) {
                out.clear();
                return false;
            }
            const std::uint32_t b1 = static_cast<unsigned char>(s[i + 1]);
            const std::uint32_t b2 = static_cast<unsigned char>(s[i + 2]);
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) {
                out.clear();
                return false;
            }
            if (b0 == 0xE0u && b1 < 0xA0u) {
                out.clear();
                return false;
            }
            if (b0 == 0xEDu && b1 >= 0xA0u) {
                out.clear();
                return false;
            }
            cp = ((b0 & 0x0Fu) << 12) | ((b1 & 0x3Fu) << 6) | (b2 & 0x3Fu);
            i += 3;
        } else if (b0 >= 0xF0u && b0 <= 0xF4u) {
            if (i + 3 >= n) {
                out.clear();
                return false;
            }
            const std::uint32_t b1 = static_cast<unsigned char>(s[i + 1]);
            const std::uint32_t b2 = static_cast<unsigned char>(s[i + 2]);
            const std::uint32_t b3 = static_cast<unsigned char>(s[i + 3]);
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u || (b3 & 0xC0u) != 0x80u) {
                out.clear();
                return false;
            }
            if (b0 == 0xF0u && b1 < 0x90u) {
                out.clear();
                return false;
            }
            if (b0 == 0xF4u && b1 > 0x8Fu) {
                out.clear();
                return false;
            }
            cp = ((b0 & 0x07u) << 18) | ((b1 & 0x3Fu) << 12) | ((b2 & 0x3Fu) << 6) | (b3 & 0x3Fu);
            i += 4;
        } else {
            out.clear();
            return false;
        }

        out.emplace_back(start, cp);
    }

    return true;
}

bool py_whitespace(std::uint32_t cp) {
    return (cp >= 9u && cp <= 13u) ||
           (cp >= 28u && cp <= 32u) ||
           cp == 133u ||
           cp == 160u ||
           cp == 5760u ||
           (cp >= 8192u && cp <= 8202u) ||
           cp == 8232u ||
           cp == 8233u ||
           cp == 8239u ||
           cp == 8287u ||
           cp == 12288u;
}

std::string trim_utf8(const std::string& s) {
    std::vector<std::pair<std::size_t, std::uint32_t>> cps;
    if (!utf8_decode(s, cps)) {
        return {};
    }

    std::size_t first = 0;
    while (first < cps.size() && py_whitespace(cps[first].second)) {
        ++first;
    }
    if (first == cps.size()) {
        return {};
    }

    std::size_t last = cps.size() - 1;
    while (last > first && py_whitespace(cps[last].second)) {
        --last;
    }

    const std::size_t begin_byte = cps[first].first;
    const std::size_t end_byte = (last + 1 < cps.size()) ? cps[last + 1].first : s.size();
    return s.substr(begin_byte, end_byte - begin_byte);
}

std::string hex_decode(const std::string& s, bool& ok) {
    if (s.empty()) {
        ok = true;
        return {};
    }
    if ((s.size() % 2u) != 0u) {
        ok = false;
        return {};
    }

    auto nibble = [](char c) -> int {
        if (c >= '0' && c <= '9') {
            return c - '0';
        }
        if (c >= 'a' && c <= 'f') {
            return 10 + (c - 'a');
        }
        return -1;
    };

    std::string out;
    out.reserve(s.size() / 2u);

    for (std::size_t i = 0; i < s.size(); i += 2) {
        const int hi = nibble(s[i]);
        const int lo = nibble(s[i + 1]);
        if (hi < 0 || lo < 0) {
            ok = false;
            return {};
        }
        out.push_back(static_cast<char>((hi << 4) | lo));
    }

    ok = true;
    return out;
}

string extract(string t,string s){map<string,vector<string>> c;map<string,string>d;
 if(t=="lead")c={{"intent",{"buy","sell"}},{"machine",{"rolling_mill","press","slitter"}},{"verified",{"0","1"}}};
 else if(t=="notice")c={{"action",{"buy","sell","award"}},{"state",{"open","closed"}},{"machine",{"rolling_mill","press"}}};
 else if(t=="mail")c={{"purpose",{"rfq","followup","spam","receipt"}},{"machine",{"rolling_mill","press"}},{"attachment",{"0","1"}}};
 else if(t=="quote")c={{"currency",{"USD","EUR"}},{"qty",{}},{"unit",{}}};else return "HOLD";
 vector<pair<size_t,uint32_t>> cps; if(s.size()>16384||!utf8_decode(s,cps)||cps.size()>4096||s.empty()||s.back()==';')return "HOLD";istringstream ss(s);string p;
 while(getline(ss,p,';')){auto n=p.find('=');if(n==string::npos||p.find('=',n+1)!=string::npos)return "HOLD";string k=trim_utf8(p.substr(0,n)),v=trim_utf8(p.substr(n+1));transform(k.begin(),k.end(),k.begin(),[](unsigned char c){return tolower(c);});if(d.count(k)||!c.count(k))return "HOLD";
 auto a=c[k];if(a.size()){if(find(a.begin(),a.end(),v)==a.end())return "HOLD";}else{if(v.empty()||v.size()>4||!all_of(v.begin(),v.end(),[](unsigned char ch){return isdigit(ch);}))return "HOLD";int q=stoi(v);if(to_string(q)!=v||(k=="qty"?q<1||q>9:q<1000||q>9900||q%100))return "HOLD";}d[k]=v;}
 if(d.size()!=c.size())return "HOLD";
 if(t=="lead")return d["intent"]=="buy"&&d["machine"]=="rolling_mill"&&d["verified"]=="1"?"qualified":"other";
 if(t=="notice")return (d["action"]=="buy"||d["action"]=="sell")&&d["state"]=="open"&&d["machine"]=="rolling_mill"?d["action"]:"other";
 if(t=="mail")return (d["purpose"]=="rfq"||d["purpose"]=="followup")&&d["machine"]=="rolling_mill"?"opportunity":"other";
 return d["currency"]+":"+to_string(stoi(d["qty"])*stoi(d["unit"]));}
int main(int argc,char**argv){bool hexmode=argc>1&&string(argv[1])=="--hex-v1";string l;while(getline(cin,l)){auto n=l.find('\t');if(n==string::npos||l.find('\t',n+1)!=string::npos){cout<<"HOLD\n";continue;}string t=l.substr(0,n),s=l.substr(n+1);if(hexmode){if(t.size()>32768||s.size()>32768){cout<<"HOLD\n";continue;}bool a=false,b=false;t=hex_decode(t,a);s=hex_decode(s,b);vector<pair<size_t,uint32_t>> cps;if(!a||!b||!utf8_decode(t,cps)){cout<<"HOLD\n";continue;}}cout<<extract(t,s)<<'\n';}}
