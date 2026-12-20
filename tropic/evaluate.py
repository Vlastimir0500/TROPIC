"""Scores the frozen predictions against the held-out runs. Writes results/tropic/*.csv and evaluation.json."""
import json, math, pathlib, time
from collections import defaultdict
import numpy as np, pandas as pd
from scipy import stats
from tropic import model as M
from tropic.design import ROOT, DATA, calibration

OUT = ROOT / "results/tropic"
RNG = np.random.default_rng(20261220)
B = 10_000


def load(folder):
    """One row per run; throughput is recomputed from counts and times rather than trusted."""
    rows = []
    for f in sorted((DATA / folder).glob("run_*.jsonl")):
        lines = [json.loads(x) for x in f.read_text().splitlines()]
        if lines[-1]["type"] != "end":
            raise SystemExit(f"{f.name} is incomplete")
        for r in lines:
            if r["type"] != "run":
                continue
            c, o = r["config"], r["outcome"]
            tps = o["span_tx"] / o["span_s"]
            assert abs(tps / o["tps"] - 1) < 1e-9 and o["transactions"] == o["blocks"] * c["block"]
            lat, sto = o["latency_us"] or [None] * 3, o["stored_latency_us"] or [None] * 3
            rows.append({"file": f.name, "position": r["position"], **c, "tps": tps, "tps_whole": o["tps_whole"],
                         "errors": o["verdict_errors"], "rejected": o["rejected"], "transactions": o["transactions"],
                         "wire_bytes": o["wire_bytes"], "stored_bytes": o["stored_bytes"], "queue": o["queue_mean"],
                         "busy": sum(o["worker_busy_s"]) / o["elapsed_s"] / (c["p"] + c["e"]),
                         "p50": lat[0], "p95": lat[1], "p99": lat[2], "stored_p50": sto[0], "stored_p95": sto[1],
                         "file_bytes": o["file_bytes"], "cpu_s": o["cpu_s"], "elapsed_s": o["elapsed_s"]})
    return pd.DataFrame(rows)


def t_interval(v):
    v = np.asarray(v, float)
    h = stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)) if len(v) > 1 else math.nan
    return v.mean() - h, v.mean() + h


def bootstrap(frame, stat, cluster="pair"):
    """95 % percentile interval, resampling whole pairs of configurations."""
    groups = [g.index.to_numpy() for _, g in frame.groupby(cluster)]
    v = {k: frame[k].to_numpy() for k in frame.columns if frame[k].dtype.kind in "fib"}
    pos = {ix: n for n, ix in enumerate(frame.index)}
    groups = [np.array([pos[i] for i in g]) for g in groups]
    out = []
    for _ in range(B):
        pick = np.concatenate([groups[i] for i in RNG.integers(0, len(groups), len(groups))])
        out.append(stat({k: x[pick] for k, x in v.items()}))
    return [float(x) for x in np.nanpercentile(out, [2.5, 97.5])]


