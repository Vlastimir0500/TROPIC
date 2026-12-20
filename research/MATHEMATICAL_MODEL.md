# Mathematical model

Labels: **[S]** standard result, **[D]** consequence derived here from standard arguments, **[P]** possibly original, subject to `NOVELTY_AUDIT.md`. Proofs are in `PROOFS.md`, assumptions (A1–A10) in `ASSUMPTIONS.md`.

## 1. Symbols

| Symbol | Meaning | Unit |
|---|---|---|
| `j = 1..N` | transaction, in order of transmission | – |
| `m = ceil(j/b)` | block containing `j`; `b` transactions per block | – |
| `S`, `S'` | transmitted and persisted bytes per transaction | bytes |
| `B`, `D` | link and storage bandwidth | bytes/s |
| `ell = max(S/B, g(S))` | link stage time; `g` is the cost of copying one transaction in | s |
| `t_w = p(S) + v_w(S)` | service time of worker `w`: parsing plus verification | s |
| `c` | number of workers; `C = sum_w 1/t_w` | –; tx/s |
| `rho` | time to record one result and append it to the block | s |
| `sigma(b) = max(alpha + beta b S', b S'/D)` | time to write one block | s |
| `W` | window: transactions admitted but not yet recorded | – |
| `K` | block buffers | – |
| `M` | largest mean stage time per transaction | s |
| `k` | speed-up of the verification operation `v_w` | – |
| `Q`, `G` | steady throughput; end-to-end speed-up | tx/s; – |

## 2. Event recurrences

`x1(j)`: received. `x2(j)`: verified. `x3(j)`: recorded, in order. `y(m)`: block `m` stored. Terms with non-positive indices are 0 (empty system at time 0). `a(j)` is the arrival time, 0 for a saturated source.

    x1(j) = max( x1(j-1), a(j), x3(j-W) ) + ell(j)
    x3(j) = max( x2(j), x3(j-1), [j first in block m] y(m-K) ) + rho(j)
    y(m)  = max( x3(m b), y(m-1) ) + sigma(m)

Verification depends on the scheduling policy.

**Round robin** (transaction `j` goes to worker `1 + (j-1) mod c`):

    x2(j) = max( x1(j), x2(j-c) ) + t_{w(j)}

**Shared queue** (first come, first served by the worker free earliest). With `phi_w` the time worker `w` becomes free:

    s(j) = max( x1(j), min_w phi_w ),   w* = argmin_w phi_w,   x2(j) = s(j) + t_{w*},   phi_{w*} := x2(j)

With round robin every update is built from `max` and `+`, so the system is **max-plus linear** [S]. The shared queue needs `min` as well and is **not** max-plus linear; that this is so for G/G/m queues is known [S, Krivulin 1994]. We therefore call the general model *event-based*, and *max-plus* only under round robin or with one worker.

For one worker, no window, and `F(i,j)` the completion of item `j` at stage `i`, the recurrences reduce to `F(i,j) = max(F(i-1,j), F(i,j-1)) + t(i,j)` with `F(0,j) = a(j)` and `F(i,0) = 0` [S].

## 3. Steady throughput

**Theorem 1 [D].** Let all stage times be constant (A1–A6), `a(j) = 0`, `K >= 2`, and

    M = max{ ell, A, rho, sigma/b },    A = 1/C (shared queue)  or  A = max_w t_w / c (round robin).

If `W >= c + 2 + t_max/M`, then `x3(j) - M j` is bounded above and `x3(j) >= M j - const`, hence `Q = lim j/x3(j) = 1/M`. For a run of `N = n b` transactions,

    N M - const <= y(n) <= N M + H,    H = ell + c M + t_max + rho + sigma.

For round robin this is the maximum cycle mean theorem [S, Baccelli et al., Thm 3.23]. The shared-queue case uses a busy-period argument.

**When the starting formulas hold.** `Q = min(C, B/S, D/S)` is Theorem 1 with `g, rho, alpha` negligible and `S' = S`. `T = max(1/C, S/B, S/D)` is the mean **interval between completions** in steady state. It is not the latency of a transaction.

