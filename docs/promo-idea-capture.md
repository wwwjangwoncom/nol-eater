# Explicit approved promo idea capture

`promo.idea_capture.v1` assembles a **draft-only** versioned update. It never reads conversations, paths, accounts, or files; supplied strings are processed locally. Explicit boolean `approved:true` is mandatory and is caller-attested approval for draft text only, never publication. The input has exactly:

- `idea:{ko,en}`: bilingual plain-text slogan, max 240 Unicode codepoints each, no embedded links, account handles, script/path/markup or secret-shaped labels.
- `artifacts:{brand_voice_md,readme_md,profile_draft_md,promo_pack}`: three supplied Markdown drafts (max 32768 codepoints each) and a typed pack `{schema:"nol-promo-pack/1",version:0,ideas:[]}`. No arbitrary path accepted.
- `change_log:[]`: sequential versioned history, validated against pack IDs and versions.

The stable idea ID is `idea-` plus SHA-256 of canonical normalized NFC bilingual JSON. Missing slogan text is appended without overwriting existing bytes; present text/idea is not duplicated. Each meaningful update advances the version and adds one ordered change record. A duplicate replay on updated data returns unchanged with the same version. The change manifest compares raw UTF-8 text SHA or canonical normalized JSON SHA for each fixed artifact and history. `written`, `published` and `external_actions` explicitly false/zero. A separate authorized executor must inspect and apply any proposed file edits or public profile changes.

```sh
python3 nol.py run promo.idea_capture.v1 --input "$(cat fixtures/promo_idea_capture/synthetic.json)"
node nol.mjs run promo.idea_capture.v1 --input "$(cat fixtures/promo_idea_capture/synthetic.json)"
python3 src/tests/test_promo_idea_capture.py
```

Synthetic fixture outer result SHA-256: `9b3a43abef76b09b2441f37e39c8c78174cfe282218bb2869480a4cbe9ab7bf3`. Python/JS actual CLI 19 contract checks, 38 calls, identical result/value hash; duplicate/partial recovery, history/integrity, unauthorized and unsafe cases. Zero runtime LLM calls. The separately approved public slogan is in README and [brand voice](brand-voice.md); no profile, account, or external posting.
