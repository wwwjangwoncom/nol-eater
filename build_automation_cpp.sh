#!/usr/bin/env sh
set -eu
# Linux preview. Existing dependencies only. No installation, download or Python.
[ "$#" -eq 1 ] || { echo "Usage: $0 /absolute/output-binary" >&2; exit 1; }
case "$1" in /*) ;; *) echo "Absolute output required" >&2; exit 1;; esac
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
: "${CXX:=g++}"
: "${JSONCPP_INCLUDE:=/opt/slicer/5.12.4/include}"
: "${JSONCPP_LIB:=/opt/slicer/5.12.4/lib}"
"$CXX" -std=c++17 -O2 -I"$JSONCPP_INCLUDE" "$ROOT/src/cli/native/automation_cpp.cpp" -L"$JSONCPP_LIB" -ljsoncpp -lcrypto -l:libicuuc.so.76 -o "$1"
