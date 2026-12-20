"""Draw every report figure from results/*.csv. Writes figures/*.{pdf,svg,png} and
figures/MANIFEST.json, which records the dataset behind each figure with its SHA-256."""
import hashlib, json, pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np, pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES, FIG = ROOT / "results", ROOT / "figures"
FIG.mkdir(exist_ok=True)
INK, MUTED, GRID = "#191919", "#666666", "#dddddd"
# One colour per algorithm family; all pairs pass the colour-vision-deficiency check
# (minimum OKLab dE 10.6). Marker shape repeats the family, labels name the scheme.
FAM = {"classical": ("#257de0", "o"), "falcon": ("#f47230", "s"), "mldsa": ("#00b894", "^"), "slh": ("#8a4a9e", "D")}
FAMNAME = {"classical": "Classical (EdDSA, ECDSA)", "falcon": "Falcon", "mldsa": "ML-DSA", "slh": "SLH-DSA"}
NAME = {"ed25519": "Ed25519", "ecdsa-secp256k1": "ECDSA secp256k1", "ecdsa-p256": "ECDSA P-256", "falcon-512": "Falcon-512",
        "falcon-1024": "Falcon-1024", "falcon-padded-512": "Falcon-512 (padded)", "falcon-padded-1024": "Falcon-1024 (padded)",
        "fn-dsa-512": "FN-DSA-512 (pre-draft)", "fn-dsa-1024": "FN-DSA-1024 (pre-draft)", "ml-dsa-44": "ML-DSA-44", "ml-dsa-65": "ML-DSA-65",
        "ml-dsa-87": "ML-DSA-87", "slh-dsa-sha2-128s": "SLH-DSA-128s", "slh-dsa-sha2-128f": "SLH-DSA-128f"}
PRIM = json.loads((ROOT / "config/experiment.json").read_text())["primary"]
ORDER = list(PRIM)
plt.rcParams.update({
    "font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 9.5, "axes.labelsize": 10, "legend.fontsize": 8.5,
    "axes.edgecolor": "#999999", "axes.linewidth": 0.7, "axes.labelcolor": INK, "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelcolor": INK, "ytick.labelcolor": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "lines.linewidth": 1.5, "pdf.fonttype": 42,
    "svg.hashsalt": "pqcbench", "savefig.facecolor": "white", "figure.constrained_layout.use": True})
manifest = {}


def fam(a):
    return "falcon" if a.startswith(("falcon", "fn-dsa")) else "mldsa" if a.startswith("ml") else "slh" if a.startswith("slh") else "classical"


def load(name):
    return pd.read_csv(RES / f"{name}.csv")


def save(fig, number, name, sources, meaning):
    for ext in ("pdf", "svg", "png"):
        meta = {"pdf": {"CreationDate": None, "ModDate": None}, "svg": {"Date": None}}.get(ext)
        fig.savefig(FIG / f"fig{number:02}_{name}.{ext}", dpi=300, metadata=meta)
    plt.close(fig)
    manifest[f"fig{number:02}_{name}"] = {"meaning": meaning, "datasets": {
        f"results/{s}.csv": hashlib.sha256((RES / f"{s}.csv").read_bytes()).hexdigest() for s in sources}}


def si(v, _=None):
    for d, u in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if abs(v) >= d:
            return f"{v / d:g}{u}"
    return f"{v:g}"


def fam_legend(ax, fams, **kw):
    return ax.legend(handles=[Line2D([], [], color=FAM[f][0], marker=FAM[f][1], ls="", ms=6, label=FAMNAME[f]) for f in fams], **kw)


S = load("summary")
main = S[(S.campaign == "main") & (S.msg_len == 32)]


def prim(df):
    return df[[PRIM.get(a) == i for a, i in zip(df.alg, df.imp)]].set_index("alg").reindex(ORDER)


