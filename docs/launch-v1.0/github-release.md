# GitHub release — proposed owner-reviewed draft
**Title:** NOL-EATER v1.0 — Let AI click once too.

**Body (publish only after verified v1.0 tag and source readback):**

I kept getting annoyed that AI had to reason through the same little tasks again. So I built a place where a checked task can become a reusable node.

NOL-EATER v1.0 is the first release of that idea. Think once. Reuse deterministically. Let AI click once too.

The concrete use case is video preparation. A normal editor + AI workflow may prompt for FFmpeg, subtitle edits, contact checks and frame checks again for each new video. Instead, the goal is to make those a six-node chain once and swap the inputs. This has an up-front setup and verification cost, and no controlled per-video cost comparison has been measured.

What works in this release:
- 13 core automation decision nodes, including mail filtering, calendar checks, change detection, shipment evidence and draft preparation.
- Independent implementations in Python, JavaScript, Rust and C++, checked against the same synthetic fixtures and canonical result SHA-256. The verified four-language matrix is 52/52 (13 × 4); Windows runs covered Python/JS/Rust, Linux runs covered Python/JS/C++. Windows C++ and Linux Rust are not claimed in this matrix.
- A local route planner prefers an already verified node; otherwise it evaluates a direct task or eligible official coding CLI against supplied authorization, requirements, auth/quota/cost evidence. Unknown evidence holds. The planner does not promise live parallel LLM requests.
- Local CLI execution of the deterministic nodes without additional runtime LLM calls. The decision nodes calculate over supplied data; they do not independently authenticate mail, calendars, chats or supply-chain facts, and they do not publish or send anything.

Try the Python CLI with the included fixtures (POSIX shell; see README for Windows):

```sh
git clone https://github.com/wwwjangwoncom/nol-eater.git
cd nol-eater
git checkout v1.0
python3 ./nol.py list --automation
python3 ./nol.py run calendar.event_check.v1 --input "$(cat fixtures/automation_secondary/calendar.event_check.v1.json)"
```

The test fixtures and receipts matter more to me than a big claim about AI. If a node returns the wrong result, I want to reproduce that exact case and fix it.

This release does not prove every input is equivalent across languages, that the full desktop app works everywhere, or that all AI costs disappear. Read the source and test evidence for the supported scope. Native backends need their documented build tools.

Source and test evidence: <VERIFIED_V1_0_RELEASE_URL>

---
**Owner preflight:** Verify tag target, assets, checks and release settings. Remove any unsupported sentence or command. Do not mark a prerelease as stable if packaging gates remain unsupported. No binaries or media links until bytes and licensing are checked.


### Verified launch-demo evidence (owner review)
- 24-second 1080p30 launch demo rendered in 8.718 seconds via the existing NOL local geometry host bridge, zero extra runtime LLM calls; fully decoded and download SHA-256 matched. Separate from the operator-reported 44.85-second six-node same-input replay with no independent raw receipt or controlled VS Code comparison. 2/10/50 repeat scenarios are illustrative, not measured costs.
- Latest 52/52 matrix spans two hosts, not four native lanes on one host. Real UTF-8 orchestrator correction verified: Windows Python/JS/Rust 13/13 and Linux Python/JS/C++ 13/13. 0.150 ms node and 109.6 ms complete CLI process refer to a synthetic fixture.
