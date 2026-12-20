# Proofs

Notation as in `MATHEMATICAL_MODEL.md`. Constant stage times; `a(j) = 0`; `M = max{ell, A, rho, sigma/b}`; `t_max = max_w t_w`.

## Theorem 1

**Lower bound.** `x1(j) >= x1(j-1) + ell` gives `x1(j) >= j ell`. Likewise `x3(j) >= j rho`, and `y(m) >= m sigma`.

*Shared queue.* By time `T` worker `w` has completed at most `T/t_w` transactions, so at most `C T` in total. Recording is in order, so all of `1..j` are verified by `x3(j)`, hence `j <= C x3(j)`.

*Round robin.* Worker `w` has completed at least `floor(j/c)` transactions by `x3(j)`, so `x3(j) >= floor(j/c) t_w >= (j/c - 1) t_max` for the slowest `w`.

*Storage.* The first transaction of block `m` is recorded after `y(m-K) >= (m-K) sigma`, so `x3(j) >= (j/b - K) sigma`.

Together `x3(j) >= M j - const`. Also `y(n) >= x3(nb)`, so `y(n) >= n b M - const`.

**Upper bound.** Put `h1 = ell`, `h2 = h1 + c M + t_max`, `h3 = h2 + rho`, `h4 = h3 + sigma`. Claim, by induction in order of transactions:

    x1(j) <= M j + h1,   x2(j) <= M j + h2,   x3(j) <= M j + h3,   y(m) <= M m b + h4.

*x1.* From `x1(j-1)`: `M(j-1) + h1 + ell <= M j + h1`. From the window: `x3(j-W) + ell <= M j - M W + h3 + ell`, which is at most `M j + h1` if `M W >= ell + c M + t_max + rho`. As `ell, rho <= M`, this follows from `W >= c + 2 + t_max/M`. For `j <= W` the window term is 0 and `ell = h1`.

*x2, shared queue.* If a worker is free when `j` arrives, `s(j) = x1(j)` and `x2(j) <= M j + h1 + t_max`. Otherwise let `i <= j` be the last transaction, up to `j`, that found a free worker on arrival (transaction 1 does, so `i` exists). From `s(i) = x1(i)` until `s(j)` all workers are busy: if a worker were idle at some time in between, the queue would be empty then, and the next transaction to arrive, one of `i+1..j`, would find a free worker, against the choice of `i`. A worker continuously busy for a time `L = s(j) - x1(i)` starts at least `L/t_w - 1` further transactions in that period. All of these are among `i+1..j`, so `j - i >= C L - c`, that is

    s(j) <= x1(i) + (j - i + c)/C <= M i + h1 + M (j - i) + c M = M j + h1 + c M.

Hence `x2(j) <= M j + h2`.

*x2, round robin.* From `x1(j)`: `M j + h1 + t_max <= M j + h2`. From `x2(j-c)`: `M(j-c) + h2 + t_max <= M j + h2`, since `t_max <= c M`.

*x3.* From `x2(j)`: `M j + h2 + rho = M j + h3`. From `x3(j-1)`: as `rho <= M`. From the buffer, for `j = (m-1)b + 1`: `y(m-K) + rho <= M (m-K) b + h4 + rho = M j - M(1 + (K-1) b) + h3 + sigma + rho <= M j + h3`, because `K >= 2` gives `sigma + rho <= M b + M`.

*y.* From `x3(mb)`: `M m b + h3 + sigma = M m b + h4`. From `y(m-1)`: as `sigma <= M b`.

So `M j - const <= x3(j) <= M j + h3` and `Q = 1/M`. The bound on `y(n)` is `h4 = H`. ∎

*Remark.* For round robin, the dependency graph has cycles of mean `ell`, `t_w/c`, `rho`, `sigma/b`, plus cycles through the window and buffers; the conditions on `W` and `K` make the latter no larger than `M`. This recovers the result from the maximum cycle mean theorem. The shared queue is not linear in max-plus algebra, so the theorem does not apply to it directly.

## Proposition 2

Theorem 1 gives `Q = 1/max(A, mu)` before and `1/max(A_k, mu)` after; their ratio is `G`. `A_k <= A`. (1) `A <= mu` makes both maxima `mu`. (2) If `A > mu` the numerator is `A`, and `A/max(A_k, mu) = min(A/A_k, A/mu)`. (3) From (2). (4) The two terms of the minimum are equal exactly when `A_k = mu`; with `p = 0`, `A_k = A/k`. (5) If `A <= (1+eps) mu` then `G <= max(1, A/mu) <= 1 + eps`. Conversely let `G(k) <= 1 + eps` for all `k`. If the parsing part is small enough that `A_k <= mu` for some `k`, then `G(k) = max(A,mu)/mu`, so `A <= (1+eps) mu`. ∎

