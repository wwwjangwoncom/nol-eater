@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
cl /nologo /O2 /std:c++17 /EHsc /utf-8 /I.git\headers\nlohmann_json\include /Fo.git\bin\capture.obj /Fe.git\bin\capture.exe src\cli\auto_capture\capture.cpp || exit /b 1
python src/cli/t15/build_cpp.py .git/bin .git/headers/nlohmann_json/include || exit /b 1
cargo build --locked --offline --release --manifest-path src/cli/auto_capture/Cargo.toml --target-dir .git/build || exit /b 1
cargo build --locked --offline --release --manifest-path src/cli/t15/Cargo.toml --target-dir .git/build
