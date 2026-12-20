# TROPIC

**Predicting post-quantum blockchain authentication throughput through tropical algebra, bottleneck modelling, and measurement-efficient calibration**

Rattan Deep, University of Arizona · December 2026 · *Preliminary research manuscript, work in progress*

> Not peer reviewed. Prepared for discussion with Professor Tony Yue Yu's research group; neither that group nor its institution has endorsed this work, and no affiliation with them is claimed.

[Paper](reports/TROPIC_Research_Paper.pdf) · [Mathematical model](reports/TROPIC_Mathematical_Model.pdf) · [Questions and answers](reports/TROPIC_Research_Defense.pdf) · [Executive summary](reports/EXECUTIVE_SUMMARY.md) · [Limitations](reports/LIMITATIONS.md) · [Novelty audit](reports/NOVELTY_AUDIT.md)

## Overview

Post-quantum signature libraries are getting faster. A blockchain node gains from this only while signature verification is its slowest step. Otherwise the link or the storage sets the pace, and post-quantum signatures make transactions larger.

> Can a mathematically derived performance model predict when faster post-quantum signature verification raises end-to-end blockchain authentication throughput on heterogeneous processors, and how few fresh measurements does it need when the state of the hardware changes?

| Finding | Result |
|---|---|
| Median throughput error, 120 held-out configurations | 5.0 % (95 % interval 3.2-7.1) |
| Limiting stage identified, clear cases | 24 of 24 |
| Comparisons in which a faster library gained nothing once another stage was the limit | 29 of 29 |
| Median error on new workloads with 102 / 4 fresh probes / the old calibration | 3.6 % / 4.3 % / 7.1 % |
| Measuring time for 102 / 4 probes | 9.4 s / 0.31 s |

Two results limit these findings. Choosing probes by the limiting stage, the method proposed here, **did not beat a standard D-optimal design**. And most of the gain over the old calibration arises when the operating system throttles the process. All data come from one laptop.

## Architecture

The testbed executes copying, parsing, signature verification, recording and file writes. The *limits* of link and storage are emulated. It is an application-level pipeline, not a blockchain.

![Testbed pipeline](figures/tropic/fig01_architecture.png)

```mermaid
flowchart LR
  A[Isolated measurements] --> B[Max-plus model]
  B --> C[Frozen predictions]
  C --> D[Held-out pipeline runs]
  D --> E[Scores and verdicts]
  F[Training epochs] --> G[State model]
  G --> H[Choice of few probes]
  H --> I[Updated stage times]
  I --> B
```

## Mathematical framework

In max-plus algebra, $a \oplus b = \max(a,b)$ and $a \otimes b = a + b$. A pipeline in which each stage serves one item at a time is linear in these operations. A shared queue feeding unequal workers also needs a minimum.

Per transaction, let $\ell$ be the link time, $\rho$ the recording time, $\sigma/b$ the block write time divided by the block length, and $t_w$ the verification time of worker $w$.

**Theorem 1.** With constant stage times, a saturated source, at least two block buffers and a large enough window, the throughput is $1/M$ with

$$M = \max\lbrace \ell,\ A,\ \rho,\ \sigma/b \rbrace, \qquad A = \Big(\sum_w 1/t_w\Big)^{-1}.$$

**Gain from a faster verifier.** Let $\mu = \max\lbrace \ell, \rho, \sigma/b \rbrace$, and let the new library shorten $A$ by the factor $\kappa$. If $A \le \mu$ the gain is 1. Otherwise it is $\min\lbrace \kappa,\ A/\mu \rbrace$, so no verifier, however fast, gains more than $A/\mu$.

**Choosing measurements.** Logarithmic stage times are modelled as Gaussian around the rested state. Probes $S$ are chosen to minimise $J(S) = \mathrm{tr}(W K_S)$, where $K_S$ is the remaining covariance and $W$ weights each quantity by how often its stage limits the target workloads.

These statements are standard or elementary, and no mathematical novelty is claimed. The link to tropical geometry is a resemblance of form: the regions in which a given stage limits are polyhedral cones. Assumptions and proofs: [`research/MATHEMATICAL_MODEL.md`](research/MATHEMATICAL_MODEL.md), [`research/PROOFS.md`](research/PROOFS.md).

## Method

