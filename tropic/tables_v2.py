"""Numbers and tables of part II; called by tropic.tables."""
import json
import pandas as pd
from tropic.design import ROOT
from tropic.figures import METHOD

RES = ROOT / "results/tropic"


def fill(V, D, R, table, num, ci):
    T = pd.read_csv(RES / "v2_evaluation_summary.csv").set_index(["method", "k"])
    P = pd.read_csv(RES / "v2_evaluation_policies_summary.csv").set_index("policy")
    X = json.loads((RES / "v2_exploratory.json").read_text())
    m = R["mdape"]
    n = len(D["probes"])
    c4, cf = T.loc[("proposed", 4), "cost_s"], T.loc[("full", n), "cost_s"]
    h7 = R["H7"]["against"]
    nice = {"stage_blind": "stage-blind optimal design", "relevance": "relevance ranking", "data_driven": "forward selection on data", "random": "random choice", "d_optimal": "D-optimal design", "mrmr": "mRMR"}
    won = [nice[k] for k in R["H7"]["beaten"]]
    s = R["H10"]["sentinel"]
    V.update({"v2.p4": num(m["proposed"]), "v2.full": num(m["full"]), "v2.v1": num(m["v1"]), "v2.warm": num(m["warm_mean"]), "v2.dopt": num(m["d_optimal"]),
              "v2.cost4": f"{c4:.2f}", "v2.costfull": f"{cf:.1f}", "v2.costshare": f"{100 * c4 / cf:.1f}", "v2.rest": n - 4,
              "v2.h5": num(R["H5"]["difference"]), "v2.h5_ci": ci(R["H5"]["ci"]), "v2.h6": num(R["H6"]["difference"]), "v2.h6_ci": ci(R["H6"]["ci"]), "v2.h7": f"{len(won)} of {len(h7)}",
              "v2.h8": num(R["H8"]["difference"]), "v2.h8_ci": ci(R["H8"]["ci"]), **{f"v2.{h}": R[h]["verdict"] for h in ("H5", "H6", "H7", "H8", "H9", "H10")},
              "v2.beaten": ", ".join(won[:-1]) + " and " + won[-1], "v2.acc4": num(100 * R["H9"]["proposed"]), "v2.accfull": num(100 * R["H9"]["full"]), "v2.scored": R["H9"]["scored"],
              "v2.nomeas": num(R["no_measurement"]["difference"]), "v2.nomeas_ci": ci(R["no_measurement"]["ci"]),
              "v2.rand4": num(T.loc[("random", 4), "mdape"]), "v2.rand8": num(T.loc[("random", 8), "mdape"]), "v2.qj": f"{D['J']['quadratic_graph']['4'] / D['J']['proposed']['4']:.1f}",
              "v2.sent": num(s["mdape"]), "v2.sentrate": f"{100 * s['recalibrations']:.0f}", "v2.sentcost": f"{s['cost_s']:.2f}", "v2.sentp90": f"{s['p90']:.0f}", "v2.thirdp90": f"{P.loc['every_third', 'p90']:.0f}",
              "v2.tsel": f"{D['seconds']['proposed.4']:.1f}", "v2.texact": f"{D['seconds']['exact.3']:.0f}", "v2.exactgain": f"{100 * (1 - D['J']['exact']['3'] / D['J']['proposed']['3']):.0f}",
              "x.ecov1": f"{X['throttled']['mdape_v1']:.0f}", "x.ecop4": num(X["throttled"]["mdape_proposed"]), "x.seenv1": num(X["seen_not_rested"]["mdape_v1"]), "x.seenp4": num(X["seen_not_rested"]["mdape_proposed"]),
              "x.seendiff": num(X["seen_not_rested"]["v1_minus_proposed"]), "x.seendiff_ci": ci(X["seen_not_rested"]["ci"]),
              "x.after4": f"{100 * X['after_four']['expected_error_removed']:.0f}", "x.afterall": f"{100 * X['after_four']['all_probes_remove']:.0f}"})
    assert X["seen_not_rested"]["ci"][0] < 0 and X["after_four"]["probes_adding_under_1_percent_of_prior"] == n, "text in results_v2.tex relies on this"
    L = json.loads((RES / "link_overhead.json").read_text())
    a, b = L["part_one_in_sample"], L["part_two_out_of_sample"]["proposed"]
    V.update({"l.us": num(L["lost_us"]), "l.median": f"{100 * L['delivered_rate_median']:.0f}", "l.min": f"{100 * L['delivered_rate_min']:.0f}", "l.p1a": num(a["net"]["frozen"]), "l.p1b": num(a["net"]["corrected"]),
              "l.p2a": num(b["net"]["frozen"]), "l.p2b": num(b["net"]["corrected"]), "l.p2alla": num(b["all"]["frozen"]), "l.p2allb": num(b["all"]["corrected"]), "l.p1allb": num(a["all"]["corrected"])})
    dag = {"d_optimal", "data_driven", "random"}
    rows = [[METHOD["proposed"], num(T.loc[("proposed", 4), "mdape"]), num(T.loc[("proposed", 4), "mean_ape"]), num(T.loc[("proposed", 4), "p90"]), "---"]]
    for k in ["greedy", "mrmr", "d_optimal", "quadratic_graph", "random", "data_driven", "stage_blind", "relevance"]:
        q = h7.get(k) or (R["H8"] if k == "quadratic_graph" else None)
        t = T.loc[(k, 4)]
        name = {"greedy": "Greedy without exchange"}.get(k) or METHOD[k]
        rows.append([name + ("$^\\dagger$" if k in dag else ""), num(t.mdape), num(t.mean_ape), num(t.p90), f"{num(q['difference'])} ({ci(q['ci'])})" if q else "not tested"])
    table("selectors", "lrrrr", "Rule & median & mean & 90th pct. & difference (95\\,\\% interval)", rows)
    table("stateablation", "lrrr", "State model & median & mean & 90th pct.", [[k, num(v["mdape"]), num(v["mean"]), num(v["p90"])] for k, v in X["state_ablation"].items()])
    inf = sorted(X["influence"].items(), key=lambda q: -q[1]["expected_error_share"])
    table("influence", "lrrr", "Quantity & cells & share of expected error (\\%) & median change (\\%)", [[k, str(v["cells"]), num(100 * v["expected_error_share"]), f"{v['median_abs_shift_percent']:.0f}"] for k, v in inf])
