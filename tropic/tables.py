"""Generates every number and table used in the TROPIC documents from results/tropic.
   python -m tropic.tables      writes reports/generated/tropic_*.tex"""
import json, re
import numpy as np, pandas as pd
from tropic import model as M
from tropic.design import DATA, ROOT, calibration
from tropic.figures import CONDITION, METHOD, MODEL, NAME, drift

RES, OUT = ROOT / "results/tropic", ROOT / "reports/generated"
V = {}


def ci(a, d=1, unit=""):
    a = [0.0 if round(x, d) == 0 else x for x in a]  # no "-0.0"
    return f"{a[0]:.{d}f}--{a[1]:.{d}f}{unit}" if a[0] >= 0 else f"$-${abs(a[0]):.{d}f} to {'$-$' if a[1] < 0 else ''}{abs(a[1]):.{d}f}{unit}"


def num(x, d=1):
    return f"{'$-$' if round(x, d) < 0 else ''}{abs(x):.{d}f}"


def table(name, spec, head, rows):
    body = " \\\\\n".join(" & ".join(r) for r in rows)
    (OUT / f"tropic_{name}.tex").write_text(f"\\begin{{tabular}}{{@{{}}{spec}@{{}}}}\n\\toprule\n{head} \\\\\n\\midrule\n{body} \\\\\n\\bottomrule\n\\end{{tabular}}\n", encoding="utf8", newline="\n")


def part_one():
    R = json.loads((RES / "evaluation.json").read_text())
    c, g, x = (pd.read_csv(RES / f"{n}.csv") for n in ("configurations", "gains", "crossovers"))
    m, s = R["models"], g[g.ratio <= 0.9]
    cv = pd.read_csv(RES / "all_configurations.csv")
    V.update({"v1.processes": R["processes"], "v1.configs": R["configurations"], "v1.runs": f"{R['runs']}", "v1.validation": R["validation_configurations"],
              "v1.tx": f"{R['transactions_verified'] / 1e6:.1f}", "v1.wrong": R["wrong_verdicts"], "v1.cv": f"{100 * R['median_cv']:.1f}",
              "v1.mdape": num(R["H1"]["mdape"]), "v1.mdape_ci": ci(R["H1"]["ci"]), "v1.max": f"{m['proposed']['max_ape']:.0f}", "v1.bias": num(m["proposed"]["bias_percent"]),
              "v1.p90": num(m["proposed"]["p90_ape"]), "v1.h2": f"{R['H2']['correct']} of {R['H2']['clear']}", "v1.cases": R["H2"]["clear"], "v1.h2_ci": ci([100 * q for q in R["H2"]["ci"]], 0, "\\,\\%"),
              "v1.h3": f"{R['H3']['within_5_percent']} of {R['H3']['saturated']}", "v1.h3_ci": ci([100 * q for q in R["H3"]["ci"]], 0, "\\,\\%"), "v1.h4": num(R["H4"]["mean_difference"]), "v1.h4_ci": ci(R["H4"]["ci"]),
              **{f"v1.{h}": R[h]["verdict"] for h in ("H1", "H2", "H3", "H4")}, "v1.pairs": R["H3"]["pairs"], "v1.saturated": R["H3"]["saturated"],
              "v1.satmin": f"{s.gain.min():.2f}", "v1.satmax": f"{s.gain.max():.2f}", "v1.kappa": f"{R['H3']['median_library_speedup_cpu_bound']:.2f}", "v1.cpugain": f"{R['H3']['median_gain_cpu_bound']:.2f}",
              "v1.boundmax": f"{100 * (R['bound_exceeded']['max_ratio'] - 1):.0f}", "v1.crossmin": f"{x.error_percent.min():.0f}", "v1.crossmax": f"{x.error_percent.max():.0f}",
              "v1.crossmed": f"{x.error_percent.abs().median():.0f}",
              "v1.ideal": num(m["ideal_bottleneck"]["mdape"]), "v1.idealmax": f"{m['ideal_bottleneck']['max_ape']:.0f}", "v1.idealstage": R["H2"]["other_models"]["ideal"],
              "v1.idealgain": num(R["gain_error"]["ideal_bottleneck"]["mdape"]), "v1.gainerr": num(R["gain_error"]["proposed"]["mdape"]),
              "v1.homcpu": num(R["H4"]["cpu_bound"][0]), "v1.procpu": num(R["H4"]["cpu_bound"][1]), "v1.nocontention": num(m["no_contention"]["mdape"]),
              "v1.nofixedmax": f"{m['no_fixed_storage_cost']['max_ape']:.0f}", "v1.closed": num(m["closed_form"]["mdape"]), "v1.sequential": num(R["sequential_mdape"]),
              "v1.msfull": f"{m['proposed']['milliseconds_per_prediction']:.0f}", "v1.msclosed": f"{m['closed_form']['milliseconds_per_prediction']:.1f}"})
    c["err"] = 100 * (c.proposed / c.tps - 1)
    cpu = c[c.stage == "cpu"]
    V.update({"v1.cpubias": num(cpu.err.median()), "v1.cpuover": f"{(cpu.err > 0).sum()} of {len(cpu)}", "v1.mixbias": num(cpu[(cpu.p == 2) & (cpu.e == 4)].err.median()),
              "v1.durmax": f"{c[c.storage == 'durable'].err.abs().max():.0f}", "v1.memmax": f"{c[c.storage == 'memory'].err.abs().max():.0f}"})
    table("models", "lrrrrrr", "Model & median & 90th pct. & maximum & MAE & RMSE & Stage",
          [[MODEL[k], num(m[k]["mdape"]), num(m[k]["p90_ape"]), f"{m[k]['max_ape']:.0f}", f"{m[k]['mae_tps'] / 1e3:.1f}", f"{m[k]['rmse_tps'] / 1e3:.1f}",
            {"ideal_bottleneck": str(R["H2"]["other_models"]["ideal"]), "homogeneous": str(R["H2"]["other_models"]["homogeneous"]), "verification_only": str(R["H2"]["other_models"]["verification_only"]), "proposed": str(R["H2"]["correct"])}.get(k, "---")] for k in M.MODELS])
    table("ablation", "lrrrr", "Model & median & 90th pct. & maximum & extra error (points)",
          [[MODEL[k], num(m[k]["mdape"]), num(m[k]["p90_ape"]), f"{m[k]['max_ape']:.0f}", "---" if k == "proposed" else f"{num(m[k]['extra_error'])} ({ci(m[k]['extra_error_ci'])})"] for k in ["proposed"] + M.ABLATIONS])
    cal = calibration()
    lib = {"ed25519": ("AWS-LC", "ed25519-dalek"), "falcon-512": ("PQClean (AVX2)", "fn-dsa"), "ml-dsa-44": ("PQClean (portable)", "libcrux (AVX2)")}
    src = (ROOT / "src/pipeline.rs").read_text(encoding="utf8")
    src = src[src.index("static SCHEMES"):]
    order = [src.index(f'("{k}"') for k in ("aws-lc", "dalek", "pqclean-avx2", "fn-dsa", "pqclean-portable", "libcrux-avx2")]
    assert order == sorted(order), "library order in src/pipeline.rs changed"
    rows = []
    for s in lib:
        for v in (0, 1):
            t = [1e6 * cal.worker(s, v, k, 1, 1024) for k in "PE"]
            rows.append([NAME[s], lib[s][v], num(t[0]), num(t[1]), num(t[1] / t[0], 2)])
    table("libraries", "llrrr", "Scheme & Library & P-core (µs) & E-core (µs) & E/P", rows)
    w = R["worker"]
    for k, n in (("0", "0"), ("1e+08", "1e8"), ("1e+09", "1e9")):
        q = w[f"shared.reserved.{k}"]
        V.update({f"w.{n}": f"{q['gain']:.2f}", f"w.{n}_ci": ci(q["ci"], 2)})


