"""Generate every number and table the report uses. Writes reports/generated/values.tex
(one named value per measurement, read with \\val{key}) and reports/generated/tab_*.tex."""
import collections, json, math, pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES, OUT = ROOT / "results", ROOT / "reports/generated"
OUT.mkdir(parents=True, exist_ok=True)
load = lambda n: pd.read_csv(RES / f"{n}.csv")
js = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8-sig"))
PRIM = js("config/experiment.json")["primary"]
NAME = {"ed25519": "Ed25519", "ecdsa-secp256k1": "ECDSA secp256k1", "ecdsa-p256": "ECDSA P-256", "falcon-512": "Falcon-512", "falcon-1024": "Falcon-1024",
        "falcon-padded-512": "Falcon-512 (padded)", "falcon-padded-1024": "Falcon-1024 (padded)", "fn-dsa-512": "FN-DSA-512 (pre-draft)",
        "fn-dsa-1024": "FN-DSA-1024 (pre-draft)", "ml-dsa-44": "ML-DSA-44", "ml-dsa-65": "ML-DSA-65", "ml-dsa-87": "ML-DSA-87",
        "slh-dsa-sha2-128s": "SLH-DSA-128s", "slh-dsa-sha2-128f": "SLH-DSA-128f"}
IMP = {"dalek": "ed25519-dalek", "aws-lc": "AWS-LC", "libsecp256k1": "libsecp256k1", "rustcrypto": "RustCrypto", "pqclean-avx2": "PQClean AVX2",
       "pqclean-ref": "PQClean portable", "pornin": "fn-dsa crate", "libcrux-avx2": "libcrux AVX2"}
V = {}


def bold(a, i):
    """Implementation name, bold when it is the pre-registered primary."""
    return "\\textbf{" + IMP[i] + "}" if PRIM.get(a) == i else IMP[i]


def sig3(x):
    """Three significant figures without exponent; thousands separated."""
    if x == 0:
        return "0"
    d = max(0, 2 - math.floor(math.log10(abs(x))))
    return f"{round(x, d):,.{d}f}" if d or abs(x) < 1000 else f"{round(x, 2 - math.floor(math.log10(abs(x)))):,.0f}"


def lat(x):
    return f"{x:,.1f}" if x < 1000 else f"{x:,.0f}"


def table(name, spec, head, rows):
    body = "\n".join(r if r.startswith("\\") else r + r" \\" for r in rows)
    (OUT / f"tab_{name}.tex").write_text(f"\\begin{{tabular}}{{{spec}}}\n\\toprule\n{head} \\\\\n\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n", encoding="utf8", newline="\n")


S = load("summary")
for r in S.itertuples():
    k = f"{r.campaign}.{r.alg}.{r.imp}.{r.op}" + ("" if r.msg_len == 32 else f".{r.msg_len}")
    for f in ("mean_us", "mean_lo", "mean_hi", "median_us", "median_lo", "median_hi", "p95_us", "p99_us", "max_us"):
        v = getattr(r, f)
        V[f"{k}.{f.removesuffix('_us')}"] = "n/a" if pd.isna(v) else lat(v)
    V[f"{k}.ops"] = f"{round(r.ops_per_s, -2):,.0f}"
    V[f"{k}.cv"] = f"{r.cv_between * 100:.1f}"
    V[f"{k}.ghz"] = f"{r.core_ghz:.2f}"
main = S[(S.campaign == "main") & (S.msg_len == 32)].set_index(["alg", "imp", "op"])
V["main.runs"] = str(int(main.runs.max()))
V["total.cells"] = f"{len(S):,}"
V["total.samples"] = f"{S.samples.sum() / 1e6:.1f}"

# ---- implementations and sizes
Z = load("sizes").set_index(["alg", "imp"])
order = sorted(Z.index, key=lambda k: (list(NAME).index(k[0]), PRIM.get(k[0]) != k[1], k[1]))
tex = lambda s: str(s).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&").replace("#", r"\#")
last, rows = None, []
for a, i in order:
    z = Z.loc[(a, i)]
    if last and last != a:
        rows.append(r"\addlinespace[2pt]")
    rows.append(f"{NAME[a] if last != a else ''} & {bold(a, i)} & {tex(z.library)} & {tex(z.backend)}")
    last = a
