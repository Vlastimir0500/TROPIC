"""Throughput predictions for the testbed, from isolated component calibrations only.

Nothing here reads a pipeline measurement: `Calibration` accepts calibration files, and `predict`
takes a configuration. Units are seconds and bytes."""
import json, pathlib
from collections import defaultdict
from statistics import median
import numpy as np

WINDOW, BUFFERS = 512, 2
CHIP = {"P": 4, "E": 8}  # verification cores available on the machine
FULL = {"P": 4, "E": 8}  # worker counts used in the calibration besides 1
MODELS = ["verification_only", "sequential", "ideal_bottleneck", "homogeneous", "proposed"]
ABLATIONS = ["no_contention", "no_handoff", "no_fixed_storage_cost", "closed_form"]


class Calibration:
    def __init__(self, files):
        service, transport, write = defaultdict(list), defaultdict(list), defaultdict(list)
        self.idle = defaultdict(list)  # same, with the link, recorder and writer cores idle
        for f in files:
            for line in pathlib.Path(f).read_text().splitlines():
                r = json.loads(line)
                if r["type"] == "service":
                    key = r["scheme"], r["verifier"], r["class"], r["workers"], r["payload"]
                    (service if r["support"] else self.idle)[key].append(r["seconds"])
                elif r["type"] == "transport":
                    transport[round(r["bytes"])].append((r["copy_s"], r["record_s"]))
                elif r["type"] == "write":
                    write[r["durable"], r["bytes"]].append(r["mean_s"])
                elif r["type"] == "run":
                    raise ValueError(f"{f} holds pipeline measurements, not calibrations")
        self.service = {k: median(v) for k, v in service.items()}
        self.lines = {}  # parse+verify time is affine in the payload
        for key in {k[:4] for k in self.service}:
            x = np.array(sorted(k[4] for k in self.service if k[:4] == key), float)
            y = np.array([self.service[(*key, int(v))] for v in x])
            q, p = np.polyfit(x, y, 1, w=1 / y)
            self.lines[key] = (p, q)
        self.sizes = np.array(sorted(transport), float)
        self.copy = np.array([median(a for a, _ in transport[int(s)]) for s in self.sizes])
        self.record = np.array([median(b for _, b in transport[int(s)]) for s in self.sizes])
        self.write = {}
        for durable in (False, True):
            x = np.array(sorted(b for d, b in write if d == durable), float)
            y = np.array([median(write[durable, int(v)]) for v in x])
            beta, alpha = np.polyfit(x, y, 1, w=1 / y)
            self.write["durable" if durable else "buffered"] = (max(alpha, 0.0), beta)

    def worker(self, scheme, verifier, cls, n, payload):
        """Service time of one worker while `n` workers of its class are busy."""
        def t(k):
            p, q = self.lines[scheme, verifier, cls, k]
            return p + q * payload
        if n <= 1:
            return t(1)
        f = (n - 1) / (FULL[cls] - 1)
        return (1 - f) * t(1) + f * t(FULL[cls])


def stages(cal, c, size, stored, contention=True, handoff=True, fixed=True, homogeneous=False):
    """Stage times (link, [worker times], record, store per block) for configuration `c`."""
    v, pay = c["verifier"], c["payload"]
    p, e = c["p"], c["e"]
    times = [cal.worker(c["scheme"], v, "P", p if contention else 1, pay)] * p
    times += [cal.worker(c["scheme"], v, "E", e if contention else 1, pay)] * e
    if homogeneous:
        rate = {k: 1 / cal.worker(c["scheme"], v, k, 1, pay) for k in CHIP}
        mean = sum(CHIP[k] * rate[k] for k in CHIP) / sum(CHIP.values())
        times = [1 / mean] * (p + e)
    copy = float(np.interp(size, cal.sizes, cal.copy)) if handoff else 0.0
    record = float(np.interp(stored, cal.sizes, cal.record)) if handoff else 0.0
    net = c.get("net_bps", 0)
    link = max(8 * size / net if net else 0.0, copy)
    block = c["block"] * stored
    kind = c.get("storage", "memory")
    if kind == "memory":
        store = 0.0
    elif kind == "emulated":
        store = block / c["disk_bps"]
    else:
        alpha, beta = cal.write[kind]
        store = (alpha if fixed else 0.0) + beta * block
    return link, times, record, store


