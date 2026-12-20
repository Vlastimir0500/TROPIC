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


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