def latency_fig(number, op, label):
    fig, ax = plt.subplots(figsize=(6.5, 3.9))
    d, p = main[main.op == op], prim(main[main.op == op])
    for y, a in enumerate(ORDER):
        c, m = FAM[fam(a)]
        o = d[(d.alg == a) & (d.imp != PRIM[a])]
        ax.plot(o.mean_us, [y] * len(o), ls="", marker=m, ms=5, mfc="white", mec=c, mew=1.1, zorder=3)
        r = p.loc[a]
        ax.errorbar(r.mean_us, y, xerr=[[r.mean_us - r.mean_lo], [r.mean_hi - r.mean_us]], color=c, marker=m, ms=7, capsize=3, lw=1.4, mec="white", zorder=4)
        ax.annotate(f"{r.mean_us:,.1f}" if r.mean_us < 1000 else f"{r.mean_us:,.0f}", (r.mean_us, y), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8)
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(FuncFormatter(si))
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.set_ylim(len(ORDER) - 0.5, -0.7)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"{label} latency (µs, log scale)")
    ax.legend(handles=[Line2D([], [], color=MUTED, marker="o", ls="", ms=7, mec="white", label="Primary implementation, mean and 95% CI"),
                       Line2D([], [], color=MUTED, marker="o", mfc="white", ls="", ms=5, label="Other implementations of the same scheme")],
              loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    save(fig, number, f"{op}_latency", ["summary"], f"{label} latency, 32-byte message, mean over runs")


latency_fig(1, "keygen", "Key generation")
latency_fig(2, "sign", "Signing")


def fig03():
    fig, ax = plt.subplots(figsize=(6.5, 4.1))
    for y, a in enumerate(ORDER):
        c, m = FAM[fam(a)]
        for op, dy, face in (("verify", -0.14, c), ("verify_wire", 0.17, "white")):
            r = prim(main[main.op == op]).loc[a]
            ax.errorbar(r.mean_us, y + dy, xerr=[[r.mean_us - r.mean_lo], [r.mean_hi - r.mean_us]], color=c, marker=m, ms=6, mfc=face, mec=c, capsize=2.5, lw=1.3)
            ax.annotate(f"{r.mean_us:.1f}", (max(r.mean_hi, r.mean_us), y + dy), xytext=(7, 0), textcoords="offset points", va="center", fontsize=7.8)
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.set_ylim(len(ORDER) - 0.5, -0.6)
    ax.set_xlim(0, None)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Verification latency (µs)")
    ax.legend(handles=[Line2D([], [], color=MUTED, marker="o", ls="", label="Operation only (parsed inputs)"),
                       Line2D([], [], color=MUTED, marker="o", mfc="white", ls="", label="From encoded bytes")], loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    save(fig, 3, "verify_latency", ["summary"], "Verification latency at both timing boundaries")


def fig04():
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    d = prim(main[main.op == "verify_wire"])
    for y, a in enumerate(ORDER):
        r = d.loc[a]
        v, lo, hi = 1e6 / r.mean_us, 1e6 / r.mean_hi, 1e6 / max(r.mean_lo, 0.1 * r.mean_us)
        ax.barh(y, v, height=0.6, color=FAM[fam(a)][0])
        ax.errorbar(v, y, xerr=[[v - lo], [hi - v]], color=INK, capsize=2.5, lw=1)
        ax.annotate(f"{v:,.0f}", (hi, y), xytext=(5, 0), textcoords="offset points", va="center", fontsize=8)
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.margins(x=0.1)
    ax.xaxis.set_major_formatter(FuncFormatter(si))
    ax.set_xlabel("Verifications per second on one P-core, from encoded bytes")
    save(fig, 4, "verify_throughput", ["summary"], "Single-core verification throughput")


Z = load("sizes")
sz = prim(Z)


def size_fig(number, col, name, label):
    fig, ax = plt.subplots(figsize=(6.5, 3.3))
    for y, a in enumerate(ORDER):
        c, m = FAM[fam(a)]
        v = sz.loc[a, col]
        ax.plot([10, v], [y, y], color=GRID, lw=1.2, zorder=1)
        if col == "sig_mean" and sz.loc[a, "sig_min"] != sz.loc[a, "sig_max"]:
            ax.plot([sz.loc[a, "sig_min"], sz.loc[a, "sig_max"]], [y, y], color=c, lw=3, solid_capstyle="butt")
        ax.plot(v, y, marker=m, color=c, ms=7, mec="white", zorder=3)
        ax.annotate(f"{v:,.0f}" if abs(v - round(v)) < 1e-6 else f"{v:,.1f}", (v, y), xytext=(8, 0), textcoords="offset points", va="center", fontsize=8.5)
    ax.set_xscale("log")
    ax.set_xlim(20, sz[col].max() * 2.2)
    ax.xaxis.set_major_formatter(FuncFormatter(si))
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.set_ylim(len(ORDER) - 0.5, -0.5)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(label)
    save(fig, number, name, ["sizes"], label)


def fig07():
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    base = sz.loc["ed25519", "auth_mean"]
    for y, a in enumerate(ORDER):
        c = FAM[fam(a)][0]
        ax.barh(y, sz.loc[a, "pk"], height=0.6, color=c, alpha=0.45, lw=0)
        ax.barh(y, sz.loc[a, "sig_mean"], left=sz.loc[a, "pk"] + 25, height=0.6, color=c, lw=0)
        t = sz.loc[a, "auth_mean"]
        ax.annotate(f"{t:,.0f} B   {t / base:.1f}×" if a != "ed25519" else f"{t:,.0f} B   reference", (t + 25, y), xytext=(5, 0), textcoords="offset points", va="center", fontsize=8.3)
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.invert_yaxis()
    ax.margins(x=0.16)
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlabel("Public key plus signature (bytes); multiples are relative to Ed25519")
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=MUTED, alpha=0.45, lw=0, label="Public key"), plt.Rectangle((0, 0), 1, 1, color=MUTED, lw=0, label="Signature (mean length)")],
              loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    save(fig, 7, "auth_size", ["sizes"], "Combined authentication data")


