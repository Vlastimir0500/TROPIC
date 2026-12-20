# Test results

Written by `python reproduce.py check`.

| Check | Status | Detail |
|---|---|---|
| raw data complete: calibration | pass | 5 of 5 processes |
| raw data complete: heldout | pass | 6 of 6 processes |
| raw data complete: factorial | pass | 8 of 8 processes |
| raw data complete: training | pass | 3 of 3 processes |
| raw data complete: evaluation | pass | 6 of 6 processes |
| no wrong verdict in any pipeline run | pass | 65156640 transactions |
| schedule: rejected attempts | pass | 0 rejected of 47 attempts, including superseded campaigns |
| data/raw matches the redaction record | pass | 158 files |
| originals are in the Git history | pass | tag baseline-data |
| frozen files unchanged since tropic-v1-frozen | pass | data/tropic/calibration, data/tropic/design_heldout.jsonl, data/tropic/predictions_heldout.json |
| tropic-v1-frozen committed before the first heldout run | pass | 3 s earlier |
| frozen files unchanged since tropic-v2-frozen | pass | data/tropic/design_v2.json, data/tropic/plans_evaluation, tropic/evaluate_v2.py, tropic/state.py, tropic/select.py |
| tropic-v2-frozen committed before the first evaluation run | pass | 49 s earlier |
| H1 error recomputed from raw files | pass | 4.9661 %, n = 120 |
| part II error recomputed by another formula | pass | 4.3379 %, n = 432 |
| mathematical tests (Python) | pass | 11 passed |
| Rust tests, release, Windows | pass | 197 passed, 0 failed |
| Rust tests, debug, Windows | pass | 197 passed, 0 failed |
| Rust tests, release, Linux (WSL2) | pass | 197 passed, 0 failed |
| cargo fmt | pass |  |
| cargo clippy | pass |  |
| tropic.evaluate reproduces its stored result | pass | identical |
| tropic.factorial reproduces its stored result | pass | identical |
| tropic.evaluate_v2 reproduces its stored result | pass | identical |
| tropic.explore_v2 reproduces its stored result | pass | identical |
| tropic.link_overhead reproduces its stored result | pass | identical |
| every number in the documents has a source | pass | 126 numbers |
| README agrees with the results | pass | regenerated and compared |
| README links exist | pass | 31 links |