| Quantity | Definition | Relation to `M` |
|---|---|---|
| Throughput | `1/M` | by Theorem 1 |
| Transaction latency | `y(m(j)) - a(j)` | at least `ell + t + rho + sigma`; grows with queues; in a saturated system set by the window (Little's law), not by `M` |
| Block completion latency | `y(m) - x1((m-1)b)` | at least `(b-1)M + rho + sigma` once steady |
| Start-up and drain | `H` | biases `N/y(n)` downwards by a relative amount of at most `H/(N M)` |
| Sequential execution | one thread does everything | interval `ell + t + rho + sigma/b`, a sum |
| Open arrivals at rate `r` | `a(j) = j/r` | `Q = min(r, 1/M)`; queues grow without bound if `r > 1/M` |

## 4. What limits the system

Write `z = (z_net, z_cpu, z_rec, z_sto) = (ell, A, rho, sigma/b)`. The system is network-, CPU-, recorder- or storage-bound when that coordinate is the unique maximum.

* Network-bound: `S/B > max(A, rho, sigma/b)`, so `B < S / max(A, rho, sigma/b)`.
* CPU-bound: `C < 1/max(ell, rho, sigma/b)`.
* Storage-bound: `sigma(b)/b > max(ell, A, rho)`. With a fixed cost per block, storage binds for `b < alpha / (max(ell, A, rho) - beta S')` when that denominator is positive: small blocks with durable writes are storage-bound at any storage bandwidth.

## 5. What a faster verifier buys

Let a library change divide `v_w` by `k` for all workers, so `A` becomes `A_k`, and let `mu = max(ell, rho, sigma/b)` be the largest other stage time. The CPU stage itself improves by `kappa(k) = A/A_k <= k`, with equality only if `p = 0`.

**Proposition 2 [D].** `G(k) = max(A, mu)/max(A_k, mu)`, and therefore

1. if `A <= mu`, then `G(k) = 1` for every `k`;
2. if `A > mu`, then `G(k) = min( kappa(k), A/mu )`;
3. in case 2, `G(k) <= A/mu` for every `k`: an infinitely fast verifier gains at most the ratio of CPU time to the next-largest stage time;
4. the gain saturates where `A_k = mu`. If `p = 0` this is `k* = A/mu`;
5. if `A <= (1 + eps) mu` then `G(k) <= 1 + eps` for every `k`. The converse holds if some `k` brings `A_k` down to `mu`, that is, unless parsing alone already exceeds `mu`.

This is the pipeline counterpart of Amdahl's law: there the remaining parts add, here the largest remains.

**Changing the scheme as well as the code.** Going from Ed25519 to Falcon or ML-DSA changes `S` and `v_w` together, so `mu` moves too and `G` can be below 1 although verification is faster.

## 6. Heterogeneous workers

**Proposition 3 [D].** `c/max_w t_w <= sum_w 1/t_w`, with equality exactly when all `t_w` are equal. Round robin over unequal cores wastes the difference; a shared queue does not.

**Proposition 4 [D].** Replacing `C` by a homogeneous estimate `C_h` changes the predicted throughput by the factor `min(C_h, 1/mu)/min(C, 1/mu)`. The error is zero whenever `min(C, C_h) >= 1/mu`. A homogeneous model is therefore only distinguishable from a heterogeneous one where the system is CPU-bound under at least one of them.

`t_w` may depend on which other cores are active, through shared power, cache and memory bandwidth. The model takes `t_P(n)` and `t_E(n)` from runs with `n` workers of **one** class and assumes classes do not affect each other (A7). Mixed configurations test that assumption.

## 7. Performance regions

**Proposition 5 [S/D].** For a non-empty index set `I` let `R_I = { z in R^n_{>=0} : z_i = max_j z_j exactly for i in I }`. Each `R_I` is a relatively open convex polyhedral cone (within the orthant) and the closure of `R_I` is the union of `R_J` over `J` containing `I`.

`R_{i}` is the region with one bottleneck; larger `I` are ties. `max_j z_j` is a tropical linear form and the ties form its tropical hypersurface. The same holds in `log z`, so also in log-capacities.

Which coordinates give polyhedral regions:

| Coordinates | Boundary | Polyhedral? |
|---|---|---|
| stage times `z` | `z_i = z_j` | yes |
| `log B, log C, log D, log S` with `ell = S/B`, `sigma/b = S/D`, `C` independent of `S` | linear | yes |
| `(1/b, S')` with `alpha, beta` fixed | `alpha/b + beta S' = const` | yes |
| `(S, B)` with `C` fixed and independent of `S` | `S = B/C` | yes (line through the origin) |
| `(S, B, C)` | `S C = B` | **no**: the boundary surface is curved |
| `(S, B)` with `A = (p + q S)/c` | `c S = B (p + q S)` | **no**: hyperbola |
| `(log S, log B)` with the same affine `A` | `log B = log(cS/(p+qS))` | **no** |

The measured map in `(S, B)` therefore has curved boundaries, and is drawn and described as such.

## 8. Relation to Yu's work

Proposition 6.9 of Yu (arXiv:1407.8444) says: tropical curves of a fixed *combinatorial type* are parametrised by an open convex polyhedron cut out by finitely many strict linear inequalities, and its closure is the union of strata of degenerate types. Proposition 5 has the same *form*: the type is the set of attaining stages, the stratum is a polyhedral cone, and degenerations are ties.

The resemblance stops there. Our statement follows in a few lines from linear inequalities. It uses no tropical curves, Berkovich spaces or moduli, and none of Yu's theorems applies to or is needed for it. The same idea in performance analysis, with congestion phases as cells of a polyhedral complex, is due to Allamigeon, Boeuf, Boyet and Gaubert, in far greater generality.
