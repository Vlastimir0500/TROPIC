"""Runs replicates of a testbed command, one process each, on a constant power source.
   python -m tropic.campaign calibration|development|heldout|factorial N"""
import json, pathlib, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from run_campaign import background_load, on_mains  # same guards as the baseline campaign

name, n = sys.argv[1], int(sys.argv[2])
exe = next(p for p in (ROOT / "target/release/tropic.exe", ROOT / "target/release/tropic") if p.exists())
folder = ROOT / "data/tropic" / name
folder.mkdir(parents=True, exist_ok=True)
log = (ROOT / "data/tropic/schedule.jsonl").open("a", newline="\n")
done, attempt = 0, 0
while done < n:
    out = folder / f"run_{done:02d}.jsonl"
    if out.exists():
        done += 1
        continue
    while not on_mains():
        print("waiting: on battery", flush=True)
        time.sleep(20)
    load, start = background_load(), time.time()
    seed = 20261220 * 1000 + {"calibration": 1, "development": 2, "heldout": 3, "factorial": 4}[name] * 100 + done
    cmd = {"calibration": ["calibrate"], "factorial": ["factorial"]}.get(name, ["run", "--design", str(ROOT / f"data/tropic/design_{name}.jsonl")])
    tmp = folder / f"partial_{done:02d}.jsonl"
    p = subprocess.run([str(exe), *cmd, "--seed", str(seed), "--out", str(tmp)], capture_output=True, text=True)
    ok = p.returncode == 0 and on_mains()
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