def recurrence(link, times, record, store, block, blocks, round_robin=False, window=WINDOW, buffers=BUFFERS):
    """Steady rate from the event recurrences, measured over the same blocks as the testbed."""
    phi, x3, y, ends = [0.0] * len(times), [0.0] * window, [], []
    x1 = last = 0.0
    for j in range(blocks * block):
        x1 = max(x1, x3[j % window]) + link
        w = j % len(times) if round_robin else phi.index(min(phi))
        phi[w] = max(x1, phi[w]) + times[w]
        m = j // block
        free = y[m - buffers] if j % block == 0 and m >= buffers else 0.0
        last = max(phi[w], last, free) + record
        x3[j % window] = last
        if (j + 1) % block == 0:
            ends.append(last)
            y.append(max(last, y[-1] if y else 0.0) + store)
    a = min(max(blocks // 4, 2), blocks - 2)
    return (blocks - 1 - a) * block / (ends[-1] - ends[a])


def vector(link, times, record, store, block, round_robin=False):
    """Mean stage times per transaction: (net, cpu, rec, sto)."""
    cpu = max(times) / len(times) if round_robin else 1 / sum(1 / t for t in times)
    return {"net": link, "cpu": cpu, "rec": record, "sto": store / block}


def predict(cal, c, size, stored, model="proposed"):
    """Predicted steady throughput in transactions per second."""
    b, rr = c["block"], c.get("policy") == "round_robin"
    off = {"no_contention": "contention", "no_handoff": "handoff", "no_fixed_storage_cost": "fixed"}
    if c.get("mode") == "sequential" and model == "proposed":
        one = dict(c, p=1 if c["p"] else 0, e=0 if c["p"] else 1)
        link, times, record, store = stages(cal, one, size, stored)
        return 1 / (link + times[0] + record + store / b)
    if model == "verification_only":
        return 1 / vector(*stages(cal, c, size, stored), b, rr)["cpu"]
    if model == "sequential":
        return 1 / sum(vector(*stages(cal, c, size, stored), b, rr).values())
    if model == "ideal_bottleneck":  # textbook min(C, B/S, D/S): nominal rates only
        return 1 / max(vector(*stages(cal, c, size, stored, False, False, False), b, rr).values())
    if model == "homogeneous":
        return 1 / max(vector(*stages(cal, c, size, stored, homogeneous=True), b, rr).values())
    s = stages(cal, c, size, stored, **({off[model]: False} if model in off else {}))
    rate = 1 / max(vector(*s, b, rr).values())
    if model == "closed_form":
        return rate
    blocks = max(12, min(int(rate * c.get("secs", 0.6) / b), 24_000 // b))
    return recurrence(*s, b, max(blocks, 12), rr)


def bottleneck(cal, c, size, stored):
    """Predicted limiting stage and the ratio of the largest to the second-largest stage time."""
    z = vector(*stages(cal, c, size, stored), c["block"], c.get("policy") == "round_robin")
    order = sorted(z, key=z.get, reverse=True)
    return order[0], z[order[0]] / z[order[1]], z


# Mean serialized sizes without the payload: 12-byte header, public key and (mean) signature.
OVERHEAD = {"ed25519": 12 + 32 + 64, "falcon-512": 12 + 897 + 666, "ml-dsa-44": 12 + 1312 + 2420}


def sizes(c):
    size = OVERHEAD[c["scheme"]] + c["payload"]
    return size, 1 + (c["payload"] if c.get("persist") == "pruned" else size)
