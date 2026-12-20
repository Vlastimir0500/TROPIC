"""Epoch plans for TROPIC v2. One epoch: bring the machine into a condition, take every candidate
measurement once in random order, then run pipelines. Training and evaluation plans share neither
workloads nor, for `eco`, conditions.   python -m tropic.plans training|evaluation"""
import json, random, sys
from tropic import model as M
from tropic.design import DATA, SCHEMES, calibration, feasible

# name: (idle before, load before, rested during the epoch, execution-speed throttling)
CONDITIONS = {
    "rested": (12, 0, True, "off"),
    "sustained": (0, 15, False, "off"),
    "recovering": (6, 12, False, "off"),
    "working": (8, 0, False, "off"),
    "eco": (4, 0, False, "on"),          # evaluation only
    "eco-sustained": (0, 12, False, "on"),  # evaluation only
}


def workload(cal, rng, name, payloads, mixes, stage):
    while True:
        p, e = rng.choice(mixes)
        c = {"scheme": rng.choice(SCHEMES), "verifier": rng.randint(0, 1), "payload": rng.choice(payloads), "p": p, "e": e,
             "block": rng.choice([64, 256, 1024, 4096]), "net_bps": rng.choice([0, 0, 2e8, 5e8, 1e9, 2.5e9, 5e9]),
             "storage": rng.choice(["memory", "memory", "emulated", "buffered", "durable"]), "persist": rng.choice(["full", "full", "pruned"]), "secs": 0.35}
        if c["storage"] == "emulated":
            c["disk_bps"] = rng.choice([1e8, 4e8, 1.5e9])
        # The predicted stage only balances the sample; it uses the rested v1 calibration.
        if feasible(cal, c) and M.bottleneck(cal, c, *M.sizes(c))[0] in stage:
            return dict(c, id=name)


def plan(cal, rng, tag, conditions, payloads, mixes, per_epoch):
    steps, info = [], []
    for n, cond in enumerate(conditions):
        idle, load, rested, thr = CONDITIONS[cond]
        if load:
            steps.append({"step": "load", "secs": load, "throttling": thr})
        if idle:
            steps.append({"step": "idle", "secs": idle})
        steps.append({"step": "probe", "epoch": n, "throttling": thr, "rested": rested})
        for i in range(per_epoch):
            # Five of eight workloads are predicted to be limited by verification.
            stage = ["cpu"] if i % 8 < 5 else ["net"] if i % 8 < 6 else ["sto", "net"] if i % 8 < 7 else ["cpu", "net", "sto", "rec"]
            c = workload(cal, rng, f"{tag}.{n}.{i}", payloads, mixes, stage)
            steps.append({"step": "run", "epoch": n, "rested": rested, "config": dict(c, throttling=thr)})
        info.append({"epoch": n, "condition": cond, "rested": rested})
    return steps, info


if __name__ == "__main__":
    kind = sys.argv[1]
    folder = DATA / f"plans_{kind}"
    if folder.exists():
        sys.exit(f"{folder.name} exists; plans are frozen once written")
    folder.mkdir(parents=True)
    cal = calibration()
    if kind == "training":
        rng, files = random.Random(101), 3
        base = ["rested", "rested", "working", "working", "sustained", "sustained", "recovering", "recovering"]
        payloads, mixes, per = [32, 1024, 16384], [(1, 0), (4, 0), (0, 1), (0, 8), (2, 4), (4, 8)], 2
    else:
        rng, files = random.Random(202612202), 6
        base = ["rested", "working", "sustained", "sustained", "recovering", "recovering", "eco", "eco", "eco-sustained"]
        payloads, mixes, per = [512, 2048, 8192], [(3, 0), (0, 6), (1, 3), (3, 6), (4, 8), (4, 2)], 8
    for f in range(files):
        order = base[:]
        rng.shuffle(order)
        steps, info = plan(cal, rng, f"{kind[0]}{f}", order, payloads, mixes, per)
        (folder / f"plan_{f:02d}.jsonl").write_text("".join(json.dumps(s) + "\n" for s in steps), newline="\n")
        (folder / f"epochs_{f:02d}.json").write_text(json.dumps(info), newline="\n")
    print(files, "plans,", files * len(base), "epochs,", files * len(base) * per, "pipeline runs")
