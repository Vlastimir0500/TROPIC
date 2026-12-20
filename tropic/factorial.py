"""Stage 5: what produced the 3.16x difference between the first and the corrected throughput test?
   python -m tropic.factorial      reads data/tropic/factorial, writes results/tropic/factorial*.{csv,json}"""
import itertools, json, math
import numpy as np, pandas as pd
from scipy import stats
from tropic.design import DATA, ROOT

OUT = ROOT / "results/tropic"
FACTORS = ["structure", "placement", "inputs", "throttling"]


def load():
    rows = []
    for f in sorted((DATA / "factorial").glob("run_*.jsonl")):
        lines = [json.loads(x) for x in f.read_text().splitlines()]
        assert lines[-1]["type"] == "end", f
        rows += [{"file": f.name, **r} for r in lines if r["type"] == "cell"]
    return pd.DataFrame(rows)


def ratio(a, b):
    """Geometric mean ratio a/b paired by process, with a 95 % t interval."""
    d = np.log(a.to_numpy() / b.to_numpy())
    h = stats.t.ppf(0.975, len(d) - 1) * d.std(ddof=1) / math.sqrt(len(d))
    return {"ratio": math.exp(d.mean()), "ci": [math.exp(d.mean() - h), math.exp(d.mean() + h)], "n": len(d)}


def main():
    F = load()
    OUT.mkdir(parents=True, exist_ok=True)
    F.to_csv(OUT / "factorial_cells.csv", index=False, lineterminator="\n")
    R = {"processes": int(F.file.nunique()), "cells": int(len(F))}
    M = F[F.block == "main"].copy()
    # +1 is the corrected choice of each factor.
    M["structure"] = np.where(M.batched, -1, 1)
    M["placement"] = np.where(M.placement == "all", 1, -1)
    M["inputs"] = np.where(M.distinct == 256, 1, -1)
    M["throttling"] = np.where(M.throttling_off, 1, -1)
    for threads, x in M.groupby("threads"):
        w = x.pivot_table(index="file", columns=FACTORS, values="ops_per_s")
        assert w.notna().all().all()
        L = np.log(w)
        cells = np.array(list(L.columns))
        eff = {}
        for r in (1, 2):
            for c in itertools.combinations(range(4), r):
                sign = cells[:, list(c)].prod(1)
                # Effect per process: mean log at +1 minus mean log at -1.
                d = (L.to_numpy() * sign).sum(1) / 8
                h = stats.t.ppf(0.975, len(d) - 1) * d.std(ddof=1) / math.sqrt(len(d))
                eff[" x ".join(FACTORS[i] for i in c)] = {"factor": math.exp(d.mean()), "ci": [math.exp(d.mean() - h), math.exp(d.mean() + h)]}
        # A original structure + OS, B corrected structure + OS, C original + pinned, D corrected + pinned;
        # inputs and throttling as in the respective version (repeated/default for A).
        g = lambda s, p, i, t: w[(s, p, i, t)]
        A, Dd = g(-1, -1, -1, -1), g(1, 1, 1, 1)
        steps, path = [], [(-1, -1, -1, -1), (1, -1, -1, -1), (1, -1, -1, 1), (1, 1, -1, 1), (1, 1, 1, 1)]
        for a, b, name in zip(path, path[1:], ["persistent workers", "no execution-speed throttling", "pinned threads", "distinct inputs"]):
            steps.append({"step": name, **ratio(w[b], w[a])})
        R[f"threads_{threads}"] = {"effects": eff, "total": ratio(Dd, A), "steps": steps,
                                   "abcd_throttling_off_distinct": {n: float(w[k].median()) for n, k in
                                       {"A": (-1, -1, 1, 1), "B": (1, -1, 1, 1), "C": (-1, 1, 1, 1), "D": (1, 1, 1, 1)}.items()},
                                   "B_over_A": ratio(g(1, -1, 1, 1), g(-1, -1, 1, 1)), "C_over_A": ratio(g(-1, 1, 1, 1), g(-1, -1, 1, 1)),
                                   "D_over_A": ratio(g(1, 1, 1, 1), g(-1, -1, 1, 1)), "first_version_ops": float(A.median()), "corrected_ops": float(Dd.median())}
        o = F[(F.block == "original") & (F.threads == threads)].set_index("file").ops_per_s
        R[f"threads_{threads}"]["original_code_ops"] = float(o.median())
        R[f"threads_{threads}"]["original_code_vs_rebuilt_A"] = ratio(o.loc[A.index], A)
        R[f"threads_{threads}"]["corrected_vs_original_code"] = ratio(Dd, o.loc[A.index])
    b = F[(F.block == "backend") & ~F.batched & (F.placement == "all")].pivot_table(index="file", columns=["library", "payload"], values="ops_per_s")
    libs = sorted({c[0] for c in b.columns})
    R["library"] = {str(p): {"faster": libs, **ratio(*(b[(l, p)] for l in sorted(libs, key=lambda l: -b[(l, p)].median())))} for p in sorted({c[1] for c in b.columns})}
    R["library_ops"] = {f"{l}.{p}": float(b[(l, p)].median()) for l, p in b.columns}
    c = F[(F.block == "core") & ~F.batched].pivot_table(index="file", columns="placement", values="ops_per_s")
    R["core"] = {"ops": {k: float(v) for k, v in c.median().items()}, "P_over_E": ratio(c["P"], c["E"]), "os_over_P": ratio(c["os"], c["P"])}
    (OUT / "factorial.json").write_text(json.dumps(R, indent=1), newline="\n")
    print(json.dumps(R, indent=1))


if __name__ == "__main__":
    main()
