"""Draws the figures of the TROPIC paper from results/tropic and data/tropic.   python -m tropic.figures [name ...]"""
import hashlib, json, re, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np, pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
from tropic import model as M
from tropic.design import DATA, ROOT, calibration

RES, FIG = ROOT / "results/tropic", ROOT / "figures/tropic"
INK, MUTED, GRID = "#191919", "#666666", "#dddddd"
COL = {"ed25519": "#257de0", "falcon-512": "#f47230", "ml-dsa-44": "#00b894"}
MARK = {"ed25519": "o", "falcon-512": "s", "ml-dsa-44": "^"}
NAME = {"ed25519": "Ed25519", "falcon-512": "Falcon-512", "ml-dsa-44": "ML-DSA-44"}
STAGE = {"net": "link", "cpu": "verification", "rec": "recorder", "sto": "storage"}
MODEL = {"verification_only": "Verification only", "sequential": "Sequential sum", "ideal_bottleneck": "Textbook bottleneck", "homogeneous": "Homogeneous cores", "proposed": "Proposed",
         "no_contention": "without contention", "no_handoff": "without copy and record cost", "no_fixed_storage_cost": "without fixed write cost", "closed_form": "closed form (Theorem 1)"}
METHOD = {"proposed": "Limiting-stage aware (proposed)", "stage_blind": "Stage-blind optimal design", "d_optimal": "D-optimal", "relevance": "Relevance ranking", "mrmr": "mRMR",
          "data_driven": "Forward selection on data", "quadratic_graph": "Pairwise graph (QUBO)", "random": "Random"}
plt.rcParams.update({
    "font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 9.5, "axes.labelsize": 10, "axes.titlesize": 10, "legend.fontsize": 8.5,
    "axes.edgecolor": "#999999", "axes.linewidth": 0.7, "axes.labelcolor": INK, "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelcolor": INK, "ytick.labelcolor": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "lines.linewidth": 1.5, "pdf.fonttype": 42,
    "svg.hashsalt": "tropic", "savefig.facecolor": "white", "figure.constrained_layout.use": True})
manifest = {}


def save(fig, name, sources, meaning):
    FIG.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        meta = {"pdf": {"CreationDate": None, "ModDate": None}, "svg": {"Date": None}}.get(ext)
        fig.savefig(FIG / f"{name}.{ext}", dpi=220, metadata=meta)
    plt.close(fig)
    manifest[name] = {"meaning": meaning, "datasets": {s: hashlib.sha256((ROOT / s).read_bytes()).hexdigest() for s in sources}}


def si(v, _=None):
    for d, u in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if abs(v) >= d:
            return f"{v / d:g}{u}"
    return f"{v:g}"


def plain(axis):
    axis.set_major_formatter(FuncFormatter(si))
    axis.set_minor_formatter(NullFormatter())


def ev():
    return json.loads((RES / "evaluation.json").read_text())


def fig01_architecture():
    fig, ax = plt.subplots(figsize=(6.6, 2.3))
    ax.set(xlim=(0, 100), ylim=(0, 34)); ax.axis("off"); ax.grid(False)
    box = lambda x, y, w, h, t, s="", c="#f4f6f9": (ax.add_patch(Rectangle((x, y), w, h, fc=c, ec="#8a94a3", lw=0.9)),
                                                    ax.text(x + w / 2, y + h / 2 + (1.7 if s else 0), t, ha="center", va="center", fontsize=9.5),
                                                    s and ax.text(x + w / 2, y + h / 2 - 2.4, s, ha="center", va="center", fontsize=7.5, color=MUTED))
    box(0, 13, 15, 10, "Source", "1 P-core, link rate")
    box(21, 13, 12, 10, "Ring", "512 slots", "#ffffff")
    for k, y in enumerate((25, 18, 11, 4)):
        box(39, y, 17, 5.4, ["P worker", "P worker", "E worker", "E worker"][k], "", "#e7f0fc" if k < 2 else "#eaf7f3")
    ax.text(47.5, 1, "parse and verify, 1-4 P and 1-8 E", ha="center", fontsize=7.5, color=MUTED)
    box(62, 13, 14, 10, "Recorder", "1 P-core, in order")
    box(82, 13, 17, 10, "Writer", "1 LP-E core, file")
    arrow = lambda a, b: ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, color="#555555", lw=0.9, shrinkA=1, shrinkB=1))
    arrow((15, 18), (21, 18)); arrow((76, 18), (82, 18))
    for y in (27.7, 20.7, 13.7, 6.7):
        arrow((33, 18), (39, y)); arrow((56, y), (62, 18))
    ax.text(79, 24.5, "2 block\nbuffers", ha="center", va="bottom", fontsize=7.5, color=MUTED)
    save(fig, "fig01_architecture", [], "Structure of the testbed (schematic)")


