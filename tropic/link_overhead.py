"""EXPLORATORY. The emulated link loses a fixed time per transaction (bug B13). The constant is estimated
from part I runs whose link limits by a factor above 2, then applied unchanged to the part II evaluation runs.
   python -m tropic.link_overhead"""
import json, math
import numpy as np, pandas as pd
from tropic import model as M
from tropic.design import DATA, ROOT, calibration
from tropic.evaluate_v2 import epochs, load_design
from tropic.state import Space, Workload

OUT = ROOT / "results/tropic/link_overhead.json"


def main():
    pred, cal = json.loads((DATA / "predictions_heldout.json").read_text()), calibration()
    lost, rate = [], []
    for f in sorted((DATA / "heldout").glob("run_*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r["type"] != "run":
                continue
            c, o, q = r["config"], r["outcome"], pred.get(r["config"]["id"])
            if q and q["stage"] == "net" and q["margin"] > 2 and c["net_bps"] > 0 and c.get("slow", "none") == "none":
                want = 8 * o["wire_bytes"] / c["net_bps"]
                lost.append(o["span_s"] / o["span_tx"] - want)
                rate.append(want / (want + lost[-1]))
    extra = float(np.median(lost))
    R = {"runs": len(lost), "lost_us": extra * 1e6, "lost_us_quartiles": [float(x) * 1e6 for x in np.percentile(lost, [25, 75])],
         "delivered_rate_median": float(np.median(rate)), "delivered_rate_min": float(np.min(rate))}
    # In sample: the same part I data that gave the constant.
    v = pd.read_csv(ROOT / "results/tropic/configurations.csv")
    e = []
    for c in v.to_dict("records"):
        z = M.vector(*M.stages(cal, c, *M.sizes(c)), c["block"])
        a = max(z.values())
        z["net"] += extra * (c["net_bps"] > 0)
        e.append((c["stage"], 100 * abs(1 / a / c["tps"] - 1), 100 * abs(1 / max(z.values()) / c["tps"] - 1)))
    e = pd.DataFrame(e, columns=["stage", "frozen", "corrected"])
    both = lambda x: {"runs": len(x), "frozen": float(x.frozen.median()), "corrected": float(x.corrected.median())}
    R["part_one_in_sample"] = {"all": both(e), **{k: both(x) for k, x in e.groupby("stage")}}
    # Out of sample: part II evaluation.
    ev = epochs("evaluation")
    sp = Space(ev[0])
    d, m = load_design(sp)
    r4 = [i for q in d["sets"]["proposed"]["4"] for i in sp.rows[q]]
    n = {"proposed": [], "v1": [], "full": []}
    for x in ev:
        y = sp.vector(x)
        L = {"proposed": m.posterior(r4, y[r4])[0], "full": y}
        for c, o in x["runs"]:
            t = o["span_s"] / o["span_tx"]
            add = extra * (c["net_bps"] > 0)
            z = {k: Workload(sp, c, *M.sizes(c)).stages(l) for k, l in L.items()}
            q = M.vector(*M.stages(cal, c, *M.sizes(c)), c["block"])
            z["v1"] = np.array([q[k] for k in Workload.STAGES])
            for k, a in z.items():
                b = a.copy()
                b[0] += add
                n[k].append((Workload.STAGES[int(a.argmax())], 100 * abs(t / a.max() - 1), 100 * abs(t / b.max() - 1)))
    R["part_two_out_of_sample"] = {}
    for k, rows in n.items():
        e = pd.DataFrame(rows, columns=["stage", "frozen", "corrected"])
        R["part_two_out_of_sample"][k] = {"all": both(e), **{s: both(x) for s, x in e.groupby("stage")}}
    OUT.write_text(json.dumps(R, indent=1), newline="\n")
    print(json.dumps(R, indent=1))


if __name__ == "__main__":
    main()
