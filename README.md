# Post-quantum signature benchmarks and blockchain authentication cost

Preliminary research by Rattan Deep, University of Arizona, December 2026. Prepared for discussion with Professor Tony Yue Yu's cryptography research group. Not peer reviewed or endorsed, and not a Caltech publication.

The project measures Ed25519, ECDSA (secp256k1, P-256), Falcon, ML-DSA and SLH-DSA in several implementations under one harness, tests four earlier performance claims, and projects the cost of signatures on a ledger.

**Start here:** [`reports/PQC_Blockchain_Research_Report.pdf`](reports/PQC_Blockchain_Research_Report.pdf), then [`reports/MEETING_BRIEF.md`](reports/MEETING_BRIEF.md).

## Layout

| Path | Content |
|---|---|
| `src/schemes.rs` | One adapter per implementation; no primitive is modified |
| `src/harness.rs`, `platform.rs`, `memory.rs`, `stats.rs` | Timing, core control, allocation and stack probes, statistics |
| `src/model.rs` | Storage, bandwidth, block and CPU cost model |
| `src/harness_v0.rs` | The first harness, kept as the baseline for comparison |
| `src/bin/` | `bench`, `concurrent`, `memprobe`, `coldstart`, `engineering`, `analyze`, `model` |
| `benches/` | Criterion cross-check |
| `tests/` | Known-answer, functional, framework and regression tests; vectors with provenance |
| `config/` | Earlier claims, pre-registered design, model assumptions |
| `data/raw/` | Every timed sample, one file per process, and the run schedule |
| `results/` | Tables computed from raw data (`data/processed/` explains the split) |
| `figures/` | PDF, SVG, PNG and `MANIFEST.json` (dataset and hash behind each figure) |
| `scripts/` | Campaign runner, independent Python validation, figures, LaTeX tables, final checks |
| `reports/` | Report source and PDF, bug report, corrections, test results, meeting documents |

## Use

```powershell
pwsh ./run_all.ps1 -SkipBenchmarks   # tests, analysis, figures and PDF from the recorded data
pwsh ./run_all.ps1                   # everything, about two hours on an idle machine on mains power
./target/release/bench.exe --out x.jsonl --run 0 --seed 1 --imps falcon-512,ed25519 --ops verify,verify_wire
```

See [`REPRODUCE.md`](REPRODUCE.md) for requirements and [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) for the measurement method.

## Reading the numbers

* Latencies describe particular library versions on one laptop. They do not rank algorithms in general.
* `verify` starts from parsed inputs; `verify_wire` starts from bytes and is the figure to compare between libraries.
* Storage, bandwidth and block figures are projections from a model. No blockchain was run.
* Falcon is not yet a NIST standard, and the FN-DSA rows follow a library author's guess at a future draft.
* This is benchmark code. Do not use the adapters in production.
