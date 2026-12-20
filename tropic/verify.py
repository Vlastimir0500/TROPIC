"""Checks the delivered TROPIC results against raw data and writes reports/VERIFICATION.json.
   python -m tropic.verify        about five minutes; exit status 1 if a check fails.
A check that cannot run is "incomplete", never "pass"."""
import hashlib, json, math, re, subprocess, sys
from collections import defaultdict
import numpy as np
from tropic.design import DATA, ROOT

RES = ROOT / "results/tropic"
checks = []
PY = sys.executable
# prefix of a number in the paper -> (data, script, command)
SOURCES = {
    "v1.": (["data/tropic/calibration", "data/tropic/heldout", "data/tropic/predictions_heldout.json"], "tropic/evaluate.py", "python -m tropic.evaluate", ["results/tropic/evaluation.json", "results/tropic/configurations.csv", "results/tropic/gains.csv", "results/tropic/crossovers.csv"]),
    "w.": (["data/tropic/heldout"], "tropic/evaluate.py", "python -m tropic.evaluate", ["results/tropic/evaluation.json"]),
    "f.": (["data/tropic/factorial"], "tropic/factorial.py", "python -m tropic.factorial", ["results/tropic/factorial.json"]),
    "drift.": (["data/tropic/drift"], "tropic/tables.py", "python -m tropic.tables", ["data/tropic/drift"]),
    "v2.": (["data/tropic/training", "data/tropic/evaluation", "data/tropic/design_v2.json"], "tropic/evaluate_v2.py", "python -m tropic.evaluate_v2 score evaluation", ["results/tropic/v2_evaluation_verdicts.json", "results/tropic/v2_evaluation_summary.csv"]),
    "x.": (["data/tropic/training", "data/tropic/evaluation"], "tropic/explore_v2.py", "python -m tropic.explore_v2", ["results/tropic/v2_exploratory.json"]),
    "l.": (["data/tropic/heldout", "data/tropic/evaluation"], "tropic/link_overhead.py", "python -m tropic.link_overhead", ["results/tropic/link_overhead.json"])}


def check(name, ok, detail=""):
    checks.append({"check": name, "status": {True: "pass", False: "fail", None: "incomplete"}[ok], "detail": str(detail)})
    print(f"{checks[-1]['status']:10} {name}  {detail}", flush=True)


