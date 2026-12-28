# Hashnode — proposed owner-reviewed technical article
Review all facts/code on the final release. Keep this focused on a technical idea, not mass promotional content. Suggested tags: opensource, testing, programming, ai. AI-assisted draft; retain disclosure after actual review.

## Why I started testing AI-built tasks across four languages

I was using AI to help build software, and I kept running into the same problem. An answer looked finished, but the next time I asked for the same thing, the system had to figure it out again.

My experiment is called NOL-EATER. One part of it is simple: make a small task reusable, describe its inputs and output, then check it independently.

### What I actually tested

The v1.0 core contains 13 bounded decision nodes. The implementations in Python, JavaScript, Rust and C++ are tested on the same synthetic fixtures. The verified matrix is 52/52 at the reviewed commit: 13 fixtures × four languages. Windows runs covered Python/JS/Rust, Linux runs covered Python/JS/C++. I am not claiming every backend on each host. Each result has a SHA-256 computed from its canonical output JSON. Matching hashes are useful evidence here, because numeric formatting, ordering and normalization can otherwise hide small differences.

For example, a calendar overlap check compares timezone-aware intervals, and an exact duplicate is not the same thing as a different appointment that happens to have the same title. A mail filter needs a clear reason for each accept or reject. A proposed chat row is a draft plan, not evidence that it was sent.

Try an included fixture:

```sh
python3 ./nol.py run calendar.event_check.v1 --input "$(cat fixtures/automation_secondary/calendar.event_check.v1.json)"
```

### A real workflow to test: repeated video preparation

A traditional editor + AI workflow may ask the model again for FFmpeg, subtitle changes, contact details and checks on video frames. The reuse experiment is to build one six-node chain, change inputs, and run it again. The first chain requires actual setup and validation. I do not have a controlled VS Code comparison or a measured break-even number for video 2, 10 or 50. Same SHA on identical-input replay does not mean different videos should produce identical outputs.

### Choosing when to ask another model

The existing planner gives verified nodes first preference. For a new task it can evaluate a safe direct route or official coding CLI against explicit permission, capability, authentication, quota and cost evidence. Unknown evidence should block a dispatch, not turn into an invented success. The four-language fixture runs are independent software runtimes; they are not evidence of simultaneous calls to four live AI providers.

### What I learned

The useful part is not a claim that a hash solves correctness. The useful part is that independent implementations have something concrete to disagree about. An invalid input should be rejected, and a missing fact should stay unknown. The deterministic part can run again without asking an LLM to rediscover the logic.

The scope is bounded: fixture agreement is not proof of all inputs, all platforms or a complete GUI. I want to find the next failing input, not just make a bigger demo.

The source and reproduction steps: <VERIFIED_V1_0_RELEASE_URL>

*This article was prepared with AI assistance and reviewed by the project builder before publication.*


### Verified launch-demo evidence (owner review)
- 24-second 1080p30 launch demo rendered in 8.718 seconds via the existing NOL local geometry host bridge, zero extra runtime LLM calls; fully decoded and download SHA-256 matched. Separate from the operator-reported 44.85-second six-node same-input replay with no independent raw receipt or controlled VS Code comparison. 2/10/50 repeat scenarios are illustrative, not measured costs.
- Latest 52/52 matrix spans two hosts, not four native lanes on one host. Real UTF-8 orchestrator correction verified: Windows Python/JS/Rust 13/13 and Linux Python/JS/C++ 13/13. 0.150 ms node and 109.6 ms complete CLI process refer to a synthetic fixture.
