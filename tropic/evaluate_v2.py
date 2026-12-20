"""Evaluation of TROPIC v2 on epochs that were never used for fitting or selection.

   python -m tropic.evaluate_v2 freeze     fit on training epochs, choose probes, write design_v2.json
   python -m tropic.evaluate_v2 score SET  score training or evaluation epochs with the frozen design"""
import json, math, sys, time
import numpy as np, pandas as pd
from tropic import model as M, select as S
from tropic.design import DATA, ROOT, calibration
from tropic.state import Space, Workload, fit, goal, read, StateModel, EFFECTS

OUT = ROOT / "results/tropic"
KMAX, DRAWS, B = 8, 200, 10_000
METHODS = ["proposed", "exchange", "stage_blind", "d_optimal", "relevance", "mrmr", "quadratic_graph", "data_driven"]


def epochs(kind):
    files = sorted((DATA / kind).glob("run_*.jsonl"))
    out = read(files)
    for e in out:
        n = e["file"][4:6]
        info = json.loads((DATA / f"plans_{kind}" / f"epochs_{n}.json").read_text())
        e.update(info[e["epoch"]])
    return out


def targets(space):
    """Workloads the design is meant for: the v1 designs. None of them is in the v2 evaluation."""
    out = []
    for line in (DATA / "design_heldout.jsonl").read_text().splitlines():
        c = json.loads(line)
        plain = c.get("placement", "reserved") == "reserved" and c.get("policy", "shared") == "shared" and c.get("mode", "pipeline") == "pipeline"
        if plain and c.get("slow", "none") == "none" and not c.get("rate"):
            out.append(Workload(space, c, *M.sizes(c)))
    return out


def freeze():
    train = epochs("training")
    space = Space(train[0])
    model, info = fit(space, train)
    tg = targets(space)
    cost = np.median([[e["cost"][m] for m in space.probes] for e in train], 0)
    W, t_goal = S.timed(goal, model, tg)
    W0 = goal(model, tg, aware=False)
    P, P0 = S.Problem(model, W, cost), S.Problem(model, W0, cost)
    D = np.array([space.vector(e) for e in train if not e["rested"]]) - model.ref
    sets, seconds = {m: {} for m in METHODS + ["exact", "quadratic_graph_exact"]}, {}
    for k in range(1, KMAX + 1):
        for name, f in [("proposed", lambda: S.greedy(P, k)), ("exchange", lambda: S.exchange(S.Problem(model, W), S.greedy(S.Problem(model, W), k))),
                        ("stage_blind", lambda: S.greedy(P0, k)), ("d_optimal", lambda: S.d_optimal(P, k)), ("relevance", lambda: S.top_relevance(P, k)),
                        ("mrmr", lambda: S.mrmr(P, k)), ("quadratic_graph", lambda: S.qubo(P, k)), ("data_driven", lambda: S.data_driven(P, k, D))]:
            sets[name][k], seconds[f"{name}.{k}"] = S.timed(f)
        if k <= 3:
            sets["exact"][k], seconds[f"exact.{k}"] = S.timed(S.exact, S.Problem(model, W), k)
            sets["quadratic_graph_exact"][k], _ = S.timed(S.qubo_exact, P, k)
    plain = S.Problem(model, W)
    design = {"cells": [str(c) for c in space.cells], "probes": [list(m) for m in space.probes], "cost_s": cost.tolist(), "reference": model.ref.tolist(),
              "noise": model.noise.tolist(), "fit": info, "sets": sets, "seconds": seconds, "goal_seconds": t_goal,
              "J": {m: {k: plain.J(v) for k, v in x.items()} for m, x in sets.items()}, "J_prior": plain.prior, "J_full": plain.J(range(plain.n)),
              "relevance": (plain.gains(model.K) / plain.prior).tolist(), "influence": np.diag(W).tolist()}
    (DATA / "design_v2.json").write_text(json.dumps(design, indent=1), newline="\n")
    print(json.dumps(info, indent=1))
    for k in (1, 2, 3, 4, 6, 8):
        print(k, {m: round(1e4 * design["J"][m][k], 2) for m in sets if k in sets[m]})
    print("prior", design["J_prior"] * 1e4, "full", design["J_full"] * 1e4)
    print([design["probes"][m] for m in sets["proposed"][8]])


