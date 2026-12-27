from pathlib import Path
import json, jsonschema
from copy import deepcopy
root=Path(__file__).resolve().parents[1]
for p in sorted((root/'schemas').glob('SPEC-*.schema.json')):
    name=p.name.split('.')[0]
    schema=json.loads(p.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    validator=jsonschema.Draft202012Validator(schema)
    ex=json.loads((root/'examples'/f'{name}.json').read_text())
    validator.validate(ex)
    invalid=deepcopy(ex);invalid['unexpected']=True
    if validator.is_valid(invalid): raise AssertionError(name+' unknown fields accepted')
    print(name+' schema valid/example valid/unknown field rejected')