*Why the converse needs its condition.* If parsing alone exceeds `mu`, `G` is bounded by `kappa(infinity)`, which may be below `1 + eps` although `A > (1+eps) mu`.

*On kappa.* For the shared queue `A_k = 1/sum_w 1/(p + v_w/k)`. As `p + v_w/k >= (p + v_w)/k`, `A_k >= A/k`, so `kappa(k) <= k`, with equality for `k > 1` only if `p = 0`.

## Proposition 3

`1/t_w >= 1/max t` for each `w`; sum over `w`. Equality needs every term equal. ∎

## Proposition 4

Immediate from `Q = min(C, 1/mu)`. If both `C, C_h >= 1/mu`, numerator and denominator are both `1/mu`. ∎

## Proposition 5

`z` is in `R_I` iff `z_i = z_{i'}` for `i, i'` in `I` and `z_i > z_j` for `i` in `I`, `j` not in `I`: finitely many linear equations and strict inequalities, invariant under positive scaling. So `R_I` is a convex cone, open in the subspace `{z_i = z_{i'}}` intersected with the orthant. It is non-empty (take 1 on `I`, 0 elsewhere).

*Closure.* Limits satisfy the weak inequalities `z_i >= z_j`, and then the attaining set contains `I`. Conversely let `z` be in `R_J`, `J ⊇ I`, and let `e` be 1 on `I` and 0 elsewhere. `z + eps e` is in `R_I` for every `eps > 0` and tends to `z`. ∎

In logarithmic coordinates the inequalities `log z_i > log z_j` are again linear, so the same proof applies on the positive orthant.

## Curved boundaries

In `(S, B, C)` the surface `SC = B` contains `(1,1,1)` and `(2,4,2)` but not their midpoint: `1.5 * 1.5 = 2.25`, not 2.5. A polyhedral set has a boundary made of finitely many flat pieces. Here the surface is smooth with gradient `(C, -1, S)`, whose direction takes infinitely many values, so the region is not polyhedral. The same gradient argument applies to `cS = B(p + qS)` with `p, q > 0`. ∎

# Part II

## Proposition 6

`tau_cpu = -log sum_c n_c/t_c`, so `d tau_cpu = sum_c (n_c/t_c) d log t_c / sum_c' (n_c'/t_c')`. Service times are built as `t_c = sum_q w_q exp(sum_k a_{qk} l_k)` with `sum_k a_{qk} = 1` (interpolation weights, also when some are negative), so adding `g` to all cells multiplies `t_c` by `e^g`. The same holds for copies, records and file writes. Differentiating `tau_i(l + g 1) = tau_i(l) + g` at `g = 0` gives gradient sum 1. An emulated stage does not depend on `l`. If the maximum is unique at `l`, it is attained by the same stage in a neighbourhood, so `Y = tau_{i*}` there. ∎

## Proposition 7

Let `i` attain the maximum at `l`. `Y(l) - Y(l^) <= tau_i(l) - tau_i(l^)`, as `Y(l^) >= tau_i(l^)`. Exchange the roles for the other sign. ∎

The corollary follows from `tau_i(l + g 1) = tau_i(l) + g` for all hardware stages; emulated stages below the maximum after the change do not matter.

## Proposition 8

With `c = Cov(l, l_m | S)` and `V = Cov(y_m | S)`, positive definite, `J(S) - J(S+m) = tr(W c V^{-1} c^T) = || W^{1/2} c V^{-1/2} ||_F^2`. It is zero iff `W^{1/2} c = 0` iff `W c = 0`. If stage `i` limits no target workload with positive prior probability, its cells enter `W` only through other stages that use them; a cell used by no limiting stage has a zero row and column in `W`. If `l_m` is uncorrelated given `S` with all cells that have non-zero rows, `W c = 0`. ∎

## Proposition 9

For `|S| <= 2`, `Q = F` by definition. Write `F(S) = sum over non-empty T in S of mu(T)`, with `mu` the Moebius inverse of `F`. `mu({m}) = a_m` and `mu({m,m'}) = q_{mm'}`, so `F - Q = sum_{|T| >= 3} mu(T)`. For `k` copies of a noise-free probe any non-empty set has `F = a`, so `q = a - 2a = -a` and `Q = k a - (k(k-1)/2) a`. ∎

With noise variance `v` and signal variance `s`, `k` copies give `F = a k (s+v)/(k s + v)`, increasing in `k`, while `Q` is a downward parabola for large `s/v`.