def factorial():
    F = json.loads((RES / "factorial.json").read_text())
    t = F["threads_22"]
    V.update({"f.processes": F["processes"], "f.total22": f"{t['corrected_vs_original_code']['ratio']:.2f}", "f.total22_ci": ci(t["corrected_vs_original_code"]["ci"], 2),
              "f.total6": f"{F['threads_6']['corrected_vs_original_code']['ratio']:.2f}", "f.total6_ci": ci(F["threads_6"]["corrected_vs_original_code"]["ci"], 2),
              "f.oldops": f"{t['original_code_ops'] / 1e3:.0f}", "f.newops": f"{t['corrected_ops'] / 1e3:.0f}", "f.da": f"{t['D_over_A']['ratio']:.2f}", "f.da_ci": ci(t["D_over_A"]["ci"], 2),
              "f.library32": f"{F['library']['32']['ratio']:.2f}", "f.library32_ci": ci(F["library"]["32"]["ci"], 2), "f.library4096": f"{F['library']['4096']['ratio']:.2f}",
              **{f"f.{k}": f"{t['effects'][k]['factor']:.2f}" for k in ("structure", "placement", "inputs", "throttling")}, **{f"f.{k}_ci": ci(t["effects"][k]["ci"], 2) for k in ("structure", "placement", "inputs", "throttling")}})


def drifting():
    d = drift()
    txt = (DATA / "drift/discovery_sustained_load.txt").read_text()
    b = [float(q) for q in re.search(r"load cpu12 .*\[(.*)\]", txt)[1].split(",")]
    one = d[d.duty == 1].groupby("repeat")
    P, E = one.P.max() / one.P.first(), one.E.max() / one.E.first()
    q = d[d.duty == 0.15].groupby("repeat")
    V.update({"drift.first": f"{b[0]:.0f}", "drift.last": f"{b[-1]:.0f}", "drift.pmin": num(P.min()), "drift.pmax": num(P.max()), "drift.emax": num(E.max()), "drift.emin": num(E.min()),
              "drift.lowrange": f"{100 * (q.P.max() / q.P.min() - 1).max():.0f}"})


def part_two():
    D = json.loads((DATA / "design_v2.json").read_text())
    V.update({"v2.probes": len(D["probes"]), "v2.cells": len(D["cells"])})
    n = [json.loads(p.read_text()) for p in sorted((DATA / "plans_evaluation").glob("epochs_*.json"))]
    V.update({"v2.epochs": sum(map(len, n)), "v2.runs": 8 * sum(map(len, n))})
    f = RES / "v2_evaluation_verdicts.json"
    if not f.exists():
        return
    from tropic.tables_v2 import fill
    fill(V, D, json.loads(f.read_text()), table, num, ci)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    part_one(); factorial(); drifting(); part_two()
    (OUT / "tropic_values.tex").write_text("".join(f"\\setval{{{k}}}{{{v}}}\n" for k, v in V.items()), encoding="utf8", newline="\n")
    used = {k for p in [*(ROOT / "reports/paper").glob("*.tex"), *(ROOT / "reports").glob("TROPIC*.tex")] for k in re.findall(r"\\val\{([^}]*)\}", p.read_text(encoding="utf8"))}
    print(len(V), "values; missing:", sorted(used - set(V)), "unused:", sorted(set(V) - used))


if __name__ == "__main__":
    main()
