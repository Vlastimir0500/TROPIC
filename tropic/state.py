"""TROPIC v2: predictions for a machine whose state changes, from a few chosen measurements.

Logarithmic component times in the current state are  l = l_ref + d,  d ~ N(0, K).
`l_ref` comes from rested reference epochs, K from a covariance model fitted on training epochs.
A measurement reveals one or two entries of l with noise. Throughput follows from l through the
max-plus model. See research/MATHEMATICAL_MODEL.md, part II."""
import json, pathlib
from collections import defaultdict
import numpy as np
from scipy.optimize import minimize

SCHEMES = ["ed25519", "falcon-512", "ml-dsa-44"]
PAYLOADS = [32, 1024, 16384]
CORES = [(1, 0), (4, 0), (0, 1), (0, 8), (4, 8)]


def read(files):
    """Epochs: {"file", "epoch", "values": {cell: seconds}, "cost": {probe: seconds}, "runs": [...]}."""
    out = []
    for f in files:
        lines = [json.loads(x) for x in pathlib.Path(f).read_text().splitlines()]
        if lines[-1]["type"] != "end":
            raise SystemExit(f"{f} is incomplete")
        ep = defaultdict(lambda: {"values": {}, "cost": {}, "rows": {}, "runs": []})
        for r in lines:
            if r["type"] == "probe":
                e, k = ep[r["epoch"]], r["probe"]
                if k == "service":
                    m = ("svc", r["scheme"], r["verifier"], r["payload"], r["p"], r["e"])
                    v = {(*m, c): r[f"seconds_{c.lower()}"] for c in "PE" if r[f"seconds_{c.lower()}"] is not None}
                elif k == "clock":
                    m = ("clk", r["p"], r["e"])
                    v = {(*m, c): r[f"seconds_{c.lower()}"] for c in "PE" if r[f"seconds_{c.lower()}"] is not None}
                elif k == "transport":
                    b = round(r["bytes"])
                    m = ("trn", b)
                    v = {("copy", b): r["copy_s"], ("rec", b): r["record_s"]}
                else:
                    m = ("wr", r["durable"], r["bytes"])
                    v = {m: r["seconds"]}
                e["values"].update(v)
                e["cost"][m] = r["cost_s"]
                e["rows"][m] = list(v)
            elif r["type"] == "run":
                ep[r["epoch"]]["runs"].append((r["config"], r["outcome"]))
        for n in sorted(ep):
            out.append({"file": pathlib.Path(f).name, "epoch": n, **ep[n]})
    return out


class Space:
    """Index of observable cells and candidate measurements."""
    def __init__(self, epoch):
        self.cells = sorted(epoch["values"], key=str)
        self.ix = {c: i for i, c in enumerate(self.cells)}
        self.probes = sorted(epoch["cost"], key=str)
        self.rows = [[self.ix[c] for c in epoch["rows"][m]] for m in self.probes]

    def vector(self, epoch):
        return np.log([epoch["values"][c] for c in self.cells])


# ------------------------------------------------------------------ covariance of the state change
# `service` and `clock` separate verification from the integer loop: verification can slow down while the
# clock loop does not. `warm` is the mean shift of epochs that are not rested, as one shared direction.
EFFECTS = ["global", "service", "clock", "class", "load", "library", "library_class", "transport", "write", "rest_cpu", "rest_other", "warm"]
FIRST_VERSION = [k for k in EFFECTS if k not in ("service", "clock", "warm")]


def masks(space, warm=None):
    """One matrix per variance component: 0/1 for shared effects, an outer product for `warm`."""
    n = len(space.cells)
    A = {k: np.zeros((n, n)) for k in EFFECTS}
    info = []
    for c in space.cells:
        if c[0] == "svc":
            info.append(dict(kind="cpu", cls=c[6], load=(c[4], c[5]), lib=c[1:3]))
        elif c[0] == "clk":
            info.append(dict(kind="cpu", cls=c[3], load=(c[1], c[2]), lib=None))
        elif c[0] in ("copy", "rec"):
            info.append(dict(kind="trn", cls="P", load=None, lib=None, sub=c[0]))
        else:
            info.append(dict(kind="wr", cls=None, load=None, lib=None, sub=c[1]))
    for i, a in enumerate(info):
        for j, b in enumerate(info):
            moving = a["kind"] != "wr" and b["kind"] != "wr"
            A["global"][i, j] = moving
            A["service"][i, j] = a["lib"] is not None and b["lib"] is not None
            A["clock"][i, j] = a["kind"] == b["kind"] == "cpu" and a["lib"] is None and b["lib"] is None
            A["class"][i, j] = moving and a["cls"] == b["cls"]
            A["load"][i, j] = a["kind"] == b["kind"] == "cpu" and a["cls"] == b["cls"] and a["load"] == b["load"]
            same = a["lib"] is not None and a["lib"] == b["lib"]
            A["library"][i, j] = same
            A["library_class"][i, j] = same and a["cls"] == b["cls"]
            A["transport"][i, j] = a["kind"] == b["kind"] == "trn" and a["sub"] == b["sub"]
            A["write"][i, j] = a["kind"] == b["kind"] == "wr" and a["sub"] == b["sub"]
        A["rest_cpu" if a["kind"] == "cpu" else "rest_other"][i, i] = 1
    if warm is not None:
        A["warm"] = np.outer(warm, warm)
    return A