def fig02_predicted_observed():
    v = pd.read_csv(RES / "configurations.csv")
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 3.3), sharey=True)
    lim = (v[["tps", "proposed"]].min().min() * 0.8, v[["tps", "proposed"]].max().max() * 1.25)
    for ax, m, t in zip(axs, ["ideal_bottleneck", "proposed"], ["Textbook bottleneck", "Proposed model"]):
        ax.plot(lim, lim, color=INK, lw=0.8)
        ax.fill_between(lim, [x / 1.1 for x in lim], [x * 1.1 for x in lim], color="#e6e6e6", lw=0, zorder=0)
        for s in COL:
            x = v[v.scheme == s]
            ax.scatter(x.tps, x[m], s=17, color=COL[s], marker=MARK[s], edgecolor="white", lw=0.4, label=NAME[s])
        ax.set(xscale="log", yscale="log", xlim=lim, ylim=(lim[0], max(lim[1], 1)), title=t, xlabel="Observed transactions per second")
        plain(ax.xaxis); plain(ax.yaxis)
    if v.ideal_bottleneck.max() > lim[1]:
        axs[0].text(0.03, 0.03, f"{(v.ideal_bottleneck > lim[1]).sum()} points above the axis", transform=axs[0].transAxes, fontsize=8, color=MUTED)
    axs[0].set_ylabel("Predicted transactions per second")
    axs[1].legend(loc="lower right")
    save(fig, "fig02_predicted_observed", ["results/tropic/configurations.csv"], "Held-out predictions against observations; grey band is 10 %")


def fig03_regions():
    cal = calibration()
    v = pd.read_csv(RES / "configurations.csv")
    pay, net = np.geomspace(32, 16384, 700), np.geomspace(5e7, 2e10, 700)
    names, shades = ["net", "cpu", "rec", "sto"], ["#cfe0f7", "#fbd9c6", "#d9d9d9", "#e4d3ea"]
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 3.1), sharey=True)
    for ax, ver, t in zip(axs, (0, 1), ("slower library", "faster library")):
        Z = np.zeros((len(net), len(pay)))
        for j, q in enumerate(pay):
            c = {"scheme": "falcon-512", "verifier": ver, "payload": float(q), "p": 4, "e": 8, "block": 1024, "net_bps": 0, "storage": "emulated", "disk_bps": 1e9, "persist": "full"}
            size, stored = M.sizes(c)
            s = M.stages(cal, c, size, stored)
            z = M.vector(*s, 1024)
            T = np.array([np.maximum(8 * size / net, z["net"]), *(np.full(len(net), z[n]) for n in names[1:])])
            Z[:, j] = T.argmax(0)
        ax.contourf(pay, net, Z, levels=[-0.5, 0.5, 1.5, 2.5, 3.5], colors=shades)
        ax.contour(pay, net, Z, levels=[0.5, 1.5, 2.5], colors="#555555", linewidths=0.8)
        for k, n in enumerate(names):
            if (Z == k).mean() > 0.02:
                i, j = np.argwhere(Z == k).mean(0).astype(int)
                ax.text(pay[j], net[i], STAGE[n], ha="center", va="center", fontsize=10)
        ax.set(xscale="log", yscale="log", title=f"Falcon-512, {t}", xlabel="Payload (bytes)")
        ax.grid(False)
        ax.set_xticks([32, 256, 2048, 16384], ["32", "256", "2048", "16384"]); ax.xaxis.set_minor_formatter(NullFormatter()); plain(ax.yaxis)
    axs[0].set_ylabel("Link bandwidth (bit/s)")
    save(fig, "fig03_regions", ["results/tropic/configurations.csv"], "Predicted limiting stage for Falcon-512, 4P+8E, blocks of 1024, storage 1 GB/s")


