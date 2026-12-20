"""python -m pytest tropic   or   python -m tropic.test_tropic"""
import random
from fractions import Fraction as F
from tropic import model as M
from tropic.des import simulate


def recurrences(n, block, link, service, record, store, window, buffers, rr):
    """Direct transcription of MATHEMATICAL_MODEL.md, section 2, in exact arithmetic."""
    phi, x1, x2, x3, y = [F(0)] * len(service), [], [], [], []
    for j in range(n):
        x1.append(max(x1[j - 1] if j else F(0), x3[j - window] if j >= window else F(0)) + link)
        w = j % len(service) if rr else phi.index(min(phi))
        phi[w] = max(x1[j], phi[w]) + service[w]
        x2.append(phi[w])
        m = j // block
        free = y[m - buffers] if j % block == 0 and m >= buffers else F(0)
        x3.append(max(x2[j], x3[j - 1] if j else F(0), free) + record)
        if (j + 1) % block == 0:
            y.append(max(x3[j], y[-1] if y else F(0)) + store)
    return x1, x2, x3, y


def test_hand_example():
    # Link 1, one worker of 3, blocks of two: x1 = 1 2 3 4, x2 = 4 7 10 13.
    r = simulate(4, 2, 1, [3], 0, 0)
    assert r["received"] == [1, 2, 3, 4] and r["verified"] == [4, 7, 10, 13] and r["stored"] == [7, 13]
    # Two unequal workers, shared queue: x2 = 3 8 5 7 and in-order recording 3 8 8 8.
    r = simulate(4, 2, 1, [2, 6], 0, 0)
    assert r["verified"] == [3, 8, 5, 7] and r["recorded"] == [3, 8, 8, 8]
    r = simulate(4, 2, 1, [2, 6], 0, 0, round_robin=True)
    assert r["verified"] == [3, 8, 5, 14]


def test_event_simulation_equals_recurrences_exactly():
    rng = random.Random(1)
    q = lambda hi: F(rng.randint(1, hi), rng.randint(1, 7))
    for _ in range(400):
        c, block = rng.randint(1, 5), rng.randint(1, 6)
        n = block * rng.randint(3, 12)
        # Round-robin workers may be blocked by a small window in both descriptions alike.
        args = (n, block, q(9), [q(40) for _ in range(c)], q(9), q(40))
        w, k, rr = rng.randint(1, 20), rng.randint(1, 3), rng.random() < 0.5
        a = recurrences(*args, w, k, rr)
        b = simulate(*args, window=w, buffers=k, round_robin=rr)
        assert a[2] == b["recorded"] and a[3] == b["stored"] and a[0] == b["received"] and a[1] == b["verified"]


def test_steady_rate_is_the_bottleneck():
    rng = random.Random(2)
    for _ in range(60):
        t = [rng.uniform(1, 9) for _ in range(rng.randint(1, 8))]
        link, rec, store, b = rng.uniform(0, 2), rng.uniform(0, 2), rng.uniform(0, 40), 16
        z = M.vector(link, t, rec, store, b)
        got = M.recurrence(link, t, rec, store, b, 400)
        assert abs(got * max(z.values()) - 1) < 0.01


def test_speedup_properties():
    rng = random.Random(3)
    for _ in range(2000):
        a, mu, k = rng.uniform(0.1, 10), rng.uniform(0.1, 10), rng.uniform(1, 50)
        g = max(a, mu) / max(a / k, mu)
        assert 1 <= g <= k + 1e-12 and g <= max(1, a / mu) + 1e-12
        assert max(a, mu) / max(a / (k + 1), mu) >= g  # monotone in k
        eps = 0.05
        if a <= (1 + eps) * mu:
            assert g <= 1 + eps + 1e-12


def test_round_robin_never_beats_shared_queue_rate():
    rng = random.Random(4)
    for _ in range(500):
        t = [rng.uniform(1, 9) for _ in range(rng.randint(1, 12))]
        assert len(t) / max(t) <= sum(1 / x for x in t) + 1e-12


def test_extremes():
    assert abs(M.recurrence(0, [1.0], 0, 0, 4, 20) - 1) < 1e-9
    assert abs(M.recurrence(5.0, [1e-9] * 8, 0, 0, 4, 20) - 0.2) < 1e-9
    # A window of one transaction turns the pipeline into a sequential process.
    assert abs(M.recurrence(1.0, [2.0], 3.0, 0, 4, 20, window=1) - 1 / 6) < 1e-9


class _Toy:
    """Random Gaussian state with `n` probes, some returning two cells."""
    def __init__(self, seed, n=9):
        import numpy as np
        rng = np.random.default_rng(seed)
        self.rows, i = [], 0
        for _ in range(n):
            w = 1 + int(rng.random() < 0.3)
            self.rows.append(list(range(i, i + w)))
            i += w
        A = rng.normal(size=(i, 4))
        self.space, self.K, self.noise = self, A @ A.T + 0.05 * np.eye(i), 0.02 + 0.1 * rng.random(i)
        G = rng.normal(size=(6, i))
        self.W = G.T @ G / 6