def load_design(space):
    d = json.loads((DATA / "design_v2.json").read_text())
    assert d["cells"] == [str(c) for c in space.cells]
    model = StateModel(space, np.array(d["reference"]), np.array(d["noise"]), [d["fit"]["variances"][k] for k in EFFECTS])
    return d, model


def observed_stage(c, o):
    """From utilisation, without any model: the saturated stage, or the link if none is saturated."""
    u = {"cpu": sum(o["worker_busy_s"]) / o["elapsed_s"] / (c["p"] + c["e"]), "rec": o["recorder_busy_s"] / o["elapsed_s"], "sto": o["writer_busy_s"] / o["elapsed_s"]}
    top = max(u, key=u.get)
    return (top if u[top] >= 0.9 else "net" if c.get("net_bps") and u[top] < 0.8 else "unclear"), u


def boot(frame, f, seed=1):
    """95 % interval, resampling epochs."""
    rng = np.random.default_rng(seed)
    g = [x for _, x in frame.groupby(["file", "epoch"])]
    ix = [x.index.to_numpy() for x in g]
    v = [f(frame.loc[np.concatenate([ix[i] for i in rng.integers(0, len(ix), len(ix))])]) for _ in range(2000)]
    return [float(x) for x in np.percentile(v, [2.5, 97.5])]


def score(kind):
    OUT.mkdir(parents=True, exist_ok=True)
    ev = epochs(kind)
    space = Space(ev[0])
    d, model = load_design(space)
    cal = calibration()
    sets = {m: {int(k): v for k, v in x.items()} for m, x in d["sets"].items()}
    rng = np.random.default_rng(7)
    n = len(space.probes)
    rand = [list(rng.permutation(n)[:KMAX]) for _ in range(DRAWS)]
    rows = []
    for e in ev:
        y = space.vector(e)
        cost = np.array([e["cost"][m] for m in space.probes])
        w = [Workload(space, c, *M.sizes(c)) for c, _ in e["runs"]]
        obs = np.array([-math.log(o["span_tx"] / o["span_s"]) for _, o in e["runs"]])
        lab = [observed_stage(c, o)[0] for c, o in e["runs"]]

        def add(method, k, l, sec, frac=1.0):
            for q, (x, (c, o)) in enumerate(zip(w, e["runs"])):
                z = x.stages(l)
                r = math.log(z.max()) - obs[q]
                rows.append({"file": e["file"], "epoch": e["epoch"], "condition": e["condition"], "id": c["id"], "method": method, "k": k, "cost_s": sec,
                             "log_error": r, "ape": 100 * abs(math.exp(-r) - 1), "observed_stage": lab[q], "stage": x.STAGES[int(z.argmax())], "tps": math.exp(-obs[q]), "weight": frac})
        for q, (c, o) in enumerate(e["runs"]):
            s = M.sizes(c)
            r = -math.log(M.predict(cal, c, *s, "closed_form")) - obs[q]
            rows.append({"file": e["file"], "epoch": e["epoch"], "condition": e["condition"], "id": c["id"], "method": "v1_frozen", "k": 0, "cost_s": 0.0, "log_error": r,
                         "ape": 100 * abs(math.exp(-r) - 1), "observed_stage": lab[q], "stage": M.bottleneck(cal, c, *s)[0], "tps": math.exp(-obs[q]), "weight": 1.0})
        add("reference", 0, model.ref, 0.0)
        add("full", n, y, cost.sum())
        allrows = sorted(r for m in range(n) for r in space.rows[m])
        add("full_filtered", n, model.posterior(allrows, y[allrows])[0], cost.sum())
        for m, x in sets.items():
            for k, v in x.items():
                r = [i for q in v for i in space.rows[q]]
                add(m, k, model.posterior(r, y[r])[0], cost[v].sum())
        for t in rand:
            for k in (1, 2, 4, 8):
                r = [i for q in t[:k] for i in space.rows[q]]
                add("random", k, model.posterior(r, y[r])[0], cost[t[:k]].sum(), 1 / DRAWS)
        # Ablation: the proposed probes without the covariance structure (global shift only).
        for k in (1, 2, 4, 8):
            r = [i for q in sets["proposed"][k] for i in space.rows[q]]
            add("global_shift", k, model.ref + np.mean(y[r] - model.ref[r]), cost[sets["proposed"][k]].sum())
    F = pd.DataFrame(rows)
    F[F.method != "random"].to_csv(OUT / f"v2_{kind}.csv", index=False, lineterminator="\n")
    T = F.groupby(["method", "k"]).agg(mdape=("ape", "median"), mean_ape=("ape", "mean"), p90=("ape", lambda v: np.percentile(v, 90)), cost_s=("cost_s", "mean")).reset_index()
    hit = F[F.observed_stage != "unclear"].assign(hit=lambda x: x.stage == x.observed_stage).groupby(["method", "k"]).hit.mean()
    T["stage_accuracy"] = [hit[(a, b)] for a, b in zip(T.method, T.k)]
    T.to_csv(OUT / f"v2_{kind}_summary.csv", index=False, lineterminator="\n")
    C = F.groupby(["condition", "method", "k"]).ape.median().unstack("condition")
    C.to_csv(OUT / f"v2_{kind}_conditions.csv", lineterminator="\n")
    policies(ev, space, model, sets["proposed"], kind)
    return F, T, C