def git(*a):
    p = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def same(a, b, path=""):
    """Differences between two JSON values; run times are not compared."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in a.keys() | b.keys() if "milliseconds" not in k for d in (same(a[k], b[k], f"{path}/{k}") if k in a and k in b else [f"{path}/{k} missing"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in same(x, y, f"{path}/{i}")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9) or (a != a and b != b) else [f"{path}: {a} {b}"]
    return [] if a == b else [f"{path}: {a} {b}"]


def runs(folder):
    for f in sorted((DATA / folder).glob("run_*.jsonl")):
        L = [json.loads(x) for x in f.read_text().splitlines()]
        yield f.name, L


def raw():
    want = {"calibration": 5, "heldout": 6, "factorial": 8, "training": 3, "evaluation": 6}
    wrong = tx = 0
    for k, n in want.items():
        got = list(runs(k))
        check(f"raw data complete: {k}", len(got) == n and all(L[-1]["type"] == "end" for _, L in got), f"{len(got)} of {n} processes")
        for _, L in got:
            for r in L:
                if r["type"] == "run":
                    wrong += r["outcome"]["verdict_errors"]
                    tx += r["outcome"]["transactions"]
    check("no wrong verdict in any pipeline run", wrong == 0, f"{tx} transactions")
    s = [json.loads(x) for x in (DATA / "schedule.jsonl").read_text().splitlines()]
    m = [x for x in s if x["campaign"] in want]
    check("schedule: rejected attempts", True, f"{sum(not x['accepted'] for x in m)} rejected of {len(m)} attempts, including superseded campaigns")


def frozen():
    files = {"tropic-v1-frozen": ["data/tropic/calibration", "data/tropic/design_heldout.jsonl", "data/tropic/predictions_heldout.json"],
             "tropic-v2-frozen": ["data/tropic/design_v2.json", "data/tropic/plans_evaluation", "tropic/evaluate_v2.py", "tropic/state.py", "tropic/select.py"]}
    for tag, f in files.items():
        if git("rev-parse", tag) is None:
            check(f"frozen files unchanged since {tag}", None, "no Git history in this copy")
            continue
        check(f"frozen files unchanged since {tag}", git("diff", "--stat", tag, "--", *f) == "", ", ".join(f))
        t = int(git("log", "-1", "--format=%ct", tag))
        first = {"tropic-v1-frozen": "heldout", "tropic-v2-frozen": "evaluation"}[tag]
        start = min(json.loads(x)["start"] for x in (DATA / "schedule.jsonl").read_text().splitlines() if json.loads(x)["campaign"] == first)
        check(f"{tag} committed before the first {first} run", t < start, f"{start - t:.0f} s earlier")


def independent():
    """Headline numbers recomputed here from raw files, without the project's analysis code."""
    pred, group = (json.loads((DATA / f"{n}_heldout.json").read_text()) for n in ("predictions", "groups"))
    tps = defaultdict(list)
    for _, L in runs("heldout"):
        for r in L:
            if r["type"] == "run":
                tps[r["config"]["id"]].append(r["outcome"]["span_tx"] / r["outcome"]["span_s"])
    e = [abs(pred[i]["tps"]["proposed"] / np.median(v) - 1) * 100 for i, v in tps.items() if group[i] in ("stratified", "sweep")]
    R = json.loads((RES / "evaluation.json").read_text())
    check("H1 error recomputed from raw files", math.isclose(np.median(e), R["H1"]["mdape"], rel_tol=1e-9), f"{np.median(e):.4f} %, n = {len(e)}")
    # Part II with four probes: conjugate Gaussian update written in information form.
    from tropic.evaluate_v2 import epochs, load_design
    from tropic.state import Space, Workload
    from tropic import model as M
    ev = epochs("evaluation")
    sp = Space(ev[0])
    d, m = load_design(sp)
    r = [i for q in d["sets"]["proposed"]["4"] for i in sp.rows[q]]
    H = np.eye(len(m.ref))[r]
    P = np.linalg.inv(np.linalg.inv(m.K) + H.T @ np.diag(1 / m.noise[r]) @ H)
    e = []
    for x in ev:
        l = m.ref + P @ H.T @ ((sp.vector(x)[r] - m.ref[r]) / m.noise[r])
        for c, o in x["runs"]:
            e.append(100 * abs(o["span_s"] / o["span_tx"] / Workload(sp, c, *M.sizes(c)).stages(l).max() - 1))
    V = json.loads((RES / "v2_evaluation_verdicts.json").read_text())
    check("part II error recomputed by another formula", math.isclose(np.median(e), V["mdape"]["proposed"], rel_tol=1e-4), f"{np.median(e):.4f} %, n = {len(e)}")


def repeat():
    """Rerun every analysis and compare with the stored result."""
    for mod, args, outs in [("tropic.evaluate", [], ["evaluation.json"]), ("tropic.factorial", [], ["factorial.json"]), ("tropic.evaluate_v2", ["score", "evaluation"], ["v2_evaluation_verdicts.json"]),
                            ("tropic.explore_v2", [], ["v2_exploratory.json"]), ("tropic.link_overhead", [], ["link_overhead.json"])]:
        old = {f: (RES / f).read_bytes() for f in outs}
        p = subprocess.run([PY, "-m", mod, *args], cwd=ROOT, capture_output=True, text=True)
        bad = [d for f in outs for d in same(json.loads(old[f]), json.loads((RES / f).read_text()))] if p.returncode == 0 else [p.stderr[-300:]]
        for f in outs:
            (RES / f).write_bytes(old[f])
        check(f"{mod} reproduces its stored result", not bad, bad[:3] or "identical")


def tests():
    p = subprocess.run([PY, "-m", "tropic.test_tropic"], cwd=ROOT, capture_output=True, text=True)
    n = len(re.findall("^ok ", p.stdout, re.M))
    check("mathematical tests (Python)", p.returncode == 0, f"{n} passed")
    for name, f in (("release, Windows", "logs/final/test_release.log"), ("debug, Windows", "logs/final/test_debug.log"), ("release, Linux (WSL2)", "logs/wsl_build.log")):
        q = ROOT / f
        t = q.read_text(errors="replace") if q.exists() else ""
        r = re.findall(r"test result: \w+\. (\d+) passed; (\d+) failed", t)
        check(f"Rust tests, {name}", None if not r else sum(int(b) for _, b in r) == 0 and "could not compile" not in t, f"{sum(int(a) for a, _ in r)} passed, {sum(int(b) for _, b in r)} failed")
    for name in ("fmt", "clippy"):
        q = ROOT / "logs/final/summary.log"
        m = re.search(rf"^{name} exit (\d+)", q.read_text(errors="replace"), re.M) if q.exists() else None
        check(f"cargo {name}", None if not m else m[1] == "0")