table("implementations", r"l>{\raggedright}p{24mm}>{\raggedright}p{40mm}>{\raggedright\arraybackslash}p{46mm}", "Scheme & Implementation & Library and version & Backend compiled on Windows", rows)
base = Z.loc[("ed25519", "dalek"), "auth_mean"]
rows = []
for a, i in [(a, i) for a, i in PRIM.items()] + [("falcon-padded-512", "pqclean-avx2"), ("falcon-padded-1024", "pqclean-avx2")]:
    z = Z.loc[(a, i)]
    fixed = z.sig_min == z.sig_max
    V[f"size.{a}.pk"], V[f"size.{a}.sig"], V[f"size.{a}.auth"] = f"{z.pk:,}", f"{z.sig_mean:,.0f}" if fixed else f"{z.sig_mean:,.1f}", f"{z.auth_mean:,.0f}" if fixed else f"{z.auth_mean:,.1f}"
    V[f"size.{a}.x"], V[f"size.{a}.sigmin"], V[f"size.{a}.sigmax"] = f"{z.auth_mean / base:.2f}", f"{z.sig_min:.0f}", f"{z.sig_max:,.0f}"
    V[f"size.{a}.n"] = f"{z.sig_n:,}"
    cat = {0: "---"}.get(z.nist_category, z.nist_category) if not pd.isna(z.nist_category) else "---"
    cat = cat if isinstance(cat, str) else f"{cat:.0f}"
    rows.append(f"{NAME[a]} & {cat} & {z.pk:,} & {z.sk:,} & {V[f'size.{a}.sig']} & {'fixed' if fixed else f'{z.sig_min:,.0f}--{z.sig_max:,.0f}'} & {V[f'size.{a}.auth']} & {z.auth_mean / base:.1f}")
table("sizes", "lcrrrrrr", r"Scheme & Cat. & Public key & Private key & Signature & Range & $A$ & $A/A_{\text{Ed25519}}$", rows)

# ---- latency
OPS = ("keygen", "sign", "verify", "verify_wire")
rows = []
for a, i in PRIM.items():
    c = [NAME[a]]
    for op in OPS:
        r = main.loc[(a, i, op)]
        c.append(f"{lat(r.mean_us)} & {{\\footnotesize [{lat(r.mean_lo)}, {lat(r.mean_hi)}]}}")
    rows.append(" & ".join(c))
table("latency", "l" + "r@{\\ }l" * 4, r"Scheme & \multicolumn{2}{c}{Key generation} & \multicolumn{2}{c}{Signing} & \multicolumn{2}{c}{Verify (op.)} & \multicolumn{2}{c}{Verify (wire)}", rows)
rows = []
for a, i in PRIM.items():
    r = main.loc[(a, i, "verify")]
    rows.append(f"{NAME[a]} & {r.samples:,.0f} & {lat(r.min_us)} & {lat(r.p50_us)} & {lat(r.mean_us)} & {lat(r.p95_us)} & {lat(r.p99_us)} & {lat(r.max_us)} & {lat(r.sd_us)} & {r.cv_between * 100:.1f}")
table("distribution", "lrrrrrrrrr", r"Scheme & $n$ & Min & P50 & Mean & P95 & P99 & Max & SD & CV (\%)", rows)
last, rows = None, []
for a, i in order:
    c = [NAME[a] if last != a else "", bold(a, i)]
    if last and last != a:
        rows.append(r"\addlinespace[2pt]")
    rows.append(" & ".join(c + [lat(main.loc[(a, i, op)].mean_us) for op in OPS]))
    last = a
table("all", "llrrrr", "Scheme & Implementation & Key gen. & Sign & Verify (op.) & Verify (wire)", rows)
rows = []
for a, i in PRIM.items():
    d = S[(S.campaign == "sweep") & (S.alg == a) & (S.imp == i) & (S.op == "verify")].set_index("msg_len").mean_us
    if len(d):
        rows.append(f"{NAME[a]} & " + " & ".join(lat(d[n]) for n in (32, 128, 256, 1024, 4096, 16384, 65536)))
