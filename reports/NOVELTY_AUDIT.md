# Novelty audit

Search date: 20 December 2026. Sources: arXiv, CrossRef, general web search, and the references of the papers found. Queries combined *max-plus*, *tropical*, *timed event graph*, *parametric throughput*, *bottleneck*, *heterogeneous/asymmetric multicore* with *blockchain*, *signature verification*, *post-quantum*, *Hyperledger Fabric*. A web search is not a systematic review; a negative result means "not found", not "does not exist".

Proposition numbers refer to `research/MATHEMATICAL_MODEL.md`, not to the paper.

## What is not new

| Element of this project | Prior work | Verdict |
|---|---|---|
| Throughput = smallest stage capacity | Operational analysis (Denning and Buzen 1978), Roofline (2009), Gables (2019) | Textbook |
| Max-plus recurrences for pipelines; throughput as maximum cycle mean | Baccelli, Cohen, Olsder, Quadrat 1992; de Groote et al. 2012 | Textbook |
| Multi-server queue needs `min` as well as `max` | Krivulin 1994 | Known |
| Throughput as a function of parametric stage times | Ghamarian et al. 2008; Skelin et al. 2014 | Known |
| Bottleneck regions as cells of a polyhedral complex, with explicit reference to tropical geometry | Allamigeon, Boeuf, Gaubert 2015; Allamigeon, Boyet, Gaubert 2021 | Known, and far more general than Proposition 5 |
| Validated stage-level performance models of blockchain nodes | Sukhwani et al. 2018 (stochastic reward nets); Wang and Chu 2023 (queues per phase) | Known |
| PQ verification is often not what limits a ledger; size is | Santos et al. 2026; Mikhaiel and Ghadafi 2026; Mallick et al. 2025; Sie 2026 | Known |
| Moving signature checks off the bottleneck moves the bottleneck | Thakkar et al. 2018; Wang and Chu 2020 | Known |

## What was not found

1. A model that **predicts, before running the pipeline**, when replacing one verification library by a faster one for the *same* signatures raises end-to-end throughput, and is then tested on held-out configurations with a running pipeline.
2. A measured comparison of homogeneous and heterogeneous capacity models for post-quantum verification on a hybrid (P/E-core) processor.
3. Bottleneck labels obtained by perturbing one resource at a time, used to score such a model.

## Claim we can defend

> An empirical validation study. A standard bottleneck model, calibrated only on isolated components, is tested on held-out pipeline configurations for post-quantum and classical signatures on one hybrid processor, with its failures reported.

The mathematics is standard or elementary. Theorem 1 is a short self-contained argument for a heterogeneous shared queue with in-order recording and finite window. We did not find this exact statement, but the ingredients are routine and a queueing specialist may well know it; it is labelled "derived here", not "new".

## Part II: choosing measurements

*Already known.* Optimal experiment design for performance models (Ernest 2016); cost-aware sampling for performance models (Ritter et al. 2020); correcting an old performance model with few new samples (Jamshidi et al. 2017); designs aimed at a quantity of interest (Attia et al. 2018), also a nonlinear one (Neuberger et al. 2024); Gaussian conditioning; greedy selection; pairwise relevance-redundancy objectives (Li et al. 2024 and the mRMR literature). Performance drift under sustained load is ordinary thermal and power management, not a discovery.

*Not found.* A measurement-selection criterion whose weights come from the limiting stages of a max-plus or bottleneck model; a test of such a criterion on running pipelines under machine states absent from training. Searches were web and arXiv searches on 20 December 2026, in English, without database access.

*Claim we can defend.* An application of goal-oriented design to a bottleneck model, with the weight matrix derived from the limiting stage, and a controlled comparison with eight other selection rules. Propositions 6 to 9 are elementary; they are labelled "derived here", not "new".

*Must not be claimed.* That selecting measurements for performance models is new; that QAOA was evaluated here; that the method beats a quantum method.

## Claims we must not make

* That Professor Yu's theorems are used or extended. Proposition 6.9 is cited for a resemblance of form only.
* That max-plus modelling of performance, or region maps, are introduced here.
* That post-quantum verification being cheap relative to its bytes is our discovery.
* That results hold on hardware other than the one laptop measured.

## Open items before any submission

* Read in full: Santos et al. (CCIS 2026; ePrint 2026/609 refused automated download), Ghamarian et al. 2008, de Groote et al. 2012, Sukhwani et al. 2018. Only abstracts were available here.
* Search IEEE Xplore, ACM DL and zbMATH directly with a librarian's help.
* Ask a queueing or max-plus specialist whether Theorem 1 is in the literature.
* The SURF opportunity page (AO 3031) could not be reached: the server did not respond on 20 December 2026. Nothing here relies on it.
