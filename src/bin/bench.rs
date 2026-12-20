//! One process-level benchmark run. Writes JSON lines: a header, then one record per cell.
//!
//! bench --out FILE --run N --seed S [--core P|E|LpE|none] [--imps a:b,c:d] [--ops x,y]
//!       [--msg 32] [--sweep] [--components] [--budget-ms 300] [--pool 256] [--sizes] [--tag TEXT]
use pqcbench::{harness::*, platform::*, schemes::os_random, workload::Rng};
use serde_json::json;
use std::io::Write;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const SWEEP: [usize; 7] = [32, 128, 256, 1024, 4096, 16384, 65536];

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str| {
        args.iter()
            .position(|a| a == k)
            .and_then(|i| args.get(i + 1).cloned())
    };
    let has = |k: &str| args.iter().any(|a| a == k);
    let seed: u64 = get("--seed").map_or(1, |s| s.parse().expect("--seed"));
    let run: u32 = get("--run").map_or(0, |s| s.parse().expect("--run"));
    let msg_len: usize = get("--msg").map_or(32, |s| s.parse().expect("--msg"));
    let budget_ms: u64 = get("--budget-ms").map_or(300, |s| s.parse().expect("--budget-ms"));
    let pool: usize = get("--pool").map_or(DEFAULT_POOL, |s| s.parse().expect("--pool"));
    let class = match get("--core").as_deref() {
        None | Some("P") => Some(CoreClass::P),
        Some("E") => Some(CoreClass::E),
        Some("LpE") => Some(CoreClass::LpE),
        Some("none") => None,
        Some(o) => panic!("unknown core class {o}"),
    };
    let imps = get("--imps").map(|s| s.split(',').map(str::to_owned).collect::<Vec<_>>());
    let ops: Vec<Op> = match get("--ops") {
        Some(s) => s
            .split(',')
            .map(|o| serde_json::from_value(json!(o)).expect("unknown op"))
            .collect(),
        None => MAIN_OPS.to_vec(),
    };

    // On a machine without distinct core classes fall back to any core.
    let cpu = class.map(|c| {
        pick_cpu(c)
            .or_else(|| pick_cpu(CoreClass::Uniform))
            .expect("no core of the requested class")
    });
    if let Some(c) = cpu {
        assert!(pin(c), "could not set thread affinity");
    }
    // `--core none` reproduces an uncontrolled run: OS placement, normal priority and the
    // system's own power-throttling decision. Otherwise all three are controlled.
    let (raised, unthrottled) = if class.is_some() {
        (raise_priority(), set_power_throttling(Some(false)))
    } else {
        (false, false)
    };
    let tsc_hz = calibrate_tsc();

    let out = get("--out").expect("--out is required");
    let mut f = std::io::BufWriter::new(std::fs::File::create(&out).expect("create output"));
    let started = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs();
    let mut emit = |v: serde_json::Value| writeln!(f, "{v}").expect("write output");
    emit(json!({
        "type": "header", "schema": 1, "run": run, "seed": seed, "started_unix": started,
        "tag": get("--tag"), "os": std::env::consts::OS, "arch": std::env::consts::ARCH,
        "tsc_hz": tsc_hz, "timer_overhead_ticks": timer_overhead_ticks(),
        "pinned_cpu": cpu, "core_class": class, "high_priority": raised, "throttling_disabled": unthrottled,
        "budget_ms": budget_ms, "pool": pool, "args": args, "debug_assertions": cfg!(debug_assertions),
        "topology": topology(),
    }));

    let mut benches: Vec<_> = all()
        .into_iter()
        .filter(|b| {
            let i = b.info();
            imps.as_ref().is_none_or(|l| {
                l.iter()
                    .any(|s| s == i.alg || *s == format!("{}:{}", i.alg, i.imp))
            })
        })
        .collect();
    assert!(!benches.is_empty(), "no implementation matches --imps");

    let budget = Budget {
        max_samples: 1000,
        min_samples: 10,
        max_time: Duration::from_millis(budget_ms),
        warmup_time: Duration::from_millis(budget_ms / 10),
    };
    let mut rng = Rng(seed);
    let mut seq = 0u32;
    let mut lens = vec![msg_len];
    if has("--sweep") {
        lens = SWEEP.to_vec();
    }
    rng.shuffle(&mut lens);
    for len in lens {
        for b in benches.iter_mut() {
            b.prepare(len, rng.next_u64(), pool);
        }
        let mut cells: Vec<(usize, Op)> = (0..benches.len())
            .flat_map(|i| {
                ops.iter()
                    .copied()
                    .chain(if has("--components") {
                        COMPONENT_OPS.to_vec()
                    } else {
                        vec![]
                    })
                    .map(move |o| (i, o))
            })
            .collect();
        rng.shuffle(&mut cells);
        for (i, op) in cells {
            let info = benches[i].info();
            let ghz_pre = estimate_core_ghz(tsc_hz);
            let s = benches[i].measure(op, &budget);
            let ghz_post = estimate_core_ghz(tsc_hz);
            emit(
                json!({"type": "cell", "seq": seq, "alg": info.alg, "imp": info.imp, "op": op,
                "msg_len": len, "batch": s.batch, "warmup_ops": s.warmup_ops,
                "ghz_pre": ghz_pre, "ghz_post": ghz_post, "cpu": current_cpu(), "distinct_inputs": benches[i].distinct_inputs(), "ticks": s.ticks}),
            );
            seq += 1;
        }
    }
    if has("--components") {
        shared_components(&mut emit, &budget);
    }
    if has("--sizes") {
        for b in &benches {
            let i = b.info();
            let n = if i.alg.contains("slh") { 5 } else { 200 };
            let s = b.sizes(n, rng.next_u64());
            emit(json!({"type": "sizes", "info": i, "pk": s.pk, "sk": s.sk, "sig": s.sig}));
        }
    }
}