table("sweep", "lrrrrrrr", r"Scheme & 32 & 128 & 256 & 1\,Ki & 4\,Ki & 16\,Ki & 64\,Ki", rows)

# ---- claims
C = json.loads((RES / "claims.json").read_text())
TEXT = {"C1": (r"Falcon-512 verification", r"\us{%s}"), "C2": ("Ed25519 verification", r"\us{%s}"), "C3": ("Ed25519 / Falcon-512 time", r"$%s\times$"), "C4": ("Falcon-512 / Ed25519 bytes", r"$%s\times$")}
rows = []
for h in C["headline"]:
    m, (t, f), d = h["measured"], TEXT[h["claim"]], 2 if h["claim"] in ("C3", "C4") else 1
    e, lo, hi = (f"{m[k]:.{d}f}" for k in ("estimate", "lo", "hi"))
    V.update({f"claim.{h['claim']}.est": e, f"claim.{h['claim']}.lo": lo, f"claim.{h['claim']}.hi": hi, f"claim.{h['claim']}.class": h["class"],
              f"claim.{h['claim']}.was": f"{h['claimed']:g}", f"claim.{h['claim']}.diff": f"{(m['estimate'] / h['claimed'] - 1) * 100:+.0f}"})
    rows.append(f"{h['claim']} & {t} & {f % format(h['claimed'], 'g')} & {f % e} & {'counted, not timed' if h['claim'] == 'C4' else f'[{lo}, {hi}]'} & {h['class'].capitalize()}")
table("claims", "llrrll", r"& Quantity & Earlier & Reproduced & 95\% interval & Classification", rows)
rows, last = [], None
for g in C["grid"]:
    if g["claim"] == "C4" or (g["claim"] == "C3" and g["op"] != "verify"):
        continue
    a, i = g["alg"].split("/")[-1], " / ".join(IMP[x] for x in g["imp"].split("/"))
    m, d = g["measured"], 2 if g["claim"] == "C3" else 1
    if last and last != (g["claim"], g["op"]):
        rows.append(r"\addlinespace[2pt]")
    last = (g["claim"], g["op"])
    rows.append(f"{g['claim']} & {'Ed25519 / ' if g['claim'] == 'C3' else ''}{NAME[a]} & {i} & {'op.' if g['op'] == 'verify' else 'wire'} & {m['estimate']:.{d}f} & [{m['lo']:.{d}f}, {m['hi']:.{d}f}] & {g['class']}")
    V[f"grid.{g['claim']}.{g['alg'].replace('/', '-')}.{g['imp'].replace('/', '-')}.{g['op']}"] = f"{m['estimate']:.{d}f}"
table("claimgrid", "llllrll", r"& Scheme & Implementation & Boundary & Measured & 95\% interval & Against claim", rows)
for g in C["grid"]:
    if g["claim"] == "C4":
        V[f"grid.C4.{g['alg'].split('/')[0]}.{g['imp']}"] = f"{g['measured']['estimate']:.2f}"

# ---- ratios (reference / scheme, so larger is faster than Ed25519)
R = load("ratios")
for r in R.itertuples():
    k = f"rel.{r.campaign}.{r.alg}.{r.imp}.{r.op}"
    V[k], V[k + ".lo"], V[k + ".hi"] = f"{1 / r.ratio:.2f}", f"{1 / r.hi:.2f}", f"{1 / r.lo:.2f}"
PLACES = [("main", "Windows, P-core"), ("core-E", "Windows, E-core"), ("core-LpE", "Windows, LP-E core"), ("placement-uncontrolled", "Windows, uncontrolled"), ("wsl", "Linux (WSL2)")]
WHO = [("ed25519", "dalek"), ("ed25519", "aws-lc"), ("ecdsa-secp256k1", "libsecp256k1"), ("ecdsa-p256", "aws-lc"), ("falcon-512", "pqclean-avx2"), ("falcon-padded-512", "pornin"),
       ("ml-dsa-44", "libcrux-avx2"), ("ml-dsa-44", "aws-lc"), ("ml-dsa-44", "pqclean-avx2"), ("ml-dsa-65", "libcrux-avx2"), ("ml-dsa-87", "libcrux-avx2")]
