"""Independent recomputation of every Rust result from the raw samples.

Shares no code with src/: statistics come from NumPy/SciPy, the cost model is written out
again from the equations in the report. Writes results/validation.json; exit status 1 if
any comparison disagrees.
"""
import collections, glob, json, math, pathlib, sys
import numpy as np, pandas as pd
from scipy import stats

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW, RES = ROOT / "data/raw", ROOT / "results"
checks = collections.OrderedDict()


def compare(group, what, rust, mine, rel=1e-6, ab=1e-6):
    """CSV values carry six decimals, hence the absolute tolerance."""
    g = checks.setdefault(group, {"compared": 0, "mismatches": []})
    g["compared"] += 1
    both_missing = (rust is None or pd.isna(rust)) and (mine is None or pd.isna(mine))
    if not both_missing and not (rust is not None and mine is not None and math.isclose(rust, mine, rel_tol=rel, abs_tol=ab)):
        g["mismatches"].append({"item": what, "rust": None if rust is None else float(rust), "python": None if mine is None else float(mine)})


def require(group, what, ok):
    g = checks.setdefault(group, {"compared": 0, "mismatches": []})
    g["compared"] += 1
    if not ok:
        g["mismatches"].append({"item": what})


def jsonl(p):
    with open(p, encoding="utf8") as f:
        return [json.loads(x) for x in f]


def ci(v, level=0.95):
    v = np.asarray(v, float)
    m, h = v.mean(), stats.t.ppf(0.5 + level / 2, len(v) - 1) * stats.sem(v)
    return m, m - h, m + h


def paired(a, b):
    m, lo, hi = ci(np.log(np.asarray(a) / np.asarray(b)))
    return math.exp(m), math.exp(lo), math.exp(hi)


# ---------------------------------------------------------------- raw data
cells, comps, sizes = collections.defaultdict(dict), collections.defaultdict(list), {}
files = 0
for d in ("main", "sweep", "pool", "cores", "placement", "builds", "power", "wsl"):
    for p in sorted(glob.glob(str(RAW / d / "*.jsonl"))):
        files += 1
        rows = jsonl(p)
        h = rows[0]
        require("raw schema", p, h["type"] == "header" and h["schema"] == 1 and h["debug_assertions"] is False)
        tag, hz = h.get("tag") or d, h["tsc_hz"]
        for r in rows[1:]:
            if r["type"] == "cell":
                us = np.array(r["ticks"], float) / r["batch"] / hz * 1e6
                require("raw schema", f"{p} positive ticks", len(us) >= 10 and (us > 0).all())
                k = (tag, r["alg"], r["imp"], r["op"], r["msg_len"])
                require("raw schema", f"{p} duplicate {k}", h["run"] not in cells[k])
                cells[k][h["run"]] = (us, r["batch"])
            elif r["type"] == "component" and tag == "main":
                comps[(r["name"], r["len"])].append(np.median(np.array(r["ticks"], float) / r["batch"] / hz * 1e9))
            elif r["type"] == "sizes" and tag == "main":
                z = sizes.setdefault((r["info"]["alg"], r["info"]["imp"]), [r["pk"], r["sk"], []])
                require("raw schema", f"{p} size drift", z[:2] == [r["pk"], r["sk"]])
                z[2] += r["sig"]

