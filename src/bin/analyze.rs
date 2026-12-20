//! Reads raw JSON-lines runs and writes results/*.csv and results/claims.json.
//!
//! analyze [--raw data/raw] [--out results] [--config config]
//! Nothing here contains an expected performance value: claims come from config/claims.json
//! and are only compared with, never used to adjust, the measurements.
use pqcbench::{stats::*, units::*};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

type Key = (String, String, String, String, u64); // tag, alg, imp, op, msg_len

/// Scheme info, public-key size, secret-key size, observed signature sizes.
type Sizes = (Value, u64, u64, Vec<f64>);
/// Verifications per second and busy cores, one entry per run.
type Throughput = (Vec<f64>, Vec<f64>);

struct Cell {
    run: u64,
    batch: f64,
    us: Vec<f64>,
    ghz: f64,
}

fn read_lines(p: &Path) -> Vec<Value> {
    std::fs::read_to_string(p)
        .unwrap_or_else(|e| panic!("{}: {e}", p.display()))
        .lines()
        .enumerate()
        .map(|(i, l)| {
            serde_json::from_str(l).unwrap_or_else(|e| panic!("{}:{}: {e}", p.display(), i + 1))
        })
        .collect()
}

fn files(dir: &Path) -> Vec<PathBuf> {
    let mut v: Vec<_> = std::fs::read_dir(dir)
        .map(|d| d.map(|e| e.unwrap().path()).collect())
        .unwrap_or_default();
    v.retain(|p: &PathBuf| p.extension().is_some_and(|e| e == "jsonl"));
    v.sort();
    v
}

