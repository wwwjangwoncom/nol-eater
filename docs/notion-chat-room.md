# notion.chat_room.v1 (offline)
The Python and JS node implementations operate on explicitly provided sanitized room snapshots. No Notion API call, external posting or runtime LLM occurs. The runtime scope is an authorized data_source_id, never a baked-in database ID. The caller must verify actual database property names/types, independently retrieve **all** returned pages and preserve the cursor and seen map atomically after handling changes. When re-reading inclusive time boundaries, use the canonical UTC millisecond time plus the lexicographic page ID to break ties. Older records at/before cursor are skipped; use a full rescan if recovering from incomplete pagination or late data.

* poll: rows, cursor (null or last_edited_time/page_id), speakers, optional seen map (page_id -> last_edited_time). Returns only new/edited records strictly after cursor, deterministic cursor, seen map, quiet and should_fire. A dedicated CLI adapter should use exit 1 for a successful quiet poll, exit 2 for invalid input, existing normal output unchanged otherwise.
* post: entry, speakers, data_source_id, seen_hashes. Speaker and assignee must be in runtime allowed speakers; type/status supported by node. A scoped canonical hash guards duplicate posts. The returned Notion JSON row is a proposed payload only. The caller must verify scope and real property schema (Message, Speaker, Type, Status, Timestamp, Detail, Link, Dedup, optional Assignee) before any authorized write. Reconcile actual remote dedup hashes before submitting and verify resulting page ID.
* status: rows, speakers, optional recent_limit. Lists pending instructions, counts by assignee, recent activity with bounded length.
* Fixtures use synthetic source IDs and names. Run python+Node parity tests with `python3 -m unittest discover -s src/tests -p test_notion_chat_room.py`.

Actual CLI syntax after source pin registration:
`python3 ./nol.py run notion.chat_room.v1 --input "$(cat fixtures/notion_chat_room/poll.json)"`

## Explicit official Notion transport (Python sidecar)

The pure node and all pinned runtime lanes stay network-free. A separate opt-in
runner, `python3 src/cli/notion_chat_transport.py --source <uuid>`, reads one JSON
object from stdin. Only the official HTTPS origin is used, redirects and environment
proxies are disabled, and the API version is pinned to 2026-12-01. The operator must
supply `NOL_NOTION_ALLOWED_SOURCES` (comma-separated UUIDs, no spaces) and supply
`NOL_NOTION_TOKEN` via the platform's secure environment injection for actual reads
or writes. Never place the token in args, JSON, files, chat or logs. Share only the
intended Notion data source with the connection, with read access for poll/status;
add insert permission only for a designated posting operator. A database ID and a
data source ID are not interchangeable.

| stdin fields | Result |
|---|---|
| `op=poll, speakers, cursor[, seen]` | Complete bounded query using all pagination cursors, then the pure node's stable UTC/time+page-ID change detection. |
| `op=status, speakers[, recent_limit]` | Complete bounded query, then pending/recent summary. |
| `op=post, speakers, entry` | Offline preview. Return exact scoped dedup SHA and proposed payload, no token or HTTP needed. |
| Same post input plus CLI `--approve-sha256 <reviewed_sha> --journal <private_durable_sqlite_path>` | Exact approval, live data-source/property/option checks, remote dedup query, durable local claim, one create, then remote readback by dedup hash and page ID. |

Listen for quiet poll exit **1**, success **0**, hard failure **2**, partial unknown legacy diagnostic **3**, or acknowledged-only partial monitor **4**. Persist returned
cursor and seen map together only after upstream processing succeeds. Re-scan
with a null cursor and retained seen map for late records when appropriate. The
adapter fails closed on missing/malformed pages, duplicate IDs, cursor cycles,
Notion's incomplete marker, or more than 10,000 results (or 200 pagination requests).
Concurrent edits can affect remote pagination; queries are not an atomic Notion
snapshot. No follow-up text from Notion is automatically executed. Read operations
pace calls to roughly three per second per HTTP client and respect bounded
`Retry-After` on 429, including query POSTs which are semantically reads.
Create is never automatically retried, even on 429 or an ambiguous disconnect.

