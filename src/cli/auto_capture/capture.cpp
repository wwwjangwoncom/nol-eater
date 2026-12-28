#include <sstream>
// Windows C++17. CNG hashes raw bytes; canonical JSON uses UTF-8.
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <fcntl.h>
#include <io.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <regex>
#include <set>
#include <vector>
#pragma comment(lib, "bcrypt.lib")

namespace fs = std::filesystem;
using std::string;
using std::wstring;
using Index = std::set<string>;
const string node = "universe.auto_capture.v1";

void require(bool ok) {
    if (!ok) throw std::runtime_error("capture failed");
}

string sha(const string& data) {
    unsigned char bytes[32];
    require(data.size() <= MAXDWORD);
    require(BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0,
            (PUCHAR)data.data(), ULONG(data.size()), bytes, 32) == 0);
    string hex;
    for (auto b : bytes) {
        const char* digits = "0123456789abcdef";
        hex += digits[b >> 4];
        hex += digits[b & 15];
    }
    return hex;
}

string read_file(const fs::path& path) {
    std::ifstream f(path, std::ios::binary);
    require(f.is_open());
    string data(std::istreambuf_iterator<char>(f), {});
    require(data.size() == fs::file_size(path));
    return data;
}

void atomic(const fs::path& dest, const string& data) {
    fs::path tmp = dest;
    tmp += L".tmp";
    HANDLE file = CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr,
                              CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) throw std::system_error(GetLastError(),std::system_category());
    DWORD n = 0;
    bool ok = WriteFile(file, data.data(), DWORD(data.size()), &n, nullptr)
              && n == data.size() && FlushFileBuffers(file);
    CloseHandle(file);
    if (!ok || !MoveFileExW(tmp.c_str(), dest.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(tmp.c_str());
        throw std::system_error(GetLastError(),std::system_category());
    }
}

bool link_path(const fs::path& path) {
    DWORD attr = GetFileAttributesW(path.c_str());
    return attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_REPARSE_POINT);
}

#include <nlohmann/json.hpp>
#include <map>
using J = nlohmann::json;
using Events = std::map<string, std::pair<J,string>>;

Index strings(const J& a) {
    require(a.is_array());
    Index values;
    for (auto& v : a) {
        require(v.is_string() && v != "");
        values.insert(v.get<string>());
    }
    return values;
}

J row(const J& x, string source, string digest) {
    string title=x.at("title"), domain=x.value("domain","other"), slug=x.value("slug","");
    require(title.find_first_not_of(" \r\n\t")!=string::npos);
    if (slug.empty()) {
        for (unsigned char c : title) {
            if (c>='A' && c<='Z') c+=32;
            if ((c>='a' && c<='z') || (c>='0' && c<='9')) slug+=c;
            else if (!slug.empty() && slug.back()!='-') slug+='-';
        }
        if (!slug.empty() && slug.back()=='-') slug.pop_back();
        slug=slug.empty()?"task":slug.substr(0,64);
    }
    static const std::regex token("[a-z0-9_-]{1,64}"), hash("[0-9a-f]{64}");
    string h=x.value("source_sha256",digest);
    require(std::regex_match(domain,token) && std::regex_match(slug,token) && std::regex_match(h,hash));
    auto sources=strings(x.value("sources",J::array({x.value("source",source)})));
    require(!sources.empty());
    auto parents=strings(x.value("parents",x.contains("parent_id")?J::array({x.at("parent_id")}):J::array()));
    return {{"node_id",domain+"."+slug+"."+h.substr(0,12)},{"domain",domain},{"slug",slug},
            {"title",title},{"source_sha256",h},{"sources",sources},{"parents",parents}};
}

string trim(string s) {
    auto start=s.find_first_not_of(" \t\r");
    return start==string::npos?"":s.substr(start,s.find_last_not_of(" \t\r")-start+1);
}

void scan(const fs::path& root,const fs::path& base,const fs::path& ledger,Events& events) {
    require(!link_path(root));
    for (const auto& file : fs::directory_iterator(root)) {
        auto p=file.path();
        if (link_path(p)) continue;
        if (file.is_directory() && p.filename()!=L".git") scan(p,base,ledger,events);
        bool md=!_wcsicmp(p.extension().c_str(),L".md");
        if (!file.is_regular_file() || (!md && _wcsicmp(p.extension().c_str(),L".json"))) continue;
        if (fs::exists(ledger) && fs::equivalent(p,ledger)) continue;
        string data=read_file(p);
        J x=J::object();
        if (md) {
            std::istringstream input(data);
            string line;
            while (std::getline(input,line)) {
                auto i=line.find(':');
                auto k=line.substr(0,i);
                if (i!=string::npos && (k=="title"||k=="slug"||k=="domain"||k=="parent_id"||k=="status"))
                    x[k]=trim(line.substr(i+1));
                if (line.rfind("# ",0)==0 && !x.contains("title")) x["title"]=trim(line.substr(2));
            }
        } else x=J::parse(data);
        events[p.lexically_relative(base).generic_u8string()]={x,sha(data)};
    }
}