def fig04_crossovers():
    v = pd.read_csv(RES / "configurations.csv")
    v = v[v.group == "sweep"]
    cal = calibration()
    fig, axs = plt.subplots(1, 3, figsize=(6.6, 2.7))
    for ax, s in zip(axs, COL):
        for ver, ls, fc in ((0, "--", "white"), (1, "-", COL[s])):
            x = v[(v.scheme == s) & (v.verifier == ver)].sort_values("net_bps")
            c0, grid = x.iloc[0].to_dict(), np.geomspace(x.net_bps.min() * 0.9, x.net_bps.max() * 1.1, 200)
            ax.plot(grid, [M.predict(cal, dict(c0, net_bps=b), *M.sizes(c0), "closed_form") for b in grid], color=COL[s], ls=ls, lw=1.2)
            ax.errorbar(x.net_bps, x.tps, [np.maximum(x.tps - x.lo, 0), np.maximum(x.hi - x.tps, 0)], ls="", marker=MARK[s], ms=4.5, color=COL[s], mfc=fc, mec=COL[s], elinewidth=0.8)
        ax.set(xscale="log", yscale="log", title=NAME[s], xlabel="Link (Gbit/s)")
        for axis, div in ((ax.xaxis, 1e9), (ax.yaxis, 1e3)):
            axis.set_major_locator(LogLocator(subs=(1, 2, 5))); axis.set_minor_locator(LogLocator(subs=()))
            axis.set_major_formatter(FuncFormatter(lambda q, _, d=div: f"{q / d:g}"))
    axs[0].set_ylabel("Transactions per second (1000)")
    axs[0].legend(handles=[Line2D([], [], color=MUTED, ls="--", marker="o", mfc="white", ms=4.5, label="slower library"), Line2D([], [], color=MUTED, marker="o", ms=4.5, label="faster library")], loc="lower right", fontsize=7.5)
    save(fig, "fig04_crossovers", ["results/tropic/configurations.csv"], "Bandwidth sweeps; lines are predictions, points are medians with 95 % intervals")


def fig05_gain():
    g = pd.read_csv(RES / "gains.csv")
    fig, ax = plt.subplots(figsize=(5.2, 3.3))
    x = np.geomspace(g.ratio.min() * 0.8, g.ratio.max() * 1.2, 200)
    ax.plot(x, np.maximum(1, x), color=INK, lw=1, label="bound $\\max(1,A/\\mu)$")
    for s in COL:
        q = g[g.scheme == s]
        ax.scatter(q.ratio, q.gain, s=18, color=COL[s], marker=MARK[s], edgecolor="white", lw=0.4, label=f"{NAME[s]} (verifier ×{q.kappa.median():.1f})")
    ax.axvspan(x[0], 1, color="#f3f3f3", lw=0, zorder=0)
    ax.set(xscale="log", yscale="log", ylim=(0.8, g.gain.max() * 1.6), xlim=(x[0], x[-1]), xlabel="Verification time / largest other stage time, slower library ($A/\\mu$)", ylabel="Observed end-to-end gain")
    ax.set_yticks([1, 2, 3]); ax.yaxis.set_major_formatter(FuncFormatter(si)); ax.yaxis.set_minor_formatter(NullFormatter()); plain(ax.xaxis)
    ax.legend(loc="upper left")
    save(fig, "fig05_gain", ["results/tropic/gains.csv"], "End-to-end gain of the faster library against the predicted ratio of verification to the next stage")


