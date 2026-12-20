# TROPIC: when does faster signature verification make a blockchain node faster?

Preliminary research by Rattan Deep, University of Arizona, December 2026. Prepared for discussion with Professor Tony Yue Yu's research group. Not peer reviewed, not endorsed by that group, and not a Caltech publication.

TROPIC predicts the throughput of an authentication pipeline (link, verification workers, recorder, storage) from isolated measurements, and says when a faster post-quantum verifier helps. It also chooses a few fresh measurements when the state of the machine has changed.

**Start here:** [`reports/EXECUTIVE_SUMMARY.md`](reports/EXECUTIVE_SUMMARY.md), then [`reports/TROPIC_Research_Paper.pdf`](reports/TROPIC_Research_Paper.pdf).

## Use

```
python reproduce.py check     validate the delivered results from raw data (about five minutes)
python reproduce.py report    rebuild tables, figures and PDFs
python reproduce.py all       repeat the study on an idle machine on mains power (about 3.5 hours)
```

Requirements are in [`REPRODUCE.md`](REPRODUCE.md).

## Layout

| Path | Content |
|---|---|
| `reports/` | Paper, mathematical model, defence document, summaries, bug report, `VERIFICATION.json` (source of every number) |
| `research/` | Model, proofs, preregistration, related work, novelty audit, audit of the earlier study |
| `tropic/` | Model, state model, probe selection, campaign runner, scoring, figures, checks (Python) |
| `src/pipeline.rs`, `src/bin/tropic.rs` | The testbed (Rust) |
| `src/` (rest), `benches/`, `run_all.ps1` | The earlier benchmark of signature libraries, which supplied the harness |
| `tests/` | Known-answer, functional and regression tests |
| `data/tropic/`, `results/tropic/` | Raw data, frozen predictions and scores; `superseded/` holds discarded data with reasons |
| `data/raw/`, `results/` | Raw data and results of the earlier benchmark |
| `reports/superseded_draft/` | Unfinished draft about the earlier benchmark |

Git tags `tropic-v1-frozen` and `tropic-v2-frozen` mark the states committed before the corresponding evaluation runs.

No cryptographic code is modified. The testbed is not a blockchain, and its link and storage limits are emulated.
