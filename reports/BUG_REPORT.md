# Bug report

Defects found in this project's own framework. Each has a guard that fails if the defect returns.

| ID | Defect | Effect | Fix | Guard |
|---|---|---|---|---|
| B1 | Timed threads were not pinned, and Windows applied execution-speed throttling (EcoQoS) to the background process | Times depended on which core and frequency the thread received | Pin, raise priority, opt out of throttling, record all three | `b1_cells_stay_on_the_pinned_core_with_throttling_disabled` |
| B2 | One signature was verified over and over | The branch predictor learns the data; data-dependent code (fn-dsa's hash-to-point and decoding) looks faster than it is | Rotate through 256 distinct signatures; report the size effect | `b2_default_fixture_uses_many_distinct_signatures` |
| B3 | A one-second set-up limit silently reduced the number of distinct inputs (92 instead of 256 in a debug build) | None in the recorded data; every cell stores its count | Limit applies only to SLH-DSA; count recorded | `b2_default_fixture_uses_many_distinct_signatures` |
| B4 | The output-schema test assumed the number of implementations available on Windows, and the WSL script hid the failure behind a pipe | Linux test failure not reported by the script's exit code | Count derived from the registry; `pipefail` in the script | `bench_output_schema` |
| B5 | The power source was not controlled. During the pilot the laptop switched to battery, where P-cores are limited to about 2.8 GHz | Pilot times up to 1.5 times longer | Orchestrator waits for mains, sets aside and repeats affected runs; battery measured as its own condition | `constant power source within every accepted run` |
| B6 | The stack-probe test demanded byte accuracy although the baseline subtraction is only good to about 0.5 KiB | False failure | Tolerance stated and tested | `probes_report_known_usage` |
| B7 | A calibration window could shrink to zero when one thread started late | Missing service times in the first TROPIC calibration | Window opens only when all threads are ready; calibration repeated | assertion in `together` (`src/bin/tropic.rs`) |
| B8 | The power guard of the TROPIC runner tested a dictionary for truth, which is always true | Battery runs would have been accepted; none occurred (checked against the schedule) | `mains()` reads the field | `mains` in `tropic/campaign.py` |
| B9 | Service times were calibrated with the link, recorder and writer cores idle | Development predictions 10-37 % too fast | Support cores poll during calibration, as in the pipeline; both variants are recorded | `support` field; `Calibration` reads only `support: true` |
| B10 | Calibration and runs heated the machine, so later measurements described another state than earlier ones | Same verification 39 to 79 us within 40 s of full load | Rest of one third of the CPU time used after each run | `rest` in `src/bin/tropic.rs` |
| B11 | Event simulation and recurrence broke ties between simultaneously free workers differently | Exact comparison failed on some random systems | One documented rule: lowest index first | `test_event_simulation_equals_recurrences_exactly` |
| B12 | The pairwise selection objective counted an interaction of a probe with itself, so its exact search and its heuristic disagreed and the search did not terminate | None in results; found by the unit test before any use | Diagonal set to zero | `test_selectors_against_enumeration` |
| B13 | The emulated link starts each transmission when the source thread returns from the previous one, not when it should have ended | About 1.2 us lost per transaction; delivered rate 97 % of the configured one in the median, 86 % at worst, in link-limited runs. Predictions were not corrected and are too optimistic there | **Not fixed**: the data were taken with it. Quantified in `results/tropic/link_overhead.json` and reported in the paper | `tropic/link_overhead.py` |
| B14 | Pipeline tests overlapped, and the pacing test used runs of 0.3 s with unpinned threads, of which 0.12-0.18 s were scored. One interruption of about 20 ms exceeded the 5 % tolerance | The pacing test failed in 8 of 8 overlapping and 1 of 8 separate runs on Windows, and in 20 of 20 under WSL. Runs of 2 s deliver 97-99 % under WSL. Clock error was excluded (0.05 %). Campaign runs are pinned and use six processes | Tests take a lock, runs last 2 s, the median of three is judged; tolerance unchanged | `alone` in `tests/pipeline.rs` |
| B15 | The pacing test assumed that verification is much faster than the emulated limit, which is false in a debug build (about 430 transactions per second) | The test failed in every debug run; no effect on data, which come from optimised builds | Debug builds test a tenth of the limits | `pacing_delivers_the_configured_limits` |

## Behaviour of third-party libraries

Not bugs in this project, and not reported upstream by it:

* On Windows, `pqcrypto-mldsa` 0.1.2 builds only portable ML-DSA code; its AVX2 code is disabled for that target. AWS-LC likewise leaves out its native ML-DSA and Curve25519 code on Windows. Neither says so at run time. A benchmark that names only the library would compare a portable ML-DSA with an optimised Falcon.