1. Components are measured in isolation, per library, core type and load level.
2. Predictions, test configurations and decision rules are committed to Git **before** the runs that test them (tags `tropic-v1-frozen` and `tropic-v2-frozen`). This is a local, time-ordered record, not a public registration.
3. Part I: 287 configurations in 6 processes, 1722 runs. 120 configurations with payloads and worker sets that were never calibrated score the models. Limiting stages are established by slowing each stage in turn, not by the model.
4. Part II: 54 epochs and 432 pipeline runs on workloads, worker sets and throttled states absent from training.
5. Ed25519, Falcon-512 and ML-DSA-44 are each verified by two unmodified libraries. 52.3 million signatures were checked in Part I, with 0 wrong verdicts.

Details: [`research/PREREGISTRATION.md`](research/PREREGISTRATION.md), which lists every amendment.

## Results

### Predictions on a rested machine

![Predicted and observed throughput](figures/tropic/fig02_predicted_observed.png)

| Model | median | 90th pct. | maximum | MAE | RMSE | Stage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Verification only | 65.7 | 1020.4 | 13164 | 52.3 | 87.5 | 5 |
| Sequential sum | 25.2 | 43.0 | 62 | 19.9 | 32.4 | – |
| Textbook bottleneck | 6.7 | 25.1 | 174 | 10.1 | 17.7 | 23 |
| Homogeneous cores | 6.4 | 25.3 | 72 | 9.4 | 16.0 | 24 |
| Proposed | 5.0 | 14.5 | 44 | 5.9 | 10.4 | 24 |

*Absolute percentage error on 120 held-out configurations; MAE and RMSE in 1000 transactions per second; "Stage" counts correct limiting stages in 24 clear cases.*

The textbook bottleneck formula is nearly as good in the median. The proposed model mainly avoids large errors. Where verification limits, its median error is 9.8 %, usually on the optimistic side.

### When a faster library helps

![Observed gain against predicted limit](figures/tropic/fig05_gain.png)

### Few measurements on a changing machine

![Error against the number of probes](figures/tropic/fig12_budget.png)

| Rule | median | mean | 90th pct. | difference (95 % interval) |
| --- | ---: | ---: | ---: | ---: |
| Limiting-stage aware (proposed) | 4.3 | 7.2 | 15.2 | – |
| Greedy without exchange | 4.1 | 6.9 | 14.5 | not tested |
| mRMR | 4.3 | 7.1 | 14.6 | -0.1 (-0.4 to 0.1) |
| D-optimal† | 3.9 | 7.9 | 19.2 | 0.7 (-0.2 to 1.6) |
| Pairwise graph (QUBO) | 4.5 | 7.3 | 14.1 | 0.1 (-0.7 to 1.0) |
| Random† | 5.0 | 8.8 | 19.2 | 1.6 (1.1-2.2) |
| Forward selection on data† | 4.9 | 9.7 | 22.0 | 2.5 (1.5-3.4) |
| Stage-blind optimal design | 5.2 | 10.5 | 23.6 | 3.3 (2.2-4.6) |
| Relevance ranking | 5.6 | 12.8 | 30.0 | 5.6 (3.5-7.8) |

*Absolute percentage error with four probes. The last column is the mean paired difference to the proposed rule in points; positive means that the proposed rule is better. Rules marked † use no information about the pipeline.*

![Error by machine condition](figures/tropic/fig13_conditions.png)

In throttled states, which did not occur in training, the old calibration has a median error of 70 % and four probes 5.4 %. In the other states that were not rested the figures are 5.1 % and 3.9 %; the mean gain of 1.0 points has an interval that includes zero (-0.2 to 2.1). This split was not preregistered.

### Preregistered hypotheses

| | Hypothesis | Verdict |
|---|---|---|
| H1 | Median error of the proposed model below 10 % | supported |
| H2 | Limiting stage right in at least 90 % of clear cases | supported |
| H3 | No gain once another stage limits | supported |
| H4 | Separate rates for P- and E-cores beat one mean rate | supported |
| H5 | Four probes within 2 points of all 102 | supported |
| H6 | Four probes beat the old calibration when the machine is not rested | supported |
| H7 | The proposed rule beats six other rules | partly supported (4 of 6) |
| H8 | A pairwise graph objective is no better | not supported |
| H9 | Limiting stage found as often as with all probes | supported |
| H10 | A sentinel probe saves time at little loss | supported |

