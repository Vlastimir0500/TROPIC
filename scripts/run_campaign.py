"""Run the benchmark campaigns as independent processes in a randomised order.

python scripts/run_campaign.py [--only main,pool] [--scale 1.0] [--out data/raw]

Every entry in the schedule is one fresh process. Processes of different campaigns are
interleaved at random so slow drift (temperature, background work) is not confounded
with a campaign. Background CPU load and power source are logged before each process.
Runs are only accepted when the laptop stays on the requested power source for the whole
process (battery operation caps the clock). A run during which the source changed is moved
to <out>/power_changed/ and repeated; it is kept and logged, not deleted. Any other failure
is recorded and stops the script.
"""
import argparse, ctypes, json, pathlib, platform, random, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXE = ".exe" if platform.system() == "Windows" else ""


def background_load(seconds=1.0):
    """Fraction of total CPU time in use while this script sleeps."""
    if platform.system() != "Windows":
        def snap():
            v = [int(x) for x in open("/proc/stat").readline().split()[1:]]
            return v[3] + v[4], sum(v)
    else:
        def snap():
            idle, kern, user = (ctypes.c_ulonglong() for _ in range(3))
            ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in (idle, kern, user)))
            return idle.value, kern.value + user.value  # kernel time includes idle time
    i0, t0 = snap()
    time.sleep(seconds)
    i1, t1 = snap()
    return 1 - (i1 - i0) / (t1 - t0)


def on_mains():
    if platform.system() != "Windows":
        return None
    class S(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("pct", ctypes.c_byte),
                    ("sys", ctypes.c_byte), ("t", ctypes.c_ulong), ("f", ctypes.c_ulong)]
    s = S()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return {"ac": s.ac == 1, "battery_percent": s.pct}


def wait_for(source):
    """Block until the machine is on the requested power source. Returns seconds waited."""
    t0 = time.time()
    while source != "any":
        p = on_mains()
        if p is None or p["ac"] == (source == "ac"):
            break
        if time.time() - t0 < 1:
            print(f"waiting: power source is not '{source}'", flush=True)
        time.sleep(10)
    waited = time.time() - t0
    if waited > 5:
        time.sleep(60)  # let the clock and temperature settle after a change
    return round(waited, 1)


def schedule(cfg, exe_dir, scale, win, power):
    c, prim = cfg["campaigns"], cfg["primary"]
    prims = ",".join(f"{a}:{i}" for a, i in prim.items())
    fast = ",".join(f"{a}:{i}" for a, i in prim.items() if not a.startswith("slh"))
    vset = fast + ",falcon-padded-512:pornin,falcon-padded-1024:pornin,ed25519:aws-lc"
    n = lambda k: max(2, round(c[k]["runs"] * scale))
    b = lambda k: ["--budget-ms", str(c[k]["budget_ms"])]
    bench = str(exe_dir / f"bench{EXE}")
    jobs = []
    add = lambda camp, name, cmd: jobs.append({"campaign": camp, "name": name, "cmd": cmd})
    for r in range(n("main")):
        add("main", f"run_{r:02}", [bench, "--run", str(r), *b("main"), "--components", "--sizes"])
    for r in range(n("sweep")):
        add("sweep", f"run_{r:02}", [bench, "--run", str(r), *b("sweep"), "--sweep", "--ops", "sign,verify",
                                     "--imps", fast + ",falcon-padded-512:pornin,slh-dsa-sha2-128f:rustcrypto"])
    for size in c["pool"]["sizes"]:
        for r in range(n("pool")):
            add("pool", f"pool{size:04}_run_{r:02}", [bench, "--run", str(r), *b("pool"), "--pool", str(size),
                "--tag", f"pool-{size}", "--ops", "verify", "--imps", vset])
    if win:
        for core in ("P", "E", "LpE"):
            for r in range(n("cores")):
                add("cores", f"{core}_run_{r:02}", [bench, "--run", str(r), *b("cores"), "--core", core,
                    "--tag", f"core-{core}", "--ops", "sign,verify,verify_wire", "--imps", vset])
        for mode in ("P", "none"):
            for r in range(n("placement")):
                add("placement", f"{mode}_run_{r:02}", [bench, "--run", str(r), *b("placement"), "--core", mode,
                    "--tag", "placement-" + ("controlled" if mode == "P" else "uncontrolled"),
                    "--ops", "verify", "--imps", vset])
        for build in ("default", "native", "serial"):
            d = ROOT / ("target" if build == "default" else f"target-{build}") / "release"
            if not (d / f"bench{EXE}").exists():
                print(f"skipping build variant {build}: not compiled", file=sys.stderr)
                continue
            for r in range(n("builds")):
                add("builds", f"{build}_run_{r:02}", [str(d / f"bench{EXE}"), "--run", str(r), *b("builds"),
                    "--tag", f"build-{build}", "--ops", "sign,verify", "--imps", vset])
        for r in range(n("power")):
            add("power", f"{power}_run_{r:02}", [bench, "--run", str(r), *b("power"), "--tag", f"power-{power}",
                "--ops", "sign,verify,verify_wire", "--imps", vset])
    for r in range(n("concurrent")):
        add("concurrent", f"run_{r:02}", [str(exe_dir / f"concurrent{EXE}"), "--run", str(r),
            "--secs", str(c["concurrent"]["secs"]), "--imps", prims + ",falcon-padded-512:pornin"])
    return jobs


