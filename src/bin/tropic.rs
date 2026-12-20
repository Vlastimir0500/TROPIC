//! TROPIC experiments. One process is one replicate: every configuration of a design once, in an
//! order drawn from the seed. Output is JSON Lines.
//!
//!   tropic run       --design configs.jsonl --seed N --out FILE
//!   tropic calibrate --seed N --out FILE      isolated components; no pipeline is run
//!   tropic factorial --seed N --out FILE      worker design x placement x inputs x throttling
//!   tropic plan      --plan steps.jsonl --seed N --out FILE   idle, load, probe and run steps in order
//!
//! `run` and `calibrate` rest after every measurement for a third of the CPU time it used. With that
//! duty cycle the service times stay within about 1 % over minutes; under sustained load they do not.
use pqcbench::{
    harness_v0, pipeline::*, platform::*, schemes::FalconPornin512, stats::median, workload::*,
};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::hint::black_box;
use std::io::Write;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering::*};
use std::sync::Mutex;
use std::time::{Duration, Instant};

const POOL: usize = 512;

/// Idle time that keeps the machine in its rested state.
fn rest(cpu_seconds: f64) {
    std::thread::sleep(Duration::from_secs_f64((cpu_seconds / 3.0).min(8.0)));
}

struct Out(std::fs::File);
impl Out {
    fn line(&mut self, v: Value) {
        writeln!(self.0, "{v}").unwrap();
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str| {
        args.iter()
            .position(|a| a == k)
            .and_then(|i| args.get(i + 1).cloned())
    };
    let seed: u64 = get("--seed").expect("--seed").parse().unwrap();
    let out = std::path::PathBuf::from(get("--out").expect("--out"));
    let mut f = Out(std::fs::File::create(&out).unwrap());
    let hz = calibrate_tsc();
    // Same priority for every command, as in the baseline harness.
    let priority = raise_priority();
    f.line(
        json!({"type": "header", "command": args[0], "seed": seed, "tsc_hz": hz,
        "priority_raised": priority, "pool": POOL, "window": WINDOW, "buffers": BUFFERS,
        "logical_cpus": topology().len()}),
    );
    let mut rng = Rng(seed);
    match args[0].as_str() {
        "run" => {
            let text = std::fs::read_to_string(get("--design").expect("--design")).unwrap();
            let mut design: Vec<Config> = text
                .lines()
                .filter(|l| !l.trim().is_empty())
                .map(|l| serde_json::from_str(l).expect("valid configuration"))
                .collect();
            rng.shuffle(&mut design);
            run_design(
                &design,
                &mut rng,
                hz,
                &out.with_extension("scratch"),
                &mut f,
            );
        }
        "calibrate" => calibrate(&mut rng, hz, &out.with_extension("scratch"), &mut f),
        "plan" => {
            let text = std::fs::read_to_string(get("--plan").expect("--plan")).unwrap();
            plan(&text, &mut rng, hz, &out.with_extension("scratch"), &mut f);
        }
        "factorial" => factorial(&mut rng, hz, &mut f),
        c => panic!("unknown command {c}"),
    }
    let _ = std::fs::remove_file(out.with_extension("scratch"));
    f.line(json!({"type": "end"}));
}

fn run_design(design: &[Config], rng: &mut Rng, hz: f64, scratch: &std::path::Path, f: &mut Out) {
    let mut pools: HashMap<(String, usize), Vec<Tx>> = HashMap::new();
    for (position, c) in design.iter().enumerate() {
        let pool = pools
            .entry((c.scheme.clone(), c.payload))
            .or_insert_with(|| scheme(&c.scheme).transactions(POOL, c.payload, rng.next_u64()));
        let o = run(c, pool, hz, scratch);
        f.line(json!({"type": "run", "position": position, "config": c, "outcome": o}));
        rest(o.cpu_s);
    }
}

/// Run `body(i)` on every listed CPU at once for `secs`; returns (ticks per iteration) per CPU.
/// The `support` CPUs meanwhile poll as idle pipeline threads do: they share the power budget.
fn together(
    cpus: &[usize],
    support: &[usize],
    secs: f64,
    body: impl Fn(usize, usize) + Sync,
) -> Vec<f64> {
    let (stop, ready) = (AtomicBool::new(false), AtomicU32::new(0));
    std::thread::scope(|s| {
        for &cpu in support {
            let stop = &stop;
            s.spawn(move || {
                assert!(pin(cpu));
                wait(|| stop.load(Relaxed));
            });
        }
        let hs: Vec<_> = cpus
            .iter()
            .enumerate()
            .map(|(w, &cpu)| {
                let (stop, ready, body, n) = (&stop, &ready, &body, cpus.len() as u32);
                s.spawn(move || {
                    assert!(pin(cpu));
                    ready.fetch_add(1, AcqRel);
                    while ready.load(Acquire) < n {
                        std::hint::spin_loop();
                    }
                    let mut i = 0;
                    let warm = Instant::now();
                    while warm.elapsed() < Duration::from_secs_f64(secs / 4.0) {
                        body(w, i);
                        i += 1;
                    }
                    let (t, first) = (begin(), i);
                    while !stop.load(Relaxed) {
                        body(w, i);
                        i += 1;
                    }
                    assert!(i > first, "no iteration inside the window");
                    (end() - t) as f64 / (i - first) as f64
                })
            })
            .collect();
        // The window opens when every thread is running, so a late start cannot shorten it.
        while ready.load(Acquire) < cpus.len() as u32 {
            std::thread::yield_now();
        }
        std::thread::sleep(Duration::from_secs_f64(1.25 * secs));
        stop.store(true, Relaxed);
        hs.into_iter().map(|h| h.join().unwrap()).collect()
    })
}

/// Isolated component costs: the only inputs of the predictions.
fn calibrate(rng: &mut Rng, hz: f64, scratch: &std::path::Path, f: &mut Out) {
    set_power_throttling(Some(false));
    let l = layout().expect("known topology");
    // 1. Parse and verify, one core class at a time. Payloads 256 and 4096 are left out on purpose.
    let mut jobs = Vec::new();
    for (s, _) in schemes().iter().enumerate() {
        for payload in [32usize, 1024, 16384] {
            for verifier in [0usize, 1] {
                for (class, n) in [("P", 1), ("P", 4), ("E", 1), ("E", 8)] {
                    for supported in [true, false] {
                        jobs.push((s, payload, verifier, class, n, supported));
                    }
                }
            }
        }
    }
    rng.shuffle(&mut jobs);
    let mut pools: HashMap<(usize, usize), Vec<Tx>> = HashMap::new();
    let support = [l.source, l.recorder, l.writer];
    for (s, payload, verifier, class, n, supported) in jobs {
        let sch = &schemes()[s];
        let pool = pools
            .entry((s, payload))
            .or_insert_with(|| sch.transactions(POOL, payload, rng.next_u64()));
        let cpus = if class == "P" {
            &l.workers_p[..n]
        } else {
            &l.workers_e[..n]
        };
        let v = sch.verifiers[verifier].1;
        let t = together(cpus, if supported { &support } else { &[] }, 0.2, |w, i| {
            let tx = &pool[(w * 61 + i) % POOL];
            let ok = parse_tx(&tx.bytes).is_some_and(|x| v(x.pk, x.payload, x.sig));
            assert_eq!(black_box(ok), tx.valid);
        });
        let rate: f64 = t.iter().map(|t| hz / t).sum();
        f.line(
            json!({"type": "service", "scheme": sch.name, "verifier": verifier,
            "library": sch.verifiers[verifier].0, "payload": payload, "class": class,
            "workers": n, "support": supported, "seconds": n as f64 / rate}),
        );
        rest(0.25 * (n + 3 * supported as usize) as f64);
    }
    // 2. Copy in and append, measured between two cores without verification.
    let mut sizes = [128usize, 1024, 4096, 8192, 20480];
    rng.shuffle(&mut sizes);
    for size in sizes {
        // The transport does not look at the content, so unsigned filler of the right length is used.
        let pool = scheme("ed25519").transactions(POOL, size - 108, rng.next_u64());
        let c: Config = serde_json::from_value(json!({"id": "transport", "scheme": "ed25519",
            "verifier": 2, "payload": size - 108, "block": 512, "p": 1, "e": 0, "secs": 0.3}))
        .unwrap();
        let o = run(&c, &pool, hz, scratch);
        let n = o.transactions as f64;
        f.line(
            json!({"type": "transport", "bytes": o.wire_bytes, "copy_s": o.source_busy_s / n,
            "record_s": o.recorder_busy_s / n, "interval_s": 1.0 / o.tps}),
        );
    }
    set_power_throttling(Some(false));
    // 3. File writes by the writer core alone.
    let mut writes = Vec::new();
    for durable in [false, true] {
        for kib in [64usize, 512, 4096] {
            writes.push((durable, kib));
        }
    }
    rng.shuffle(&mut writes);
    for (durable, kib) in writes {
        let data = rng.bytes(kib << 10);
        let count = ((48 << 10) / kib).min(64);
        let secs = std::thread::scope(|s| {
            s.spawn(|| {
                assert!(pin(l.writer));
                let mut file = std::fs::OpenOptions::new()
                    .create(true)
                    .write(true)
                    .truncate(false)
                    .open(scratch)
                    .unwrap();
                let mut t = Vec::new();
                for i in 0..count + 3 {
                    let a = begin();
                    file.write_all(&data).unwrap();
                    if durable {
                        file.sync_data().unwrap();
                    }
                    if i >= 3 {
                        t.push((begin() - a) as f64 / hz);
                    }
                }
                t
            })
            .join()
            .unwrap()
        });
        f.line(
            json!({"type": "write", "durable": durable, "bytes": kib << 10,
            "median_s": median(&secs), "mean_s": secs.iter().sum::<f64>() / secs.len() as f64,
            "writes": count}),
        );
    }
    set_power_throttling(None);
}

/// One step of a plan. `rested` inserts the idle time that `run` and `calibrate` use.
#[derive(serde::Deserialize)]
#[serde(tag = "step", rename_all = "lowercase", deny_unknown_fields)]
enum Step {
    Idle {
        secs: f64,
    },
    /// All verification cores busy.
    Load {
        secs: f64,
        throttling: String,
    },
    /// Every candidate measurement once, in random order.
    Probe {
        epoch: usize,
        throttling: String,
        rested: bool,
    },
    Run {
        epoch: usize,
        rested: bool,
        config: Box<Config>,
    },
}

/// A candidate measurement. `p` and `e` are the busy P- and E-cores.
enum Probe {
    Service {
        scheme: usize,
        verifier: usize,
        payload: usize,
        p: usize,
        e: usize,
    },
    /// A fixed integer loop: its time is inversely proportional to the core clock.
    Clock {
        p: usize,
        e: usize,
    },
    Transport {
        payload: usize,
    },
    Write {
        durable: bool,
        kib: usize,
        count: usize,
    },
}

const PROBE_SECS: f64 = 0.06;
const PAYLOADS: [usize; 3] = [32, 1024, 16384];

fn probes() -> Vec<Probe> {
    let cores = [(1, 0), (4, 0), (0, 1), (0, 8), (4, 8)];
    let mut v = Vec::new();
    for (p, e) in cores {
        v.push(Probe::Clock { p, e });
        for scheme in 0..schemes().len() {
            for verifier in [0, 1] {
                for payload in PAYLOADS {
                    v.push(Probe::Service {
                        scheme,
                        verifier,
                        payload,
                        p,
                        e,
                    });
                }
            }
        }
    }
    for payload in [916, 4096 - 108, 20480 - 108] {
        v.push(Probe::Transport { payload });
    }
    for (durable, kib, count) in [
        (false, 64, 32),
        (false, 1024, 6),
        (true, 64, 12),
        (true, 1024, 4),
    ] {
        v.push(Probe::Write {
            durable,
            kib,
            count,
        });
    }
    v
}

fn plan(text: &str, rng: &mut Rng, hz: f64, scratch: &std::path::Path, f: &mut Out) {
    let l = layout().expect("known topology");
    let steps: Vec<Step> = text
        .lines()
        .filter(|x| !x.trim().is_empty())
        .map(|x| serde_json::from_str(x).expect("valid step"))
        .collect();
    // All signatures are made before the first step so that the machine state is only set by the plan.
    let mut pools: HashMap<(String, usize), Vec<Tx>> = HashMap::new();
    let mut want: Vec<(String, usize)> = Vec::new();
    for s in schemes() {
        want.extend(PAYLOADS.iter().map(|p| (s.name.to_string(), *p)));
    }
    want.extend([916, 4096 - 108, 20480 - 108].map(|p| ("ed25519".to_string(), p)));
    for s in &steps {
        if let Step::Run { config, .. } = s {
            want.push((config.scheme.clone(), config.payload));
        }
    }
    for (s, p) in want {
        let seed = rng.next_u64();
        pools
            .entry((s.clone(), p))
            .or_insert_with(|| scheme(&s).transactions(POOL, p, seed));
    }
    let support = [l.source, l.recorder, l.writer];
    let t0 = Instant::now();
    for step in steps {
        let at = t0.elapsed().as_secs_f64();
        match step {
            Step::Idle { secs } => std::thread::sleep(Duration::from_secs_f64(secs)),
            Step::Load {
                secs,
                throttling: t,
            } => {
                set_power_throttling(throttling(&t));
                let cpus = [&l.workers_p[..], &l.workers_e[..]].concat();
                let (v, txs) = (
                    schemes()[1].verifiers[0].1,
                    &pools[&("falcon-512".into(), 1024)],
                );
                together(&cpus, &support, secs, |w, i| {
                    let x = parse_tx(&txs[(w * 61 + i) % POOL].bytes).unwrap();
                    black_box(v(x.pk, x.payload, x.sig));
                });
                f.line(json!({"type": "load", "at": at, "seconds": secs}));
            }
            Step::Probe {
                epoch,
                throttling: t,
                rested,
            } => {
                let mut list = probes();
                rng.shuffle(&mut list);
                for q in list {
                    set_power_throttling(throttling(&t));
                    probe(
                        &q,
                        epoch,
                        &l,
                        &support,
                        &pools,
                        hz,
                        scratch,
                        (t0, &t),
                        rested,
                        f,
                    );
                }
            }
            Step::Run {
                epoch,
                rested,
                config,
            } => {
                let pool = &pools[&(config.scheme.clone(), config.payload)];
                let o = run(&config, pool, hz, scratch);
                f.line(
                    json!({"type": "run", "epoch": epoch, "at": at, "position": epoch,
                    "config": config, "outcome": o}),
                );
                if rested {
                    rest(o.cpu_s);
                }
            }
        }
    }
    set_power_throttling(None);
}

#[allow(clippy::too_many_arguments)]
fn probe(
    q: &Probe,
    epoch: usize,
    l: &Layout,
    support: &[usize],
    pools: &HashMap<(String, usize), Vec<Tx>>,
    hz: f64,
    scratch: &std::path::Path,
    (t0, throttle): (Instant, &str),
    rested: bool,
    f: &mut Out,
) {
    let (at, cpu) = (t0.elapsed().as_secs_f64(), process_cpu_seconds());
    let classes = |p: usize, e: usize, secs: f64, body: &(dyn Fn(usize, usize) + Sync)| {
        let cpus = [&l.workers_p[..p], &l.workers_e[..e]].concat();
        let t = together(&cpus, support, secs, body);
        // Harmonic mean of the per-core times: the reciprocal of the mean rate.
        let mean = |t: &[f64]| {
            (!t.is_empty()).then(|| t.len() as f64 / t.iter().map(|x| hz / x).sum::<f64>())
        };
        (mean(&t[..p]), mean(&t[p..]))
    };
    let mut line = match *q {
        Probe::Service {
            scheme,
            verifier,
            payload,
            p,
            e,
        } => {
            let s = &schemes()[scheme];
            let pool = &pools[&(s.name.to_string(), payload)];
            let v = s.verifiers[verifier].1;
            let (a, b) = classes(p, e, PROBE_SECS, &|w, i| {
                let tx = &pool[(w * 61 + i) % POOL];
                let ok = parse_tx(&tx.bytes).is_some_and(|x| v(x.pk, x.payload, x.sig));
                assert_eq!(black_box(ok), tx.valid);
            });
            json!({"probe": "service", "scheme": s.name, "verifier": verifier, "payload": payload,
                "p": p, "e": e, "seconds_p": a, "seconds_e": b})
        }
        Probe::Clock { p, e } => {
            let (a, b) = classes(p, e, PROBE_SECS, &|_, _| {
                black_box(estimate_core_ghz(hz));
            });
            json!({"probe": "clock", "p": p, "e": e, "seconds_p": a, "seconds_e": b})
        }
        Probe::Transport { payload } => {
            let c: Config = serde_json::from_value(json!({"id": "transport", "scheme": "ed25519",
                "verifier": 2, "payload": payload, "block": 512, "p": 1, "e": 0, "secs": 0.08,
                "throttling": throttle}))
            .unwrap();
            let o = run(&c, &pools[&("ed25519".to_string(), payload)], hz, scratch);
            let n = o.transactions as f64;
            json!({"probe": "transport", "bytes": o.wire_bytes, "copy_s": o.source_busy_s / n,
                "record_s": o.recorder_busy_s / n})
        }
        Probe::Write {
            durable,
            kib,
            count,
        } => {
            let data = vec![0x5au8; kib << 10];
            let secs = std::thread::scope(|s| {
                s.spawn(|| {
                    assert!(pin(l.writer));
                    let mut file = std::fs::OpenOptions::new()
                        .create(true)
                        .write(true)
                        .truncate(false)
                        .open(scratch)
                        .unwrap();
                    let mut sum = 0.0;
                    for i in 0..count + 1 {
                        let a = begin();
                        file.write_all(&data).unwrap();
                        if durable {
                            file.sync_data().unwrap();
                        }
                        if i > 0 {
                            sum += (begin() - a) as f64 / hz;
                        }
                    }
                    sum / count as f64
                })
                .join()
                .unwrap()
            });
            json!({"probe": "write", "durable": durable, "bytes": kib << 10, "seconds": secs})
        }
    };
    line["type"] = json!("probe");
    line["epoch"] = json!(epoch);
    line["at"] = json!(at);
    line["cost_s"] = json!(t0.elapsed().as_secs_f64() - at);
    f.line(line);
    if rested {
        rest(process_cpu_seconds() - cpu);
    }
}

/// One timed run of a worker loop. `batched` = first-version structure, else persistent workers.
/// Both call the same verifier on the same transactions; only structure and placement differ.
fn loops(
    batched: bool,
    cpus: &Option<Vec<usize>>,
    threads: usize,
    v: Verifier,
    txs: &[Tx],
    secs: f64,
) -> f64 {
    let work = |w: usize, i: usize| {
        let tx = parse_tx(&txs[(w * 61 + i) % txs.len()].bytes).unwrap();
        assert!(black_box(v(tx.pk, tx.payload, tx.sig)));
    };
    let place = |w: usize| {
        if let Some(c) = cpus {
            assert!(pin(c[w]));
        }
    };
    let start = Instant::now();
    let done: u64 = if batched {
        let results = Mutex::new(Vec::new());
        let mut done = 0u64;
        while start.elapsed().as_secs_f64() < secs {
            std::thread::scope(|s| {
                for w in 0..threads {
                    let (results, work, place) = (&results, &work, &place);
                    s.spawn(move || {
                        place(w);
                        for i in 0..100 {
                            let t = Instant::now();
                            work(w, i);
                            results.lock().unwrap().push((true, t.elapsed().as_nanos()));
                        }
                    });
                }
            });
            done += 100 * threads as u64;
        }
        done
    } else {
        let stop = AtomicBool::new(false);
        std::thread::scope(|s| {
            let hs: Vec<_> = (0..threads)
                .map(|w| {
                    let (stop, work, place) = (&stop, &work, &place);
                    s.spawn(move || {
                        place(w);
                        let mut i = 0;
                        while !stop.load(Relaxed) {
                            work(w, i);
                            i += 1;
                        }
                        i as u64
                    })
                })
                .collect();
            std::thread::sleep(Duration::from_secs_f64(secs));
            stop.store(true, Relaxed);
            hs.into_iter().map(|h| h.join().unwrap()).sum()
        })
    };
    done as f64 / start.elapsed().as_secs_f64()
}

fn factorial(rng: &mut Rng, hz: f64, f: &mut Out) {
    let _ = hz;
    let order: Vec<usize> = scaling_order().iter().map(|c| c.id).collect();
    let topo = topology();
    let class = |k: CoreClass| -> Vec<usize> {
        topo.iter()
            .filter(|c| c.class == k && c.smt == 0)
            .map(|c| c.id)
            .collect()
    };
    let (ps, es) = (class(CoreClass::P), class(CoreClass::E));
    let s = scheme("falcon-512");
    let mut sets: HashMap<(usize, usize), Vec<Tx>> = HashMap::new();
    for payload in [32usize, 4096] {
        let many: Vec<Tx> = s
            .transactions(POOL, payload, rng.next_u64())
            .into_iter()
            .filter(|t| t.valid)
            .take(256)
            .collect();
        let one = s.transactions(1, payload, rng.next_u64());
        sets.insert((payload, 256), many);
        sets.insert((payload, 1), one);
    }
    // (block, threads, batched, placement, distinct, throttling off, verifier, payload)
    type Cell = (
        &'static str,
        usize,
        bool,
        &'static str,
        usize,
        bool,
        usize,
        usize,
    );
    let mut cells: Vec<Cell> = Vec::new();
    for batched in [true, false] {
        for place in ["os", "all"] {
            for distinct in [1, 256] {
                for off in [false, true] {
                    for threads in [6, 22] {
                        cells.push(("main", threads, batched, place, distinct, off, 1, 32));
                    }
                }
            }
            // Library and message size, throttling off, diverse inputs.
            for verifier in [0, 1] {
                for payload in [32, 4096] {
                    cells.push(("backend", 22, batched, place, 256, true, verifier, payload));
                }
            }
        }
        // Core type at equal thread count.
        for place in ["os", "P", "E"] {
            cells.push(("core", 6, batched, place, 256, true, 1, 32));
        }
    }
    cells.push(("original", 6, true, "os", 1, false, 1, 32));
    cells.push(("original", 22, true, "os", 1, false, 1, 32));
    rng.shuffle(&mut cells);
    let msg = vec![0x42u8; 32];
    // One unrecorded run so that the first cell does not carry the process start-up.
    loops(false, &None, 22, s.verifiers[1].1, &sets[&(32, 256)], 0.3);
    for (block, threads, batched, place, distinct, off, verifier, payload) in cells {
        let threads = threads.min(order.len());
        let cpus = match place {
            "all" => Some(order[..threads].to_vec()),
            "P" => Some(ps[..threads.min(ps.len())].to_vec()),
            "E" => Some(es[..threads.min(es.len())].to_vec()),
            _ => None,
        };
        set_power_throttling(if off { Some(false) } else { None });
        let t = std::time::Instant::now();
        let ops = if block == "original" {
            harness_v0::concurrent::<FalconPornin512>(
                threads,
                threads * 12_000,
                threads * 100,
                &msg,
            )
        } else {
            let txs = &sets[&(payload, distinct)];
            loops(batched, &cpus, threads, s.verifiers[verifier].1, txs, 0.4)
        };
        set_power_throttling(None);
        // Same rest rule as the pipeline runs, so that no cell inherits the heat of the previous one.
        rest(t.elapsed().as_secs_f64() * threads as f64);
        f.line(
            json!({"type": "cell", "block": block, "threads": threads, "batched": batched,
            "placement": place, "distinct": distinct, "throttling_off": off,
            "library": s.verifiers[verifier].0, "payload": payload, "ops_per_s": ops}),
        );
    }
}
