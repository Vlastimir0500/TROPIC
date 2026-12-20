# TROPIC data

All files are raw output of the testbed or were frozen before the runs they refer to. Files are JSON lines: a `header` (seed, clock rate), one `run` per pipeline run with its configuration and outcome, and an `end` record that marks a complete process.

| Path | Content |
|---|---|
| `calibration/` | Isolated component times used by the Part I predictions |
| `development/` | Runs used to find programming errors; never used for scoring |
| `design_heldout.jsonl`, `predictions_heldout.json`, `groups_heldout.json` | Held-out configurations, frozen predictions and their grouping |
| `heldout/` | Part I evaluation, six processes |
| `factorial/` | Controlled test of the earlier 3.16-fold speed-up |
| `drift/` | Verification time under sustained load: first observation and repetitions |
| `plans_training/`, `training/` | Part II training epochs |
| `design_v2.json`, `plans_evaluation/` | Frozen state model, probe sets and evaluation plans |
| `evaluation/` | Part II evaluation, six processes |
| `schedule.jsonl` | Every process started, with seed, background load and acceptance |
| `superseded/` | Data that were discarded before any held-out run, kept for inspection |

Reasons for discarding: `calibration_v1_short_window`, a window could shrink to zero (bug B7); `calibration_v2_idle_support`, the supporting cores were idle (B9); `calibration_v3_unrested` and `development_unrested`, the machine heated up during the measurement (B10). See `reports/BUG_REPORT.md`.