X = S[(S.msg_len == 32) & (S.op == "verify")].set_index(["campaign", "alg", "imp"])
have = [p for p in PLACES if p[0] in X.index.get_level_values(0)]
cell = lambda p, a, i: f"{lat(X.loc[(p, a, i)].median_us)}" if (p, a, i) in X.index else "---"
table("environments", "ll" + "r" * len(have), "Scheme & Implementation & " + " & ".join(r"\makecell[r]{" + n.replace(", ", r",\\") + "}" for _, n in have),
      [f"{NAME[a]} & {IMP[i]} & " + " & ".join(cell(p, a, i) for p, _ in have) for a, i in WHO])
BUILD = [("build-default", "Baseline x86-64"), ("build-native", "target-cpu=native"), ("build-serial", "dalek serial backend")]
table("builds", "llrrr", "Scheme & Implementation & " + " & ".join(n for _, n in BUILD),
      [f"{NAME[a]} & {IMP[i]} & " + " & ".join(cell(p, a, i) for p, _ in BUILD) for a, i in WHO if (BUILD[0][0], a, i) in X.index])
POOL = [1, 4, 16, 64, 256, 1024]
pr = []
for a, i in WHO:
    if ("pool-1", a, i) in X.index:
        v = [X.loc[(f"pool-{p}", a, i)].median_us for p in POOL]
        V[f"pool.{a}.{i}"] = f"{(v[4] / v[0] - 1) * 100:.0f}"
        V[f"pool.{a}.{i}.up"] = f"{(v[5] / v[4] - 1) * 100:.1f}"
        pr.append(f"{NAME[a]} & {IMP[i]} & " + " & ".join(lat(x) for x in v) + f" & {(v[4] / v[0] - 1) * 100:+.0f}")
table("pool", "llrrrrrrr", "Scheme & Implementation & 1 & 4 & 16 & 64 & 256 & 1024 & 1 to 256 (\\%)", pr)

# ---- components, cold start, memory
K = load("components")
for r in K.itertuples():
    V[f"comp.{r.component}.{r.len}"] = sig3(r.median_ns)
K32 = K.groupby("component")
rows = [f"{tex(n)} & " + " & ".join(sig3(g.set_index('len').median_ns[x]) if x in set(g.len) else "---" for x in (32, 1024, 65536)) for n, g in K32]
table("components", "lrrr", "Shared component & 32 B & 1 KiB & 64 KiB", rows)
D = {o: S[(S.campaign == "main") & (S.op == o)].set_index(["alg", "imp"]).median_us for o in ("decode_pk", "decode_sig", "decode_sk", "encode_sig", "sign", "sign_wire", "verify", "verify_wire", "auth_e2e")}
rows = []
for a, i in PRIM.items():
    g = lambda o: D[o].get((a, i), float("nan"))
    f = lambda x: "---" if pd.isna(x) else (f"{x:.2f}" if x < 10 else lat(x))
    rows.append(f"{NAME[a]} & " + " & ".join(f(g(o)) for o in ("decode_pk", "decode_sig", "verify", "verify_wire", "sign_wire", "auth_e2e")))
    V[f"e2e.{a}"] = f(g("auth_e2e"))
table("boundary", "lrrrrrr", "Scheme & Parse key & Parse sig. & Verify (op.) & Verify (wire) & Sign (wire) & End to end", rows)
W = load("coldstart").set_index(["alg", "imp"])
for (a, i), r in W.iterrows():
    V[f"cold.{a}.{i}.first"], V[f"cold.{a}.{i}.steady"] = lat(r.first_us_median), lat(r.steady_us_median)
M = load("memory").set_index(["alg", "imp", "op"])
rows = []
for a, i in PRIM.items():
    c = [NAME[a]]
    for op in ("keygen", "sign", "verify_wire"):
        r = M.loc[(a, i, op)]
        c += [f"{r.stack_bytes / 1024:.1f}", f"{r.peak_heap_bytes / 1024:.1f}", f"{r.allocations:.0f}"]
        V[f"mem.{a}.{op}.stack"] = f"{r.stack_bytes / 1024:.1f}"
    c.append(lat(W.loc[(a, i)].first_us_median))
    rows.append(" & ".join(c))