int wmain(int argc, wchar_t** argv) try {
    std::vector<wstring> args;
    fs::path ledger=L"capture.json", out;
    for (int i=1; i<argc; i++) {
        wstring flag=argv[i];
        if (flag==L"--ledger" || flag==L"--out") {
            require(++i<argc);
            (flag==L"--ledger"?ledger:out)=argv[i];
        } else args.push_back(flag);
    }
    require(!args.empty() && args.size()<=2 && !link_path(ledger));
    const auto& cmd=args[0];
    if (!out.empty()) {
        require(cmd==L"export-graph" && !link_path(out));
        require(_wcsicmp(fs::weakly_canonical(out).c_str(),fs::weakly_canonical(ledger).c_str())!=0);
    }
    string old=fs::exists(ledger)?read_file(ledger):"{}\n";
    J rows=J::parse(old);
    require(rows.is_object() && rows.dump()+"\n"==old);
    std::map<string,string> hashes;
    for (auto& [key,v]:rows.items()) {
        require(row(v,"","")==v && v["node_id"]==key);
        require(hashes.emplace(v.at("source_sha256").get<string>(),key).second);
    }
    Events events;
    if (cmd==L"record" && args.size()==2 && args[1]==L"--stdin") {
        _setmode(_fileno(stdin),_O_BINARY);
        string input(std::istreambuf_iterator<char>(std::cin), {});
        events["stdin"]={J::parse(input),sha(input)};
    } else if (cmd==L"scan-handoffs") {
        fs::path root=args.size()==2?args[1]:L"handoffs";
        scan(root,root,ledger,events);
    } else require(args.size()==1 && (cmd==L"status" || cmd==L"export-graph"));
    int completed=0,added=0,updated=0,reused=0;
    for (auto& [source,event]:events) {
        auto& x=event.first;
        require(x.is_object());
        auto status=x.value("status","");
        if (cmd==L"scan-handoffs" && status!="completed" && status!="done" && status!="완료") continue;
        ++completed;
        auto r=row(x,source,event.second);
        string h=r["source_sha256"], id=r["node_id"];
        if (hashes.count(h)) {
            auto& prev=rows[hashes[h]]["sources"];
            auto merged=strings(prev);
            for (auto& s:strings(r["sources"])) merged.insert(s);
            if (merged.size()==prev.size()) ++reused;
            else {prev=merged; ++updated;}
        } else {
            require(!rows.contains(id));
            rows[id]=r;
            hashes[h]=id;
            ++added;
        }
    }
    string raw=rows.dump()+"\n";
    if (raw!=old) atomic(ledger,raw);
    J result={{"ok",true},{"node_id",node},{"total",rows.size()},{"added",added},{"updated",updated},
        {"reused",reused},{"scanned",events.size()},{"completed",completed},
        {"ledger_written",raw!=old},{"ledger_sha256",sha(raw)}};
    if (cmd==L"export-graph") {
        J nodes=J::array(), edges=J::array();
        size_t i=0;
        for (auto& [id,r]:rows.items()) {
            nodes.push_back({{"id",id},{"domain",r["domain"]},{"title",r["title"]},{"ring",i%3+1},
                {"angle_mdeg",(i/3)*360000/((rows.size()+2-i%3)/3)}});
            for (auto& parent:strings(r["parents"]))
                if (parent!=id && rows.contains(parent))
                    edges.push_back({{"from",parent},{"kind","PARENT"},{"to",id}});
            ++i;
        }
        J graph={{"nodes",nodes},{"edges",edges}};
        string encoded=graph.dump()+"\n";
        result["graph_sha256"]=sha(encoded);
        result["orphan_edges"]=0;
        if (out.empty()) result["graph"]=graph;
        else atomic(out,encoded);
    }
    std::cout<<result.dump()<<"\n";
    return 0;
} catch (const std::system_error&) {
    std::cout<<"{\"ok\":false}\n";
    return 3;
} catch (...) {
    std::cout<<"{\"ok\":false}\n";
    return 2;
}
