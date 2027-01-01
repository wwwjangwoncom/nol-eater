'''Wave proof: scripted baseline vs verified recovery, loopback probe, cleanroom replay.

Run: python -B tools/wave_proof.py [--json PATH] [--known-sha SHA256]
Scripted times are machine times. Human time and external paid use are HOLD_EXTERNAL.
'''
import argparse
import copy
import hashlib
import io
import json
import os
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EXPECTED_RESULT_SHA = '73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049'
HOLD = 'HOLD'
COMPACT = (',', ':')
RUN_INPUT = json.dumps({'version': '1.0.0', 'value': 41}, separators=COMPACT)
GOOD = json.dumps({'schema': 1, 'value': 'x'}, separators=COMPACT)
TRUNC = json.dumps({'schema': 1, 'value': 'sy'}, separators=COMPACT)[:-2]

# (name, kind, drifted input, golden). Goldens are literals, never computed by repair code.
CASES = (
    ('schema_key', 'dict', {'schema': 1, 'val': 'x'}, {'schema': 1, 'value': 'x'}),
    ('selector', 'selector', {'selector': 'span.price', 'page': {'span.amount': '9', 'div.note': 'n'}}, '9'),
    ('env_config', 'env', {'APP_PORT': '8080'}, {'PORT': '8080'}),
    ('json_missing_brace', 'json', GOOD[:-1], {'schema': 1, 'value': 'x'}),
    ('json_truncated_value', 'json', TRUNC, HOLD),
    ('type', 'dict', {'schema': '1', 'value': 'x'}, {'schema': 1, 'value': 'x'}),
    ('ambiguity', 'dict', {'schema': 1, 'value': 'a', 'val': 'b'}, HOLD),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=COMPACT).encode('utf8'))


def baseline(kind, x):
    '''Blind per-case script: no verification, never holds.'''
    if kind == 'selector':
        return next(v for k, v in x['page'].items() if k.startswith('span'))
    if kind == 'env':
        return {k.replace('APP_', ''): v for k, v in x.items()}
    if kind == 'json':
        return json.loads(x + (chr(34) + '}' if x.count(chr(34)) % 2 else '}'))
    d = dict(x)
    if 'val' in d:
        d['value'] = d.pop('val')
    if isinstance(d['schema'], str):
        d['schema'] = int(d['schema'])
    return d


def contract(d):
    return (isinstance(d, dict) and set(d) == {'schema', 'value'} and type(d['schema']) is int
            and d['schema'] == 1 and type(d['value']) is str)


def candidate(kind, x):
    '''Scripted repair plus verification; HOLD when unsafe or ambiguous.'''
    if kind == 'selector':
        tag = x['selector'].split('.')[0]
        hits = [k for k in x['page'] if k.split('.')[0] == tag]
        return ('OK', x['page'][hits[0]]) if len(hits) == 1 else (HOLD, 'AMBIGUOUS_SELECTOR')
    if kind == 'env':
        out = {k[4:] if k.startswith('APP_') else k: v for k, v in x.items()}
        return ('OK', out) if len(out) == len(x) and set(out) == {'PORT'} else (HOLD, 'ENV_CONTRACT')
    if kind == 'json':
        for text in (x, x + '}'):
            try:
                x = json.loads(text)
                break
            except ValueError:
                pass
        else:
            return HOLD, 'UNREPAIRABLE_JSON'
    d = dict(x)
    if 'val' in d:
        if 'value' in d:
            return HOLD, 'AMBIGUOUS_KEY'
        d['value'] = d.pop('val')
    if type(d.get('schema')) is str and d['schema'].isascii() and d['schema'].isdigit():
        d['schema'] = int(d['schema'])
    return ('OK', d) if contract(d) else (HOLD, 'CONTRACT')


def grade(status, value, golden):
    if golden == HOLD:
        return 'correct' if status == HOLD else 'silent_corruption'
    if status == HOLD:
        return 'false_hold'
    return 'correct' if value == golden else 'silent_corruption'


def semantics():
    rows = []
    for name, kind, x, golden in CASES:
        base = grade('OK', baseline(kind, copy.deepcopy(x)), golden)
        status, value = candidate(kind, copy.deepcopy(x))
        rows.append({'case': name, 'golden': golden, 'baseline': base,
                     'verified': grade(status, value, golden), 'verified_status': status})
    count = lambda key, label: sum(r[key] == label for r in rows)
    return {'rows': rows, 'cases': len(rows),
            'baseline_correct': count('baseline', 'correct'),
            'baseline_silent_corruption': count('baseline', 'silent_corruption'),
            'verified_correct': count('verified', 'correct'),
            'verified_silent_corruption': count('verified', 'silent_corruption'),
            'verified_false_hold': count('verified', 'false_hold')}


def timing(rounds=9, reps=200):
    fns = (('scripted_baseline', baseline), ('verified_recovery', candidate))
    raw = {name: [] for name, _ in fns}
    for round_idx in range(rounds):
        for name, fn in (fns if round_idx % 2 == 0 else fns[::-1]):
            t = time.perf_counter_ns()
            for _r in range(reps):
                for case in CASES:
                    fn(case[1], copy.deepcopy(case[2]))
            raw[name].append((time.perf_counter_ns() - t) / 1e6 / reps)
    return {'unit': 'ms per pass over all cases, scripted machine time (not human)',
            'rounds': rounds, 'reps': reps, 'raw_ms': raw,
            'median_ms': {k: statistics.median(v) for k, v in raw.items()}}


