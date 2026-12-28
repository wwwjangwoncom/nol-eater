#pragma once
#include <map>
#include <stdexcept>
#include <string>
namespace nol {
struct Nodes {
  std::map<std::string, long long (*)(long long)> nodes;
  void add(std::string name, long long (*fn)(long long)) {
    if (!nodes.emplace(name, fn).second)
      throw std::invalid_argument(name);
  }
  long long run(std::string name, long long v) const {
    return nodes.at(name)(v);
  }
};
} // namespace nol
