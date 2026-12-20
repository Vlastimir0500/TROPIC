# TROPIC: executive summary

Rattan Deep, University of Arizona, December 2026. Preliminary, not peer reviewed, not endorsed by any group.

**Question.** When does a faster post-quantum signature verifier make a blockchain node faster, and how few fresh measurements are needed to predict it when the state of the machine changes?

**Answer.** Faster verification helps only while verification is the slowest stage, and then by at most the ratio to the next stage. On the one laptop tested this can be predicted from isolated measurements. When the operating system throttles the process, the old calibration fails and four short probes repair it.

| Result | Value |
|---|---|
| Median throughput error on 120 held-out configurations | 5.0 % (95 % interval 3.2-7.1) |
| Limiting stage identified, clear cases | 24 of 24 |
| Pairs in which a faster library gained nothing once another stage limited | 29 of 29 |
| Error with four probes on new workloads | 4.3 % |
| Error with all 102 probes / with the old calibration | 3.6 % / 7.1 % |
| Measuring time, four probes / all | 0.31 s / 9.4 s |
| Earlier 3.16-fold speed-up, controlled test | 2.48 (1.54-4.00) |
| The same change inside a pipeline: no link limit, 1 Gbit/s, 100 Mbit/s | 5.71, 1.47, 1.00 |

**What did not work, or was not better**

* Choosing probes by the limiting stage, our own idea, did not beat a standard D-optimal design (median 3.9 %) and tied with mRMR.
* The claim that a pairwise graph objective is inferior was not supported on running pipelines.
* The textbook bottleneck formula has a median error of 6.7 %, close to the proposed model. The proposed model is better mainly in the worst cases (44 % against 174 %).
* Most of the gain over the old calibration comes from throttled states (70 % down to 5.4 %). In ordinary warm states it is small (5.1 % down to 3.9 %) and its interval includes zero.
* Where verification limits, the median error is 9.8 %, and predictions are usually too high.
* The emulated link loses about 1.2 us per transaction. This was found after the evaluation; the scores were left as they were.

**Scope.** One laptop, one operating system, an application-level testbed with emulated link and storage limits. Not a deployed blockchain.
