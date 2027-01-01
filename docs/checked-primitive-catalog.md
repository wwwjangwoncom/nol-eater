# Shared checked primitive catalog

The four versioned roles below are reusable by any registered local NOL graph, without generating project-specific wrapper code.

| Role | Input ports | Output port |
| --- | --- | --- |
| primitive.u32_compare.v1 | left, right: exact unsigned 32-bit integers | order: -1, 0, or 1 |
| primitive.u32_increment.v1 | value: exact unsigned 32-bit integer | incremented: integer |
| primitive.u32_multiply.v1 | left, right: exact unsigned 32-bit integers | product: integer |
| primitive.order_select_text.v1 | order: exact -1/0/1; lower, equal, higher: label strings | outcome: selected label |

Every role rejects unknown/missing/extra input keys. The integer domain is 0 through 4,294,967,295; bool and floating point values (including JSON 1.0) are not integers under this contract. Increment/multiply overflow fails closed. All three labels are checked, even an unselected arm. Each label is 1–80 Unicode characters, nonblank and printable under Python str.isprintable(); control/format/surrogate characters and non-printable separators are excluded.

The normal standalone CLI preserves exact integer JSON tokens only for these four explicit node IDs. Existing legacy number parsing is unchanged. All four roles share a pinned implementation; changing that source changes the source address for all four. They retain separate node IDs and contracts.

The semantic composer has explicit units u32.dimensionless.v1, order.enum.v1 and text.label.v1. A mismatched declared composer unit cannot form a compatible contract. The lower-level direct GraphIR still has number/string ports: it enforces the primitive value domain, but does not yet statically distinguish two semantic units with the same numeric wire type. That guarantee remains HOLD at the direct-IR boundary. No claim of generalized dimensional analysis.

Run the reproducible synthetic test:

    python -B tests/test_checked_primitives.py

The tests exercise actual graph-first operations, no text-parser round-trip, NOLG pack, exact source pin, repeated reuse, selective execution, malformed input and semantic composer units. First-use shared implementation and registry overhead is distinct from per-workflow graph size; there is no universal speed or code-size superiority claim.
