# Four dependency-free local gate nodes
Pure caller-supplied JSON in, deterministic decision JSON out. No service API, no token calls, no scheduler, no durable writes. Runtime caller owns state, authorization, source authenticity, and delivery. Commands from repository root:

```sh
python3 ./nol.py run notion.poll_diff.v1 --input "$(cat fixtures/automation_priority/notion.json)"
python3 ./nol.py run radar.metrics_diff.v1 --input "$(cat fixtures/automation_priority/radar.json)"
python3 ./nol.py run mail.triage_filter.v1 --input "$(cat fixtures/automation_priority/mail.json)"
python3 ./nol.py run slack.thread_diff.v1 --input "$(cat fixtures/automation_priority/slack.json)"
```

Expected canonical result_sha256:
- notion: a08428f8e34a3b8771907b97e21a7549c4cd710e39845598aad9f783a1c08a03
- radar: 69ed30789353f5ea4a8b8e0c25c834fad56bece470c5afffda46da7e1106c31e
- mail: 126ea48a39c5a09fdb55669dcc490957dd21abf5615f26990782c5d9cc324412
- slack: 6bcdf766ecefe9411c85c26fbdd65b2392248ef317860239d0bcdbcc886f13af

`python3 test-automation-priority.py`: 26 assertions/groups, 35 independent CLI invocations with an empty PATH. Actual replay exact. Module source pin SHA-256 04e693c8d8d61bb13120a63e7818f5dd84cc96b8c828bdb3d3a20338525a4455.

## Input contracts
- notion: rows {id,speaker,last_edited_time,title,status,detail}, seen ID-to-ISO map, speakers exact list. Selected speakers only, input-order changes, actual timezone-aware UTC comparisons. New IDs and strictly later versions only. Optional now_kst ISO +09:00 and rest boolean (default false). Opt-in 00:00–04:59:59 KST suppresses firing, **retains previous cursor** so changes are not lost. Caller commits next_seen only after successful handling.
- radar: prev/curr {github:{stars,forks,issues,watchers},hn_karma}, now_kst ISO +09:00, optional rest boolean. Non-negative safe integer counts; delta is signed. Positive-only notification; rest is opt-in.
- mail: messages {id,sender,subject,labels,is_reply}, important_senders and mute_keywords lists. An exact important address or explicit reply overrides all suppression. Domain case is normalized; local-part case and plus tags preserved rather than conflated. No-reply aliases, newsletter/promo labels or subject markers and subject mute keywords suppress other mail. Explicit reason on every returned message. Reject ambiguously formatted senders. Decision does not authenticate message origin.
- slack: messages {ts,user,text}, last_ts, self_user_id. Slack timestamps must be strings, compared with Decimal. Chronological new non-self messages only; highest valid cursor includes self; conflicting duplicates rejected. Caller commits next_last_ts only after handling. No API or persistence.

No private account identifiers, user names, real messages or credentials in checked-in fixtures. Invalid schema/JSON exits nonzero; robot callers must not interpret it as quiet.