def fig08():
    fig, ax = plt.subplots(figsize=(6.5, 4.0))
    d = main[main.op == "verify_wire"].merge(Z[["alg", "imp", "auth_mean"]], on=["alg", "imp"])
    for r in d.itertuples():
        c, m = FAM[fam(r.alg)]
        if PRIM.get(r.alg) != r.imp:
            ax.plot(r.mean_us, r.auth_mean, marker=m, ms=5, mfc="white", mec=c, ls="", zorder=3)
    off = {"ecdsa-secp256k1": (-8, -3, "right"), "ecdsa-p256": (8, 5, "left"), "ed25519": (-2, -14, "center"), "falcon-512": (8, -11, "left"), "falcon-1024": (8, -11, "left"),
           "ml-dsa-44": (-7, 4, "right"), "ml-dsa-65": (-7, 4, "right"), "ml-dsa-87": (-7, 4, "right"), "slh-dsa-sha2-128s": (2, 9, "center"), "slh-dsa-sha2-128f": (-9, -3, "right")}
    for a in ORDER:
        r, (c, m) = d[(d.alg == a) & (d.imp == PRIM[a])].iloc[0], FAM[fam(a)]
        ax.plot(r.mean_us, r.auth_mean, marker=m, ms=8, color=c, mec="white", ls="", zorder=4)
        x, y, ha = off.get(a, (8, 5, "left"))
        ax.annotate(NAME[a], (r.mean_us, r.auth_mean), xytext=(x, y), textcoords="offset points", ha=ha, fontsize=8.2)
    ax.set(xscale="log", yscale="log", xlabel="Verification latency from encoded bytes (µs, log scale)", ylabel="Public key plus signature (bytes, log scale)", ylim=(55, 30000))
    ax.xaxis.set_major_formatter(FuncFormatter(si)); ax.yaxis.set_major_formatter(FuncFormatter(si))
    ax.xaxis.set_minor_formatter(FuncFormatter(lambda v, _: si(v) if f"{v:.0e}"[0] in "25" else "")); ax.tick_params(axis="x", which="minor", labelsize=8)
    h = [Line2D([], [], color=FAM[f][0], marker=FAM[f][1], ls="", ms=6, label=FAMNAME[f]) for f in FAM] + [Line2D([], [], color=MUTED, marker="o", mfc="white", ls="", ms=5, label="Non-primary")]
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=5, handletextpad=0.2, columnspacing=1.2)
    save(fig, 8, "latency_vs_size", ["summary", "sizes"], "Verification latency against authentication size")


P = load("model_projections")
LINES = ["ed25519", "falcon-512", "ml-dsa-44", "ml-dsa-87", "slh-dsa-sha2-128s"]


def volume_fig(number, name, col, ylabel):
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.3), sharey=True)
    for ax, mode, title in zip(axes, ("inline", "registered"), ("Public key in every transaction", "Registered key, 5% new accounts")):
        d = P[(P["mode"] == mode) & (P.payload == 250) & (P.sigs_per_tx == 1)]
        if mode == "registered":
            d = d[d.new_fraction == 0.05]
        d = d.assign(chain_tb_year=d.chain_gb_year / 1000)
        for a in LINES:
            e, (c, m) = d[d.alg == a].sort_values("tps"), FAM[fam(a)]
            ax.plot(e.tps, e[col], color=c, marker=m, ms=5, mec="white", ls="--" if a == "ml-dsa-87" else "-", label=NAME[a])
        ax.set(xscale="log", yscale="log", xlabel="Transactions per second")
        ax.set_title(title, fontsize=9.5)
        ax.xaxis.set_major_formatter(FuncFormatter(si)); ax.yaxis.set_major_formatter(FuncFormatter(si))
    axes[0].set_ylabel(ylabel)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h[::-1], l[::-1], loc="outside upper center", ncols=5, columnspacing=1.2)
    save(fig, number, name, ["model_projections"], f"PROJECTION: {ylabel}, 250 B payload, one signature")