/// Costs that are not specific to one scheme: hashing, randomness and an FFI round trip.
fn shared_components(emit: &mut impl FnMut(serde_json::Value), budget: &Budget) {
    use sha2::Digest;
    use std::hint::black_box;
    let mut go = |name: &str, len: usize, f: &mut dyn FnMut()| {
        // Keep each batch near 10-100 us whatever the input length.
        let batch = (200 * 64 / len.max(64)).max(1) as u32;
        let n = budget.max_samples.min(300);
        let mut ticks = Vec::with_capacity(n);
        for i in 0..n + 50 {
            let t0 = begin();
            for _ in 0..batch {
                f();
            }
            let t = end() - t0;
            if i >= 50 {
                ticks.push(t);
            }
        }
        emit(
            json!({"type": "component", "name": name, "len": len, "batch": batch, "ticks": ticks}),
        );
    };
    for len in SWEEP {
        let m = Rng(len as u64).bytes(len);
        go("sha256", len, &mut || {
            black_box(sha2::Sha256::digest(black_box(&m)));
        });
        go("sha512", len, &mut || {
            black_box(sha2::Sha512::digest(black_box(&m)));
        });
        go("sha3_256", len, &mut || {
            black_box(sha3::Sha3_256::digest(black_box(&m)));
        });
    }
    go("os_random_32", 32, &mut || {
        black_box(os_random::<32>());
    });
    go("os_random_40", 40, &mut || {
        black_box(os_random::<40>());
    });
    // A C function that returns immediately for an invalid length: call overhead only.
    go("ffi_call", 0, &mut || {
        // SAFETY: the library rejects the zero-length signature before dereferencing pointers.
        let b = [0u8; 1];
        black_box(unsafe {
            pqcbench::schemes::mldsa_ffi::clean44_verify(b.as_ptr(), 0, b.as_ptr(), 0, b.as_ptr())
        });
    });
    go("empty_loop", 0, &mut || {
        black_box(());
    });
}
