"""Runs replicates of a testbed command, one process each, on a constant power source.
   python -m tropic.campaign calibration|development|heldout|factorial|training|evaluation N"""
import json, pathlib, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from run_campaign import background_load, on_mains  # same guards as the baseline campaign

def mains():
    s = on_mains()
    return s is None or bool(s["ac"])


name, n = sys.argv[1], int(sys.argv[2])
exe = next(p for p in (ROOT / d / "release" / f"tropic{x}" for d in ("target-tropic", "target") for x in (".exe", "")) if p.exists())
folder = ROOT / "data/tropic" / name
folder.mkdir(parents=True, exist_ok=True)
log = (ROOT / "data/tropic/schedule.jsonl").open("a", newline="\n")
done, attempt = 0, 0
while done < n:
    out = folder / f"run_{done:02d}.jsonl"
    if out.exists():
        done += 1
        continue
    while not mains():
        print("waiting: on battery", flush=True)
        time.sleep(20)
    # Start only on an idle machine: below 8 % load, for at most ten minutes of waiting.
    for waited in range(120):
        if background_load() < 0.08:
            break
        time.sleep(4)
    load, before, start = background_load(), mains(), time.time()
    seed = 20261220 * 1000 + {"calibration": 1, "development": 2, "heldout": 3, "factorial": 4, "training": 5, "evaluation": 6}[name] * 100 + done
    cmd = {"calibration": ["calibrate"], "factorial": ["factorial"]}.get(name, ["plan", "--plan", str(ROOT / f"data/tropic/plans_{name}/plan_{done:02d}.jsonl")] if name in ("training", "evaluation") else ["run", "--design", str(ROOT / f"data/tropic/design_{name}.jsonl")])
    tmp = folder / f"partial_{done:02d}.jsonl"
    p = subprocess.run([str(exe), *cmd, "--seed", str(seed), "--out", str(tmp)], capture_output=True, text=True)
    ok = p.returncode == 0 and before and mains()
    if ok:
        tmp.rename(out)
        done += 1
    else:  # kept, never overwritten
        (folder / "rejected").mkdir(exist_ok=True)
        if tmp.exists():
            tmp.rename(folder / "rejected" / f"run_{done:02d}_attempt{attempt}_{int(start)}.jsonl")
        attempt += 1
        print("failed:", p.stderr[-800:], flush=True)
    log.write(json.dumps({"campaign": name, "run": done - ok, "seed": seed, "start": start, "seconds": round(time.time() - start, 1),
                          "background_load": round(load, 4), "accepted": ok, "returncode": p.returncode}) + "\n")
    log.flush()
    print(f"{name} {done}/{n} load={load:.0%} {time.time() - start:.0f}s", flush=True)
    if attempt > 5:
        sys.exit("failed too often")
print("finished")