def fig12():
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.5, 3.3))
    d = P[(P["mode"] == "registered") & (P.payload == 250) & (P.sigs_per_tx == 1) & (P.tps == 1000)]
    am = load("model_amortised")
    for a in LINES:
        c, m = FAM[fam(a)]
        ls = "--" if a == "ml-dsa-87" else "-"
        e = d[d.alg == a].sort_values("new_fraction")
        a1.plot(e.new_fraction * 100, e.auth_bytes_per_tx, color=c, marker=m, ms=5, mec="white", ls=ls, label=NAME[a])
        e = am[am.alg == a]
        a2.plot(e.signatures, e.amortised_key_bytes, color=c, marker=m, ms=5, mec="white", ls=ls)
    a1.set(yscale="log", xlabel="Signatures from new accounts (%)", ylabel="Authentication bytes per transaction")
    a2.set(xscale="log", yscale="log", xlabel="Signatures per account lifetime", ylabel="Key bytes per signature")
    a2.axhline(20, color=MUTED, lw=1.2, ls=(0, (6, 4)))
    a2.annotate("20 B account reference", (1000, 20), xytext=(0, -10), textcoords="offset points", ha="right", fontsize=8)
    a2.set_ylim(13, None)
    for ax in (a1, a2):
        ax.yaxis.set_major_formatter(FuncFormatter(si))
    a2.xaxis.set_major_formatter(FuncFormatter(si))
    h, l = a1.get_legend_handles_labels()
    fig.legend(h[::-1], l[::-1], loc="outside upper center", ncols=5, columnspacing=1.2)
    save(fig, 12, "key_reuse", ["model_projections", "model_amortised"], "PROJECTION: sensitivity to public-key reuse")


def fig13():
    d = load("concurrency")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.5, 3.5))
    for a in LINES + ["falcon-padded-512"]:
        e, (c, m) = d[d.alg == a].sort_values("threads"), FAM[fam(a)]
        ls = "--" if a == "ml-dsa-87" else ":" if a == "falcon-padded-512" else "-"
        lab = "Falcon-512 (fn-dsa crate)" if a == "falcon-padded-512" else NAME[a]
        a1.errorbar(e.threads, e.ops_per_s, yerr=[e.ops_per_s - e.lo, e.hi - e.ops_per_s], color=c, marker=m, ms=4.5, ls=ls, capsize=2, lw=1.3, label=lab)
        a2.plot(e.threads, e.speedup, color=c, marker=m, ms=4.5, ls=ls, lw=1.3)
    t = sorted(d.threads.unique())
    a2.plot([1, t[-1]], [1, t[-1]], color=MUTED, lw=1.2, ls=(0, (6, 4)))
    a2.annotate("linear", (12, 12), xytext=(-4, 4), textcoords="offset points", ha="right", fontsize=8)
    for x, lab in ((6, "6 P"), (14, "+8 E"), (16, "+2 LP-E")):
        a2.axvline(x, color=GRID, lw=1)
        a2.annotate(lab, (x, 21.5), xytext=(-2 if x != 16 else 2, 0), textcoords="offset points", ha="right" if x != 16 else "left", fontsize=7.5, color=MUTED)
    a2.set_ylim(0, 23)
    a1.set(yscale="log", ylabel="Verifications per second")
    a1.yaxis.set_major_formatter(FuncFormatter(si))
    a2.set_ylabel("Speed-up over one thread")
    for ax in (a1, a2):
        ax.set_xlabel("Threads"); ax.set_xticks([1, 4, 6, 8, 12, 16, 22])
    h, l = a1.get_legend_handles_labels()
    fig.legend(h, l, loc="outside upper center", ncols=3)
    save(fig, 13, "concurrency", ["concurrency"], "Concurrent verification scaling")


