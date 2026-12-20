# Corrections to earlier claims

| Earlier claim | Corrected statement | Evidence |
|---|---|---|
| Falcon-512 verifies in about 8.9 us | 29.8 us with PQClean (AVX2), 7.6 us with fn-dsa on a P-core of this laptop | `results/claims.json` |
| Ed25519 verifies in about 44 us | 26.1 us with ed25519-dalek, 55.8 us with AWS-LC on Windows | same |
| Falcon-512 verifies 4.9 times faster than Ed25519 | Not a property of the algorithms. Between 0.8 and 7.3 depending on the two libraries | same |
| Falcon-512 needs 16.3 times the bytes of Ed25519 | Confirmed: 16.2 | same |
| The revised benchmark made verification 3.16 times faster | Verification itself did not change. Persistent workers (1.99) and pinned threads (2.04) raised throughput. Controlled factor 2.48 (1.54-4.00) | `results/tropic/factorial.json` |
| Verification drifts from 39 to 79 us | True of one run. In repetitions the peak was 1.5 to 2.3 times the starting value, and the increase was not steady | `data/tropic/drift` |
| The pairwise graph objective is much worse (stated while the work was in progress) | By the model's own criterion, yes (3.3 times). On running pipelines the difference was 0.1 points (-0.7 to 1.0) | `results/tropic/v2_evaluation_verdicts.json` |
| The emulated link delivers the configured rate | It delivers 97 % in the median | `results/tropic/link_overhead.json` |
