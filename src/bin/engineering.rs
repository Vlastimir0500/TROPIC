//! Paired comparisons of the first-version harness (v0) with the current one (v1).
//! Within each repetition the two variants run in random order.
//!
//! engineering --out FILE [--reps 15]
use pqcbench::{harness::*, harness_v0, platform::*, schemes::*, workload::Rng};
use serde_json::json;
use std::hint::black_box;
use std::io::Write;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

type Subject = FalconPornin512; // the fastest verification, hence the hardest on the harness

fn v1_concurrent(b: &Runner<Subject>, threads: usize, secs: f64, cpus: Option<&[usize]>) -> f64 {
    let stop = AtomicBool::new(false);
    std::thread::scope(|s| {
        let t0 = Instant::now();
        let hs: Vec<_> = (0..threads)
            .map(|t| {
                let (stop, cpu) = (&stop, cpus.map(|c| c[t]));
                s.spawn(move || {
                    if let Some(c) = cpu {
                        assert!(pin(c));
                    }
                    b.verify_until(stop, t * 37)
                })
            })
            .collect();
        std::thread::sleep(Duration::from_secs_f64(secs));
        stop.store(true, Ordering::Relaxed);
        let n: u64 = hs.into_iter().map(|h| h.join().unwrap()).sum();
        n as f64 / t0.elapsed().as_secs_f64()
    })
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str| {
        args.iter()
            .position(|a| a == k)
            .and_then(|i| args.get(i + 1).cloned())
    };
    let reps: usize = get("--reps").map_or(15, |s| s.parse().unwrap());
    let mut f = std::fs::File::create(get("--out").expect("--out")).unwrap();
    let mut rng = Rng(20_261_220);
    let mut emit = |exp: &str, rep: usize, variant: &str, metric: &str, value: f64| {
        writeln!(
            f,
            "{}",
            json!({"type": "ab", "experiment": exp, "rep": rep,
            "variant": variant, "metric": metric, "value": value})
        )
        .unwrap();
    };
    let tsc_hz = calibrate_tsc();

    // 1. Concurrent verification, changing one factor at a time:
    //    v0           threads per batch, shared mutex, one repeated signature, OS placement
    //    v1_same      persistent workers and private counters, still one repeated signature
    //    v1_noeco     v1_same with execution-speed throttling (EcoQoS) disabled
    //    v1_pinned    v1_same plus one thread per core in scaling order
    //    v1_diverse   v1_pinned plus 256 distinct signatures (the reported configuration)
    let mut one = Runner::<Subject>::default();
    one.prepare(32, 7, 1);
    let mut many = Runner::<Subject>::default();
    many.prepare(32, 7, DEFAULT_POOL);
    let order_cpus: Vec<usize> = scaling_order().iter().map(|c| c.id).collect();
    let msg = vec![0x42u8; 32];
    for threads in [6usize, 22] {
        let threads = threads.min(order_cpus.len());
        let name = format!("concurrent_{threads}");
        for rep in 0..=reps {
            let mut order = ["v0", "v1_same", "v1_noeco", "v1_pinned", "v1_diverse"];
            rng.shuffle(&mut order);
            for v in order {
                let ops = match v {
                    "v0" => harness_v0::concurrent::<Subject>(
                        threads,
                        threads * 12_000,
                        threads * 100,
                        &msg,
                    ),
                    "v1_same" => v1_concurrent(&one, threads, 0.4, None),
                    "v1_noeco" => {
                        set_power_throttling(Some(false));
                        let r = v1_concurrent(&one, threads, 0.4, None);
                        set_power_throttling(None);
                        r
                    }
                    "v1_pinned" => v1_concurrent(&one, threads, 0.4, Some(&order_cpus)),
                    _ => v1_concurrent(&many, threads, 0.4, Some(&order_cpus)),
                };
                if rep > 0 {
                    emit(&name, rep, v, "ops_per_s", ops); // repetition 0 is warm-up
                }
            }
        }
    }

    // 2. Cost and resolution of one empty timed region.
    pin(pick_cpu(CoreClass::P)
        .or_else(|| pick_cpu(CoreClass::Uniform))
        .unwrap());
    raise_priority();
    const N: usize = 100_000;
    for rep in 1..=reps {
        let t = Instant::now();
        let mut smallest = u128::MAX;
        for _ in 0..N {
            let a = Instant::now();
            let d = a.elapsed().as_nanos();
            if d > 0 {
                smallest = smallest.min(d);
            }
        }
        emit(
            "timer",
            rep,
            "v0",
            "cost_ns",
            t.elapsed().as_nanos() as f64 / N as f64,
        );
        emit("timer", rep, "v0", "resolution_ns", smallest as f64);
        let t = Instant::now();
        let mut smallest = u64::MAX;
        for _ in 0..N {
            let a = begin();
            smallest = smallest.min(black_box(end() - a));
        }
        emit(
            "timer",
            rep,
            "v1",
            "cost_ns",
            t.elapsed().as_nanos() as f64 / N as f64,
        );
        // One tick is the granularity; the fences set the minimum measurable interval.
        emit("timer", rep, "v1", "resolution_ns", 1e9 / tsc_hz);
        emit(
            "timer",
            rep,
            "v1",
            "minimum_interval_ns",
            smallest as f64 / tsc_hz * 1e9,
        );
    }

    // 3. Writing 100 000 samples: pretty-printed floats against compact integer ticks.
    let ticks: Vec<u64> = (0..100_000)
        .map(|_| 20_000 + rng.next_u64() % 90_000)
        .collect();
    let floats: Vec<f64> = ticks.iter().map(|&t| (t * 100) as f64).collect();
    for rep in 1..=reps {
        let t = Instant::now();
        let a = serde_json::to_string_pretty(&floats).unwrap();
        emit(
            "output",
            rep,
            "v0",
            "time_ms",
            t.elapsed().as_secs_f64() * 1e3,
        );
        emit(
            "output",
            rep,
            "v0",
            "bytes_per_sample",
            a.len() as f64 / 1e5,
        );
        let t = Instant::now();
        let a = serde_json::to_string(&ticks).unwrap();
        emit(
            "output",
            rep,
            "v1",
            "time_ms",
            t.elapsed().as_secs_f64() * 1e3,
        );
        emit(
            "output",
            rep,
            "v1",
            "bytes_per_sample",
            a.len() as f64 / 1e5,
        );
    }

    // 4. Fresh output vector per signature (v0) against a reused buffer (v1), largest lattice signature.
    let k = MlDsa87Libcrux::encode_keys(&MlDsa87Libcrux::generate());
    let mut sk = MlDsa87Libcrux::decode_sk(&k.sk, &k.pk).unwrap();
    let sig = MlDsa87Libcrux::sign(&mut sk, b"x");
    let mut buf = Vec::with_capacity(8192);
    for rep in 1..=reps {
        let mut order = ["v0", "v1"];
        rng.shuffle(&mut order);
        for v in order {
            let t0 = begin();
            for _ in 0..20_000 {
                if v == "v0" {
                    let mut out = Vec::new();
                    MlDsa87Libcrux::encode_sig(black_box(&sig), &mut out);
                    black_box(&out);
                } else {
                    buf.clear();
                    MlDsa87Libcrux::encode_sig(black_box(&sig), &mut buf);
                    black_box(&buf);
                }
            }
            emit(
                "sig_buffer",
                rep,
                v,
                "ns_per_op",
                (end() - t0) as f64 / tsc_hz * 1e9 / 20_000.0,
            );
        }
    }
}
