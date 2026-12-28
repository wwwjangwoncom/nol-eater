import sys,json,importlib.util
from pathlib import Path
root=Path(__file__).resolve().parents[5]
p=root/'src/cli/automation_native_rust.py'
spec=importlib.util.spec_from_file_location('adapter',p)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
data=json.loads((Path(__file__).parent/'parity_fixtures.json').read_text(encoding='utf8'))
checked=0
for x in data:
 if x['expected_result'] is None:continue
 out=mod.run(x['node'],x['input'])
 assert out['result']==x['expected_result'] and out['result_sha256']==x['expected_sha256']
 assert out['backend']=='rust-native-automation' and out['extra_llm_calls']==0
 checked+=1
print(json.dumps({'ok':True,'native_dispatch_checked':checked,'semantic_engine':'Rust','runtime_extra_llm_calls':0}))
