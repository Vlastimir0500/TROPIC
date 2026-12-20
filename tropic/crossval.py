"""Leave-one-process-out comparison of state models on TRAINING epochs. Used to choose the model before
any evaluation epoch exists.   python -m tropic.crossval"""
import json, math
import numpy as np, pandas as pd
from tropic import model as M, select as S
from tropic.evaluate_v2 import OUT, epochs, targets
from tropic.state import EFFECTS, FIRST_VERSION, Space, Workload, fit, goal

VARIANTS = {"first": FIRST_VERSION, "service": [k for k in EFFECTS if k != "warm"], "warm": FIRST_VERSION + ["warm"], "both": EFFECTS}


def main():
    ev = epochs("training")
    sp = Space(ev[0])
    tg, rows = targets(sp), []
    rng = np.random.default_rng(3)
    draws = [list(rng.permutation(len(sp.probes))[:8]) for _ in range(100)]
    for held in sorted({e["file"] for e in ev}):
        for name, use in VARIANTS.items():
            m, _ = fit(sp, [e for e in ev if e["file"] != held], use)
            P, P0 = S.Problem(m, goal(m, tg)), S.Problem(m, goal(m, tg, aware=False))
            sets = {("reference", 0): [[]], ("full", 102): [list(range(P.n))]}
            for k in (1, 2, 4, 8):
                sets["proposed", k] = [S.exchange(P, S.greedy(P, k))]
                sets["stage_blind", k] = [S.exchange(P0, S.greedy(P0, k))]
                sets["random", k] = [d[:k] for d in draws]
            for e in [x for x in ev if x["file"] == held]:
                y = sp.vector(e)
                C = m.K + np.diag(m.noise)
                z = y - m.ref
                ll = 0.5 * (z @ np.linalg.solve(C, z) + np.linalg.slogdet(C)[1]) if not e["rested"] else math.nan
                w = [(Workload(sp, c, *M.sizes(c)), -math.log(o["span_tx"] / o["span_s"])) for c, o in e["runs"]]
                for (meth, k), ss in sets.items():
                    for s in ss:
                        r = [i for q in s for i in sp.rows[q]]
                        l = m.posterior(r, y[r])[0]
                        for x, obs in w:
                            rows.append({"model": name, "method": meth, "k": k, "held": held, "ape": 100 * abs(math.exp(obs - x.log_interval(l)) - 1), "nll": ll})
    F = pd.DataFrame(rows)
    T = F.groupby(["method", "k", "model"]).ape.agg(["median", "mean"]).unstack("model")
    T.to_csv(OUT / "v2_crossval.csv", lineterminator="\n")
    print(T.round(1).to_string())
    print("negative log likelihood of unseen cells per epoch:", F[F.method == "full"].groupby("model").nll.mean().round(1).to_dict())


if __name__ == "__main__":
    main()
