# Limitations

1. **One machine.** Every measurement comes from one Intel Core Ultra 9 185H laptop. WSL runs on the same processor and is not a replication. Nothing shows that the numbers, or the chosen probes, carry over.
2. **Not a blockchain.** The testbed has no consensus, peers, mempool, state execution or real network. Link and storage limits are emulated, except for buffered and durable file writes.
3. **The emulated link is inexact.** It loses about 1.2 us per transaction. In link-limited runs it delivered 97 % of the configured rate in the median and 86 % at worst. The frozen scores include this as error. An exploratory correction is in `results/tropic/link_overhead.json`.
4. **Too optimistic where verification limits.** The median error there is 9.8 %; 39 of 45 configurations were overpredicted. Calibration never loaded both core classes together.
5. **Durable writes** are poorly predicted: errors up to 44 %.
6. **The state model was corrected once** after it failed on training data. The correction was committed before any evaluation epoch existed.
7. **The benefit of fresh probes is concentrated** in throttled states. Outside them the mean gain is 1.0 points (-0.2 to 2.1).
8. **Small samples.** Six processes per campaign. Epochs within a process are not independent. There is no correction for multiple tests.
9. **Preregistration is a local Git record**, not an entry in a public registry. A reader has to trust the commit times.
10. **Libraries.** Speeds belong to particular builds on Windows; two lack optimised code there. Schemes have different security categories. This is not a ranking of schemes.
11. **Mathematics.** The results are standard or elementary and have not been checked by a specialist.
12. **Literature search** used the web and arXiv, not a systematic database search. Some sources were available only as abstracts.
13. **No quantum computing.** QAOA was not run, so nothing is claimed about how it would perform. The argument against it here is that exact or near-exact classical solutions are cheap at this size.