def errors(pred, obs):
    e = np.asarray(pred) - np.asarray(obs)
    p = 100 * np.abs(e) / np.asarray(obs)
    return {"mae_tps": float(np.abs(e).mean()), "rmse_tps": float(np.sqrt((e**2).mean())), "mdape": float(np.median(p)),
            "p90_ape": float(np.percentile(p, 90)), "max_ape": float(p.max()), "bias_percent": float(np.mean(100 * e / obs))}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cal = calibration()
    pred = json.loads((DATA / "predictions_heldout.json").read_text())
    groups = json.loads((DATA / "groups_heldout.json").read_text())
    runs = load("heldout")
    runs["group"] = runs.id.map(groups)
    assert runs.errors.sum() == 0, "wrong verdicts"
    runs.to_csv(OUT / "runs.csv", index=False, lineterminator="\n")
    n_proc = runs.file.nunique()
    counts = runs.groupby("id").size()
    assert (counts == n_proc).all() and set(counts.index) == set(groups), "every process runs every configuration"

    # One row per configuration.
    agg = runs.groupby("id").agg(tps=("tps", "median"), tps_mean=("tps", "mean"), sd=("tps", "std"), p50=("p50", "median"),
                                 p95=("p95", "median"), p99=("p99", "median"), stored_p50=("stored_p50", "median"),
                                 queue=("queue", "median"), busy=("busy", "median"))
    meta = runs.drop_duplicates("id").set_index("id")[["group", "scheme", "verifier", "payload", "block", "p", "e", "placement", "policy", "mode",
                                                       "net_bps", "storage", "disk_bps", "persist", "rate", "slow", "wire_bytes", "stored_bytes"]]
    conf = meta.join(agg)
    ci = runs.groupby("id").tps.apply(t_interval)
    conf["lo"], conf["hi"], conf["cv"] = ci.str[0], ci.str[1], conf.sd / conf.tps_mean

    v = conf[conf.group.isin(["stratified", "sweep"])].copy()
    v["pair"] = [i.split(".")[0] for i in v.index]
    for m in M.MODELS + M.ABLATIONS:
        v[m] = [pred[i]["tps"][m] for i in v.index]
        v["ape_" + m] = 100 * (v[m] - v.tps).abs() / v.tps
    v["stage"] = [pred[i]["stage"] for i in v.index]
    v["margin"] = [pred[i]["margin"] for i in v.index]
    z = {i: pred[i]["z"] for i in v.index}
    v["A"] = [z[i]["cpu"] for i in v.index]
    v["mu"] = [max(x for k, x in z[i].items() if k != "cpu") for i in v.index]
    v.to_csv(OUT / "configurations.csv", lineterminator="\n")
    conf.to_csv(OUT / "all_configurations.csv", lineterminator="\n")
    R = {"processes": int(n_proc), "configurations": int(len(conf)), "runs": int(len(runs)), "validation_configurations": int(len(v)),
         "transactions_verified": int(runs.transactions.sum()), "wrong_verdicts": int(runs.errors.sum()),
         "median_cv": float(conf.cv.median()), "file_gib": float(runs.file_bytes.sum() / 2**30)}

    # Models.
    R["models"] = {}
    for m in M.MODELS + M.ABLATIONS:
        r = errors(v[m], v.tps)
        r["mdape_ci"] = bootstrap(v, lambda d, k="ape_" + m: np.median(d[k]))
        r["by_group"] = {g: float(x["ape_" + m].median()) for g, x in v.groupby("group")}
        r["by_stage"] = {g: float(x["ape_" + m].median()) for g, x in v.groupby("stage")}
        if m != "proposed":
            r["extra_error"] = float((v["ape_" + m] - v.ape_proposed).mean())
            r["extra_error_ci"] = bootstrap(v, lambda d, k="ape_" + m: (d[k] - d["ape_proposed"]).mean())
            r["better_than_proposed"] = int((v["ape_" + m] < v.ape_proposed).sum())
        t = time.perf_counter()
        for i in list(v.index)[:20]:
            c = v.loc[i].to_dict()
            M.predict(cal, c, *M.sizes(c), m)
        r["milliseconds_per_prediction"] = (time.perf_counter() - t) / 20 * 1e3
        R["models"][m] = r
    p = R["models"]["proposed"]
    R["H1"] = {"mdape": p["mdape"], "ci": p["mdape_ci"], "verdict": "supported" if p["mdape_ci"][1] < 10 else "inconclusive" if p["mdape"] < 10 else "not supported"}
    h = R["models"]["homogeneous"]
    R["H4"] = {"mean_difference": h["extra_error"], "ci": h["extra_error_ci"], "verdict": "supported" if h["extra_error_ci"][0] > 0 else "not supported",
               "homogeneous_mdape": h["mdape"], "by_mix": {f"{a}P+{b}E": [float(x.ape_homogeneous.median()), float(x.ape_proposed.median())] for (a, b), x in v.groupby(["p", "e"])},
               "cpu_bound": [float(x) for x in v[v.stage == "cpu"][["ape_homogeneous", "ape_proposed"]].median()]}

    # H2: elasticities, paired within a process.
    wide = runs.pivot(index="file", columns="id", values="tps")
    el = defaultdict(dict)
    for i in conf.index[conf.group == "perturbed"]:
        base, stage = i.split("/")
        el[base][stage] = float((-np.log(wide[i] / wide[base]) / math.log(1.25)).median())
    rows = []
    for base, e in el.items():
        o = sorted(e, key=e.get, reverse=True)
        c = v.loc[base].to_dict()
        zi = M.vector(*M.stages(cal, c, *M.sizes(c), False, False, False), c["block"])
        zh = M.vector(*M.stages(cal, c, *M.sizes(c), homogeneous=True), c["block"])
        rows.append({"id": base, **{f"e_{k}": e.get(k) for k in ("net", "cpu", "rec", "sto")}, "observed": o[0],
                     "clear": e[o[0]] >= 0.6 and e[o[1]] <= 0.3, "predicted": v.stage[base], "margin": v.margin[base],
                     "ideal": max(zi, key=zi.get), "homogeneous": max(zh, key=zh.get), "verification_only": "cpu"})
    e = pd.DataFrame(rows).set_index("id")
    e.to_csv(OUT / "elasticity.csv", lineterminator="\n")
    k = e[e.clear]
    ok = int((k.observed == k.predicted).sum())
    iv = stats.binomtest(ok, len(k)).proportion_ci(0.95) if len(k) else (math.nan,) * 2
    R["H2"] = {"cases": int(len(e)), "clear": int(len(k)), "correct": ok, "proportion": ok / max(len(k), 1), "ci": [float(iv[0]), float(iv[1])],
               "all_cases_correct": int((e.observed == e.predicted).sum()), "observed_counts": k.observed.value_counts().to_dict(),
               "other_models": {m: int((k.observed == k[m]).sum()) for m in ("ideal", "homogeneous", "verification_only")},
               "verdict": "supported" if len(k) and ok / len(k) >= 0.9 else "not supported"}

    # Gains from the faster library, paired within a process.
    rows = []
    for pair, x in v.groupby("pair"):
        a, b = f"{pair}.0", f"{pair}.1"
        lg = np.log(wide[b] / wide[a])
        lo, hi = t_interval(lg)
        A0, A1, mu = v.A[a], v.A[b], v.mu[a]
        rows.append({"pair": pair, **{q: v.loc[a, q] for q in ("group", "scheme", "payload", "block", "p", "e", "net_bps", "storage", "disk_bps", "persist")},
                     "gain": float(np.exp(lg.median())), "lo": math.exp(lo), "hi": math.exp(hi), "ratio": A0 / mu, "kappa": A0 / A1,
                     "closed_form_gain": max(A0, mu) / max(A1, mu), "bound": max(1, A0 / mu),
                     **{f"gain_{m}": v.loc[b, m] / v.loc[a, m] for m in M.MODELS}, "stage_slow": v.stage[a], "stage_fast": v.stage[b]})
    g = pd.DataFrame(rows).set_index("pair")
    g.to_csv(OUT / "gains.csv", lineterminator="\n")
    s = g[g.ratio <= 0.9]
    inside = int(s.gain.between(0.95, 1.05).sum())
    iv = stats.binomtest(inside, len(s)).proportion_ci(0.95)
    R["H3"] = {"pairs": int(len(g)), "saturated": int(len(s)), "within_5_percent": inside, "proportion": inside / len(s), "ci": [float(iv[0]), float(iv[1])],
               "median_gain_saturated": float(s.gain.median()), "max_gain_saturated": float(s.gain.max()), "median_gain_cpu_bound": float(g[g.ratio > 1.1].gain.median()),
               "median_library_speedup_cpu_bound": float(g[g.ratio > 1.1].kappa.median()), "verdict": "supported" if inside / len(s) >= 0.9 else "not supported"}
    R["gain_error"] = {m: {"mdape": float((100 * (g[f"gain_{m}"] - g.gain).abs() / g.gain).median()), "max": float((100 * (g[f"gain_{m}"] - g.gain).abs() / g.gain).max())} for m in M.MODELS}
    R["bound_exceeded"] = {"over_5_percent": int((g.gain > 1.05 * g.bound).sum()), "max_ratio": float((g.gain / g.bound).max())}

    # Crossovers of the bandwidth sweeps.
    rows = []
    for (scheme, ver), x in v[v.group == "sweep"].groupby(["scheme", "verifier"]):
        size = x.wire_bytes.iloc[0]
        c = x.iloc[0].to_dict()
        cpu = z[x.index[0]]["cpu"]
        predicted = 8 * size / cpu
        sat = x[x.net_bps >= 1.2 * predicted]
        for f in sorted(runs.file.unique()):
            plateau = wide.loc[f, sat.index].median() if len(sat) else math.nan
            rows.append({"scheme": scheme, "verifier": ver, "file": f, "observed": 8 * size * plateau, "predicted": predicted})
    cr = pd.DataFrame(rows)
    cs = cr.groupby(["scheme", "verifier"]).agg(observed=("observed", "median"), predicted=("predicted", "first"), lo=("observed", lambda q: t_interval(q)[0]), hi=("observed", lambda q: t_interval(q)[1])).reset_index()
    cs["error_percent"] = 100 * (cs.predicted / cs.observed - 1)
    cs.to_csv(OUT / "crossovers.csv", index=False, lineterminator="\n")
    R["crossover"] = {"median_abs_error_percent": float(cs.error_percent.abs().median()), "max_abs_error_percent": float(cs.error_percent.abs().max())}

    # Separate experiments.
    x = conf[conf.group == "sequential"].copy()
    x["predicted"] = [M.predict(cal, dict(r, mode=r["mode"]), *M.sizes(r)) for r in x.to_dict("records")]
    R["sequential"] = {i: [float(r.tps), float(r.predicted)] for i, r in x.iterrows()}
    R["sequential_mdape"] = float((100 * (x.predicted - x.tps).abs() / x.tps)[x["mode"] == "sequential"].median())
    q = conf[conf.group.isin(["policy", "os"])]
    R["policy"] = {i: [float(r.tps), float(r.lo), float(r.hi)] for i, r in q.iterrows()}
    rr = []
    for i in q.index[q.index.str.startswith("rr.")]:
        c = q.loc[i].to_dict()
        rr.append({"id": i[3:], "round_robin": q.tps[i], "shared": q.tps["sq." + i[3:]], "os": q.tps["os." + i[3:]],
                   "predicted_rr": M.predict(cal, c, *M.sizes(c), "closed_form"), "predicted_shared": M.predict(cal, dict(c, policy="shared"), *M.sizes(c), "closed_form")})
    pd.DataFrame(rr).to_csv(OUT / "policy.csv", index=False, lineterminator="\n")
    w = conf[conf.group == "worker"]
    R["worker"] = {}
    for net in sorted(w.net_bps.unique()):
        n = f"{net:g}"
        base = wide[f"worker.spawn.os.{n}"]
        for pol, pl in [("shared", "os"), ("spawn", "reserved"), ("shared", "reserved")]:
            lg = np.log(wide[f"worker.{pol}.{pl}.{n}"] / base)
            lo, hi = t_interval(lg)
            R["worker"][f"{pol}.{pl}.{n}"] = {"tps": float(w.tps[f"worker.{pol}.{pl}.{n}"]), "gain": float(np.exp(lg.mean())), "ci": [math.exp(lo), math.exp(hi)]}
        R["worker"][f"spawn.os.{n}"] = {"tps": float(base.median())}
    L = conf[conf.group == "latency"]
    L[["rate", "tps", "p50", "p95", "p99", "stored_p50", "queue"]].to_csv(OUT / "latency.csv", lineterminator="\n")
    (OUT / "evaluation.json").write_text(json.dumps(R, indent=1), newline="\n")
    print(json.dumps({k: R[k] for k in ("processes", "configurations", "runs", "H1", "H2", "H3", "H4", "crossover", "bound_exceeded")}, indent=1))
    print(pd.DataFrame(R["models"]).T[["mdape", "p90_ape", "max_ape", "bias_percent", "extra_error"]].to_string())


if __name__ == "__main__":
    main()