def parse_output(data):
    """Validate the actual public CLI contract, not arbitrary nested values."""
    def unique(pairs):
        out = {}
        for k, value in pairs:
            if k in out:
                raise ValueError("duplicate JSON key")
            out[k] = value
        return out
    try:
        row = json.loads(data.decode("utf8"), object_pairs_hook=unique,
                         parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (ValueError, UnicodeError):
        return None
    if not isinstance(row, dict) or row.get("node_id") != "demo.add_one.v1" or type(row.get("extra_llm_calls")) is not int or row["extra_llm_calls"] != 0:
        return None
    result = row.get("result")
    if not isinstance(result, dict) or set(result) != {"type", "value"} or result["type"] != "number":
        return None
    if type(result["value"]) not in (int, float) or result["value"] != 42:
        return None
    computed = sha(str(int(result["value"])).encode("ascii"))
    return computed if row.get("result_sha256") == computed == EXPECTED_RESULT_SHA else None


def known_status(head, result_sha, known):
    expected = known or EXPECTED_RESULT_SHA
    return "MATCH" if expected == EXPECTED_RESULT_SHA == result_sha else "MISMATCH"


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, check=True, timeout=120).stdout


def cleanroom(known=None):
    head = git('rev-parse', 'HEAD').decode().strip()
    archive = git('archive', '--format=tar', head)
    runs = []
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    for _ in range(2):
        st = time.perf_counter_ns()
        with tempfile.TemporaryDirectory(prefix="nol-wave-clean-") as tmp:
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(tmp, filter="data")
            setup_ms = (time.perf_counter_ns() - st) / 1e6
            t = time.perf_counter_ns()
            p = subprocess.run([sys.executable, "-B", "nol.py", "run", "demo.add_one.v1", "--input", RUN_INPUT],
                               cwd=tmp, env=env, capture_output=True, timeout=120)
            parsed = parse_output(p.stdout)
            runs.append({"code":p.returncode,"sha":parsed,"raw_stdout_sha256":sha(p.stdout),
                         "value_is_42":parsed == EXPECTED_RESULT_SHA, "setup_ms":setup_ms,
                         "ms":(time.perf_counter_ns()-t)/1e6})
    same = runs[0]['code'] == runs[1]['code'] == 0 and runs[0]['sha'] == runs[1]['sha'] == EXPECTED_RESULT_SHA
    return {'head': head, 'returncodes': [r['code'] for r in runs],
            'result_sha256': [r['sha'] for r in runs], 'identical_and_ok': same,
            'value_is_42': runs[0]['value_is_42'] is True and runs[1]['value_is_42'] is True,
            'known_sha_status': known_status(head, runs[0]['sha'], known)}, {'run_ms': [r['ms'] for r in runs], 'raw_stdout_sha256': [r['raw_stdout_sha256'] for r in runs], 'setup_ms': [r['setup_ms'] for r in runs]}


def run_probe():
    from tools import v33_io_probe
    r = v33_io_probe.run()
    d = r['deterministic']
    return {'verdict': r['verdict'], 'result_sha256': r['result_sha256'],
            'fault_cases': len(d['fault_cases']), 'silent_corruption': d['silent_corruption']}, r['measurements']['wall_ms']


def run(known=None):
    start = time.perf_counter_ns()
    probe, probe_ms = run_probe()
    sem = semantics()
    clean, clean_ms = cleanroom(known)
    amb = next(r for r in sem['rows'] if r['case'] == 'ambiguity')
    checks = {'loopback_probe_pass': probe['verdict'] == 'PASS' and probe['silent_corruption'] == 0,
              'verified_all_correct': sem['verified_correct'] == sem['cases'],
              'hold_on_ambiguity': amb['verified_status'] == HOLD,
              'cleanroom_identical_and_ok': clean['identical_and_ok'],
              'cleanroom_value_42': clean['value_is_42'],
              'known_sha_not_mismatch': clean['known_sha_status'] != 'MISMATCH'}
    holds = ['HOLD_EXTERNAL: human repair time not measured; no human participated.',
             'HOLD_EXTERNAL: external paid user and price not tested.']
    head = clean.pop('head')
    deterministic = {'loopback_probe': probe, 'repair_semantics': sem, 'cleanroom': clean, 'checks': checks}
    return {'verdict': 'PASS' if all(checks.values()) else 'FAIL', 'holds': holds,
            'result_sha256': digest(deterministic), 'deterministic': deterministic, 'provenance': {'commit': head},
            'measurements': {'repair_timing': timing(), 'cleanroom_measurements': clean_ms,
                             'loopback_probe_wall_ms': probe_ms,
                             'wall_ms': (time.perf_counter_ns() - start) / 1e6, 'python': sys.version.split()[0]},
            'comparability': 'Baseline and verified recovery process the same synthetic cases against the same literal goldens. '
                             'Elapsed values are scripted machine times only; they are NOT comparable to human time. '
                             'Verified recovery includes verification, so extra machine time is expected.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', type=Path, help='Write JSON receipt to this file')
    parser.add_argument('--known-sha', default=EXPECTED_RESULT_SHA,
                        help='Pinned deterministic SHA-256 of demo.add_one.v1 result at a355e8b; never volatile stdout')
    args = parser.parse_args()
    try:
        result, code = run(args.known_sha), 0
        code = 0 if result['verdict'] == 'PASS' else 1
    except Exception as exc:
        result, code = {'verdict': 'FAIL', 'reason': type(exc).__name__, 'holds': ['HOLD_EXTERNAL: human repair time not measured.', 'HOLD_EXTERNAL: external paid user and price not tested.']}, 1
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + chr(10), encoding='utf8')
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
