"""Final consistency checks. Writes reports/VERIFICATION.json and reports/TEST_RESULTS.md.
Exit status 1 if any check fails. A check that cannot run is reported as incomplete, never as passed."""
import collections, datetime, hashlib, json, pathlib, re, subprocess, sys
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
R = lambda p: ROOT / p
checks = []


def check(name, status, detail=""):
    """status: True, False or None (incomplete)."""
    checks.append({"check": name, "status": {True: "pass", False: "fail", None: "incomplete"}[status], "detail": detail})


def text(p):
    b = R(p).read_bytes() if R(p).exists() else b""
    return b.decode("utf-16" if b[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf8", "replace")


sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

# ---- tool logs
tests = {}
for name, label in (("test_debug", "Debug build, Windows"), ("test_release", "Release build, Windows"), ("wsl_build", "Release build, Linux (WSL2)")):
    log = text(f"logs/{name}.log")
    res = re.findall(r"test result: (\w+)\. (\d+) passed; (\d+) failed; (\d+) ignored", log)
    if not res:
        check(f"tests: {label}", None, f"logs/{name}.log missing or empty")
        continue
    p, f, i = (sum(int(x[k]) for x in res) for k in (1, 2, 3))
    cases = dict(re.findall(r"^test (\S+) \.\.\. (ok|FAILED)", log, re.M))
    tests[label] = {"passed": p, "failed": f, "ignored": i, "cases": cases}
    check(f"tests: {label}", f == 0 and p > 0 and "error:" not in log, f"{p} passed, {f} failed, {i} ignored")
for name, cmd in (("fmt", "cargo fmt --check"), ("clippy", "cargo clippy --all-targets --all-features -- -D warnings"), ("cargo_bench", "cargo bench")):
    p = R(f"logs/{name}.log")
    check(cmd, None if not p.exists() else not re.search(r"^(error|warning: unused|Diff in)", text(f"logs/{name}.log"), re.M), f"logs/{name}.log")

# ---- raw data against the schedule
L = [json.loads(x) for x in text("data/raw/schedule.jsonl").splitlines()]
missing = [f"{x['campaign']}/{x['name']}" for x in L if x["accepted"] and not R(f"data/raw/{x['campaign']}/{x['name']}.jsonl").exists()]
known = {(x["campaign"], x["name"]) for x in L if x["accepted"]}
extra = [str(p.relative_to(ROOT)) for d in sorted({x["campaign"] for x in L}) for p in R(f"data/raw/{d}").glob("*.jsonl") if (d, p.stem) not in known]
failed = [x["name"] for x in L if x["exit"]]
check("raw files match the run schedule", not missing and not extra, f"{len(known)} accepted runs; missing {missing[:3]}; unscheduled {extra[:3]}")
check("no benchmark process failed", not failed, f"{len(L)} processes, {len(failed)} failed, {sum(not x['accepted'] for x in L)} set aside because the power source changed")
wrong = [x["name"] for x in L if x["accepted"] and x["power"] and x["power"]["ac"] != x["power_after"]["ac"]]
check("constant power source within every accepted run", not wrong, str(wrong[:3]))
design = json.loads(text("config/experiment.json"))["campaigns"]
got = collections.Counter(re.sub(r"_?run_\d+$", "", x["name"]) + "@" + x["campaign"] for x in L if x["accepted"])
short = {k: v for k, v in got.items() if v < design[k.split("@")[1]]["runs"]}
check("every campaign reached its planned number of runs", not short and {k.split("@")[1] for k in got} >= {"main", "sweep", "pool", "cores", "placement", "builds", "power", "concurrent"}, str(short))

# ---- independent recomputation
v = json.loads(text("results/validation.json"))
check("independent Python recomputation agrees", v["total_mismatches"] == 0, f"{v['total_compared']} comparisons, {v['total_mismatches']} mismatches")

# ---- measurement sanity
S = pd.read_csv(R("results/summary.csv"))
check("estimates lie inside their intervals and are positive", bool(((S.mean_lo <= S.mean_us) & (S.mean_us <= S.mean_hi) & (S.min_us > 0) & (S.min_us <= S.median_us) & (S.median_us <= S.max_us)).all()), f"{len(S)} cells")
p = S.dropna(subset=["p95_us", "p99_us"])
check("percentiles are ordered and supported by enough samples", bool(((p.p50_us <= p.p95_us) & (p.p95_us <= p.p99_us)).all() and p.samples.min() >= 1000), f"{len(p)} cells with P99")
main = S[(S.campaign == "main") & (S.msg_len == 32)]
cores = set()
for f in R("data/raw/main").glob("*.jsonl"):
    with open(f, encoding="utf8") as h:
        for line in h:
            r = json.loads(line)
            if r["type"] == "header":
                pin = r["pinned_cpu"]
            elif r["type"] == "cell":
                cores.add(r["cpu"] == pin)
check("all main cells ran on the pinned core", cores == {True}, "")
if R("data/raw/criterion.json").exists():
    prim, worst, n = json.loads(text("config/experiment.json"))["primary"], (0, ""), 0
    for c in json.loads(text("data/raw/criterion.json")):
        alg, imp, op = c["id"].split("/")
        if prim.get(alg) == imp and op == "verify":
            m = main[(main.alg == alg) & (main.imp == imp) & (main.op == op)].mean_us.iloc[0]
            worst, n = max(worst, (abs(c["mean"]["us"] / m - 1), alg)), n + 1
    check("Criterion agrees with the harness on verification within 15%", worst[0] <= 0.15, f"{n} schemes, largest difference {worst[0]:.1%} ({worst[1]})")
else:
    check("Criterion agrees with the harness on verification within 15%", None, "data/raw/criterion.json missing")

# ---- figures and report
M = json.loads(text("figures/MANIFEST.json"))
bad = [f"{k}:{d}" for k, m in M.items() for d, h in m["datasets"].items() if sha(R(d)) != h] + [f"{k}.{e}" for k in M for e in ("pdf", "svg", "png") if not R(f"figures/{k}.{e}").exists()]
check("every figure matches a current dataset and exists as PDF, SVG and PNG", not bad and len(M) >= 16, f"{len(M)} figures; problems {bad[:3]}")
src = "\n".join(p.read_text(encoding="utf8") for p in [R("reports/PQC_Blockchain_Research_Report.tex"), *sorted(R("reports/sections").glob("*.tex"))])
used, have = set(re.findall(r"\\val\{([^}]+)\}", src)), set(re.findall(r"\\setval\{([^}]+)\}", text("reports/generated/values.tex")))
check("every generated number used in the report exists", used <= have, f"{len(used)} distinct values used; unknown {sorted(used - have)[:3]}")
figs = set(re.findall(r"\\fig(?:\[[^]]*\])?\{([^}]+)\.pdf\}", src))
check("every generated figure appears in the report", figs == set(M), f"unused {sorted(set(M) - figs)}; unknown {sorted(figs - set(M))}")
log = text("reports/PQC_Blockchain_Research_Report.log")
warn = re.findall(r"(LaTeX Warning: (?:Reference|Citation|There were undefined)[^\n]*|Overfull \\hbox \((?:[5-9]|\d\d+)\.\d+pt[^\n]*)", log)
check("report compiled without undefined references or overfull lines", bool(log) and not warn, "; ".join(warn[:3]))
cited = set(x.strip() for c in re.findall(r"\\cite[tp]?\{([^}]+)\}", src) for x in c.split(","))
bib = set(re.findall(r"^@\w+\{([^,]+),", text("reports/references.bib"), re.M))
check("every citation has a bibliography entry", cited <= bib, f"{len(cited)} cited; unknown {sorted(cited - bib)}")

git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
diff = git("diff", "--stat", "campaign-v1", "--", "src/harness.rs", "src/schemes.rs", "src/platform.rs", "src/bin/bench.rs", "src/bin/concurrent.rs", "Cargo.toml", "Cargo.lock", ".cargo") if git("tag", "-l", "campaign-v1") else None
check("measured code unchanged since the campaign", None if diff is None else diff == "", diff or ("no tag (archive without Git history)" if diff is None else ""))

# ---- each corrected bug names a test (Rust) or a data check (this script) that guards it
bugs = re.findall(r"^\| (B\d+) \|.*\| `([^`]+)` \|$", text("reports/BUG_REPORT.md"), re.M)
ran = tests.get("Release build, Windows", {}).get("cases", {})
guard = lambda t: ran.get(t) or next((c["status"] for c in checks if c["check"] == t), "not found")
check("every corrected framework bug has a passing regression guard", bool(bugs) and all(guard(t) in ("ok", "pass") for _, t in bugs), "; ".join(f"{b}: {guard(t)}" for b, t in bugs))

claims = json.loads(text("results/claims.json"))["headline"]
out = {"generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "git_commit": git("rev-parse", "HEAD") or None,
       "overall": "fail" if any(c["status"] == "fail" for c in checks) else "incomplete" if any(c["status"] == "incomplete" for c in checks) else "pass",
       "checks": checks, "tests": {k: {x: t[x] for x in ("passed", "failed", "ignored")} for k, t in tests.items()}, "validation": v["checks"],
       "claims": [{"id": c["claim"], "claimed": c["claimed"], "measured": c["measured"]["estimate"], "interval": [c["measured"]["lo"], c["measured"]["hi"]], "classification": c["class"], "source": "results/claims.json"} for c in claims],
       "data_sha256": {str(p.relative_to(ROOT)).replace("\\", "/"): sha(p) for p in sorted(R("results").glob("*")) if p.is_file()},
       "projections_not_measurements": ["results/model_projections.csv", "results/model_blocks.csv", "results/model_amortised.csv"]}
R("reports/VERIFICATION.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf8", newline="\n")

rows = ["# Test results", "", "Generated by `scripts/verify.py` from the logs in `logs/`. Do not edit.", "", "| Run | Passed | Failed | Ignored |", "|---|---|---|---|"]
rows += [f"| {k} | {t['passed']} | {t['failed']} | {t['ignored']} |" for k, t in tests.items()]
rows += ["", "## Checks", "", "| Check | Status | Detail |", "|---|---|---|"] + [f"| {c['check']} | {c['status']} | {c['detail'].replace('|', '/')} |" for c in checks]
rows += ["", "## Earlier failures", "", "Failures met during development, with causes and fixes, are in `BUG_REPORT.md` and `CORRECTIONS.md`.", "", "## Cases (release build, Windows)", "", "| Test | Result |", "|---|---|"]
rows += [f"| `{k}` | {v} |" for k, v in sorted(ran.items())]
R("reports/TEST_RESULTS.md").write_text("\n".join(rows) + "\n", encoding="utf8", newline="\n")
for c in checks:
    print(f"{c['status']:10} {c['check']}  {c['detail'][:140]}")
print("overall:", out["overall"])
sys.exit(1 if out["overall"] == "fail" else 0)
