"""Build from an MSVC x64 developer prompt, using an installed nlohmann header."""
import subprocess
import sys
from pathlib import Path

src = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
policy = (src/"policy.json").read_text(encoding="utf-8")
(out/"policy.hpp").write_text('constexpr char policy_text[]=R"policy('+policy+')policy";', encoding="utf-8")
subprocess.run(["cl","/nologo","/std:c++17","/EHsc","/utf-8","/I"+str(out),
                "/I"+sys.argv[2],"/Fo"+str(out/"t15.obj"),"/Fe"+str(out/"t15.exe"),src/"main.cpp"],check=True)
