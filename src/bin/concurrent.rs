//! Concurrent verification throughput from encoded bytes.
//!
//! concurrent --out FILE --run N --seed S [--secs 0.4] [--threads 1,2,4] [--imps a:b]
//!            [--placement pinned|os]
use pqcbench::{harness::*, platform::*, workload::Rng};
use serde_json::json;
use std::io::Write;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Barrier;
use std::time::{Duration, Instant};

struct Outcome {
    ops: Vec<u64>,
    wall: f64,
    cpu: f64,
}

/// Every worker owns its counter; the only shared writes are the two stop flags.
fn run(
    b: &(dyn Bench + Send + Sync),
    cpus: Option<&[usize]>,
    threads: usize,
    secs: f64,
) -> Outcome {
    let (warm, stop) = (AtomicBool::new(false), AtomicBool::new(false));
    let (ready, go) = (Barrier::new(threads + 1), Barrier::new(threads + 1));
    std::thread::scope(|s| {
        let hs: Vec<_> = (0..threads)
            .map(|t| {
                let (warm, stop, ready, go) = (&warm, &stop, &ready, &go);
                let cpu = cpus.map(|c| c[t]);
                s.spawn(move || {
                    if let Some(c) = cpu {
                        assert!(pin(c), "affinity");
                    }
                    ready.wait();
                    b.verify_until(warm, t * 37);
                    go.wait();
                    b.verify_until(stop, t * 37)
                })
            })
            .collect();
        ready.wait();
        std::thread::sleep(Duration::from_secs_f64(secs / 4.0));
        warm.store(true, Ordering::Relaxed);
        go.wait();
        let (t0, c0) = (Instant::now(), process_cpu_seconds());
        std::thread::sleep(Duration::from_secs_f64(secs));
        stop.store(true, Ordering::Relaxed);
        let ops = hs.into_iter().map(|h| h.join().expect("worker")).collect();
        // Workers finish the operation in flight, so wall time is taken after the join.
        Outcome {
            ops,
            wall: t0.elapsed().as_secs_f64(),
            cpu: process_cpu_seconds() - c0,
        }
    })
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str| {
        args.iter()
            .position(|a| a == k)
            .and_then(|i| args.get(i + 1).cloned())
    };
    let seed: u64 = get("--seed").map_or(1, |s| s.parse().unwrap());
    let run_id: u32 = get("--run").map_or(0, |s| s.parse().unwrap());
    let secs: f64 = get("--secs").map_or(0.4, |s| s.parse().unwrap());
    let order: Vec<usize> = scaling_order().iter().map(|c| c.id).collect();
    let threads: Vec<usize> = get("--threads").map_or_else(
        || vec![1, 2, 4, 6, 8, 11, 14, 16, 22],
        |s| s.split(',').map(|x| x.parse().unwrap()).collect(),
    );
    let imps: Vec<String> = get("--imps")
        .expect("--imps")
        .split(',')
        .map(str::to_owned)
        .collect();
    let pinned = get("--placement").is_none_or(|p| p == "pinned");
    let mut f =
        std::io::BufWriter::new(std::fs::File::create(get("--out").expect("--out")).unwrap());
    let unthrottled = set_power_throttling(Some(false));
    let mut rng = Rng(seed);
    let mut benches: Vec<_> = all()
        .into_iter()
        .filter(|b| imps.contains(&format!("{}:{}", b.info().alg, b.info().imp)))
        .collect();
    assert_eq!(
        benches.len(),
        imps.len(),
        "unknown implementation in --imps"
    );
    for b in benches.iter_mut() {
        b.prepare(32, rng.next_u64(), DEFAULT_POOL);
    }
    writeln!(
        f,
        "{}",
        json!({"type": "header", "schema": 1, "run": run_id, "seed": seed, "secs": secs,
        "placement": if pinned { "pinned" } else { "os" }, "throttling_disabled": unthrottled, "scaling_order": scaling_order()})
    )
    .unwrap();
    let mut cells: Vec<(usize, usize)> = (0..benches.len())
        .flat_map(|i| {
            threads
                .iter()
                .filter(|&&t| t <= order.len())
                .map(move |&t| (i, t))
        })
        .collect();
    rng.shuffle(&mut cells);
    for (i, t) in cells {
        let o = run(benches[i].as_ref(), pinned.then_some(&order[..]), t, secs);
        let info = benches[i].info();
        writeln!(f, "{}", json!({"type": "concurrent", "alg": info.alg, "imp": info.imp, "threads": t,
            "placement": if pinned { "pinned" } else { "os" }, "wall_s": o.wall, "cpu_s": o.cpu, "ops": o.ops})).unwrap();
    }
}