def fig14():
    d = S[S.campaign == "sweep"]
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.5), sharey=True)
    groups = (("ed25519", "ecdsa-secp256k1", "ecdsa-p256"), ("falcon-512", "falcon-1024", "ml-dsa-44", "ml-dsa-65", "ml-dsa-87"))
    for ax, g, t in zip(axes, groups, ("Classical", "Falcon and ML-DSA")):
        for a, ls in zip(g, ("-", "--", ":") if t == "Classical" else ("-", "--", "-", "--", ":")):
            e, (c, m) = d[(d.alg == a) & (d.imp == PRIM[a]) & (d.op == "verify")].sort_values("msg_len"), FAM[fam(a)]
            ax.errorbar(e.msg_len, e.mean_us, yerr=[e.mean_us - e.mean_lo, e.mean_hi - e.mean_us], color=c, marker=m, ms=4.5, ls=ls, capsize=2, lw=1.3, label=NAME[a])
        ax.set(xscale="log", xlabel="Message length (bytes)")
        ax.set_xscale("log", base=2)
        ax.set_xticks([32, 128, 256, 1024, 4096, 16384, 65536], ["32", "128", "256", "1k", "4k", "16k", "64k"])
        ax.set_title(t, fontsize=9.5)
        ax.legend(loc="upper left")
    axes[0].set_ylim(0, None)
    axes[0].set_ylabel("Verification latency (µs)")
    save(fig, 14, "message_size", ["summary"], "Verification latency against message length")


def fig15():
    runs = load("runs")
    d = runs[(runs.campaign == "main") & (runs.op == "verify")]
    fig, ax = plt.subplots(figsize=(6.5, 3.7))
    rng = np.random.default_rng(0)
    for y, a in enumerate(ORDER):
        v = d[(d.alg == a) & (d.imp == PRIM[a])].median_us.to_numpy()
        r = prim(main[main.op == "verify"]).loc[a]
        c, m = FAM[fam(a)]
        ax.plot((v / v.mean() - 1) * 100, y + 0.2 + rng.uniform(-0.08, 0.08, len(v)), ls="", marker="o", ms=3, color=c, alpha=0.6, mec="none")
        ax.errorbar(0, y - 0.15, xerr=[[(1 - r.median_lo / r.median_us) * 100], [(r.median_hi / r.median_us - 1) * 100]], color=c, marker=m, ms=5.5, capsize=3)
    ax.axvline(0, color=MUTED, lw=0.8)
    ax.set_yticks(range(len(ORDER)), [NAME[a] for a in ORDER])
    ax.set_ylim(len(ORDER) - 0.5, -0.6)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Deviation of run medians from their mean (%)")
    ax.legend(handles=[Line2D([], [], color=MUTED, marker="o", ms=3, ls="", label="One process run"), Line2D([], [], color=MUTED, marker="o", ms=5.5, label="95% CI of the mean")],
              loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    save(fig, 15, "variability", ["runs", "summary"], "Between-run variability of verification medians")


ENG = {"v1_same": "Persistent workers, private counters", "v1_noeco": "…and power throttling disabled", "v1_pinned": "…or threads pinned to cores", "v1_diverse": "…pinned, and 256 distinct signatures"}


def fig16():
    e = load("engineering")
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 2.9), sharey=True)
    for ax, exp, t in zip(axes, ("concurrent_6", "concurrent_22"), ("6 threads", "22 threads")):
        d = e[e.experiment == exp].set_index("variant")
        ax.barh(0, d.baseline_mean.iloc[0] / 1e3, height=0.55, color="#aaaaaa")
        ax.annotate(f"{d.baseline_mean.iloc[0] / 1e3:,.0f}", (d.baseline_mean.iloc[0] / 1e3, 0), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8)
        for y, v in enumerate(ENG, 1):
            r = d.loc[v]
            ax.barh(y, r.variant_mean / 1e3, height=0.55, color=FAM["classical"][0])
            ax.annotate(f"{r.variant_mean / 1e3:,.0f}  ({r.ratio:.2f}×, {r.ratio_lo:.2f}–{r.ratio_hi:.2f})", (r.variant_mean / 1e3, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=7.6)
        ax.set_title(t, fontsize=9.5)
        ax.set_xlim(0, d.variant_mean.max() / 1e3 * 2.15)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Thousand verifications per second")
    axes[0].set_yticks(range(5), ["First version (v0)", *ENG.values()])
    axes[0].invert_yaxis()
    save(fig, 16, "engineering", ["engineering"], "Measured harness throughput before and after each change (geometric-mean ratio, paired 95% CI)")


def fig17():
    d = S[S.campaign.str.startswith("pool-")].copy()
    d["pool"] = d.campaign.str[5:].astype(int)
    fig, ax = plt.subplots(figsize=(6.5, 3.3))
    for a, i, ls, lab in (("falcon-padded-512", "pornin", "-", "Falcon-512, fn-dsa crate"), ("falcon-512", "pqclean-avx2", "--", "Falcon-512, PQClean AVX2"),
                          ("ed25519", "dalek", "-", "Ed25519, dalek"), ("ecdsa-secp256k1", "libsecp256k1", "--", "ECDSA secp256k1, libsecp256k1"), ("ml-dsa-44", "libcrux-avx2", "-", "ML-DSA-44, libcrux")):
        e, (c, m) = d[(d.alg == a) & (d.imp == i) & (d.op == "verify")].sort_values("pool"), FAM[fam(a)]
        b = e.median_us.iloc[0]
        ax.errorbar(e.pool, e.median_us / b, yerr=[(e.median_us - e.median_lo) / b, (e.median_hi - e.median_us) / b], color=c, marker=m, ms=5, ls=ls, capsize=2.5, label=lab)
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 4, 16, 64, 256, 1024], ["1", "4", "16", "64", "256", "1024"])
    ax.set(xlabel="Distinct signatures cycled through by the benchmark", ylabel="Median latency relative\nto one repeated signature")
    fig.legend(loc="outside upper center", ncols=2)
    save(fig, 17, "input_diversity", ["summary"], "Effect of input diversity on measured verification latency")


