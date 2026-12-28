# Peerlist project update — proposed owner-reviewed draft
Use individual builder profile; verify the project is on that profile and mandatory name, cover, demo URL and release fields are complete. If the current project already exists, update it rather than launching a duplicate. A relaunch is conditional on Launchpad eligibility and the official schedule. No upvote solicitation.

**Name:** NOL-EATER v1.0

**Tagline:** Let AI click once too.

**Description:**

I wanted AI to stop reasoning through the same work every day. NOL-EATER makes a checked task into a reusable node with a clear input, output and result hash.

v1.0 has 13 core automation decision nodes, independently checked using the same fixtures in Python, JavaScript, Rust and C++ (52/52 language-fixture matrix across Windows and Linux, not every backend on both hosts). The deterministic runs need no additional LLM call. It includes an advisory route planner for choosing a verified node, safe direct task or eligible official coding CLI from supplied evidence. Live provider concurrency is not claimed. It is a local execution and verification tool, not an autonomous publishing service.

Try the source and included examples: <VERIFIED_V1_0_RELEASE_URL>

For example: instead of asking AI for FFmpeg, subtitles, contact and frame checks for each video, build the chain once and rerun it with new input. The first build still costs time, so repeated reuse is the thing to measure.

The feedback I most need: what input would break the contract? What evidence would make a node safe enough for you to reuse?

**Cover/demo:** Select only an actual release screenshot or verified reproducible demo. Do not use unverified video durations or fake UI.


### Verified launch-demo evidence (owner review)
- 24-second 1080p30 launch demo rendered in 8.718 seconds via the existing NOL local geometry host bridge, zero extra runtime LLM calls; fully decoded and download SHA-256 matched. Separate from the operator-reported 44.85-second six-node same-input replay with no independent raw receipt or controlled VS Code comparison. 2/10/50 repeat scenarios are illustrative, not measured costs.
- Latest 52/52 matrix spans two hosts, not four native lanes on one host. Real UTF-8 orchestrator correction verified: Windows Python/JS/Rust 13/13 and Linux Python/JS/C++ 13/13. 0.150 ms node and 109.6 ms complete CLI process refer to a synthetic fixture.