# ---------------------------------------------------------------- latency statistics
S = pd.read_csv(RES / "summary.csv")
require("latency statistics", "same cells", len(S) == len(cells))
for r in S.itertuples():
    k = (r.campaign, r.alg, r.imp, r.op, r.msg_len)
    runs = [cells[k][i][0] for i in sorted(cells[k])]
    single = all(b == 1 for _, b in cells[k].values())
    x = np.concatenate(runs)
    m, d = ci([u.mean() for u in runs]), ci([np.median(u) for u in runs])
    meds = np.array([np.median(u) for u in runs])
    q = lambda p, need: np.percentile(x, p) if single and len(x) >= need else None
    for name, rust, mine in [
        ("runs", r.runs, len(runs)), ("samples", r.samples, len(x)),
        ("mean", r.mean_us, m[0]), ("mean_lo", r.mean_lo, m[1]), ("mean_hi", r.mean_hi, m[2]),
        ("median", r.median_us, d[0]), ("median_lo", r.median_lo, d[1]), ("median_hi", r.median_hi, d[2]),
        ("sd", r.sd_us, x.std(ddof=1)), ("cv_within", r.cv_within, x.std(ddof=1) / x.mean()),
        ("cv_between", r.cv_between, meds.std(ddof=1) / meds.mean()), ("min", r.min_us, x.min()), ("max", r.max_us, x.max()),
        ("p50", r.p50_us, q(50, 20)), ("p95", r.p95_us, q(95, 200)), ("p99", r.p99_us, q(99, 1000)),
    ]:
        compare("latency statistics", f"{k} {name}", rust, mine, 2e-6)
    compare("unit conversions", f"{k} ops/s", r.ops_per_s, 1e6 / m[0], 1e-5, 1e-3)

C = pd.read_csv(RES / "components.csv")
for r in C.itertuples():
    m = ci(comps[(r.component, r.len)])
    for rust, mine in zip((r.median_ns, r.lo, r.hi), m):
        compare("components", f"{r.component} {r.len}", rust, mine, 1e-6, 1e-4)

# ---------------------------------------------------------------- sizes against the specifications
Z = pd.read_csv(RES / "sizes.csv")
SPEC = {  # public key, maximum signature; FIPS 204 table 2, FIPS 205 table 2, Falcon specification table 3.3
    "ed25519": (32, 64), "ecdsa-secp256k1": (33, 64), "ecdsa-p256": (33, 64),
    "ml-dsa-44": (1312, 2420), "ml-dsa-65": (1952, 3309), "ml-dsa-87": (2592, 4627),
    "falcon-padded-512": (897, 666), "falcon-padded-1024": (1793, 1280), "fn-dsa-512": (897, 666), "fn-dsa-1024": (1793, 1280),
    "slh-dsa-sha2-128s": (32, 7856), "slh-dsa-sha2-128f": (32, 17088),
}
for r in Z.itertuples():
    pk, sk, sig = sizes[(r.alg, r.imp)]
    sig = np.array(sig, float)
    for name, rust, mine in [("pk", r.pk, pk), ("sk", r.sk, sk), ("mean", r.sig_mean, sig.mean()), ("min", r.sig_min, sig.min()),
                             ("max", r.sig_max, sig.max()), ("sd", r.sig_sd, sig.std(ddof=1)), ("auth", r.auth_mean, pk + sig.mean())]:
        compare("sizes", f"{r.alg}:{r.imp} {name}", rust, mine, 1e-6, 1e-4)
    if r.alg in SPEC:
        require("sizes match specification", r.alg, pk == SPEC[r.alg][0] and (sig == SPEC[r.alg][1]).all())
    else:
        spec = {"falcon-512": (897, 752), "falcon-1024": (1793, 1462)}[r.alg]
        require("sizes match specification", r.alg, pk == spec[0] and sig.max() <= spec[1])

# ---------------------------------------------------------------- ratios and claims
R = pd.read_csv(RES / "ratios.csv")
med = lambda k: {i: np.median(u) for i, (u, _) in cells[k].items()}
for r in R.itertuples():
    ref = r.reference.split(":")
    a, b = med((r.campaign, r.alg, r.imp, r.op, 32)), med((r.campaign, *ref, r.op, 32))
    ks = sorted(set(a) & set(b))
    for rust, mine in zip((r.ratio, r.lo, r.hi), paired([a[i] for i in ks], [b[i] for i in ks])):
        compare("ratios", f"{r.campaign} {r.alg}:{r.imp} {r.op}", rust, mine, 1e-5)