class StateModel:
    """Gaussian model of l - l_ref. `noise` is the variance of one probe around the current state."""
    def __init__(self, space, reference, noise, variances, use=None, warm=None):
        self.warm = warm
        self.space, self.ref, self.noise = space, reference, noise
        self.var = dict(zip(EFFECTS, variances))
        A = masks(space, warm)
        self.K = sum(self.var[k] * A[k] for k in EFFECTS if use is None or k in use)

    def posterior(self, rows, y):
        """Mean of l and covariance after observing the cells `rows` (log seconds `y`)."""
        if not len(rows):
            return self.ref.copy(), self.K.copy()
        H = self.K[:, rows]
        S = H[rows] + np.diag(self.noise[rows])
        G = np.linalg.solve(S, H.T).T
        return self.ref + G @ (y - self.ref[rows]), self.K - G @ H.T

    def covariance(self, rows):
        return self.posterior(rows, self.ref[rows])[1]


def likelihood(x, D, M, noise):
    """Penalised negative log likelihood of the rows of D, and its gradient in the log variances."""
    v = np.exp(x)
    P = np.linalg.inv(sum(a * m for a, m in zip(v, M)) + np.diag(noise))
    Z = D @ P
    f = -0.5 * len(D) * np.linalg.slogdet(P)[1] + 0.5 * (Z * D).sum() + 0.005 * ((x + 5) ** 2).sum()
    g = np.array([0.5 * a * (len(D) * (P * m).sum() - ((Z @ m) * Z).sum()) for a, m in zip(v, M)]) + 0.01 * (x + 5)
    return f, g


def fit(space, training, use=EFFECTS):
    """Reference, noise and variance components from training epochs (dicts with a "rested" flag)."""
    L = np.array([space.vector(e) for e in training])
    rested = np.array([e["rested"] for e in training])
    ref = np.median(L[rested], 0)
    # Probe noise: scatter of rested epochs after removing each epoch's common level, pooled by kind.
    R = L[rested] - ref
    noise = np.zeros(len(space.cells))
    kinds = defaultdict(list)
    for i, c in enumerate(space.cells):
        kinds[c[0] if c[0] != "wr" else c[:2]].append(i)
    for ix in kinds.values():
        r = R[:, ix] - np.median(R[:, ix], 1, keepdims=True)
        noise[ix] = max((1.4826 * np.median(np.abs(r))) ** 2, 1e-5)
    D = L[~rested] - ref
    warm = D.mean(0)
    A = masks(space, warm)
    M = [A[k] for k in use]

    best = minimize(likelihood, np.full(len(M), -5.0), args=(D, M, noise), jac=True, method="L-BFGS-B", bounds=[(-14, 1)] * len(M))
    var = dict.fromkeys(EFFECTS, 0.0) | dict(zip(use, map(float, np.exp(best.x))))
    return StateModel(space, ref, noise, [var[k] for k in EFFECTS], warm=warm), {"nll": float(best.fun), "variances": var, "epochs": len(D)}


