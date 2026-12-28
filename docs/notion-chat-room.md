# notion.chat_room.v1 (offline)
The Python and JS node implementations operate on explicitly provided sanitized room snapshots. No Notion API call, external posting or runtime LLM occurs. The runtime scope is an authorized data_source_id, never a baked-in database ID. The caller must verify actual database property names/types, independently retrieve **all** returned pages and preserve the cursor and seen map atomically after handling changes. When re-reading inclusive time boundaries, use the canonical UTC millisecond time plus the lexicographic page ID to break ties. Older records at/before cursor are skipped; use a full rescan if recovering from incomplete pagination or late data.

* poll: rows, cursor (null or last_edited_time/page_id), speakers, optional seen map (page_id -> last_edited_time). Returns only new/edited records strictly after cursor, deterministic cursor, seen map, quiet and should_fire. A dedicated CLI adapter should use exit 1 for a successful quiet poll, exit 2 for invalid input, existing normal output unchanged otherwise.
* post: entry, speakers, data_source_id, seen_hashes. Speaker and assignee must be in runtime allowed speakers; type/status supported by node. A scoped canonical hash guards duplicate posts. The returned Notion JSON row is a proposed payload only. The caller must verify scope and real property schema (Message, Speaker, Type, Status, Timestamp, Detail, Link, Dedup, optional Assignee) before any authorized write. Reconcile actual remote dedup hashes before submitting and verify resulting page ID.
* status: rows, speakers, optional recent_limit. Lists pending instructions, counts by assignee, recent activity with bounded length.
* Fixtures use synthetic source IDs and names. Run python+Node parity tests with `python3 -m unittest discover -s src/tests -p test_notion_chat_room.py`.

Actual CLI syntax after source pin registration:
`python3 ./nol.py run notion.chat_room.v1 --input "$(cat fixtures/notion_chat_room/poll.json)"`