def fig06_heterogeneous():
    e = ev()["H4"]["by_mix"]
    fig, ax = plt.subplots(figsize=(5.2, 2.6))
    for i, (k, (h, p)) in enumerate(e.items()):
        ax.plot([p, h], [i, i], color="#bbbbbb", lw=1.4, zorder=1)
        ax.scatter(h, i, color="white", edgecolor=INK, s=34, zorder=2, label="homogeneous" if i == 0 else None)
        ax.scatter(p, i, color=INK, s=34, zorder=2, label="proposed" if i == 0 else None)
    ax.set_yticks(range(len(e)), list(e)); ax.invert_yaxis()
    ax.set(xlabel="Median absolute error (%)", xlim=(0, None)); ax.legend(loc="lower right")
    save(fig, "fig06_heterogeneous", ["results/tropic/evaluation.json"], "Error by worker set: homogeneous and proposed model")


def fig07_error_distribution():
    v = pd.read_csv(RES / "configurations.csv")
    fig, ax = plt.subplots(figsize=(5.2, 3.1))
    sty = {"proposed": (INK, "-"), "homogeneous": ("#257de0", "-"), "ideal_bottleneck": ("#f47230", "-"), "verification_only": ("#00b894", "--"), "sequential": ("#8a4a9e", ":")}
    for m, (c, ls) in sty.items():
        x = np.sort(v["ape_" + m])
        ax.step(np.maximum(x, 0.05), np.arange(1, len(x) + 1) / len(x), color=c, ls=ls, label=MODEL[m], lw=1.8 if m == "proposed" else 1.3)
    ax.axvline(10, color=MUTED, lw=0.7)
    ax.set(xscale="log", xlabel="Absolute error (%)", ylabel="Share of held-out configurations", ylim=(0, 1.01)); plain(ax.xaxis); ax.legend(loc="upper left", fontsize=7.8)
    save(fig, "fig07_error_distribution", ["results/tropic/configurations.csv"], "Cumulative distribution of absolute errors")


def dots(names, title, name, meaning):
    e = ev()["models"]
    fig, ax = plt.subplots(figsize=(5.4, 0.42 * len(names) + 0.9))
    for i, m in enumerate(names):
        r = e[m]
        ax.plot(r["mdape_ci"], [i, i], color=INK if m == "proposed" else "#777777", lw=2)
        ax.scatter(r["mdape"], i, color=INK if m == "proposed" else "#777777", s=32, zorder=3)
        ax.scatter(r["p90_ape"], i, marker="|", color=MUTED, s=60)
        ax.text(1.02, i, f"{r['mdape']:.1f} %", transform=ax.get_yaxis_transform(), va="center", fontsize=9)
    ax.set_yticks(range(len(names)), [MODEL[m] for m in names]); ax.invert_yaxis()
    ax.set(xscale="log", xlabel=title); plain(ax.xaxis)
    save(fig, name, ["results/tropic/evaluation.json"], meaning)


def fig08_models():
    dots(M.MODELS, "Absolute error (%): median, 95 % interval; tick: 90th percentile", "fig08_models", "Accuracy of five models on the held-out set")


def fig09_ablation():
    dots(["proposed"] + M.ABLATIONS, "Absolute error (%): median, 95 % interval; tick: 90th percentile", "fig09_ablation", "Accuracy after removing one component of the model")


def fig10_failures():
    v = pd.read_csv(RES / "configurations.csv")
    v["err"] = 100 * (v.proposed / v.tps - 1)
    fig, ax = plt.subplots(figsize=(5.4, 3.1))
    c = {"net": "#257de0", "cpu": "#f47230", "sto": "#8a4a9e", "rec": "#777777"}
    mk = {"net": "o", "cpu": "s", "sto": "D", "rec": "^"}
    for s in c:
        x = v[v.stage == s]
        if len(x):
            ax.scatter(x.margin, x.err, s=17, color=c[s], marker=mk[s], edgecolor="white", lw=0.4, label=f"{STAGE[s]} limits ({len(x)})")
    ax.axhspan(-10, 10, color="#f0f0f0", lw=0, zorder=0); ax.axhline(0, color=INK, lw=0.8, zorder=1)
    ax.set(xscale="log", xlabel="Largest / second-largest predicted stage time", ylabel="Signed error (%)"); plain(ax.xaxis); ax.legend(loc="best")
    save(fig, "fig10_failures", ["results/tropic/configurations.csv"], "Signed error against the distance from a regime boundary")


