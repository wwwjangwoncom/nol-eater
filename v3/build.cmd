@echo off
setlocal
if not defined JSON_INCLUDE set "JSON_INCLUDE=.git\headers\nlohmann_json\include"
if not exist .git\bin mkdir .git\bin
if not defined VSCMD_VER call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
cargo build --release --manifest-path v3/Cargo.toml --target-dir .git/build || exit /b 1
cl /nologo /O2 /std:c++17 /EHsc /utf-8 /I"%JSON_INCLUDE%" /Fo.git\bin\v3.obj /Fe.git\bin\v3.exe v3\core.cpp