# ------------------------------------------------------------------ max-plus model on log cells
class Workload:
    """Log interval between completions as a function of log cells; vectorised over samples."""
    STAGES = ["net", "cpu", "rec", "sto"]

    def __init__(self, space, c, size, stored):
        self.c, ix = c, space.ix
        s, v, pay, p, e = c["scheme"], c["verifier"], c["payload"], c["p"], c["e"]
        b = np.searchsorted(PAYLOADS, pay)
        b = int(np.clip(b, 1, len(PAYLOADS) - 1))
        lo, hi = PAYLOADS[b - 1], PAYLOADS[b]
        f = (pay - lo) / (hi - lo)
        self.pay = [(lo, 1 - f), (hi, f)]
        cell = lambda q, pp, ee, k: ix[("svc", s, v, q, pp, ee, k)]
        # log t = sum of weights * cells, for each payload node and class.
        self.cpu = []
        if p:
            a = (p - 1) / 3
            self.cpu.append((p, [(w, [(cell(q, 1, 0, "P"), 1 - a), (cell(q, 4, 0, "P"), a - e / 8), (cell(q, 4, 8, "P"), e / 8)]) for q, w in self.pay]))
        if e:
            a = (e - 1) / 7
            self.cpu.append((e, [(w, [(cell(q, 0, 1, "E"), 1 - a), (cell(q, 0, 8, "E"), a - p / 4), (cell(q, 4, 8, "E"), p / 4)]) for q, w in self.pay]))
        self.net = 8 * size / c["net_bps"] if c.get("net_bps") else 0.0
        sizes = sorted(x[1] for x in space.cells if x[0] == "copy")

        def interp(kind, x):
            x = min(max(x, sizes[0]), sizes[-1])
            j = int(np.clip(np.searchsorted(sizes, x), 1, len(sizes) - 1))
            g = (x - sizes[j - 1]) / (sizes[j] - sizes[j - 1])
            return [(ix[(kind, sizes[j - 1])], 1 - g), (ix[(kind, sizes[j])], g)]
        self.copy, self.rec = interp("copy", size), interp("rec", stored)
        self.block = c["block"] * stored
        kind = c.get("storage", "memory")
        self.sto = None
        if kind == "emulated":
            self.sto = self.block / c["disk_bps"] / c["block"]
        elif kind in ("buffered", "durable"):
            d = kind == "durable"
            x = sorted(q[2] for q in space.cells if q[0] == "wr" and q[1] == d)
            g = (self.block - x[0]) / (x[1] - x[0])
            self.sto = [(ix[("wr", d, x[0])], (1 - g) / c["block"]), (ix[("wr", d, x[1])], g / c["block"])]
            self.floor = min(1.0, self.block / x[0]) / c["block"]
        used = {i for _, nodes in self.cpu for _, cells in nodes for i, w in cells if w} | {i for i, _ in self.copy + self.rec}
        if isinstance(self.sto, list):
            used |= {i for i, _ in self.sto}
        self.used = sorted(used)

    def stages(self, l):
        """Seconds per transaction of each stage; `l` has shape (..., cells)."""
        rate = 0
        for n, nodes in self.cpu:
            t = sum(w * np.exp(sum(a * l[..., i] for i, a in cells)) for w, cells in nodes)
            rate = rate + n / t
        z = np.zeros(l.shape[:-1] + (4,))
        z[..., 0] = np.maximum(self.net, sum(a * np.exp(l[..., i]) for i, a in self.copy))
        z[..., 1] = 1 / rate
        z[..., 2] = sum(a * np.exp(l[..., i]) for i, a in self.rec)
        if isinstance(self.sto, list):
            z[..., 3] = np.maximum(sum(a * np.exp(l[..., i]) for i, a in self.sto), 0.2 * self.floor * np.exp(l[..., self.sto[0][0]]))
        elif self.sto:
            z[..., 3] = self.sto
        return z

    def log_interval(self, l):
        return np.log(self.stages(l).max(-1))

    def gradients(self, l, n, aware=True):
        """Rows g(sample) = d log(interval)/d l. `aware=False` averages over all stages instead."""
        h = 1e-5
        G = np.zeros((*l.shape[:-1], n)) if aware else np.zeros((*l.shape[:-1], 4, n))
        z0 = self.stages(l)
        for i in self.used:
            m = l.copy()
            m[..., i] += h
            z1 = self.stages(m)
            if aware:
                G[..., i] = (np.log(z1.max(-1)) - np.log(z0.max(-1))) / h
            else:
                G[..., i] = np.where(z0 > 0, np.log(np.maximum(z1, 1e-300)) - np.log(np.maximum(z0, 1e-300)), 0) / h
        return G


def goal(model, workloads, mean=None, cov=None, samples=64, aware=True, seed=1):
    """W = E[g g^T] averaged over target workloads; J(S) = trace(W Cov_S) is the expected squared
    error of the predicted log throughput to first order."""
    rng = np.random.default_rng(seed)
    mean = model.ref if mean is None else mean
    cov = model.K if cov is None else cov
    n = len(mean)
    w, V = np.linalg.eigh(cov)
    l = mean + rng.standard_normal((samples, n)) @ (V * np.sqrt(np.clip(w, 0, None))).T
    W = np.zeros((n, n))
    for x in workloads:
        G = x.gradients(l, n, aware).reshape(-1, n)
        W += G.T @ G / len(G)
    return W / len(workloads)
