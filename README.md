# NOL-EATER · selfhost 03b

**Think once. Reuse deterministically. Catch silent bugs before they ship.**

[Public challenge](LEADERBOARD.md) · Permanent credits open for the first verified entry.

## Honest Limits

- The replay worker tests trusted in-memory JS graphs and generated media. POST /api/bundle/verify provides no general sandbox or arbitrary-code safety guarantee. External state, imports and real I/O are outside this test.
- Seven showcase examples measure replay latency only. Neither the entire IDE nor AI bills inherit these ratios. Shortest JS used fewer tokens in part of an earlier single-task comparison. No paid AI billing, native OS picker, completed download or live Bevy game was verified.
- Trace collection and filtering are linear. Localization assumes one persistent, non-cancelling deficit in a linear chain and a later correction can hide it. A candidate is reported `verified` only when an isolated faulty replay, a single-slot ablation, and two baseline replays restore the full semantic trace and final result; two-slot deficits, compensating changes, no fault, truncated traces and non-reproducible replays return `inconclusive` with a null id. That is evidence for this deterministic fixture, not universal causal proof. Post-localization verification — thanks to Mahmoud Angelović on Dev.to.
- Run 8 historical coverage has 634 raw entries and 571 unique entries. A_native (native_nol) has 7 raw. A_foreign_js (sandbox_foreign_js) has 169 raw and 154 unique. The generic Rust path still has 392 unsupported cases. These counts are separate from the seven showcase examples.
- The runner checks the grader hash and prior evidence file. It does not rerun the grader or the full 56-test suite. The native isolation test runs only with the matching local binary.

## 30-second start

This repository holds the 03b source and evidence tree (`src/`, `NOL_TASK/`, `projects/`) together with the launch kit. Run from the repository root with Node 24. No account or API key is needed.

```sh
node bench.mjs
```

Read [the receipt](RESULTS.md) and [raw samples](results.json). A failed assertion stops the run. Use only the output of a successful run. The original handoff commit alone lacks untracked inputs.

![30-second replay of the included results](demo.gif)

For interactive playback run `python -m http.server 8080 --bind 127.0.0.1 --directory .` from the repository root. Open http://127.0.0.1:8080/demo-split/ and press Play. The GIF is a fixed rendering of the included receipt. The HTML reloads your results. Playback stretches the recorded phases for readability.

## What changed?

1. Change a shared chart color. NOL_TASK/impact_benchmark.mjs exercises the same verification worker as the endpoint, without HTTP or UI overhead. Two warm workers alternate order and roles across 12 edits. Four of seven examples run. All seven output fingerprints must match full replay. Restoring the original reuses all seven within the session. Zero additional model calls. The two cold samples are separate.
2. Shorten each of 25 slots from 16 ticks to 12 in memory. The old project returns 100% buildings cleared at tick 300 of 400. The current aggregation checks progress. The coverage test accepts 300 and rejects 301 and 400. Separately, geo_native.mjs uses a WeakMap per universe to prevent plan collisions. Windows branch testing checks 12 universes across four rounds.
3. NOL_TASK/trace_localize.mjs injects one missing tick at each position in turn. Only recorded cursors guide diagnosis. After bounded bisection (at most 5 probes), the candidate must pass an isolated replay check: the faulty run is reproduced on a cloned snapshot, only that slot is restored, and the full semantic trace and final result must match the baseline twice. Otherwise it returns `inconclusive` with a null id instead of naming a slot. The harness checks the answer against the injected position, undoes each edit, checks addresses and compares final output: 25/25 single-deficit cases verified, 6/6 compound, compensating or incomplete traces expected `inconclusive`.

The historical WebView2 sample used DataTransfer in a temporary copy. It is a single UI observation. The hypothetical USD example uses a made-up rate for arithmetic only. Local compute and electricity are unpriced.

## The game behind the bug: Mammoth Strike

**Mammoth Strike** is a 3D city-smashing game heading to Steam. NOL-EATER grew out of building it across Antigravity, Codex, GPT, and Gemini. You are a woolly mammoth that grows past 27 m, leads up to five calves, and brings down Tokyo one building at a time. *EXTINCTION WAS A SAFETY MEASURE.*

The 400-tick battle simulation in this repository is that game's constellation edition: [`projects/mammoth_strike_constellation.nolproj`](projects/mammoth_strike_constellation.nolproj) keeps its state in 25 tick slots of 16 ticks each. Shorten the slots and the old run still reports 100% of buildings cleared at tick 300 of 400. That silent skip is the case `NOL_INCOMPLETE_TICKS` now rejects.

| | |
|:---:|:---:|
| ![Mammoth Strike title screen: EXTINCTION WAS A SAFETY MEASURE.](docs/mammoth-strike/01-title-tokyo-snow.jpg) | ![27.4 m Snow mammoth smashing through Tokyo: ROAR! Houses shaken: 13, thrown: 24](docs/mammoth-strike/02-tokyo-27m-rampage.jpg) |
| Title screen — Snow mammoth and calves, Tokyo | 27.4 m, 3161% power, 5/5 calves — ROAR! Houses shaken: 13, thrown: 24 |
| ![Stage 7 Tokyo briefing: Here they built toys that look like me. I will show them the real thing.](docs/mammoth-strike/03-stage7-tokyo-briefing.jpg) | ![Mini games menu, 5 of 8 found](docs/mammoth-strike/04-minigames.jpg) |
| 7. Tokyo — "Here they built toys that look like me. I will show them the real thing." | Mini games — 5 of 8 found |

Screenshots are from the current Windows build. **Steam page coming soon.**
