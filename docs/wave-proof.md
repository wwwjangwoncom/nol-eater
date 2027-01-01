# Wave proof

Synthetic, public, loopback-only proof for NOL-EATER commit a355e8b. It adds `tools/wave_proof.py` and `tests/test_wave_proof.py` and changes no existing source.

## One-line commands

- Proof: `python -B tools/wave_proof.py --json out/wave-proof.json`
- Tests: `python -B tests/test_wave_proof.py`

No dependency install, no network beyond the inherited loopback fixture, no email, no API keys, no paid model. Targets Python 3.13 on Windows, Linux and macOS. It requires `git` on PATH.

## What is proved

1. **Loopback I/O proof.** It calls the existing `tools.v33_io_probe.run()` and does not duplicate it. It records the verdict, result SHA-256, fault-case count and silent-corruption count.
2. **Repair baseline on 7 synthetic drift cases.** These cover schema key, selector, env configuration, JSON missing brace, JSON truncated mid-value, type, and ambiguity.
   - *Scripted baseline:* a blind per-case script with no verification and no HOLD.
   - *Verified recovery:* a scripted repair plus a contract check, with HOLD on ambiguity or unsafe repair.
   - Both run the same cases against the same literal goldens, which are written in the test file independently of the repair code. Baseline is an intentionally unguarded fixture control, not a representative benchmark of every optimized manual workflow.
   - Expected result: the baseline silently corrupts the truncated-value and ambiguity cases. Verified recovery repairs 5 cases, returns HOLD on the other 2, and has 0 silent corruption.
3. **Cleanroom reproduction.** `git archive` of the exact current `HEAD` is extracted separately into two new `TemporaryDirectory` directories with an allowlisted system environment. In each it runs: `python -B nol.py run demo.add_one.v1 --input {"version":"1.0.0","value":41}`. It requires exit code 0 both times, identical deterministic result SHA-256 and the exact fixed correct numeric value 42 in the result object.
   - Only committed files are archived, so uncommitted work is not part of the cleanroom.
   - The deterministic result SHA is independently recomputed from canonical numeric 42, and pinned to the observed a355e8b value `73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049`. Both runs must return the correct node, numeric 42, exact semantic SHA and runtime LLM count 0. Raw stdout hashes and durations are evidence only; volatile output is not a deterministic equality contract. Future commits must preserve the known result; mismatch is FAIL.

## Deterministic vs measured

- `deterministic` holds semantic results only: grades, HOLD statuses, SHAs, return codes and checks. `result_sha256` covers only this section.
- `measurements` holds elapsed times only: repair timing medians over 9 rounds, cleanroom run times, probe wall time. They vary by CPU, filesystem and scheduler.

## Comparability

The baseline and the verified recovery are comparable as machine semantics on identical synthetic work. Their elapsed times are scripted machine time. They are not human time and are not comparable to human repair time. Verified recovery does extra verification, so it is expected to take somewhat longer.

## Measured machine vs unknown human/paid

| Item | Status |
|---|---|
| Scripted repair time, verified-recovery time | Measured on this machine |
| Cleanroom reproduction | Measured on this machine |
| Human repair time | HOLD_EXTERNAL (unknown, not measured) |
| External paid user, willingness to pay, price | HOLD_EXTERNAL (unknown, not tested) |
| Actual user test | Not performed |
| 5-minute installation on a bare OS | Not claimed and not tested |

## Pilot checklist (not yet done)

- [ ] Choose a real drift sample set from a volunteer, with their consent to use it.
- [ ] Time a human doing the same work with the same goldens; record it as human time, separate from scripted time.
- [ ] Run verified recovery on the same samples and compare the results with the goldens.
- [ ] Record every HOLD and who resolved it.
- [ ] Test installation on a bare OS separately, with a stopwatch, before any install-time claim.
- [ ] Reproduce the pinned a355e8b result SHA-256 in a genuinely independent environment.

## Pilot economics (hypotheses, not validated prices)

- Test a fixed-scope paid pilot at KRW 1.5M vs KRW 3M, with consenting independent participants. No offer or payment is made.
- Track consenting visitors, completed cleanroom successes, repeat verified reuse, qualified trial requests, actual contracts and settled payments with distinct denominators. Do not treat clicks or verbal interest as sales.
- Report human time measured with a stopwatch independently from machine time; only then compute cost saving using explicitly stated labor rates.

## User-approved payment requirements

No payment step is performed or implied. A paid pilot needs all of the following first:

- Explicit written approval from the user for each paid action.
- The approved amount and the payee stated up front.
- The approved scope of data shared with any external service.
- A separate approval for each new payment or external model call. Approval for one does not carry over to another.

## Limits

- All data is synthetic. Repairs are explicit fixture scripts, not generic schema inference.
- The cleanroom validates the precise demo.add_one.v1 result object, semantic SHA and zero runtime LLM calls. Invalid output fails.
- The loopback probe's own limitations apply.