def test_gaussian_update_matches_direct_formula():
    import numpy as np
    from tropic.select import Problem
    for seed in range(20):
        t = _Toy(seed)
        P = Problem(t, t.W)
        S, C = [1, 4, 7], t.K.copy()
        for m in S:
            C = P.update(C, m)
        # Direct: posterior precision form, independent of the code under test.
        rows = [r for m in S for r in t.rows[m]]
        H = np.eye(len(t.K))[rows]
        post = np.linalg.inv(np.linalg.inv(t.K) + H.T @ np.diag(1 / t.noise[rows]) @ H)
        assert np.allclose(C, post) and abs(P.J(S) - np.trace(t.W @ post)) < 1e-9
        g = P.gains(t.K)
        assert all(abs(g[m] - (P.J([]) - P.J([m]))) < 1e-9 for m in range(P.n))


def test_selectors_against_enumeration():
    from itertools import combinations
    from tropic import select as S
    for seed in range(20):
        t = _Toy(seed)
        P = S.Problem(t, t.W)
        best = min(P.J(c) for c in combinations(range(P.n), 3))
        assert abs(P.J(S.exact(P, 3)) - best) < 1e-12
        assert best - 1e-12 <= P.J(S.exchange(P, S.greedy(P, 3))) <= P.J(S.greedy(P, 3)) + 1e-12
        a, b = S.qubo(P, 3), S.qubo_exact(P, 3)
        assert sorted(a) == sorted(b), "the heuristic finds the optimum of the quadratic objective"
        assert sorted(S.qubo_exact(P, 2)) == sorted(S.exact(P, 2)), "exact for two probes (Proposition 9)"


def test_quadratic_objective_fails_on_copies():
    """Proposition 9: k noise-free copies give F = a but Q = k a - k(k-1)a/2."""
    import numpy as np
    from tropic import select as S
    t = _Toy(0)
    t.rows, t.K, t.noise, t.W = [[i] for i in range(5)], np.ones((5, 5)), np.full(5, 1e-9), np.eye(5)
    P = S.Problem(t, t.W)
    a, Q = S.quadratic(P)
    for k in range(1, 6):
        q = a[:k].sum() + Q[:k, :k].sum() / 2 - np.trace(Q[:k, :k]) / 2
        assert abs(q - (k - k * (k - 1) / 2) * 5) < 1e-3 and abs(P.J([]) - P.J(range(k)) - 5) < 1e-3


def test_workload_agrees_with_part_one_and_is_equivariant():
    """Proposition 6 and its corollary on a synthetic state; the stage times equal a direct calculation."""
    import numpy as np
    from tropic.state import Workload, PAYLOADS, CORES
    cells = [("svc", "falcon-512", 1, q, p, e, k) for q in PAYLOADS for p, e in CORES for k in "PE" if (p if k == "P" else e)]
    cells += [(k, b) for k in ("copy", "rec") for b in (1024, 4096, 20480)] + [("wr", True, 65536), ("wr", True, 1 << 20)]

    class Sp:
        pass
    sp = Sp()
    sp.cells, sp.ix = cells, {c: i for i, c in enumerate(cells)}
    rng = np.random.default_rng(3)
    l = np.log(1e-5) + 0.3 * rng.normal(size=len(cells))
    for i, c in enumerate(cells):
        if c[0] in ("copy", "rec"):
            l[i] -= 3
        if c[0] == "wr":
            l[i] += 5
    c = dict(scheme="falcon-512", verifier=1, payload=512, p=4, e=8, block=256, net_bps=0, storage="memory")
    w = Workload(sp, c, 2087, 2088)
    f = (512 - 32) / (1024 - 32)
    T = lambda k: (1 - f) * np.exp(l[sp.ix[("svc", "falcon-512", 1, 32, 4, 8, k)]]) + f * np.exp(l[sp.ix[("svc", "falcon-512", 1, 1024, 4, 8, k)]])
    assert abs(w.stages(l)[1] - 1 / (4 / T("P") + 8 / T("E"))) < 1e-15
    assert abs(w.log_interval(l + 0.4) - w.log_interval(l) - 0.4) < 1e-9
    G = w.gradients(l[None], len(cells))[0]
    assert abs(G.sum() - 1) < 1e-4
    share = (4 / T("P")) / (4 / T("P") + 8 / T("E"))
    pcells = [i for i, x in enumerate(cells) if x[0] == "svc" and x[6] == "P"]
    assert abs(G[pcells].sum() - share) < 1e-4
    # A limiting emulated link makes every hardware gradient vanish.
    w = Workload(sp, dict(c, net_bps=1e6), 2087, 2088)
    assert np.abs(w.gradients(l[None], len(cells))).max() == 0


def test_likelihood_gradient():
    import numpy as np
    from tropic.state import likelihood
    rng = np.random.default_rng(2)
    u = rng.normal(size=7)
    M, D, noise = [np.eye(7), np.ones((7, 7)), np.outer(u, u)], rng.normal(size=(5, 7)), np.full(7, 0.1)
    x = np.array([-1.0, -2.0, -0.5])
    g = likelihood(x, D, M, noise)[1]
    for i in range(3):
        h = np.eye(3)[i] * 1e-6
        assert abs((likelihood(x + h, D, M, noise)[0] - likelihood(x - h, D, M, noise)[0]) / 2e-6 - g[i]) < 1e-5


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
