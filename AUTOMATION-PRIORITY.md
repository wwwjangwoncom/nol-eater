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
- radar: c72ae3bdd7d8edf8d13a62cf373b8d63762333a92d68091b3030bc4aa1b001e7
- mail: 034cae8257011cacc24356ef5d6768f4520772fd91acf5859b0fead26c625472
- slack: 7470f4ee87fb101bf7d6a1333b2d58040ab67d7519e0010e9888c1d133fd2174

`python3 test-automation-priority.py`: 27 assertions/groups, 36 independent CLI invocations with an empty PATH. Actual replay exact. Module source pin SHA-256 ebe980b16a4c360e00320de22ab66887a57d00f6da44263466ef028d31b1db9c.

## Input contracts
- notion: rows {id,speaker,last_edited_time,title,status,detail}, seen ID-to-ISO map, speakers exact list. Selected speakers only, input-order changes, actual timezone-aware UTC comparisons. New IDs and strictly later versions only. Optional now_kst ISO +09:00 and rest boolean (default false). Opt-in 00:00–04:59:59 KST suppresses firing, **retains previous cursor** so changes are not lost. Caller commits next_seen only after successful handling.
- radar: prev/curr {github:{stars,forks,issues,watchers},hn_karma}, now_kst ISO +09:00, optional rest boolean. Non-negative safe integer counts; flat deltas are signed and increased uses simple metric names. Positive-only notification; rest is opt-in.
- mail: messages {id,sender,subject,labels,is_reply}, important_senders and mute_keywords lists. An exact important address or explicit reply overrides all suppression. Domain case is normalized; local-part case and plus tags preserved rather than conflated. Only important sender or explicit reply enters passed; every other message goes to blocked with a reason. No-reply and notification aliases, newsletter/promo labels or subject markers, and mute keywords in sender/subject/labels supply specific block reasons. Explicit reason on every returned message. Reject ambiguously formatted senders. Decision does not authenticate message origin.
- slack: messages {ts,user,text}, last_ts, self_user_id. Slack timestamps must be strings, compared with Decimal. Chronological new non-self messages in new_messages only; highest valid cursor includes self; conflicting duplicates rejected. Caller commits next_last_ts only after handling. No API or persistence.

No private account identifiers, user names, real messages or credentials in checked-in fixtures. Invalid schema/JSON exits nonzero; robot callers must not interpret it as quiet.