### An earlier speed-up, re-examined

An earlier 3.16-fold throughput gain was tested in a controlled factorial experiment. The factor is 2.48 (1.54-4.00), and it comes from thread handling, not cryptography. Inside the pipeline the new design gives 5.71 times the throughput without a link limit (2.35-13.90), 1.47 at 1 Gbit/s (1.06-2.03) and 1.00 at 100 Mbit/s.

## Installation and reproduction

Validating the delivered results needs Python 3.11 or later and no Rust toolchain:

```
git clone https://github.com/Vlastimir0500/TROPIC.git
cd TROPIC
python reproduce.py check
```

The first call creates `.venv` and installs the pinned packages. The check takes a few minutes. It recomputes every score from raw data, compares it with the stored result, and writes [`reports/VERIFICATION.json`](reports/VERIFICATION.json), which maps each number in the documents to its data, script and command. Rust tests are read from the recorded logs.

| Command | Purpose | Time |
|---|---|---|
| `python reproduce.py check` | Validate the delivered results | minutes |
| `python reproduce.py report` | Rebuild tables, figures and PDFs (needs LaTeX) | minutes |
| `python reproduce.py all` | Repeat the study in a new data folder | about 3.5 hours |

`all` needs Windows 11, Rust 1.98.1 and an idle hybrid processor on mains power. Its stages were each run for this study, but the single command has not been run from start to finish. Expect different numbers on other hardware. Full requirements: [`REPRODUCE.md`](REPRODUCE.md).

## Limitations

* **One computer.** Nothing shows that the numbers, or the chosen probes, carry over to another machine.
* **A testbed.** There is no consensus, peer network, mempool or state execution.
* **The emulated link is inexact.** It delivers 97 % of its configured rate in the median and 86 % at worst. This was found after the evaluation; the scores were left unchanged.
* **Durable writes** are poorly predicted, with errors up to 44 %.
* **The state model was corrected once**, after failing on training data and before any evaluation data existed.
* **Proofs and literature search** have not been checked by a specialist.

The complete list is in [`reports/LIMITATIONS.md`](reports/LIMITATIONS.md), known defects in [`reports/BUG_REPORT.md`](reports/BUG_REPORT.md) and corrected earlier claims in [`reports/CORRECTIONS.md`](reports/CORRECTIONS.md).

## Future research

1. Repeat the study on a second processor, with its own calibration.
2. Calibrate P- and E-cores under joint load, the likely source of the optimism where verification limits.
3. Replace the emulated link by a real network connection.
4. Have the proofs, and the question whether Theorem 1 is already known in this form, examined by a specialist.

## Repository structure

| Path | Content |
|---|---|
| [`reports/`](reports) | PDFs with LaTeX sources, summaries, bug report, validation record |
| [`research/`](research) | Model, proofs, preregistration, literature matrix, novelty audit, audit of the earlier study |
| [`tropic/`](tropic) | Model, state model, probe selection, experiment runner, scoring, figures, validation (Python) |
| [`src/`](src) | Testbed (`pipeline.rs`, `bin/tropic.rs`) and signature benchmark harness (Rust) |
| [`tests/`](tests) | Known-answer, functional and regression tests, with the provenance of the vectors |
| [`data/tropic/`](data/tropic) | Raw data, frozen designs and predictions; discarded data in `superseded/` |
| [`data/raw/`](data/raw) | Raw data of the earlier library benchmark |
| [`results/`](results), [`figures/`](figures) | Computed tables; figures as PDF, SVG and PNG |
| [`scripts/`](scripts), [`config/`](config), [`environment/`](environment) | Test and build scripts, parameters, recorded software and hardware |
| [`logs/`](logs) | Campaign and test logs that serve as evidence |

In `data/raw/`, the absolute path in one recorded command-line argument was made relative before upload. `REDACTION.json` there lists the hash of each file before and after; no measurement changed.

## Integrity and disclosure

Cryptographic libraries are used unmodified. Negative results are reported. An AI assistant was used extensively for software, derivations, literature search, analysis and text, under the direction of the author, who is responsible for the content; the paper contains the full statement.

This page is generated from the result files by `python -m tropic.summaries`.
