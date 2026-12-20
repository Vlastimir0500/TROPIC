"""Which measurements to take. Every selector returns an ordered or unordered list of probe indices;
the prediction that follows is identical for all of them."""
import itertools, time
import numpy as np


class Problem:
    """J(S) = trace(W Cov(l | S)); lower is better."""
    def __init__(self, model, W, cost=None):
        self.model, self.W, self.rows = model, W, model.space.rows
        self.n = len(self.rows)
        self.cost = np.ones(self.n) if cost is None else np.asarray(cost, float)
        self.prior = float(np.sum(W * model.K))

    def J(self, S):
        rows = [r for m in S for r in self.rows[m]]
        if not rows:
            return self.prior
        K, N = self.model.K, self.model.noise
        H = K[rows]
        X = np.linalg.solve(H[:, rows] + np.diag(N[rows]), H)
        return self.prior - float(np.sum((self.W @ H.T) * X.T))

    def gains(self, C):
        """Decrease of J by each single probe when the covariance is C."""
        out = np.zeros(self.n)
        WC = self.W @ C
        for m, r in enumerate(self.rows):
            S = C[np.ix_(r, r)] + np.diag(self.model.noise[r])
            out[m] = np.trace(np.linalg.solve(S, C[r] @ WC[:, r]))
        return out

    def update(self, C, m):
        r = self.rows[m]
        S = C[np.ix_(r, r)] + np.diag(self.model.noise[r])
        return C - C[:, r] @ np.linalg.solve(S, C[r])


def greedy(P, k):
    C, S = P.model.K.copy(), []
    for _ in range(k):
        g = P.gains(C) / P.cost
        g[S] = -np.inf
        m = int(np.argmax(g))
        S.append(m)
        C = P.update(C, m)
    return S


def exchange(P, S):
    """Local search: swap one probe while that lowers J."""
    S, best = list(S), P.J(S)
    while True:
        step = min(((P.J(S[:i] + [m] + S[i + 1:]), i, m) for i in range(len(S)) for m in range(P.n) if m not in S), default=(best,))
        if step[0] >= best - 1e-12:
            return S
        best, S[step[1]] = step[0], step[2]


def exact(P, k):
    """Enumeration; meant for k <= 3."""
    best = min((P.J(S), S) for S in itertools.combinations(range(P.n), k))
    return list(best[1])


def top_relevance(P, k):
    """Univariate ranking, the mutual-information baseline: for a Gaussian model the order by
    single-probe information about the goal, ignoring redundancy."""
    return [int(i) for i in np.argsort(-P.gains(P.model.K) / P.cost)[:k]]


def information(P):
    """Pairwise Gaussian mutual information between probes."""
    K, N = P.model.K, P.model.noise
    ld = lambda r: np.linalg.slogdet(K[np.ix_(r, r)] + np.diag(N[r]))[1]
    one = [ld(r) for r in P.rows]
    I = np.zeros((P.n, P.n))
    for a in range(P.n):
        for b in range(a):
            I[a, b] = I[b, a] = 0.5 * (one[a] + one[b] - ld(P.rows[a] + P.rows[b]))
    return I


def mrmr(P, k):
    """Relevance minus mean redundancy (graph of mutual information between probes)."""
    I, rel = information(P), P.gains(P.model.K) / P.prior
    rel = -0.5 * np.log(np.clip(1 - rel, 1e-12, 1))  # information about the goal
    S = [int(np.argmax(rel))]
    while len(S) < k:
        score = rel - I[:, S].mean(1)
        score[S] = -np.inf
        S.append(int(np.argmax(score)))
    return S


def d_optimal(P, k):
    """Greedy log-determinant design: learns the whole state, whatever it is used for."""
    K, N, S = P.model.K, P.model.noise, []
    C = K.copy()
    for _ in range(k):
        g = np.array([np.linalg.slogdet(np.eye(len(r)) + C[np.ix_(r, r)] / np.sqrt(np.outer(N[r], N[r])))[1] for r in P.rows])
        g[S] = -np.inf
        S.append(int(np.argmax(g)))
        C = P.update(C, S[-1])
    return S


def quadratic(P):
    """Second-order truncation of F(S) = J(0) - J(S): linear terms and pair interactions (a QUBO)."""
    a = P.gains(P.model.K)
    Q = np.zeros((P.n, P.n))
    for i in range(P.n):
        g = P.gains(P.update(P.model.K, i))
        Q[i] = g - a  # F({i, j}) - F({i}) - F({j})
    np.fill_diagonal(Q, 0)  # a probe has no interaction with itself
    return a, (Q + Q.T) / 2


def qubo(P, k, restarts=40, seed=1):
    """Maximise the truncated objective over k-subsets: steepest swaps from many starts. For k <= 3
    `qubo_exact` confirms the optimum, so any better QUBO solver would return the same set."""
    a, Q = quadratic(P)
    rng = np.random.default_rng(seed)
    best = (-np.inf, None)
    for _ in range(restarts):
        S = list(rng.choice(P.n, k, replace=False))
        while True:
            s = Q[:, S].sum(1)
            # Value change of replacing S[i] by m.
            d = np.array([a + s - Q[:, i] - (a[i] + s[i]) for i in S])
            d[:, S] = -np.inf
            i, m = np.unravel_index(np.argmax(d), d.shape)
            if d[i, m] <= 1e-12:
                break
            S[i] = int(m)
        v = a[S].sum() + Q[np.ix_(S, S)].sum() / 2
        if v > best[0]:
            best = (v, [int(x) for x in S])
    return best[1]


def qubo_exact(P, k):
    a, Q = quadratic(P)
    f = lambda S: a[list(S)].sum() + sum(Q[i, j] for i, j in itertools.combinations(S, 2))
    return list(max(itertools.combinations(range(P.n), k), key=f))


def data_driven(P, k, D):
    """Classical forward selection on training epochs: probes whose log changes best explain, by
    least squares, the changes of all cells. Uses no model of the pipeline."""
    S, n = [], len(D)
    Y = D - D.mean(0)
    for _ in range(k):
        best = (np.inf, None)
        for m in range(P.n):
            if m in S:
                continue
            X = Y[:, [r for q in S + [m] for r in P.rows[q]]]
            B = np.linalg.solve(X.T @ X + 1e-3 * n * np.eye(X.shape[1]), X.T @ Y)
            best = min(best, (float(((Y - X @ B) ** 2).sum()), m))
        S.append(best[1])
    return S


def timed(f, *a):
    t = time.perf_counter()
    r = f(*a)
    return r, time.perf_counter() - t
