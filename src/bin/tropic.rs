//! TROPIC experiments. One process is one replicate: every configuration of a design once, in an
//! order drawn from the seed. Output is JSON Lines.
//!
//!   tropic run       --design configs.jsonl --seed N --out FILE
//!   tropic calibrate --seed N --out FILE      isolated components; no pipeline is run
//!   tropic factorial --seed N --out FILE      worker design x placement x inputs x throttling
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
    f.line(json!({"type": "header", "command": args[0], "seed": seed, "tsc_hz": hz,
        "pool": POOL, "window": WINDOW, "buffers": BUFFERS,
        "logical_cpus": topology().len()}));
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
            run_design(&design, &mut rng, hz, &out.with_extension("scratch"), &mut f);
        }
        "calibrate" => calibrate(&mut rng, hz, &out.with_extension("scratch"), &mut f),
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
    }
}

/// Run `body(i)` on every listed CPU at once for `secs`; returns (ticks per iteration) per CPU.
fn together(cpus: &[usize], secs: f64, body: impl Fn(usize, usize) + Sync) -> Vec<f64> {
    let (stop, ready) = (AtomicBool::new(false), AtomicU32::new(0));
    std::thread::scope(|s| {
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
                    (end() - t) as f64 / (i - first) as f64
                })
            })
            .collect();
        std::thread::sleep(Duration::from_secs_f64(secs));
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
                    jobs.push((s, payload, verifier, class, n));
                }
            }
        }
    }
    rng.shuffle(&mut jobs);
    let mut pools: HashMap<(usize, usize), Vec<Tx>> = HashMap::new();
    for (s, payload, verifier, class, n) in jobs {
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
        let t = together(cpus, 0.2, |w, i| {
            let tx = &pool[(w * 61 + i) % POOL];
            let ok = parse_tx(&tx.bytes).is_some_and(|x| v(x.pk, x.payload, x.sig));
            assert_eq!(black_box(ok), tx.valid);
        });
        let rate: f64 = t.iter().map(|t| hz / t).sum();
        f.line(json!({"type": "service", "scheme": sch.name, "verifier": verifier,
            "library": sch.verifiers[verifier].0, "payload": payload, "class": class,
            "workers": n, "seconds": n as f64 / rate}));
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
        f.line(json!({"type": "transport", "bytes": o.wire_bytes, "copy_s": o.source_busy_s / n,
            "record_s": o.recorder_busy_s / n, "interval_s": 1.0 / o.tps}));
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
        f.line(json!({"type": "write", "durable": durable, "bytes": kib << 10,
            "median_s": median(&secs), "mean_s": secs.iter().sum::<f64>() / secs.len() as f64,
            "writes": count}));
    }
    set_power_throttling(None);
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
    type Cell = (&'static str, usize, bool, &'static str, usize, bool, usize, usize);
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
        f.line(json!({"type": "cell", "block": block, "threads": threads, "batched": batched,
            "placement": place, "distinct": distinct, "throttling_off": off,
            "library": s.verifiers[verifier].0, "payload": payload, "ops_per_s": ops}));
    }
}
