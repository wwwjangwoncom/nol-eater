@echo off
setlocal
if not defined JSON_INCLUDE set "JSON_INCLUDE=.git\headers\nlohmann_json\include"
if not exist .git\bin mkdir .git\bin
if not defined VSCMD_VER call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
cargo build --release --offline --manifest-path v2/Cargo.toml --target-dir .git/build || exit /b 1
set "TMPNAME=.git\bin\core%RANDOM%"
cl /nologo /O2 /std:c++17 /EHsc /utf-8 /I"%JSON_INCLUDE%" /Fo%TMPNAME%.obj /Fe%TMPNAME%.exe v2\core.cpp || exit /b 1
python -c "from pathlib import Path;Path(r'%TMPNAME%.exe').replace('.git/bin/core.exe')"
