# Historical audit boundary (V3.3)

Status: **HOLD, not PASS**. The previously required historical commits `b705c2e` and `468f69d` are not available in the clean public baseline `94d3d510599e05e7284f246d32aab0e5eca494cc`.

On 2026-12-30 the exact read-only `git cat-file -e '<ref>^{commit}'` checks returned exit 128 for both references in the new clone. A second existence-only scan of 105 known local NOL git checkouts found neither reference (0/105 each). No private commit, file content, or history was copied or published. An additional read-only `git bundle list-heads` scan of 44 local NOL bundle headers found neither hash among the advertised tips (44 readable, 0 failures). That does not prove the objects are absent from bundle ancestry or remote/offline backups; the contents remain unverified. A manifest claiming result hashes for an unavailable commit would fabricate evidence.

The dispatch-only [historical audit](../.github/workflows/historical-audit.yml) is byte-for-byte unchanged. It retains the original strict gates and exit 2 for missing mandatory proof. The three current-public OS jobs only certify their explicitly selected current gates. Neither their artifacts nor a published summary are a substitute for strict historical proof.

Owners who recover exact originals from a legitimate backup should review provenance, redistribution rights, all history/blobs for secrets and private data, and reproducibility before considering public evidence. Do not publish private history. If the source cannot be safely redistributed, retain the HOLD and document that limitation. Existing published old receipts cannot certify a newly executed gate.

Reproduce the availability check (read-only):
```sh
git cat-file -e 'b705c2e^{commit}'; git cat-file -e '468f69d^{commit}'
```