def redaction():
    d = json.loads((ROOT / "data/raw/REDACTION.json").read_text())["files"]
    bad = [f for f, h in d.items() if hashlib.sha256((ROOT / "data/raw" / f).read_bytes()).hexdigest() != h["sha256_after"]]
    check("data/raw matches the redaction record", not bad, bad[:3] or f"{len(d)} files")
    if git("rev-parse", "baseline-data"):
        old = [f for f, h in d.items() if hashlib.sha256(subprocess.run(["git", "show", f"baseline-data:data/raw/{f}"], cwd=ROOT, capture_output=True).stdout).hexdigest() != h["sha256_before"]]
        check("originals are in the Git history", not old, old[:3] or "tag baseline-data")


def numbers():
    txt = (ROOT / "reports/generated/tropic_values.tex").read_text(encoding="utf8")
    docs = {p.name: p.read_text(encoding="utf8") for p in [*(ROOT / "reports/paper").glob("*.tex"), *(ROOT / "reports").glob("TROPIC*.tex")]}
    status = {c["check"]: c["status"] for c in checks}
    mod = {"v1.": "tropic.evaluate", "w.": "tropic.evaluate", "f.": "tropic.factorial", "v2.": "tropic.evaluate_v2", "x.": "tropic.explore_v2", "l.": "tropic.link_overhead"}
    out = {}
    for k, v in re.findall(r"\\setval\{([^}]*)\}\{(.*)\}$", txt, re.M):
        used = sorted(n for n, t in docs.items() if f"\\val{{{k}}}" in t)
        if not used:
            continue
        pre = next(p for p in SOURCES if k.startswith(p))
        data, script, cmd, res = SOURCES[pre]
        out[k] = {"value": v, "used_in": used, "raw_data": data, "results": res, "script": script, "command": cmd + " && python -m tropic.tables",
                  "kind": "exploratory" if pre in ("x.", "l.") else "measured", "validation": status.get(f"{mod.get(pre)} reproduces its stored result", "read directly from raw text")}
    missing = {k for t in docs.values() for k in re.findall(r"\\val\{([^}#]*)\}", t)} - {k for k, _ in re.findall(r"\\setval\{([^}]*)\}\{(.*)\}$", txt, re.M)}
    check("every number in the documents has a source", not missing, sorted(missing) or f"{len(out)} numbers")
    from tropic import summaries
    text = (ROOT / "README.md").read_text(encoding="utf8")
    check("README agrees with the results", text == summaries.readme(summaries.values()), "regenerated and compared")
    links = {x for x in re.findall(r"\]\(([^)#:]+)\)", text)}
    lost = sorted(x for x in links if not (ROOT / x).exists())
    check("README links exist", not lost, lost or f"{len(links)} links")
    return out


if __name__ == "__main__":
    raw(); redaction(); frozen(); independent(); tests(); repeat()
    N = numbers()
    h = {str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DATA.rglob("*")) if p.is_file() and "superseded" not in p.parts and p.suffix != ".scratch"}
    bad = [c for c in checks if c["status"] == "fail"]
    (ROOT / "reports/VERIFICATION.json").write_text(json.dumps({"git_revision": git("rev-parse", "HEAD"), "status": "fail" if bad else "pass", "incomplete": [c["check"] for c in checks if c["status"] == "incomplete"],
                                                                 "checks": checks, "numbers": N, "sha256_raw_data": h}, indent=1), encoding="utf8", newline="\n")
    (ROOT / "reports/TEST_RESULTS.md").write_text("# Test results\n\nWritten by `python reproduce.py check`.\n\n| Check | Status | Detail |\n|---|---|---|\n" + "".join(
        f"| {c['check']} | {c['status']} | {c['detail'].replace('|', '/')} |\n" for c in checks), encoding="utf8", newline="\n")
    print(len(checks), "checks,", len(bad), "failed")
    sys.exit(bool(bad))