**Deployment limits:** Use one designated writer and shared private journal per
deployment (keep journal out of Git, on a local disk). The journal stores only
source ID, dedup hash and confirmed page ID. Notion does not make this custom
field a unique constraint; separate journals/users editing the source cannot be
globally serialized by the adapter. If a claim is unresolved, do not reset the
journal or retry until an operator reconciles in Notion. Archive/trash removal
is not exposed by this tool. The approval hash is an operator check, not a
password or an authorization signature: never expose the write CLI or its flags
to somebody who cannot authorize posting. Stdin preview/results may contain chat
content, so route output only to authorized consumers. Real tenant share settings,
schema drift, authentication and create/readback remain untested.

Official references: [query](https://developers.notion.com/reference/query-a-data-source),
[retrieve source](https://developers.notion.com/reference/retrieve-a-data-source),
[create page](https://developers.notion.com/reference/post-page),
and [limits](https://developers.notion.com/reference/request-limits).
Run all mock/previous parity tests:
`python3 -m unittest discover -s src/tests -p 'test_notion_chat*.py' -v`.

### Compatibility and recovery (review follow-up)

Poll/status do not require or query the `Dedup` property: an existing room without
this field remains readable if the other property names and types match. Posting
still refuses the request before any local claim or remote write unless a
`Dedup` rich-text property exists. A local journal alone cannot reliably discover
an ambiguous or earlier remote submission. Embedding an identifier in the
existing Detail text or page body would change approved content and is not an
automatic fallback. No schema changes are performed.

Blank or malformed required values without trustworthy provider provenance are
quarantined with row ID, field and bounded reason. A blank Assignee, or a schema
with no Assignee property, remains unassigned. Exact blank Timestamp is eligible
for the server-derived fallback below. Never invent a missing value or advance a
cursor after an incomplete snapshot. Remote queries and verification run
with no open local SQLite transaction; the local claim still serializes writers
using one shared journal after remote dedup lookup.

### Exact Korean aliases and connection preflight

The transport now maps the known room labels `메시지` (title), `링크` (url),
`상세` (rich_text), `상태` (select), `시각` (date), `유형` (select), and
`화자` (select) to the respective English canonical fields. Mixed exact English
and Korean labels can work; two labels for one canonical field, unknown
substitutions, or wrong required types fail closed. Dedup must be exactly
`Dedup` (rich_text) for posting. No Assignee alias beyond exact `Assignee` is
assumed. The offline approval preview uses canonical field names; approved live
posts map these same field values to the verified existing labels, not new fields.

`notion.connection_preflight.v1` is an opt-in deterministic sidecar helper and CLI
operation, not a new automatically network-enabled runtime lane. Invoke through
`python3 src/cli/notion_chat_transport.py --source <data-source-uuid>` with stdin
`{"op":"preflight"}`. Optionally supply `schema_snapshot` (the retrieved
data-source JSON), `capabilities` (read/insert booleans, caller's declared
evidence), and `speakers` (permitted speaker names, only for coverage check).
It reports allowlisted scope, **credential presence only**, schema mapping,
documented enum coverage and next action. It never instantiates the HTTPS client,
reads token content into the returned data, changes sharing/connection settings,
or asserts actual live permissions. The operator must use approved UI mechanisms
to share the specific source and create the Dedup field; the helper does not do
either. Verify live read permissions separately before an authorized post.

### Windows one-time credential enrollment

A separate secure launcher deliberately does not turn a credential into a pure
node input. The deterministic preflight remains available through the Notion
sidecar; the fixed, pinned multiplayer runtime registry is unchanged.

In an interactive **Windows console under the intended Windows login**, from the
project root, substitute the already user-approved data-source UUID:
```powershell
python src\cli\notion_secure_windows.py setup --source <approved-data-source-uuid>
python src\cli\notion_secure_windows.py status --source <approved-data-source-uuid>
```
The first command prompts once with terminal echo disabled. Paste the token only
there. Never paste it into chat, the command line, JSON, environment setup
commands or a file. The second command reports encrypted-file presence only.
`dry-run` has the same non-decrypting semantics. Enrollment refuses existing
credentials to avoid silently replacing access. A non-Windows host or redirected
stdin is rejected before token entry.

The wrapper obtains the Windows account's OS-known LocalAppData directory and
uses current-user DPAPI, with entropy bound to the exact source UUID; only
ciphertext goes into its per-source credential file outside the repository. The
same source has a private durable write journal. The adapter runs with a fixed
Python path and reduced child environment, passing the exact approved source and
decrypting only for actual poll/status or an exactly approved post (the
credential is never an argument). The standalone preflight and a post preview
can run without decrypting. `run` accepts the same one-JSON stdin contract as
the sidecar; only `--approve-sha256` on an approved post can authorize a create.
Approval, permissions, live source/share, and dedup checks remain in force.

A Windows login is the local security boundary: DPAPI is not protection against
malware under the same user or privileged process-memory access. This wrapper
clears mutable buffers and removes the token from the dedicated child-launch
environment, but cannot promise that managed-runtime immutable copies disappear
from memory instantly. No real credential or Notion request was used in tests.
The Linux suite exercises the policy and storage flow with synthetic bytes; an
additional Windows-only real DPAPI round-trip test checks only a synthetic token
and exact-source entropy, not any live credential.

```
python -m unittest discover -s src/tests -p "test_notion*.py" -v
```


### Legacy Timestamp and quarantine diagnostics

For a genuinely blank user-entered Timestamp (`date:null`), the transport may
use the Notion page's authoritative `created_time`, but only if both server
timestamps are valid and creation does not follow `last_edited_time`.
The fallback is not an observed user-entered timestamp: returned timestamp-bearing
rows carry `timestamp_provenance: notion_created_time_fallback`, and the transport
includes the original-null and fallback timestamp in a separate
`timestamp_fallbacks` list. Explicit malformed or missing Timestamp properties
do not receive a replacement. The room's pure poll ordering still uses only
server `last_edited_time` + page ID; valid server-created-time fallback rows
can progress through ordinary polling and become quiet after their checkpoint.
No legacy pages are edited and no provider-derived date is written back.

Rows with other invalid required content or inadequate server metadata are
quarantined. The adapter returns machine-readable **exit 3**, with
`snapshot_complete:false`, `automation_safe:false`, exact invalid page IDs
and reason codes. Status still shows the valid-row subset and marks counts partial.
Poll still exposes valid observations separately in `advisory_observed_changes`,
but normal `changes` is empty, `should_fire:false`, `checkpoint_safe:false`,
and the exact input cursor/seen are returned without advancement. Never dispatch
or checkpoint these advisory observations. Repairing a row allows the next
complete poll to return changes normally. Scope, pagination, identity and
network errors remain hard failures without partial data. Ordinary complete
non-legacy snapshots return the unchanged deterministic node output.


### Explicit quarantine acknowledgement for ongoing monitoring

A malformed row remains invalid and is never processed as a room instruction.
The diagnostic contains its verified page ID, authoritative last_edited_time
(when valid), field/reason and SHA-256 fingerprint bound to source, page ID,
exact edited time and provider property data. No raw malformed content is exposed.
For non-text Detail containing Notion mentions, only their bounded recognized
type placeholders are shown with display-only provenance; mention text, IDs
and links are not followed or converted into commands.

An operator may acknowledge the **exact currently observed fingerprint** with
a dedicated CLI flag; this is local monitoring state only, not a Notion page
update, completion, approval of the malformed instruction, or write permission.
The secure Windows launcher stores the metadata-only SQLite ledger in its
existing per-source private directory. Acknowledgements are accepted only when
the fingerprint matches the fresh verified snapshot:

```powershell
python src/cli/notion_secure_windows.py run --source <approved-source-uuid> --ack-quarantine-sha256 <reviewed-fingerprint>
```

Supply an ordinary poll/status JSON on stdin; repeat the flag for separately
reviewed rows. The adapter CLI can also use an explicitly selected local
--quarantine-ledger path. No ledger file is created by a read without a new
acknowledgement. No token is stored in the ledger. A changed edit time or even
changed properties in the same millisecond invalidates the prior fingerprint.

When every malformed revision is acknowledged, exit 4 means **known partial
monitor**, not full success or quiet. Diagnostics and partial count labels remain
visible. A poll can return valid changes with checkpoint_safe=true and
monitor_ready=true; acknowledged malformed rows never enter changes or seen.
Valid work still requires normal authorization and ticket deduplication.
If any unknown malformed revision exists, exit 3 applies: observations remain
advisory, no actions, no cursor/seen advancement. Repaired quarantined rows
with a strictly newer authoritative revision are recovered even behind the
previous cursor and deduplicated via seen; ambiguous same-time/regressed
revisions remain blocked. Preserve both local acknowledgement ledger and
caller cursor/seen; never silently acknowledge a future revision.

The Windows subprocess transport explicitly emits UTF-8 and tests close SQLite
connections even when assertions fail, avoiding CP949 decoding errors and
Windows locked temporary database cleanup.