def drift():
    rows = []
    for f in sorted((DATA / "drift").glob("repeat_*.txt")):
        _, d, r = f.stem.split("_")
        for m in re.finditer(r"t=(\d+) P=([\d.]+) E=([\d.]+)", f.read_text()):
            rows.append({"duty": float(d), "repeat": int(r), "t": int(m[1]), "P": float(m[2]), "E": float(m[3])})
    return pd.DataFrame(rows)


def fig11_drift():
    d = drift()
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 2.8), sharey=True)
    sty = {1.0: ("#c0392b", "continuous load"), 0.5: ("#e59866", "half of the time"), 0.15: ("#257de0", "15 % of the time")}
    for ax, k, t in zip(axs, "PE", ("P-cores", "E-cores")):
        for u, (c, lab) in sty.items():
            for r, x in d[d.duty == u].groupby("repeat"):
                ax.plot(x.t, x[k], color=c, lw=1.2, alpha=0.9, label=lab if r == 0 else None)
        ax.set(title=t, xlabel="Time (s)")
    txt = (DATA / "drift/discovery_sustained_load.txt").read_text()
    b = [float(q) for q in re.search(r"load cpu12 .*\[(.*)\]", txt)[1].split(",")]
    axs[0].plot(np.arange(len(b)) * 2 + 1, b, color=MUTED, ls=":", lw=1.2, label="first observation")
    axs[0].set_ylabel("Falcon-512 verification (µs)"); axs[0].legend(loc="upper left", fontsize=7.8)
    axs[0].set_ylim(0, None)
    src = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (DATA / "drift").glob("*.txt") if p.stem != "README")
    save(fig, "fig11_drift", src, "Time per verification under repeated load")


def fig12_budget():
    t = pd.read_csv(RES / "v2_evaluation_summary.csv")
    fig, ax = plt.subplots(figsize=(6.0, 3.5))
    sty = {"random": ("#aaaaaa", "o", "-"), "d_optimal": ("#257de0", "v", "-"), "relevance": ("#00b894", "^", "-"), "mrmr": ("#00b894", "x", "--"), "data_driven": ("#8a4a9e", "D", "-"),
           "quadratic_graph": ("#f47230", "s", "--"), "stage_blind": ("#257de0", "+", "--"), "proposed": (INK, "o", "-")}
    for m, (c, mk, ls) in sty.items():
        x = t[(t.method == m) & (t.k >= 1)].sort_values("k")
        ax.plot(x.k, x.mdape, color=c, marker=mk, ls=ls, ms=5, label=METHOD[m], lw=2 if m == "proposed" else 1.2)
    for m, lab in (("full", "all 102 probes"), ("v1_frozen", "TROPIC v1, old calibration"), ("warm_mean", "no probes, average warm state")):
        y = t[t.method == m].mdape.iloc[0]
        ax.axhline(y, color=MUTED, lw=0.9, ls=(0, (6, 3)))
        ax.text(8.05, y, f" {lab}", va="center", fontsize=8, color=INK)
    ax.set(xlabel="Number of fresh probes", ylabel="Median absolute error (%)", ylim=(0, None), xlim=(0.8, 8)); ax.set_xticks(range(1, 9))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.28), ncol=3, fontsize=7.8)
    save(fig, "fig12_budget", ["results/tropic/v2_evaluation_summary.csv"], "Error against number of probes for eight selection methods")


CONDITION = {"rested": "rested", "working": "working", "recovering": "recovering", "sustained": "sustained load", "eco": "throttled*", "eco-sustained": "throttled, load*"}


