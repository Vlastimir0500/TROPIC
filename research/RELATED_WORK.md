# Related work

Bibliographic details, hardware, assumptions and reading depth for each source are in `literature_matrix.csv`.

**Max-plus systems.** Pipelines without choice are linear over the max-plus semiring, and the growth rate of an irreducible system is its maximum cycle mean (Baccelli et al. 1992, Theorem 3.23). The same algebra gives throughput of synchronous dataflow graphs (de Groote et al. 2012), including with parametric execution times (Ghamarian et al. 2008; Skelin et al. 2014). When a customer takes whichever server is free, the recursion also needs a minimum (Krivulin 1994).

**Tropical geometry in performance analysis.** Allamigeon, Boeuf and Gaubert (2015) and Allamigeon, Boyet and Gaubert (2021) study timed Petri nets for emergency call centres. Throughput is piecewise affine in the resources, and the "congestion phases" are cells of a polyhedral complex. This is the idea behind our region map, developed in greater generality. Kobayashi and Odagiri treat critical paths in project networks tropically (arXiv:1202.6457).

**Yu's work.** Yu (2015, *Math. Z.*) proves that the tropicalization of a moduli space of stable maps is compact and polyhedral. Within the proof, Proposition 6.9 shows that tropical curves of a fixed combinatorial type form an open convex polyhedron whose closure adds the degenerate types. Yu (2015, *Ann. Inst. Fourier*) proves balancing conditions. Both concern algebraic geometry. They motivated asking whether performance regimes are strata of the same shape; for this model they are, for elementary reasons. No result is borrowed.

**Bottleneck models in architecture.** Roofline bounds performance by the smaller of compute and bandwidth (Williams et al. 2009); Gables extends it to heterogeneous systems-on-chip (Hill and Janapa Reddi 2019); Hill and Marty (2008) extend Amdahl's law to unequal cores.

**Blockchain performance.** BLOCKBENCH (2017) showed that bottlenecks sit in different layers. Thakkar et al. (2018) found policy verification and sequential validation among Fabric's bottlenecks and removed them in turn. FastFabric (2019) and StreamChain (2018) pipeline validation; StreamChain also shows how far latency can fall at unchanged throughput. Sukhwani et al. (2018) and Wang and Chu (2023) model the stages of Fabric and check the models against measurements.

**Post-quantum signatures in ledgers.** PQFabric (2020) integrated hybrid signatures in Fabric. Schemitt et al. (2025) feed measured costs into a simulator of block verification. Mikhaiel and Ghadafi (2026) compare thirteen configurations in a single-threaded Python ledger and report 30.1 µs for Falcon-512 and no optimised ML-DSA on Windows, as we found independently. Santos et al. (2026) report, at abstract level, throughput limited by block size and bandwidth rather than computation. Sie (2026) finds that calldata pricing, not verification, sets the cost on Ethereum.

**Gap addressed.** These studies measure, or model, particular systems. We did not find one that predicts from isolated component measurements when a faster verifier for the same signatures helps end to end, then tests the prediction on unseen configurations.

## Part II: measurement selection and changing machines

**Optimal design for performance models.** Ernest (2016) picks training runs by optimal experiment design. Ritter et al. (2020) learn which experiments an empirical scaling model needs. TROPIC differs in what is measured (components, not the application) and in what the design is for (the limiting stage).

**Transfer between environments.** Jamshidi et al. (2017) find that small changes of environment are captured by a linear map of the old model. Our state model has the same spirit: an old calibration plus a structured shift.

**Goal-oriented design.** Attia et al. (2018) minimise the posterior uncertainty of a quantity of interest; Neuberger et al. (2024) extend this to nonlinear, smooth goals by a quadratic expansion. Our goal is a maximum, which is not differentiable at regime boundaries, so we average first-order terms over the prior instead.

**Graph-based selection.** Li et al. (2024) select features through a quadratic binary objective and QAOA. The author's earlier project Q-CyberSelect followed that approach. Its mutual-information baseline won because the candidate list given to the optimizer lacked two good features and cross-validation switched redundancy off, not because the optimizer failed. Here the quadratic objective is one baseline among eight, solved classically and checked by enumeration.