claims = json.loads((RES / "claims.json").read_text())
claimed = {c["id"]: c["value"] for c in json.loads((ROOT / "config/claims.json").read_text())["claims"]}
for g in claims["headline"] + claims["grid"]:
    m = g["measured"]
    if g["claim"] in ("C1", "C2"):
        mine = ci(list(med(("main", g["alg"], g["imp"], g["op"], 32)).values()))
    elif g["claim"] == "C3":
        (ea, fa), (ei, fi) = g["alg"].split("/"), g["imp"].split("/")
        a, b = med(("main", ea, ei, g["op"], 32)), med(("main", fa, fi, g["op"], 32))
        mine = paired([a[i] for i in sorted(a)], [b[i] for i in sorted(a)])
    else:
        auth = lambda k: sizes[k][0] + np.mean(sizes[k][2])
        mine = (auth((g["alg"].split("/")[0], g["imp"])) / auth(("ed25519", "dalek")),) * 3
    for rust, x in zip((m["estimate"], m["lo"], m["hi"]), mine):
        compare("claims", f"{g['claim']} {g['alg']} {g['imp']} {g['op']}", rust, x, 1e-9)
    c = claimed[g["claim"]]
    err = abs(c - mine[0]) / mine[0]
    cls = "reproduced" if mine[1] <= c <= mine[2] or err <= 0.05 else "approximately reproduced" if err <= 0.2 else "not reproduced"
    require("claim classes", f"{g['claim']} {g['alg']} {g['imp']} {g['op']}", cls == g["class"] and c == g["claimed"])

# ---------------------------------------------------------------- concurrency and engineering
conc = collections.defaultdict(list)
for p in sorted(glob.glob(str(RAW / "concurrent/*.jsonl"))):
    for r in jsonl(p)[1:]:
        conc[(r["alg"], r["imp"], r["threads"])].append((sum(r["ops"]) / r["wall_s"], r["cpu_s"] / r["wall_s"]))
for r in pd.read_csv(RES / "concurrency.csv").itertuples():
    v = np.array(conc[(r.alg, r.imp, r.threads)])
    one = np.array(conc[(r.alg, r.imp, 1)])[:, 0].mean()
    for rust, mine in zip((r.ops_per_s, r.lo, r.hi, r.speedup, r.busy_cores), (*ci(v[:, 0]), v[:, 0].mean() / one, v[:, 1].mean())):
        compare("concurrency", f"{r.alg} {r.threads}", rust, mine, 1e-5, 1e-3)

ab = collections.defaultdict(dict)
for r in jsonl(RAW / "engineering.jsonl"):
    if r["type"] == "ab":
        ab[(r["experiment"], r["metric"], r["variant"])][r["rep"]] = r["value"]
for r in pd.read_csv(RES / "engineering.csv").itertuples():
    a, b = ab[(r.experiment, r.metric, r.variant)], ab[(r.experiment, r.metric, "v0")]
    ks = sorted(set(a) & set(b))
    a, b = np.array([a[i] for i in ks]), np.array([b[i] for i in ks])
    p = paired(a, b)
    for rust, mine in zip((r.baseline_mean, r.variant_mean, r.difference, r.ratio, r.ratio_lo, r.ratio_hi, r.percent_change),
                          (b.mean(), a.mean(), a.mean() - b.mean(), *p, (p[0] - 1) * 100)):
        compare("engineering", f"{r.experiment} {r.metric} {r.variant}", rust, mine, 1e-4, 6e-3)

# ---------------------------------------------------------------- cost model, from the equations
cfg = json.loads((ROOT / "config/model.json").read_text())
prim = json.loads((ROOT / "config/experiment.json").read_text())["primary"]
ref, over, st = cfg["reference_bytes"], cfg["registration_overhead_bytes"], cfg["state_entry_overhead_bytes"]
scheme = {}
for alg, imp in prim.items():
    runs = [u.mean() for u, _ in cells[("main", alg, imp, "verify_wire", 32)].values()]
    scheme[alg] = (sizes[(alg, imp)][0], np.mean(sizes[(alg, imp)][2]), np.mean(runs) * 1e-6)