def fig13_conditions():
    t = pd.read_csv(RES / "v2_evaluation_conditions.csv")
    get = lambda m, k: t[(t.method == m) & (t.k == k)].iloc[0]
    n = int(t[t.method == "full"].k.iloc[0])
    fig, ax = plt.subplots(figsize=(6.2, 2.9))
    for j, (m, k, lab, c, mk) in enumerate([("v1_frozen", 0, "TROPIC v1, old calibration", "#f47230", "s"), ("proposed", 1, "1 probe", "#9bbfe8", "v"), ("proposed", 4, "4 probes", INK, "o"), ("full", n, "all 102 probes", "#777777", "D")]):
        r = get(m, k)
        ax.scatter([r[q] for q in CONDITION], np.arange(len(CONDITION)) + (j - 1.5) * 0.13, color=c, marker=mk, s=30, label=lab, zorder=3)
    ax.set_yticks(range(len(CONDITION)), CONDITION.values()); ax.invert_yaxis()
    ax.set(xlabel="Median absolute error (%)", xlim=(0, None)); ax.legend(loc="center left", bbox_to_anchor=(1.0, 0.5))
    save(fig, "fig13_conditions", ["results/tropic/v2_evaluation_conditions.csv"], "Error by machine condition; * was never seen in training")


def fig14_factorial():
    r = json.loads((RES / "factorial.json").read_text())
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 2.6), sharey=True)
    for ax, n in zip(axs, (6, 22)):
        s = r[f"threads_{n}"]["steps"] + [{"step": "all four", **r[f"threads_{n}"]["total"]}]
        for i, x in enumerate(s):
            c = INK if x["step"] == "all four" else "#257de0"
            ax.plot(x["ci"], [i, i], color=c, lw=2)
            ax.scatter(x["ratio"], i, color=c, s=30, zorder=3)
            ax.text(1.0, i, f"×{x['ratio']:.2f}", transform=ax.get_yaxis_transform(), va="center", ha="left", fontsize=9)
        ax.axvline(1, color=MUTED, lw=0.8)
        ax.set(xscale="log", title=f"{n} threads", xlabel="Throughput ratio"); ax.set_yticks(range(len(s)), [x["step"] for x in s])
        ax.set_xticks([1, 1.5, 2, 3, 4]); ax.xaxis.set_major_formatter(FuncFormatter(si)); ax.xaxis.set_minor_formatter(NullFormatter())
    axs[0].invert_yaxis()
    save(fig, "fig14_factorial", ["results/tropic/factorial.json"], "Throughput ratio of each change from the first test version, applied in order")


def fig15_policies():
    p = pd.read_csv(RES / "v2_evaluation_policies_summary.csv").set_index("policy")
    lab = {"never": "never", "always_full": "all 102 probes,\nevery epoch", "always_k": "4 probes, every epoch", "sentinel": "sentinel rule", "every_third": "4 probes,\nevery third epoch"}
    fig, ax = plt.subplots(figsize=(5.0, 3.0))
    for k, t in lab.items():
        r = p.loc[k]
        x = max(r.cost_s, 0.03)
        ax.scatter(x, r.mdape, color=INK if k == "sentinel" else "#777777", s=36, zorder=3)
        ax.annotate(t, (x, r.mdape), xytext={"sentinel": (-4, -14), "always_k": (6, 5)}.get(k, (6, 5)), textcoords="offset points", fontsize=8, ha="right" if k == "sentinel" else "left")
    ax.set(xscale="log", xlabel="Measuring time per epoch (s); 'never' is drawn at 0.03", ylabel="Median absolute error (%)", ylim=(0, 10.8), xlim=(0.02, 60)); plain(ax.xaxis)
    save(fig, "fig15_policies", ["results/tropic/v2_evaluation_policies_summary.csv"], "Accuracy and measuring time of recalibration policies")


if __name__ == "__main__":
    want = sys.argv[1:]
    for k, f in list(globals().items()):
        if k.startswith("fig") and callable(f) and (not want or k in want):
            f(); print(k)
    if not want:
        (FIG / "MANIFEST.json").write_text(json.dumps(manifest, indent=1), newline="\n")