def extras(a, rnd):
    """Memory, cold-start and framework A/B experiments; run after the timing campaigns."""
    run = lambda *c: subprocess.run([str(x) for x in c], check=True, capture_output=True, text=True).stdout
    (a.out / "memory.jsonl").write_text(run(a.exe_dir / f"memprobe{EXE}"), newline="\n")
    with tempfile.TemporaryDirectory() as d:
        cold = a.exe_dir / f"coldstart{EXE}"
        run(cold, "--emit", d)
        jobs = [p.stem for p in pathlib.Path(d).glob("*.json")] * max(3, round(20 * a.scale))
        rnd.shuffle(jobs)
        lines = [run(cold, "--imp", j.replace("_", ":"), "--dir", d) for j in jobs]
    (a.out / "coldstart.jsonl").write_text("".join(lines), newline="\n")
    wait_for(a.power)
    run(a.exe_dir / f"engineering{EXE}", "--out", a.out / "engineering.jsonl", "--reps", max(3, round(12 * a.scale)))
    print("extras done", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", type=pathlib.Path, default=ROOT / "data" / "raw")
    ap.add_argument("--exe-dir", type=pathlib.Path, default=ROOT / "target" / "release")
    ap.add_argument("--power", choices=("ac", "battery", "any"), default="ac")
    ap.add_argument("--seed", type=int, default=20261223)
    a = ap.parse_args()
    cfg = json.loads((ROOT / "config" / "experiment.json").read_text())
    win = platform.system() == "Windows"
    jobs = schedule(cfg, a.exe_dir, a.scale, win, a.power)
    if a.only == "extras":
        return extras(a, random.Random(a.seed))
    if a.only:
        jobs = [j for j in jobs if j["campaign"] in a.only.split(",")]
    rnd = random.Random(a.seed)
    rnd.shuffle(jobs)
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(a.out / "schedule.jsonl", "a", newline="\n") as log:
        for i, j in enumerate(jobs):
            d = a.out / j["campaign"]
            d.mkdir(exist_ok=True)
            out, attempt = d / f"{j['name']}.jsonl", 0
            while True:
                seed, waited = rnd.getrandbits(48), wait_for(a.power)
                load, before, start = background_load(), on_mains(), time.time()
                p = subprocess.run([*j["cmd"], "--seed", str(seed), "--out", str(out)], capture_output=True, text=True)
                after = on_mains()
                ok = a.power == "any" or before is None or before["ac"] == after["ac"] == (a.power == "ac")
                log.write(json.dumps({"i": i, "campaign": j["campaign"], "name": j["name"], "attempt": attempt, "seed": seed,
                                      "background_load": round(load, 4), "power": before, "power_after": after, "accepted": ok and not p.returncode,
                                      "waited_s": waited, "start_unix": round(start, 1), "seconds": round(time.time() - start, 2), "exit": p.returncode}) + "\n")
                log.flush()
                if ok or p.returncode:
                    break
                bad = a.out / "power_changed"
                bad.mkdir(exist_ok=True)
                out.replace(bad / f"{j['campaign']}_{j['name']}_attempt{attempt}.jsonl")
                attempt += 1
            if p.returncode:
                sys.exit(f"{j['campaign']}/{j['name']} failed ({p.returncode}): {p.stderr[-2000:]}")
            print(f"[{i + 1}/{len(jobs)}] {j['campaign']}/{j['name']} load={load:.0%} {time.time() - start:.1f}s "
                  f"elapsed={(time.time() - t0) / 60:.1f}min", flush=True)
    if not a.only:
        extras(a, rnd)


if __name__ == "__main__":
    main()