(OUT / "tab_memory.tex").write_text(
    "\\begin{tabular}{lrrrrrrrrrr}\n\\toprule\n& \\multicolumn{3}{c}{Key generation} & \\multicolumn{3}{c}{Signing} & \\multicolumn{3}{c}{Verify (wire)} & First \\\\\n"
    "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}\\cmidrule(lr){8-10}\nScheme & Stack & Heap & $n$ & Stack & Heap & $n$ & Stack & Heap & $n$ & call (µs) \\\\\n\\midrule\n"
    + "\n".join(r + r" \\" for r in rows) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf8", newline="\n")

# ---- concurrency and engineering
Q = load("concurrency")
threads = sorted(Q.threads.unique())
rows = []
for a, i in [*PRIM.items(), ("falcon-padded-512", "pornin")]:
    q = Q[(Q.alg == a) & (Q.imp == i)].set_index("threads")
    for t in threads:
        V[f"conc.{a}.{t}"], V[f"conc.{a}.{t}.x"], V[f"conc.{a}.{t}.busy"] = f"{round(q.ops_per_s[t], -3):,.0f}", f"{q.speedup[t]:.1f}", f"{q.busy_cores[t]:.1f}"
    show = [t for t in (1, 6, 14, 16, 22) if t in threads]
    rows.append(f"{NAME[a] if a in PRIM else 'Falcon-512 (fn-dsa crate)'} & " + " & ".join(f"{q.ops_per_s[t] / 1e3:,.1f}" for t in show) + f" & {q.speedup[threads[-1]]:.1f} & {q.busy_cores[threads[-1]]:.1f}")
table("concurrency", "l" + "r" * (len(show) + 2), "Scheme & " + " & ".join(f"{t}" for t in show) + " & Speed-up & Busy CPUs", rows)
E = load("engineering")
ED = {"concurrent_6": "Concurrent verification, 6 threads", "concurrent_22": "Concurrent verification, 22 threads"}
VAR = {"v1_same": "persistent workers, private counters", "v1_noeco": "as above, power throttling disabled", "v1_pinned": "persistent workers, pinned to cores",
       "v1_diverse": "pinned, 256 distinct signatures", "v1": "current harness"}
rows, last = [], None
for r in E.itertuples():
    V[f"eng.{r.experiment}.{r.metric}.{r.variant}"] = f"{r.ratio:.2f}"
    V[f"eng.{r.experiment}.{r.metric}.{r.variant}.lo"], V[f"eng.{r.experiment}.{r.metric}.{r.variant}.hi"] = f"{r.ratio_lo:.2f}", f"{r.ratio_hi:.2f}"
    V[f"eng.{r.experiment}.{r.metric}.base"], V[f"eng.{r.experiment}.{r.metric}.{r.variant}.mean"] = sig3(r.baseline_mean), sig3(r.variant_mean)
    V[f"eng.{r.experiment}.{r.metric}.{r.variant}.pct"] = f"{r.percent_change:+.0f}"
    rows.append((r.experiment, r.metric, f"{VAR.get(r.variant, tex(r.variant))} & {sig3(r.baseline_mean)} & {sig3(r.variant_mean)} & {sig3(r.difference)} & {r.percent_change:+.0f} & {r.ratio:.2f} [{r.ratio_lo:.2f}, {r.ratio_hi:.2f}]"))
out = []
for e, m, t in rows:
    if (e, m) != last:
        out.append(r"\addlinespace[2pt]\multicolumn{6}{l}{\textit{" + ED.get(e, tex(e).replace(r"\_", " ").capitalize()) + f", {tex(m).replace(chr(92) + '_', ' ')}" + r"}} \\")
        last = (e, m)
    out.append(t)
table("engineering", "lrrrrl", r"Variant & v0 & Variant & Difference & \% & Ratio [95\% interval]", out)

# ---- projections
P = load("model_projections")
d = P[(P.payload == 250) & (P.sigs_per_tx == 1)]
inl, reg = d[d["mode"] == "inline"].set_index(["alg", "tps"]), d[(d["mode"] == "registered") & (d.new_fraction == 0.05)].set_index(["alg", "tps"])
for m, t in (("inline", inl), ("registered", reg)):
    for (a, n), r in t.iterrows():
        k = f"proj.{m}.{a}.{n:g}"
        V.update({k + ".tx": f"{r.tx_bytes:,.0f}", k + ".auth": f"{r.auth_bytes_per_tx:,.0f}", k + ".share": f"{r.auth_share * 100:.0f}", k + ".day": sig3(r.chain_gb_day), k + ".year": sig3(r.chain_gb_year / 1000),
                  k + ".mbit": sig3(r.total_mbit_s), k + ".cpu": f"{r.verify_core_s_per_s:.2f}", k + ".cores": f"{r.cores_required:.0f}", k + ".state": sig3(r.state_gb_year)})
rows = []
for a in PRIM:
    i, g = inl.loc[(a, 1000)], reg.loc[(a, 1000)]
    rows.append(f"{NAME[a]} & {i.tx_bytes:,.0f} & {i.auth_share * 100:.0f} & {i.total_mbit_s:.1f} & {i.chain_gb_day:,.0f} & {i.chain_gb_month:,.0f} & {i.chain_gb_year / 1000:,.1f} & {g.tx_bytes:,.0f} & {g.chain_gb_year / 1000:,.1f} & {g.state_gb_year / 1000:,.2f} & {i.verify_core_s_per_s:.3f}")
(OUT / "tab_projection.tex").write_text(
    "\\begin{tabular}{lrrrrrrrrrr}\n\\toprule\n& \\multicolumn{6}{c}{Public key in every transaction} & \\multicolumn{3}{c}{Registered, $f=0.05$} & CPU \\\\\n\\cmidrule(lr){2-7}\\cmidrule(lr){8-10}\n"
    "Scheme & B/tx & Auth. \\% & Mbit/s & GB/day & GB/month & TB/year & B/tx & TB/year & State & cores \\\\\n\\midrule\n" + "\n".join(r + r" \\" for r in rows) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf8", newline="\n")
TPS = (100, 1000, 5000, 10000, 50000, 100000)
for name, col, div in (("tps_storage", "chain_gb_year", 1000), ("tps_bandwidth", "total_mbit_s", 1), ("tps_cores", "cores_required", 1)):
    table(name, "l" + "r" * 6, "Scheme & " + " & ".join(f"{t:,}" for t in TPS), [f"{NAME[a]} & " + " & ".join(f"{inl.loc[(a, t), col]:.0f}" if name == "tps_cores" else sig3(inl.loc[(a, t), col] / div) for t in TPS) for a in PRIM])
k = P[(P.payload == 250) & (P.tps == 1000) & (P["mode"] == "inline")].set_index(["alg", "sigs_per_tx"])
table("multisig", "lrrrrrr", r"Scheme & \multicolumn{3}{c}{Transaction bytes, $k=1,2,4$} & \multicolumn{3}{c}{Authentication share (\%)}",
      [f"{NAME[a]} & " + " & ".join(f"{k.loc[(a, n)].tx_bytes:,.0f}" for n in (1, 2, 4)) + " & " + " & ".join(f"{k.loc[(a, n)].auth_share * 100:.0f}" for n in (1, 2, 4)) for a in PRIM])
B = load("model_blocks")
b = B[(B.block_bytes == 2000000) & (B.interval_s == 12)].set_index(["alg", "mode"])
for r in B.itertuples():
    V[f"block.{r.mode}.{r.alg}.{r.block_bytes}.{r.interval_s}"], V[f"block.{r.mode}.{r.alg}.{r.block_bytes}.{r.interval_s}.bind"] = f"{r.tx_per_block:,.0f}", r.binding
V["block.n"], V["block.cpu"] = str(len(B)), str(int((B.binding == "cpu").sum()))
pq = B[~B.alg.isin(["ed25519", "ecdsa-secp256k1", "ecdsa-p256"])]
V["block.pq.n"], V["block.pq.cpu"], V["block.cl.cpu"], V["block.cl.n"] = str(len(pq)), str(int((pq.binding == "cpu").sum())), str(int((B.binding == "cpu").sum() - (pq.binding == "cpu").sum())), str(len(B) - len(pq))
table("blocks", "lrrrrrr", r"Scheme & \makecell[r]{Inline:\\tx/block} & tx/s & \makecell[r]{Auth. share\\of block (\%)} & \makecell[r]{Registered:\\tx/block} & tx/s & \makecell[r]{CPU limit\\(tx/block)}",
      [f"{NAME[a]} & {b.loc[(a, 'inline')].tx_per_block:,.0f} & {b.loc[(a, 'inline')].tps:,.0f} & {b.loc[(a, 'inline')].auth_share_of_block * 100:.0f} & {b.loc[(a, 'registered')].tx_per_block:,.0f} & {b.loc[(a, 'registered')].tps:,.0f} & {b.loc[(a, 'inline')].tx_by_cpu:,.0f}" for a in PRIM])
I, A = load("model_inputs").set_index("alg"), load("model_amortised").set_index(["alg", "signatures"]).amortised_key_bytes
f5 = P[(P.payload == 250) & (P.sigs_per_tx == 1) & (P.tps == 1000) & (P["mode"] == "registered")].set_index(["alg", "new_fraction"]).auth_bytes_per_tx
for a in PRIM:
    V[f"be.{a}"], V[f"be.{a}.state"] = f"{I.loc[a].break_even_chain:.0f}", f"{I.loc[a].break_even_chain_and_state:.0f}"
    V[f"reuse.{a}.save"] = f"{(1 - f5[(a, 0.05)] / inl.loc[(a, 1000)].auth_bytes_per_tx) * 100:.0f}"
table("reuse", "lrrrrrrrr", r"Scheme & $|pk|$ & \multicolumn{4}{c}{Key bytes per signature, $n=1,2,10,100$} & \multicolumn{2}{c}{Break-even $n$} & Saving (\%)",
      [f"{NAME[a]} & {I.loc[a].pk:,} & " + " & ".join(f"{A[(a, n)]:,.0f}" for n in (1, 2, 10, 100)) + f" & {V[f'be.{a}']} & {V[f'be.{a}.state']} & {V[f'reuse.{a}.save']}" for a in PRIM])

# ---- environment and validation
e = js("environment/environment.json")
V.update({"env.cpu": tex(e["cpu"]["model"]).replace("(R)", "").replace("(TM)", ""), "env.os": e["os"]["name"].replace("Microsoft ", ""), "env.build": e["os"]["version"], "env.ram": f"{e['memory']['total_bytes'] / 2**30:.0f}",
          "env.rustc": e["rustc"].split()[1], "env.gcc": tex((e["c_compiler"] or "n/a").split()[-1]), "env.power": e["power"]["scheme"], "env.vbs": "enabled" if e["virtualization_based_security"] else "disabled",
          "env.cores": str(e["cpu"]["physical_cores"]), "env.threads": str(e["cpu"]["logical_processors"]), "env.commit": e["git_commit"][:10]})
L = pd.read_json(ROOT / "data/raw/schedule.jsonl", lines=True)
V.update({"sched.n": f"{len(L)}", "sched.load": f"{L.background_load.median() * 100:.0f}", "sched.loadmax": f"{L.background_load.max() * 100:.0f}", "sched.hours": f"{(L.start_unix.max() - L.start_unix.min()) / 3600:.1f}",
          "sched.fail": str(int((L.exit != 0).sum()))})
val = js("results/validation.json")
V.update({"val.n": f"{val['total_compared']:,}", "val.bad": str(val["total_mismatches"]), "val.files": str(val["raw_files"])})
(OUT / "values.tex").write_text("\n".join(f"\\setval{{{k}}}{{{v}}}" for k, v in V.items()) + "\n", encoding="utf8", newline="\n")
print(f"{len(V)} values, {len(list(OUT.glob('tab_*.tex')))} tables")
