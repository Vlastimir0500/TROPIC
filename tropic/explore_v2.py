"""EXPLORATORY analyses of the part II evaluation, decided after the preregistered scores were seen.
   python -m tropic.explore_v2      writes results/tropic/v2_exploratory.json"""
import json, math
import numpy as np, pandas as pd
from tropic import model as M, select as S
from tropic.evaluate_v2 import OUT, boot, epochs, load_design, targets
from tropic.state import EFFECTS, FIRST_VERSION, Space, Workload, fit, goal

R = {}
F = pd.read_csv(OUT / "v2_evaluation.csv")
key = ["file", "epoch", "condition", "id"]
pick = lambda m, k: F[(F.method == m) & (F.k == k)].set_index(key).ape
D = pd.DataFrame({"v1": pick("v1_frozen", 0), "proposed": pick("proposed", 4), "full": pick("full", 102), "warm_mean": pick("warm_mean", 0), "d_optimal": pick("d_optimal", 4)})
D["stage"] = F[F.method == "full"].set_index(key).observed_stage
D = D.reset_index()
D["eco"] = D.condition.str.startswith("eco")
# 1. Where does the advantage over the old calibration come from?
for name, x in [("throttled", D[D.eco]), ("seen_not_rested", D[~D.eco & (D.condition != "rested")]), ("all_but_throttled", D[~D.eco]), ("rested", D[D.condition == "rested"])]:
    x = x.reset_index(drop=True)
    R[name] = {"runs": len(x), **{f"mdape_{m}": float(x[m].median()) for m in ("v1", "proposed", "full", "warm_mean", "d_optimal")},
               "v1_minus_proposed": float((x.v1 - x.proposed).mean()), "ci": boot(x, lambda q: (q.v1 - q.proposed).mean()),
               "warm_mean_minus_proposed": float((x.warm_mean - x.proposed).mean()), "warm_ci": boot(x, lambda q: (q.warm_mean - q.proposed).mean())}
R["by_stage"] = {s: {"runs": len(x), **{m: float(x[m].median()) for m in ("v1", "proposed", "full")}} for s, x in D.groupby("stage")}
# 2. Simple selectors against each other: proposed against D-optimal per process.
R["per_process_mdape"] = D.groupby("file")[["v1", "proposed", "d_optimal", "full"]].median().round(2).to_dict()
# 3. State-model ablation: refit on the training epochs with fewer effects, same selector.
tr, ev = epochs("training"), epochs("evaluation")
sp = Space(tr[0]); tg = targets(sp)
R["state_ablation"] = {}
for name, use in {"first version": FIRST_VERSION, "with verification and clock effects": [k for k in EFFECTS if k != "warm"], "with warm direction": FIRST_VERSION + ["warm"], "final": EFFECTS}.items():
    m, _ = fit(sp, tr, use)
    P = S.Problem(m, goal(m, tg))
    s = S.exchange(P, S.greedy(P, 4))
    r = [i for q in s for i in sp.rows[q]]
    ape = []
    for e in ev:
        y = sp.vector(e)
        l = m.posterior(r, y[r])[0]
        ape += [100 * abs(math.exp(-math.log(o["span_tx"] / o["span_s"]) - Workload(sp, c, *M.sizes(c)).log_interval(l)) - 1) for c, o in e["runs"]]
    R["state_ablation"][name] = {"mdape": float(np.median(ape)), "mean": float(np.mean(ape)), "p90": float(np.percentile(ape, 90)), "probes": [list(map(str, sp.probes[q])) for q in s]}
# 4. Which quantities matter? Weight of each group of cells in W, and the best single probe of each group.
d, m = load_design(sp)
W = goal(m, tg); P = S.Problem(m, W); g = P.gains(m.K) / P.prior
grp = {"verification, P-cores": lambda c: c[0] == "svc" and c[6] == "P", "verification, E-cores": lambda c: c[0] == "svc" and c[6] == "E", "copy": lambda c: c[0] == "copy", "record": lambda c: c[0] == "rec", "durable write": lambda c: c[:2] == ("wr", True), "buffered write": lambda c: c[:2] == ("wr", False), "clock loop": lambda c: c[0] == "clk"}
pre = {"verification": "svc", "clock loop": "clk", "copy and record": "trn", "file write": "wr"}
shift = np.array([sp.vector(e) for e in ev if e["condition"] != "rested"]) - m.ref
R["influence"] = {}
for n, f in grp.items():
    ix = [i for i, c in enumerate(sp.cells) if f(c)]
    R["influence"][n] = {"cells": len(ix), "expected_error_share": float(sum(W[i] @ m.K[:, i] for i in ix) / P.prior), "median_abs_shift_percent": float(100 * np.median(np.abs(np.expm1(shift[:, ix]))))}
R["best_single_probe"] = {n: {"removes": float(max(g[q] for q, pr in enumerate(sp.probes) if pr[0] == t)), "count": sum(pr[0] == t for pr in sp.probes)} for n, t in pre.items()}
# 5. What is left to gain after four probes?
s4 = d["sets"]["proposed"]["4"]
C = m.K.copy()
for q in s4:
    C = P.update(C, q)
left = P.gains(C); left[s4] = 0
R["after_four"] = {"expected_error_removed": 1 - P.J(s4) / P.prior, "all_probes_remove": 1 - P.J(range(P.n)) / P.prior, "probes_adding_under_1_percent_of_prior": int((left < 0.01 * P.prior).sum())}
(OUT / "v2_exploratory.json").write_text(json.dumps(R, indent=1), newline="\n")
print(json.dumps(R, indent=1))
