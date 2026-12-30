#include <cstdint>
#include <iostream>
#include <set>
#include <vector>
#include <nlohmann/json.hpp>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
using J = nlohmann::json;
using S = std::string;
J core(J q) {
  S op = q.at("op");
  J a = q.at("a"), b = q["b"], out = J::array();
  if (op == "diff") {
    S x = a, y = b;
    if (x == y)
      return -1;
    size_t i = 0;
    while (i < x.size() && i < y.size() && x[i] == y[i])
      ++i;
    return i / 2;
  }
  if (op == "limit") {
    for (size_t i = 0; i < a.size(); i++)
      if (a[i] > b.at(i))
        return i;
    return -1;
  }
  auto has = [](const J &r, const J &v) {
    return std::find(r.begin(), r.end(), v) != r.end();
  };
  if (op == "api") {
    J l = J::array(), r = J::array();
    for (auto &x : a)
      if (!has(b, x))
        l.push_back(x);
    for (auto &x : b)
      if (!has(a, x))
        r.push_back(x);
    return J::array({l, r});
  }
  if (op == "index") {
    for (auto &w : b) {
      J ids = J::array();
      for (size_t i = 0; i < a.size(); i++)
        if (has(a[i], w))
          ids.push_back(i);
      out.push_back(J::array({w, ids}));
    }
    return out;
  }
  if (op != "migrate") {
    for (size_t i = 0; i < a.size(); i++) {
      auto &x = a[i];
      if (op == "logs") {
        if (!out.empty() && out.back()[0] == x)
          out.back()[1] = out.back()[1].get<int>() + 1;
        else
          out.push_back(J::array({x, 1}));
      } else if (op == "etl") {
        J row = J::array();
        for (auto &k : b)
          row.push_back(x.at(k.get<size_t>()));
        out.push_back(row);
      } else if (op == "images")
        out.push_back(J::array(
            {x[0], x[1], x[2], x[1].get<long long>() * x[2].get<long long>()}));
      else if (op == "qa") {
        S s = x;
        if ((!s.empty() && (s.back() == ' ' || s.back() == '\t')) ||
            s.rfind("<<<<<<<", 0) == 0 || s.rfind(">>>>>>>", 0) == 0)
          out.push_back(i);
      } else if (op == "sql") {
        if (has(b, x))
          out.push_back(i);
      } else if (op == "release") {
        S s = x;
        if (s.rfind("Merge ", 0) != 0)
          out.push_back("- " + s);
      } else if (op == "secrets") {
        S s = x;
        for (S k : b)
          if (s.find(k) != S::npos) {
            out.push_back(i);
            break;
          }
      } else if (op == "flaky") {
        if (has(x, "pass") && has(x, "fail"))
          out.push_back(i);
      } else
        throw std::invalid_argument(op);
    }
    return out;
  }
  if (op == "migrate") {
    if (!b.is_array() || b.size() != 2)
      throw std::runtime_error("INVALID_MIGRATION");
    auto get_major=[](const J &x)->int {
      if (!x.is_number()) throw std::runtime_error("INVALID_MIGRATION");
      double n=x.get<double>();
      if(n!=1&&n!=2&&n!=3) throw std::runtime_error("INVALID_MIGRATION");
      return int(n);
    };
    int i = get_major(b[0]), dst = get_major(b[1]), step = i < dst ? 1 : -1;
    const S fields[] = {"", "text", "value", "payload"};
    if (!a.is_object() || a.size() != 1 || !a.contains(fields[i]) ||
        !a[fields[i]].is_string())
      throw std::runtime_error("INVALID_MIGRATION");
    for (; i != dst; i += step) {
      a = J{{fields[i + step], a.at(fields[i])}};
      out.push_back(a);
    }
    return out;
  }
  throw std::invalid_argument(op);
}
// JSON grammar validated by nlohmann; scan literal object keys before canonical hashing.
J parse_unique(const S& raw){
  std::vector<std::set<S>> stack;
  auto cb=[&](int, J::parse_event_t event, J& parsed){
    if(event==J::parse_event_t::object_start)stack.emplace_back();
    else if(event==J::parse_event_t::object_end)stack.pop_back();
    else if(event==J::parse_event_t::key){if(stack.empty()||!stack.back().insert(parsed.get<S>()).second)throw std::runtime_error("INVALID");}
    return true;
  };
  return J::parse(raw,cb);
}

int main() {
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  S s;
  while (getline(std::cin, s)) {
    try {
      std::cout << core(parse_unique(s)).dump() << '\n';
    } catch (const std::runtime_error &e) {
      S msg = e.what();
      if (msg != "INVALID_MIGRATION")
        msg = "INVALID";
      std::cout << J{{"ok", false}, {"error", msg}}.dump() << '\n';
    } catch (...) {
      std::cout << J{{"ok", false}, {"error", "INVALID"}}.dump() << '\n';
    }
  }
}
