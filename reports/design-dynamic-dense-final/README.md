# Dense LOD final independent replay

Reviewed arm_a 2993db7bc301ac5d64f2cd865a9fb7eb1aaed9c5 source (only LOD module raw SHA54aa8a30a4e30f4b92cedf846ce29b35e68a00c8932535ca80a6be2b87ba1cb4), independently checked dense path retains exact substring/domain and deterministic comparator. Own 5d78abe source, f689fa8c69c2b86de2ea03b6a75db1a0151ea346 reviewed pin. Active profile 26eaeb4c0660b892f0af452efb709bdf52cfe7142304d6c5b8900173d8e98f12, 3/3 profile tests exit0.

Original unchanged `python -B tests/test_v31_repair_capture.py` exit0: desktop 2-click343.995ms, desktop 1-click104.241ms, mobile 1-click78.867ms; all rerun SHA match, no external requests or page errors. Copies retained here, original generated files preserved. Original generated JSON SHA256 (Windows CRLF before LF normalization): 3a9db4ca91270d0474c95fa800333b38df9e9aa86cd195f8266ca8e7d4cec564. GIF SHA90da2f0991b2eceea25630643ac6e10e7da4f41a0206d3d7338e8ec1fdd8feeb.

45-state 5-width actual replay exit0 for behavioral scope: zero doc/nav overflow, 1823 confirmed opaque text AA samples, 1422 unresolved backgrounds; 30 states still have <24 CSS px SVG targets. 30.099s emulation, 144 cycles, one restored run hash; heap +3041480 B, peak11580240, DOM+4315, no forced GC, warning not leak pass. Full product HOLD. Proof SHA cebdf85d32e01c262d6551ef2a12997328f4aa26f8f00dc44f0c92ee9c528c2b.
