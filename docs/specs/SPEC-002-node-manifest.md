# SPEC-002 — Node Manifest and Content-Addressed Seal
Status: v1.0-rc proposed interoperable envelope. Existing NOL content addressing is implemented; the manifest seal is an additive reference implementation, not yet integrated with every GUI import.

## Representation
Each manifest has a permanent logical id, stable three-component version, language NOL/0.1, input/output contract strings, sorted unique transitive dependency addresses, source_address, source_sha256, seal_sha256. A logical ID is not a content address. The existing NOL engine address is exactly '@' + SHA-256(UTF-8("NOL/0.1\n" + source)); source_sha256 hashes the unmodified source string. Do not normalize line endings or omit whitespace on this address. This prefix is the historical address domain, not the language feature version.

The seal is SHA-256 of UTF-8("NOL/node-manifest/1\n" + canonical manifest without seal_sha256). Canonical JSON uses ECMAScript JSON serialization for scalar values, UTF-16 code-unit sorted object keys, preserved array order, no whitespace; only finite JSON values and valid Unicode, no duplicate keys or unsafe prototype keys. The reference accepts decoded JSON objects, so a transport MUST reject duplicate keys before decoding. Dependency addresses must match all resolved transitive dependencies, no extras, missing, cycles or mutated source. The external expected seal is required from an authenticated registry or trusted parent; a self-attested hash is integrity, not authenticity. SPEC-006 signs the seal. Version/port compatibility is SPEC-003.

## Verification
Validate JSON shape, exact fields, address and hex formats, independently recompute seal and source hash, resolve all dependencies through the actual NOL loader, compare addresses and expected seal. Reject before executing if any check fails. A manifest with a recomputed digest but a different trusted seal is rejected. A source hash is not evidence of functional correctness or signature/authority.

See schemas/SPEC-002.schema.json, examples/SPEC-002.json, tests/SPEC-002.test.mjs, reference/seal.mjs. Existing bundles use nol-address-bundle/1 and remain unchanged.