fn s(v: &Value, k: &str) -> String {
    v[k].as_str()
        .unwrap_or_else(|| panic!("missing string {k}"))
        .to_owned()
}
fn n(v: &Value, k: &str) -> f64 {
    v[k].as_f64()
        .unwrap_or_else(|| panic!("missing number {k}"))
}
fn ticks_us(v: &Value, hz: f64) -> Vec<f64> {
    let batch = n(v, "batch");
    v["ticks"]
        .as_array()
        .expect("ticks")
        .iter()
        .map(|t| ticks_to_us(t.as_f64().expect("tick") / batch, hz))
        .collect()
}
fn opt(v: Option<f64>) -> String {
    v.map_or(String::new(), |x| format!("{x:.6}"))
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str, d: &str| {
        PathBuf::from(
            args.iter()
                .position(|a| a == k)
                .and_then(|i| args.get(i + 1).cloned())
                .unwrap_or_else(|| d.into()),
        )
    };
    let (raw, out, cfg) = (
        get("--raw", "data/raw"),
        get("--out", "results"),
        get("--config", "config"),
    );
    std::fs::create_dir_all(&out).unwrap();

    // ---- individually timed cells -------------------------------------------------
    let mut cells: BTreeMap<Key, Vec<Cell>> = BTreeMap::new();
    let mut comps: BTreeMap<(String, u64), Vec<f64>> = BTreeMap::new();
    let mut sizes: BTreeMap<(String, String), Sizes> = BTreeMap::new();
    for dir in [
        "main",
        "sweep",
        "pool",
        "cores",
        "placement",
        "builds",
        "power",
        "wsl",
    ] {
        for p in files(&raw.join(dir)) {
            let lines = read_lines(&p);
            let h = &lines[0];
            assert_eq!(h["type"], "header", "{}", p.display());
            assert_eq!(h["schema"], 1);
            assert_eq!(
                h["debug_assertions"],
                false,
                "debug build in {}",
                p.display()
            );
            let (hz, run) = (n(h, "tsc_hz"), h["run"].as_u64().unwrap());
            let tag = match &h["tag"] {
                Value::String(t) => t.clone(),
                _ => dir.to_owned(),
            };
            for v in &lines[1..] {
                match v["type"].as_str().unwrap() {
                    "cell" => cells
                        .entry((
                            tag.clone(),
                            s(v, "alg"),
                            s(v, "imp"),
                            s(v, "op"),
                            v["msg_len"].as_u64().unwrap(),
                        ))
                        .or_default()
                        .push(Cell {
                            run,
                            batch: n(v, "batch"),
                            us: ticks_us(v, hz),
                            ghz: 0.5 * (n(v, "ghz_pre") + n(v, "ghz_post")),
                        }),
                    // Components from the Windows main campaign only.
                    "component" if tag == "main" => comps
                        .entry((s(v, "name"), v["len"].as_u64().unwrap()))
                        .or_default()
                        .push(median(&ticks_us(v, hz)) * 1e3),
                    "sizes" if tag == "main" => {
                        let i = v["info"].clone();
                        let e = sizes
                            .entry((s(&i, "alg"), s(&i, "imp")))
                            .or_insert_with(|| {
                                (
                                    i,
                                    v["pk"].as_u64().unwrap(),
                                    v["sk"].as_u64().unwrap(),
                                    vec![],
                                )
                            });
                        e.3.extend(
                            v["sig"]
                                .as_array()
                                .unwrap()
                                .iter()
                                .map(|x| x.as_f64().unwrap()),
                        );
                    }
                    _ => {}
                }
            }
        }
    }

    let mut sum = String::from("campaign,alg,imp,op,msg_len,runs,samples,batch,mean_us,mean_lo,mean_hi,median_us,median_lo,median_hi,sd_us,cv_within,cv_between,min_us,max_us,p50_us,p95_us,p99_us,ops_per_s,core_ghz\n");
    let mut runs =
        String::from("campaign,alg,imp,op,msg_len,run,samples,mean_us,median_us,core_ghz\n");
    for ((tag, alg, imp, op, len), cs) in &mut cells {
        cs.sort_by_key(|c| c.run);
        let means: Vec<f64> = cs.iter().map(|c| mean(&c.us)).collect();
        let meds: Vec<f64> = cs.iter().map(|c| median(&c.us)).collect();
        for (c, (m, d)) in cs.iter().zip(means.iter().zip(&meds)) {
            writeln!(
                runs,
                "{tag},{alg},{imp},{op},{len},{},{},{m:.6},{d:.6},{:.4}",
                c.run,
                c.us.len(),
                c.ghz
            )
            .unwrap();
        }
        let pooled = sorted(
            &cs.iter()
                .flat_map(|c| c.us.iter().copied())
                .collect::<Vec<_>>(),
        );
        let (mi, di) = (run_interval(&means), run_interval(&meds));
        // Percentiles describe single operations, so they are omitted for batched cells.
        let single = cs.iter().all(|c| c.batch == 1.0);
        let q = |p: f64| {
            if single {
                supported_quantile(&pooled, p)
            } else {
                None
            }
        };
        let sd = std_dev(&pooled);
        let ghz = mean(&cs.iter().map(|c| c.ghz).collect::<Vec<_>>());
        writeln!(
            sum,
            "{tag},{alg},{imp},{op},{len},{},{},{},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{},{},{},{:.3},{:.4}",
            cs.len(), pooled.len(), cs[0].batch, mi.estimate, mi.lo, mi.hi, di.estimate, di.lo, di.hi,
            sd, sd / mean(&pooled), std_dev(&meds) / mean(&meds), pooled[0], pooled[pooled.len() - 1],
            opt(q(0.5)), opt(q(0.95)), opt(q(0.99)), per_second(mi.estimate), ghz
        ).unwrap();
    }
    std::fs::write(out.join("summary.csv"), sum).unwrap();
    std::fs::write(out.join("runs.csv"), runs).unwrap();

    let mut c = String::from("component,len,runs,median_ns,lo,hi\n");
    for ((name, len), v) in &comps {
        let i = run_interval(v);
        writeln!(
            c,
            "{name},{len},{},{:.4},{:.4},{:.4}",
            i.runs, i.estimate, i.lo, i.hi
        )
        .unwrap();
    }
    std::fs::write(out.join("components.csv"), c).unwrap();

    let mut z = String::from("alg,imp,status,nist_category,pk,sk,sig_mean,sig_min,sig_max,sig_sd,sig_n,auth_mean,library,backend\n");
    for ((alg, imp), (i, pk, sk, sig)) in &sizes {
        let o = sorted(sig);
        writeln!(
            z,
            "{alg},{imp},{},{},{pk},{sk},{:.4},{},{},{:.4},{},{:.4},\"{}\",\"{}\"",
            s(i, "status"),
            i["nist_category"],
            mean(sig),
            o[0],
            o[o.len() - 1],
            std_dev(sig),
            sig.len(),
            *pk as f64 + mean(sig),
            s(i, "library"),
            s(i, "backend")
        )
        .unwrap();
    }
    std::fs::write(out.join("sizes.csv"), z).unwrap();

    // ---- concurrency ---------------------------------------------------------------
    let mut conc: BTreeMap<(String, String, u64), Throughput> = BTreeMap::new();
    for p in files(&raw.join("concurrent")) {
        for v in read_lines(&p).iter().filter(|v| v["type"] == "concurrent") {
            let ops: f64 = v["ops"]
                .as_array()
                .unwrap()
                .iter()
                .map(|x| x.as_f64().unwrap())
                .sum();
            let e = conc
                .entry((s(v, "alg"), s(v, "imp"), v["threads"].as_u64().unwrap()))
                .or_default();
            e.0.push(ops / n(v, "wall_s"));
            e.1.push(n(v, "cpu_s") / n(v, "wall_s"));
        }
    }
    let mut t = String::from("alg,imp,threads,runs,ops_per_s,lo,hi,speedup,busy_cores\n");
    for ((alg, imp, th), (ops, cpu)) in &conc {
        let i = run_interval(ops);
        let base = conc
            .get(&(alg.clone(), imp.clone(), 1))
            .map_or(f64::NAN, |b| mean(&b.0));
        writeln!(
            t,
            "{alg},{imp},{th},{},{:.3},{:.3},{:.3},{:.4},{:.4}",
            i.runs,
            i.estimate,
            i.lo,
            i.hi,
            i.estimate / base,
            mean(cpu)
        )
        .unwrap();
    }
    std::fs::write(out.join("concurrency.csv"), t).unwrap();

    // ---- memory ----------------------------------------------------------------------
    let mut m =
        String::from("alg,imp,op,allocations,allocated_bytes,peak_heap_bytes,stack_bytes\n");
    let mp = raw.join("memory.jsonl");
    if mp.exists() {
        for v in read_lines(&mp).iter().filter(|v| v["type"] == "memory") {
            writeln!(
                m,
                "{},{},{},{},{},{},{}",
                s(v, "alg"),
                s(v, "imp"),
                s(v, "op"),
                v["heap"]["allocations"],
                v["heap"]["bytes"],
                v["heap"]["peak"],
                v["stack_bytes"]
            )
            .unwrap();
        }
    }
    std::fs::write(out.join("memory.csv"), m).unwrap();

    // ---- first call in a fresh process -----------------------------------------------
    let mut cold: BTreeMap<(String, String), [Vec<f64>; 3]> = BTreeMap::new();
    let cp = raw.join("coldstart.jsonl");
    if cp.exists() {
        for v in &read_lines(&cp) {
            let e = cold.entry((s(v, "alg"), s(v, "imp"))).or_default();
            for (i, k) in ["first_us", "second_us", "steady_us"]
                .into_iter()
                .enumerate()
            {
                e[i].push(n(v, k));
            }
        }
    }
    let mut k = String::from("alg,imp,processes,first_us_median,second_us_median,steady_us_median,first_minus_steady_us\n");
    for ((alg, imp), v) in &cold {
        let m = v.each_ref().map(|x| median(x));
        writeln!(
            k,
            "{alg},{imp},{},{:.4},{:.4},{:.4},{:.4}",
            v[0].len(),
            m[0],
            m[1],
            m[2],
            m[0] - m[2]
        )
        .unwrap();
    }
    std::fs::write(out.join("coldstart.csv"), k).unwrap();

    // ---- engineering A/B ----------------------------------------------------------------
    let mut ab: BTreeMap<(String, String, String), BTreeMap<u64, f64>> = BTreeMap::new();
    let ep = raw.join("engineering.jsonl");
    if ep.exists() {
        for v in read_lines(&ep).iter().filter(|v| v["type"] == "ab") {
            ab.entry((s(v, "experiment"), s(v, "metric"), s(v, "variant")))
                .or_default()
                .insert(v["rep"].as_u64().unwrap(), n(v, "value"));
        }
    }
    let mut e = String::from("experiment,metric,baseline,variant,reps,baseline_mean,variant_mean,difference,ratio,ratio_lo,ratio_hi,percent_change\n");
    for ((exp, metric, var), xs) in &ab {
        let Some(b) = ab.get(&(exp.clone(), metric.clone(), "v0".into())) else {
            continue;
        };
        if var == "v0" {
            continue;
        }
        let reps: Vec<u64> = xs.keys().copied().filter(|r| b.contains_key(r)).collect();
        let x: Vec<f64> = reps.iter().map(|r| xs[r]).collect();
        let y: Vec<f64> = reps.iter().map(|r| b[r]).collect();
        let r = paired_ratio(&x, &y);
        writeln!(
            e,
            "{exp},{metric},v0,{var},{},{:.4},{:.4},{:.4},{:.5},{:.5},{:.5},{:.2}",
            reps.len(),
            mean(&y),
            mean(&x),
            mean(&x) - mean(&y),
            r.estimate,
            r.lo,
            r.hi,
            (r.estimate - 1.0) * 100.0
        )
        .unwrap();
    }
    std::fs::write(out.join("engineering.csv"), e).unwrap();

    // ---- ratios and claims -----------------------------------------------------------------
    let claims: Value =
        serde_json::from_str(&std::fs::read_to_string(cfg.join("claims.json")).unwrap()).unwrap();
    let exp: Value =
        serde_json::from_str(&std::fs::read_to_string(cfg.join("experiment.json")).unwrap())
            .unwrap();
    let med = |tag: &str, alg: &str, imp: &str, op: &str| -> Option<BTreeMap<u64, f64>> {
        cells
            .get(&(tag.into(), alg.into(), imp.into(), op.into(), 32))
            .map(|cs| cs.iter().map(|c| (c.run, median(&c.us))).collect())
    };
    let pair = |a: &BTreeMap<u64, f64>, b: &BTreeMap<u64, f64>| {
        let k: Vec<u64> = a.keys().copied().filter(|r| b.contains_key(r)).collect();
        paired_ratio(
            &k.iter().map(|r| a[r]).collect::<Vec<_>>(),
            &k.iter().map(|r| b[r]).collect::<Vec<_>>(),
        )
    };
    let classify = |claim: f64, i: &Interval| {
        let rel = (claim - i.estimate).abs() / i.estimate;
        if (claim >= i.lo && claim <= i.hi) || rel <= 0.05 {
            "reproduced"
        } else if rel <= 0.20 {
            "approximately reproduced"
        } else {
            "not reproduced"
        }
    };
    let cv = |id: &str| {
        let c = claims["claims"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["id"] == id)
            .expect("claim");
        n(c, "value")
    };
    let prim = |alg: &str| exp["primary"][alg].as_str().unwrap().to_owned();
    let (pe, pf) = (prim("ed25519"), prim("falcon-512"));
    let mut res = Vec::new();
    let mut grid = Vec::new();
    for op in ["verify", "verify_wire"] {
        for (id, fam) in [
            ("C1", "falcon-512|falcon-padded-512|fn-dsa-512"),
            ("C2", "ed25519"),
        ] {
            for (tag, alg, imp, o, len) in cells.keys() {
                if tag == "main" && o == op && *len == 32 && fam.split('|').any(|f| f == alg) {
                    let m = med(tag, alg, imp, op).unwrap();
                    let i = run_interval(&m.values().copied().collect::<Vec<_>>());
                    let v = json!({"claim": id, "alg": alg, "imp": imp, "op": op, "claimed": cv(id), "measured": i, "class": classify(cv(id), &i)});
                    if op == "verify"
                        && ((id == "C1" && alg == "falcon-512" && *imp == pf)
                            || (id == "C2" && *imp == pe))
                    {
                        res.push(v.clone());
                    }
                    grid.push(v);
                }
            }
        }
        for (tag, fa, fi, o, len) in cells.keys() {
            if tag != "main"
                || o != op
                || *len != 32
                || !["falcon-512", "falcon-padded-512", "fn-dsa-512"].contains(&fa.as_str())
            {
                continue;
            }
            for ei in ["dalek", "aws-lc"] {
                if let (Some(a), Some(b)) = (med(tag, "ed25519", ei, op), med(tag, fa, fi, op)) {
                    let i = pair(&a, &b);
                    let v = json!({"claim": "C3", "alg": format!("ed25519/{fa}"), "imp": format!("{ei}/{fi}"), "op": op, "claimed": cv("C3"), "measured": i, "class": classify(cv("C3"), &i)});
                    if op == "verify" && ei == pe && fa == "falcon-512" && *fi == pf {
                        res.push(v.clone());
                    }
                    grid.push(v);
                }
            }
        }
    }
    for (alg, imp) in sizes
        .keys()
        .filter(|k| k.0 == "falcon-512" || k.0 == "falcon-padded-512")
    {
        let auth = |a: &str, i: &str| {
            let z = &sizes[&(a.to_owned(), i.to_owned())];
            z.1 as f64 + mean(&z.3)
        };
        let r = auth(alg, imp) / auth("ed25519", &pe);
        // Sizes are counted, not timed; the only spread is the mean of variable-length signatures.
        let i = Interval {
            estimate: r,
            lo: r,
            hi: r,
            runs: 0,
        };
        let v = json!({"claim": "C4", "alg": format!("{alg}/ed25519"), "imp": imp, "op": "pk+sig bytes", "claimed": cv("C4"), "measured": i, "class": classify(cv("C4"), &i)});
        if alg == "falcon-512" && *imp == pf {
            res.push(v.clone());
        }
        grid.push(v);
    }
    res.sort_by_key(|v| s(v, "claim"));
    std::fs::write(
        out.join("claims.json"),
        serde_json::to_string_pretty(&json!({"headline": res, "grid": grid})).unwrap(),
    )
    .unwrap();

    // ---- verification relative to Ed25519 in every campaign/environment ------------------------
    let mut r = String::from("campaign,alg,imp,op,reference,runs,ratio,lo,hi\n");
    for (tag, alg, imp, op, len) in cells.keys() {
        if *len != 32 || !(op == "verify" || op == "verify_wire" || op == "sign") {
            continue;
        }
        if let (Some(a), Some(b)) = (med(tag, alg, imp, op), med(tag, "ed25519", &pe, op)) {
            let i = pair(&a, &b);
            writeln!(
                r,
                "{tag},{alg},{imp},{op},ed25519:{pe},{},{:.6},{:.6},{:.6}",
                i.runs, i.estimate, i.lo, i.hi
            )
            .unwrap();
        }
    }
    std::fs::write(out.join("ratios.csv"), r).unwrap();
    println!(
        "analysed {} cells, {} size sets, {} concurrency points",
        cells.len(),
        sizes.len(),
        conc.len()
    );
}
