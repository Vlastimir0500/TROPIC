# Audit of the earlier study

Baseline commit `f72e1fb`, measurement code tag `campaign-v1`, raw data tag `baseline-data`. TROPIC was developed on a branch that has since been fast-forwarded into `main`.

| Question | Answer | Evidence |
|---|---|---|
| Did all 159 runs complete? | Yes. 159 of 159 accepted. | `data/raw/schedule.jsonl` |
| Did runs fail or have to be repeated? | One. `builds/serial_run_03` ran while the laptop was on battery; it was set aside and repeated. No process crashed. | same file; `data/raw/power_changed` |
| Do the tests pass in debug and release builds? | See `reports/VERIFICATION.json` for the final code. One timing test was unreliable and, in debug builds, rested on a false premise; both were corrected (B14, B15). | `logs/final/` |
| Do functional tests pass on Windows and WSL? | See `reports/VERIFICATION.json`. WSL runs on the same processor and is not independent hardware. | `logs/final/`, `logs/wsl_build.log` |
| Do Rust and Python agree? | Yes. About 96 000 recomputed values, no mismatch beyond rounding. | `results/validation.json` |
| Are earlier measurements reproducible? | Between processes of this campaign, yes. The figures supplied from before this project are not, with one exception; see below. | `results/claims.json` |
| Do earlier speed-up claims survive? | The 3.16-fold concurrency figure survives as a direction, not as a number: 2.48 (1.54-4.00) in the controlled test, and 3.96 (2.58-6.06) in the older engineering experiment. It is thread handling, not cryptography. | `results/tropic/factorial.json`, `results/engineering.csv` |

## The four figures supplied from an earlier investigation

Primary implementations, operation only, 15 processes.

| Claim | Supplied | Measured | Verdict |
|---|---|---|---|
| Falcon-512 verification | 8.9 us | 29.8 us (PQClean AVX2) | not reproduced |
| Ed25519 verification | 44 us | 26.1 us (ed25519-dalek) | not reproduced |
| Ed25519 time / Falcon-512 time | 4.9 | 0.87 | not reproduced |
| Falcon-512 / Ed25519 public key plus signature | 16.3 | 16.2 | reproduced |

The ratio near 4.9 appears only if a slow Ed25519 build (AWS-LC on Windows) is paired with the fastest Falcon code (fn-dsa): 4.7 including parsing. With fn-dsa alone Falcon verifies in 7.6 us. **The ratio describes a choice of libraries, not the two algorithms.** It should not be quoted without naming both libraries.

## What was not done

* The Criterion cross-check (`cargo bench`) and the timing runs under WSL were not repeated on the final code.
* The separate report on the earlier benchmark was not finished. Its draft is in `reports/superseded_draft/`, because the project was narrowed to one deliverable. Its data and analysis remain in `data/raw` and `results/`.
