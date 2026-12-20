"""Experimental designs. `development` may be used to debug; `heldout` is generated once from the
calibration and frozen before it is run. Selection uses predictions only, never measurements."""
import json, pathlib, random, sys
from tropic import model as M

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data/tropic"
SCHEMES = ["ed25519", "falcon-512", "ml-dsa-44"]
SECS, LONGEST = 0.4, 3.0


def calibration():
    return M.Calibration(sorted((DATA / "calibration").glob("run_*.jsonl")))


def seconds(cal, c):
    """Expected duration: the testbed runs at least 12 blocks and at least `secs`."""
    size, stored = M.sizes(c)
    return max(SECS, 12 * c["block"] / M.predict(cal, c, size, stored, "closed_form"))


def feasible(cal, c):
    size, stored = M.sizes(c)
    return seconds(cal, c) <= LONGEST and c["block"] * stored <= 24 << 20


def development(cal):
    """Only payloads and core sets that the calibration has seen."""
    out, rng = [], random.Random(11)
    cores = [(1, 0), (4, 0), (0, 1), (0, 8)]
    while len(out) < 24:
        c = {"secs": SECS, "scheme": SCHEMES[len(out) % 3], "verifier": rng.randint(0, 1), "payload": rng.choice([32, 1024, 16384]),
             "block": rng.choice([32, 512, 2048]), "net_bps": rng.choice([0, 0, 1e9, 1e10]),
             "storage": rng.choice(["memory", "memory", "emulated", "durable"])}
        c["p"], c["e"] = rng.choice(cores)
        if c["storage"] == "emulated":
            c["disk_bps"] = rng.choice([5e7, 2e8, 1e9])
        if feasible(cal, c):
            out.append(dict(c, id=f"dev{len(out):02d}"))
    return out


MIXES = [(2, 0), (0, 4), (2, 4), (4, 8)]  # none of these worker sets is calibrated


def heldout(cal):
    """Whole combinations unseen by the calibration: payloads 256 and 4096, and new core sets."""
    rng, pairs = random.Random(20261220), []

    def add(c, group):
        n = len(pairs)
        pairs.append((dict(c, pair=f"h{n:03d}"), group))

    # A. Stratified sample: each scheme x worker set, balanced over the predicted limiting stage.
    for s in SCHEMES:
        for mix in MIXES:
            want = ["cpu", "net", "sto"]
            tries = 0
            while want:
                tries += 1
                c = {"secs": SECS, "scheme": s, "payload": rng.choice([256, 4096]), "p": mix[0], "e": mix[1],
                     "block": rng.choice([32, 128, 512, 2048, 8192]), "net_bps": rng.choice([0, 1e8, 1e9, 1e10]),
                     "storage": rng.choice(["memory", "emulated", "buffered", "durable"]),
                     "persist": rng.choice(["full", "full", "full", "pruned"])}
                if c["storage"] == "emulated":
                    c["disk_bps"] = rng.choice([5e7, 2e8, 1e9])
                if not all(feasible(cal, dict(c, verifier=v)) for v in (0, 1)):
                    continue
                top = M.bottleneck(cal, dict(c, verifier=0), *M.sizes(c))[0]
                if top in want or ("any" in want and tries > 400) or (want == ["any"]):
                    want.remove(top if top in want else "any")
                    add(c, "stratified")
                elif tries > 3000:  # a stratum that no option reaches is filled freely
                    want[0] = "any"
    # B. Bandwidth sweeps through the predicted verification/link crossover of both libraries.
    for s in SCHEMES:
        c = {"secs": SECS, "scheme": s, "payload": 256, "p": 2, "e": 4, "block": 512, "storage": "memory"}
        size, stored = M.sizes(c)
        cross = [8 * size / M.vector(*M.stages(cal, dict(c, verifier=v), size, stored), 512)["cpu"] for v in (0, 1)]
        lo, hi = min(cross), max(cross)
        grid = [lo * f for f in (0.5, 0.8, 0.95, 1.2)] + [hi * f for f in (0.85, 1.05, 1.25, 2.0)]
        for b in grid:
            add(dict(c, net_bps=round(b)), "sweep")
    out = [(dict(c, verifier=v), g) for c, g in pairs for v in (0, 1)]
    return [{**{k: x for k, x in c.items() if k != "pair"}, "id": f"{c['pair']}.{c['verifier']}", "group": g} for c, g in out]


