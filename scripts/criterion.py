"""Collect Criterion estimates (target/criterion) into data/raw/criterion.json."""
import json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
out = []
for p in sorted((ROOT / "target/criterion").glob("**/new/estimates.json")):
    e, b = json.loads(p.read_text()), json.loads((p.parent / "benchmark.json").read_text())
    f = lambda k: {"us": e[k]["point_estimate"] / 1e3, "lo": e[k]["confidence_interval"]["lower_bound"] / 1e3, "hi": e[k]["confidence_interval"]["upper_bound"] / 1e3}
    out.append({"id": b["full_id"], "mean": f("mean"), "median": f("median"), "slope": f("slope") if e.get("slope") else None})
(ROOT / "data/raw/criterion.json").write_text(json.dumps(out, indent=1) + "\n", newline="\n")
print(len(out), "Criterion benchmarks")