def fig18():
    r = load("ratios")
    r = r[(r.op == "verify")]
    rows = [("main", "Windows, P-core (main)"), ("core-E", "Windows, E-core"), ("core-LpE", "Windows, LP-E core"), ("placement-uncontrolled", "Windows, uncontrolled placement"), ("wsl", "Linux in WSL2")]
    rows = [x for x in rows if (r.campaign == x[0]).any()]
    series = (("falcon-512", "pqclean-avx2", "Falcon-512, PQClean AVX2", "falcon", True), ("falcon-padded-512", "pornin", "Falcon-512, fn-dsa crate", "falcon", False),
              ("ml-dsa-44", "libcrux-avx2", "ML-DSA-44, libcrux AVX2", "mldsa", True))
    fig, ax = plt.subplots(figsize=(6.5, 2.9))
    for k, (a, i, lab, f, fill) in enumerate(series):
        c, m = FAM[f]
        for y, (tag, _) in enumerate(rows):
            e = r[(r.campaign == tag) & (r.alg == a) & (r.imp == i)]
            if len(e):
                e = e.iloc[0]
                ax.errorbar(1 / e.ratio, y + (k - 1) * 0.2, xerr=[[1 / e.ratio - 1 / e.hi], [1 / e.lo - 1 / e.ratio]], color=c, marker=m, mfc=c if fill else "white", ms=6, capsize=2.5, label=lab if y == 0 else None)
    claim = 4.9
    ax.axvline(1, color=MUTED, lw=0.9)
    ax.axvline(claim, color=MUTED, lw=1.5, ls=(0, (6, 4)))
    ax.annotate(f"earlier claim: {claim}×", (claim, len(rows) - 0.5), xytext=(-5, 4), textcoords="offset points", ha="right", fontsize=8.3)
    ax.set_yticks(range(len(rows)), [x[1] for x in rows])
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_xlim(0, 5.3)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Ed25519 (dalek) verification time divided by scheme verification time")
    ax.legend(loc="lower center", bbox_to_anchor=(0.42, 1.0), ncols=3, columnspacing=1.2)
    save(fig, 18, "relative_by_environment", ["ratios"], "Relative verification speed by environment")


fig03(); fig04()
size_fig(5, "pk", "public_key_size", "Encoded public key (bytes, log scale)")
size_fig(6, "sig_mean", "signature_size", "Encoded signature (bytes, log scale); thick line: observed range")
fig07(); fig08()
volume_fig(9, "daily_storage", "chain_gb_day", "Chain growth (GB per day)")
volume_fig(10, "annual_storage", "chain_tb_year", "Chain growth (TB per year)")
volume_fig(11, "bandwidth", "total_mbit_s", "Transaction data rate (Mbit/s)")
fig12(); fig13(); fig14(); fig15(); fig16(); fig17(); fig18()
(FIG / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", newline="\n")
print(f"{len(manifest)} figures")