def policies(ev, space, model, sets, kind, k=4, threshold=0.05):
    """When to recalibrate: the same epochs, replayed in order under each policy."""
    tg = targets(space)
    Y = lambda l: np.array([x.log_interval(l) for x in tg])
    rows = []
    for name in ["never", "always_full", "always_k", "sentinel", "every_third"]:
        for f in sorted({e["file"] for e in ev}):
            est, age = model.ref.copy(), 99
            for e in [x for x in ev if x["file"] == f]:
                y = space.vector(e)
                cost = {m: e["cost"][m] for m in space.probes}
                probes = sets[k]
                take = []
                if name == "always_full":
                    est, take = y, list(range(len(space.probes)))
                elif name == "always_k" or (name == "every_third" and age >= 3):
                    take = probes
                elif name == "sentinel":
                    take = [probes[0]]
                    r = space.rows[probes[0]]
                    H = model.K[:, r]
                    new = est + H @ np.linalg.solve(H[r] + np.diag(model.noise[r]), y[r] - est[r])
                    if np.median(np.abs(Y(new) - Y(est))) > math.log(1 + threshold):
                        take = probes
                fired = len(take) > 1
                if fired and name != "always_full":
                    r = [i for q in probes for i in space.rows[q]]
                    est = model.posterior(r, y[r])[0]
                age = 1 if fired else age + 1
                sec = sum(cost[space.probes[m]] for m in take)
                for c, o in e["runs"]:
                    x = Workload(space, c, *M.sizes(c))
                    r = float(x.log_interval(est)) + math.log(o["span_tx"] / o["span_s"])
                    rows.append({"policy": name, "file": f, "epoch": e["epoch"], "condition": e["condition"], "fired": fired, "cost_s": sec, "ape": 100 * abs(math.exp(-r) - 1)})
    F = pd.DataFrame(rows)
    F.to_csv(OUT / f"v2_{kind}_policies.csv", index=False, lineterminator="\n")
    E = F.drop_duplicates(["policy", "file", "epoch"]).groupby("policy").agg(cost_s=("cost_s", "mean"), recalibrations=("fired", "mean"))
    print(F.groupby("policy").ape.agg(["median", "mean", lambda v: np.percentile(v, 90)]).join(E).round(3).to_string())


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    else:
        F, T, C = score(sys.argv[2])
        print(T.round(3).to_string())
        print(C.round(1).to_string())