def auth(alg, mode, k, f):
    pk, sig, _ = scheme[alg]
    return k * (pk + sig) if mode == "inline" else k * (sig + f * (pk + over) + (1 - f) * ref)


P = pd.read_csv(RES / "model_projections.csv")
for r in P.itertuples():
    pk, _, t = scheme[r.alg]
    a = auth(r.alg, r.mode, r.sigs_per_tx, r.new_fraction)
    tx, secs = r.payload + a, 24 * 3600
    state = 0 if r.mode == "inline" else r.sigs_per_tx * r.new_fraction * (pk + st)
    load = r.tps * r.sigs_per_tx * t
    for name, mine in {
        "auth_bytes_per_tx": a, "tx_bytes": tx, "auth_share": a / tx, "auth_mbit_s": a * r.tps * 8 / 1e6, "total_mbit_s": tx * r.tps * 8 / 1e6,
        "chain_gb_day": tx * r.tps * secs / 1e9, "chain_gb_month": tx * r.tps * secs * 30 / 1e9, "chain_gb_year": tx * r.tps * secs * 365 / 1e9,
        "auth_gb_day": a * r.tps * secs / 1e9, "auth_gb_year": a * r.tps * secs * 365 / 1e9,
        "state_gb_day": state * r.tps * secs / 1e9, "state_gb_year": state * r.tps * secs * 365 / 1e9,
        "verify_core_s_per_s": load, "cores_required": math.ceil(load / cfg["target_core_utilisation"]),
    }.items():
        compare("cost model projections", f"{r.alg} {r.mode} {r.tps} {name}", getattr(r, name), mine, 1e-5, 1e-4)
for r in pd.read_csv(RES / "model_blocks.csv").itertuples():
    a = auth(r.alg, r.mode, 1, cfg["default_new_account_fraction"])
    tx = cfg["default_payload_bytes"] + a
    n1 = math.floor((r.block_bytes - cfg["block_header_bytes"]) / tx)
    n2 = math.floor(r.interval_s * cfg["verification_share_of_interval"] / scheme[r.alg][2])
    for rust, mine in ((r.tx_by_size, n1), (r.tx_by_cpu, n2), (r.tx_per_block, min(n1, n2)), (r.tps, min(n1, n2) / r.interval_s),
                       (r.auth_share_of_block, min(n1, n2) * a / r.block_bytes)):
        compare("cost model blocks", f"{r.alg} {r.mode} {r.block_bytes}/{r.interval_s}", rust, mine, 1e-5, 1e-4 if rust < 1 else 1.0)
for r in pd.read_csv(RES / "model_amortised.csv").itertuples():
    compare("cost model amortisation", f"{r.alg} {r.signatures}", r.amortised_key_bytes, (r.pk + over + (r.signatures - 1) * ref) / r.signatures)
for r in pd.read_csv(RES / "model_inputs.csv").itertuples():
    def brute(state):  # direct search instead of the closed form
        return next((n for n in range(1, 10_000) if r.pk + over + (n - 1) * ref + (r.pk + st if state else 0) < n * r.pk), None)
    compare("cost model break-even", r.alg, r.break_even_chain, brute(False))
    compare("cost model break-even", r.alg + " with state", r.break_even_chain_and_state, brute(True))

bad = sum(len(g["mismatches"]) for g in checks.values())
out = {"raw_files": files, "checks": {k: {"compared": v["compared"], "mismatches": len(v["mismatches"]), "examples": v["mismatches"][:5]} for k, v in checks.items()},
       "total_compared": sum(g["compared"] for g in checks.values()), "total_mismatches": bad}
(RES / "validation.json").write_text(json.dumps(out, indent=2) + "\n", newline="\n")
for k, v in checks.items():
    print(f"{k:28} {v['compared']:>7} compared {len(v['mismatches']):>4} mismatches")
    for m in v["mismatches"][:3]:
        print("    ", m)
sys.exit(1 if bad else 0)