def perturbations(cal, held):
    """Each stage slowed by 25 % in turn, for a random half of the stratified configurations."""
    rng = random.Random(7)
    pool = [c for c in held if c["group"] == "stratified" and c["verifier"] == 1]
    out = []
    for c in rng.sample(pool, 24):
        for slow in ["net", "cpu", "rec", "sto"]:
            if slow == "sto" and c["storage"] == "memory":
                continue  # there is no storage stage to slow
            out.append(dict(c, id=f"{c['id']}/{slow}", slow=slow, slow_by=1.25, group="perturbed"))
    return out


def extras(cal):
    """Reported separately, not part of the hypothesis tests."""
    out = []
    for s in SCHEMES:
        base = {"secs": SECS, "scheme": s, "payload": 256, "block": 512, "storage": "memory"}
        for v in (0, 1):
            b = dict(base, verifier=v)
            for mix in [(2, 4), (4, 8)]:
                n = f"{s}.{v}.{mix[0]}P{mix[1]}E"
                b.update(p=mix[0], e=mix[1])
                out.append(dict(b, id=f"rr.{n}", policy="round_robin", group="policy"))
                out.append(dict(b, id=f"sq.{n}", policy="shared", group="policy"))
                out.append(dict(b, id=f"os.{n}", placement="os", group="os"))
            b.update(p=1, e=0)
            for net in (0, 1e8):
                out.append(dict(b, id=f"seq.{s}.{v}.{net:g}", mode="sequential", net_bps=net, group="sequential"))
                out.append(dict(b, id=f"pip.{s}.{v}.{net:g}", net_bps=net, group="sequential"))
    # First-version worker design and placement inside the pipeline (Falcon-512, fast library).
    for net in (0, 1e9, 1e8):
        for policy, placement, throttling in [("spawn", "os", "os"), ("shared", "os", "os"), ("spawn", "reserved", "off"), ("shared", "reserved", "off")]:
            out.append({"secs": SECS, "scheme": "falcon-512", "payload": 256, "block": 512, "storage": "memory", "verifier": 1, "p": 4, "e": 8,
                        "net_bps": net, "policy": policy, "placement": placement, "throttling": throttling,
                        "id": f"worker.{policy}.{placement}.{net:g}", "group": "worker"})
    # Open arrivals at fractions of the predicted capacity (latency).
    for f in (0.3, 0.6, 0.8, 0.9, 0.95, 1.1):
        c = {"secs": SECS, "scheme": "falcon-512", "payload": 256, "block": 128, "storage": "memory", "verifier": 1, "p": 2, "e": 4}
        c["rate"] = round(f * M.predict(cal, c, *M.sizes(c), "closed_form"))
        out.append(dict(c, id=f"rate.{f}", group="latency"))
    return out


def write(name, configs):
    DATA.mkdir(parents=True, exist_ok=True)
    keep = {"group"}
    (DATA / f"design_{name}.jsonl").write_text("".join(json.dumps({k: v for k, v in c.items() if k not in keep}) + "\n" for c in configs), newline="\n")
    (DATA / f"groups_{name}.json").write_text(json.dumps({c["id"]: c.get("group", name) for c in configs}, indent=0), newline="\n")


if __name__ == "__main__":
    cal = calibration()
    if sys.argv[1] == "development":
        d = development(cal)
        write("development", d)
    else:
        if (DATA / "design_heldout.jsonl").exists():
            sys.exit("design_heldout.jsonl is frozen; refusing to overwrite it")
        h = heldout(cal)
        d = h + perturbations(cal, h) + extras(cal)
        write("heldout", d)
        pred = {}
        for c in d:
            if c.get("slow", "none") == "none" and c["group"] in ("stratified", "sweep"):
                s = M.sizes(c)
                top, margin, z = M.bottleneck(cal, c, *s)
                pred[c["id"]] = {"tps": {m: M.predict(cal, c, *s, m) for m in M.MODELS + M.ABLATIONS}, "stage": top, "margin": margin, "z": z}
        (DATA / "predictions_heldout.json").write_text(json.dumps(pred, indent=1), newline="\n")
    print(len(d), "configurations, expected", round(sum(seconds(cal, c) for c in d) / 60, 1), "minutes per replicate")
    from collections import Counter
    print(Counter(c.get("group") for c in d), Counter(M.bottleneck(cal, c, *M.sizes(c))[0] for c in d))
