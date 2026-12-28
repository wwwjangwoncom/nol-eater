# Radial unified preview - isolated and recorded
Combines exact a736c151 radial camera with prior 18b8bb9 model projection,
using the already existing same RegistryLodIndex/SHA engine (unchanged).
Recorded 3rd preview fixture contains 40 registry definitions; unified b47
actual CLI list includes 59, so the screenshot does NOT represent all 59.
Re-export current registry via nol_start.py list --all and replace only the
registry member of registry_preview_fixture.json, then regenerate the local
resource redaction with the matching fixture. Keep verified demo receipt and
plugin fixture unchanged. No private manifest is committed.
Recorded graph is 110 nodes: 40 registry, 2 plugin, 4 provider, 32 model,
32 redacted resource references. Resource result had 72 nodes, of which 40
aliased existing registry IDs (de-duplicated). 54 actual source relations:
32 catalog containment, 21 resource reference containment, 1 verified local
synthetic plugin execution. No actual remote execution or attachment edge.
Resource names, private IDs and paths are not shown. The generic redactor
consumes the sealed resource-index result, not raw credentials or file names.
Overview visual spokes are not execution. Actual and synthetic label scopes
are kept distinct. UI has no network/provider calls beyond local files.
Official CLI source attempt Hydrogen High returned print_timeout, no usable
response and completion uncertain: no retry. Earlier actual Neon Low
generated model projection reused exactly, plus existing radial source.
Independent Chromium 12/12, total 110, 31 domains, overview label overlap 0,
23 model containment and 21 resource reference edges, demo value 14.
100 overview calls DOM p95 0.7ms, not GPU FPS. Bench uses Node 24.23.0,
same synthetic fixtures plus exact 68 metadata nodes (actual 53 relation
edges). At upper bound 99,932+68=100,000. 1K coarse p95 increased 0.0676ms,
both 10K and 100K tested detail p95 did not increase; no claim all queries
faster. Exact original 1K/10K/100K index regression PASS. No runtime LLM.
See RADIAL-UNIFIED-BENCH.json and the two CLI receipt files.
