//! Statistics, units, cost model, wire format, output schema and regressions for
//! every corrected framework bug (numbering follows reports/BUG_REPORT.md).
use pqcbench::{harness::*, model::*, platform::*, schemes::*, stats::*, units::*, workload::*};
use serde_json::Value;
use std::process::Command;

fn close(a: f64, b: f64, tol: f64) {
    assert!((a - b).abs() <= tol * b.abs().max(1e-12), "{a} != {b}");
}

// ---------------------------------------------------------------- statistics

#[test]
fn descriptive_statistics_match_hand_calculation() {
    let x = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0];
    close(mean(&x), 5.0, 1e-12);
    close(std_dev(&x), (32.0f64 / 7.0).sqrt(), 1e-12);
    close(median(&x), 4.5, 1e-12);
    // Hyndman-Fan type 7: h = 7 * 0.95 = 6.65, between 7 and 9.
    close(quantile_sorted(&x, 0.95), 7.0 + 0.65 * 2.0, 1e-12);
    assert_eq!(
        (quantile_sorted(&x, 0.0), quantile_sorted(&x, 1.0)),
        (2.0, 9.0)
    );
    assert!(std_dev(&[1.0]).is_nan());
}

#[test]
fn t_critical_values_match_published_tables() {
    for (df, t) in [
        (1, 12.7062),
        (2, 4.30265),
        (4, 2.77645),
        (9, 2.26216),
        (14, 2.14479),
        (29, 2.04523),
        (120, 1.97993),
    ] {
        close(t95(df), t, 5e-6);
    }
}

#[test]
fn run_interval_matches_worked_example() {
    // mean 10, sd 1, n 5: half-width 2.77645 / sqrt(5) * sqrt(2.5) for 8..12
    let i = run_interval(&[8.0, 9.0, 10.0, 11.0, 12.0]);
    close(i.estimate, 10.0, 1e-12);
    close(i.hi - 10.0, 2.776_445 * (2.5f64 / 5.0).sqrt(), 1e-6);
}

#[test]
fn paired_ratio_is_exact_for_constant_ratio_and_antisymmetric() {
    let b = [1.0, 2.0, 3.5, 7.0];
    let a: Vec<f64> = b.iter().map(|x| 3.0 * x).collect();
    let r = paired_ratio(&a, &b);
    close(r.estimate, 3.0, 1e-12);
    close(r.lo, 3.0, 1e-9);
    let (p, q) = (
        paired_ratio(&[1.0, 2.0, 4.0], &[2.0, 2.5, 3.0]),
        paired_ratio(&[2.0, 2.5, 3.0], &[1.0, 2.0, 4.0]),
    );
    close(p.estimate * q.estimate, 1.0, 1e-12);
    close(p.lo * q.hi, 1.0, 1e-9);
}

#[test]
fn percentiles_need_enough_observations() {
    let v: Vec<f64> = (0..999).map(f64::from).collect();
    assert!(supported_quantile(&v, 0.99).is_none());
    let v: Vec<f64> = (0..1000).map(f64::from).collect();
    assert!(supported_quantile(&v, 0.99).is_some());
    assert!(
        supported_quantile(&v[..199], 0.95).is_none()
            && supported_quantile(&v[..200], 0.95).is_some()
    );
}

// ---------------------------------------------------------------- units

#[test]
fn unit_conversions() {
    close(ticks_to_us(3_000.0, 3e9), 1.0, 1e-12);
    close(bytes_to_gb(5e9), 5.0, 1e-12);
    close(bytes_per_s_to_mbit_per_s(125_000.0), 1.0, 1e-12);
    close(per_second(50.0), 20_000.0, 1e-12);
    assert_eq!(SECONDS_PER_DAY, 24.0 * 60.0 * 60.0);
}

// ---------------------------------------------------------------- cost model

fn cfg() -> Config {
    serde_json::from_str(
        &std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/config/model.json"))
            .unwrap(),
    )
    .unwrap()
}
fn toy() -> Scheme {
    Scheme {
        alg: "toy".into(),
        imp: "toy".into(),
        pk: 100.0,
        sig: 50.0,
        verify_us: 20.0,
    }
}

#[test]
fn inline_projection_matches_hand_calculation() {
    // 2 signatures of 150 B each, 200 B payload, 1000 tx/s.
    let w = Workload {
        mode: KeyMode::Inline,
        tps: 1000.0,
        payload: 200.0,
        sigs_per_tx: 2.0,
        new_fraction: 0.5,
    };
    let p = project(&toy(), &w, &cfg());
    close(p.auth_bytes_per_tx, 300.0, 1e-12);
    close(p.tx_bytes, 500.0, 1e-12);
    close(p.auth_share, 0.6, 1e-12);
    close(p.total_mbit_s, 4.0, 1e-12); // 500 B * 1000 / s = 4 Mbit/s
    close(p.chain_gb_day, 43.2, 1e-12); // 500 kB/s * 86 400 s
    close(p.chain_gb_year, 43.2 * 365.0, 1e-12);
    close(p.verify_core_seconds_per_s, 0.04, 1e-12); // 2000 * 20 us
    assert_eq!(p.cores_required, 1.0);
    assert_eq!(p.state_gb_day, 0.0);
}

#[test]
fn registered_projection_charges_key_reference_and_state() {
    let c = cfg();
    assert_eq!(
        (
            c.reference_bytes,
            c.registration_overhead_bytes,
            c.state_entry_overhead_bytes
        ),
        (20.0, 8.0, 28.0)
    );
    let w = Workload {
        mode: KeyMode::Registered,
        tps: 10.0,
        payload: 0.0,
        sigs_per_tx: 1.0,
        new_fraction: 0.25,
    };
    // 50 + 0.25 * 108 + 0.75 * 20 = 92
    close(auth_bytes(&toy(), &w, &c), 92.0, 1e-12);
    // 0.25 * (100 + 28) = 32 B of state per transaction
    close(state_bytes_per_tx(&toy(), &w, &c), 32.0, 1e-12);
    close(
        project(&toy(), &w, &c).state_gb_day,
        32.0 * 10.0 * 86_400.0 / 1e9,
        1e-12,
    );
}

#[test]
fn registration_is_never_free_and_break_even_is_consistent() {
    let c = cfg();
    assert!(
        amortised_key_bytes(100.0, 1.0, &c) > 100.0,
        "a single use costs more than inline"
    );
    for pk in [32.0, 33.0, 897.0, 1312.0, 2592.0] {
        for state in [false, true] {
            let n = break_even_signatures(pk, &c, state).unwrap() as f64;
            let extra = if state {
                pk + c.state_entry_overhead_bytes
            } else {
                0.0
            };
            let total = |n: f64| amortised_key_bytes(pk, n, &c) * n + extra;
            assert!(total(n) < n * pk, "pk {pk} at n = {n}");
            assert!(
                n == 1.0 || total(n - 1.0) >= (n - 1.0) * pk,
                "pk {pk}: n - 1 should not pay off"
            );
        }
    }
    assert_eq!(break_even_signatures(20.0, &c, false), None);
    // 897 + 8 + 20 (n-1) < 897 n first holds at n = 2.
    assert_eq!(break_even_signatures(897.0, &c, false), Some(2));
}

#[test]
fn block_limits_match_hand_calculation() {
    let c = cfg();
    let w = Workload {
        mode: KeyMode::Inline,
        tps: 0.0,
        payload: 250.0,
        sigs_per_tx: 1.0,
        new_fraction: 0.0,
    };
    // 400 B per transaction: (1 000 000 - 1000) / 400 = 2497.5
    let l = block_limits(&toy(), &w, &c, 1e6, 12.0);
    assert_eq!((l.tx_by_size, l.binding), (2497.0, "bytes"));
    assert_eq!(l.tx_by_cpu, 60_000.0); // 12 s * 10 % / 20 us
    close(l.tps, 2497.0 / 12.0, 1e-12);
    let l = block_limits(&toy(), &w, &c, 32e6, 1.0);
    assert_eq!((l.tx_per_block, l.binding), (5000.0, "cpu"));
}

// ---------------------------------------------------------------- wire format and RNG

#[test]
fn transaction_round_trip_and_rejection() {
    let mut tx = vec![9; 10];
    write_tx(&mut tx, b"payload", b"key", b"signature");
    assert_eq!(tx.len(), TX_HEADER + 7 + 3 + 9);
    let v = parse_tx(&tx).unwrap();
    assert_eq!(
        (v.payload, v.pk, v.sig),
        (&b"payload"[..], &b"key"[..], &b"signature"[..])
    );
    assert!(parse_tx(&tx[..tx.len() - 1]).is_none() && parse_tx(&tx[..5]).is_none());
    tx[0] = 0xff;
    assert!(parse_tx(&tx).is_none());
}

#[test]
fn workload_rng_is_reproducible() {
    // Published SplitMix64 outputs for seed 1234567.
    let mut r = Rng(1_234_567);
    assert_eq!(
        [r.next_u64(), r.next_u64()],
        [6_457_827_717_110_365_317, 3_203_168_211_198_807_973]
    );
    let mut v: Vec<u32> = (0..100).collect();
    Rng(5).shuffle(&mut v);
    let mut w: Vec<u32> = (0..100).collect();
    Rng(5).shuffle(&mut w);
    assert_eq!(v, w);
    w.sort_unstable();
    assert_eq!(w, (0..100).collect::<Vec<_>>());
}

// ---------------------------------------------------------------- output schema

fn bench_run(extra: &[&str]) -> Vec<Value> {
    bench_run_seeded("9", extra)
}

fn bench_run_seeded(seed: &str, extra: &[&str]) -> Vec<Value> {
    let p = std::env::temp_dir().join(format!(
        "pqcbench-{}-{:?}.jsonl",
        std::process::id(),
        std::thread::current().id()
    ));
    let o = Command::new(env!("CARGO_BIN_EXE_bench"))
        .args([
            "--out",
            p.to_str().unwrap(),
            "--run",
            "3",
            "--seed",
            seed,
            "--budget-ms",
            "5",
        ])
        .args(extra)
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let t = std::fs::read_to_string(&p).unwrap();
    std::fs::remove_file(&p).unwrap();
    t.lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

#[test]
fn bench_output_schema() {
    let r = bench_run(&[
        "--imps",
        "ed25519:dalek,ml-dsa-44",
        "--ops",
        "keygen,sign,verify,verify_wire",
        "--sizes",
        "--pool",
        "8",
    ]);
    let h = &r[0];
    assert_eq!(
        (
            h["type"].as_str(),
            h["schema"].as_u64(),
            h["run"].as_u64(),
            h["seed"].as_u64()
        ),
        (Some("header"), Some(1), Some(3), Some(9))
    );
    assert!(h["tsc_hz"].as_f64().unwrap() > 1e8 && h["timer_overhead_ticks"].as_u64().unwrap() > 0);
    let cells: Vec<_> = r.iter().filter(|v| v["type"] == "cell").collect();
    // The set of ML-DSA-44 backends depends on the platform, so the count comes from the registry.
    let imps = 1 + all().iter().filter(|b| b.info().alg == "ml-dsa-44").count();
    assert!(imps >= 5);
    assert_eq!(cells.len(), imps * 4, "four operations per implementation");
    for c in &cells {
        let t = c["ticks"].as_array().unwrap();
        assert!(t.len() >= 10 && t.iter().all(|x| x.as_u64().unwrap() > 0));
        assert_eq!(c["distinct_inputs"], serde_json::json!([8, 8]));
        assert!(c["ghz_pre"].as_f64().unwrap() > 0.2 && c["ghz_post"].as_f64().unwrap() < 10.0);
        for k in ["alg", "imp", "op"] {
            assert!(c[k].is_string());
        }
    }
    let seqs: Vec<u64> = cells.iter().map(|c| c["seq"].as_u64().unwrap()).collect();
    assert_eq!(seqs, (0..cells.len() as u64).collect::<Vec<_>>());
    let z: Vec<_> = r.iter().filter(|v| v["type"] == "sizes").collect();
    assert_eq!(z.len(), imps);
    assert!(z.iter().all(|z| z["sig"].as_array().unwrap().len() == 200));
}

#[test]
fn cell_order_is_randomised_and_reproducible_from_the_seed() {
    let order = |seed: &str| -> Vec<String> {
        let args = [
            "--imps",
            "ed25519,ecdsa-p256,ecdsa-secp256k1",
            "--ops",
            "sign,verify",
            "--pool",
            "2",
        ];
        bench_run_seeded(seed, &args)[1..]
            .iter()
            .map(|c| format!("{}{}{}", c["alg"], c["imp"], c["op"]))
            .collect()
    };
    let (a, b, c) = (order("1"), order("1"), order("2"));
    assert_eq!(a, b, "same seed, same order");
    assert_ne!(
        a, c,
        "12 cells: equal orders for two seeds would be a 1 in 479 001 600 event"
    );
    let sort = |mut v: Vec<String>| {
        v.sort();
        v
    };
    assert_eq!(sort(a), sort(c), "same set of cells");
}

// ---------------------------------------------------------------- regressions

/// B1: unpinned, throttled threads on a hybrid CPU mixed core types within one cell.
#[test]
fn b1_cells_stay_on_the_pinned_core_with_throttling_disabled() {
    let r = bench_run(&["--imps", "ed25519:dalek", "--pool", "4"]);
    let cpu = r[0]["pinned_cpu"].as_u64().expect("pinned by default");
    if cfg!(windows) {
        assert_eq!(
            (
                r[0]["high_priority"].as_bool(),
                r[0]["throttling_disabled"].as_bool()
            ),
            (Some(true), Some(true))
        );
    }
    assert!(r[1..].iter().all(|c| c["cpu"].as_u64() == Some(cpu)));
    if topology().iter().any(|c| c.class == CoreClass::P) {
        let c = topology().into_iter().find(|c| c.id as u64 == cpu).unwrap();
        assert_eq!((c.class, c.smt), (CoreClass::P, 0));
    }
}

/// B2: a small input pool lets the branch predictor learn the verification.
#[test]
fn b2_default_fixture_uses_many_distinct_signatures() {
    const { assert!(DEFAULT_POOL >= 256) };
    let fx = Fixture::<Ed25519Dalek>::new(32, 1, DEFAULT_POOL);
    assert_eq!(fx.distinct_inputs(), (DEFAULT_POOL, DEFAULT_POOL));
    let fx = Fixture::<Falcon512Avx2>::new(32, 1, 64);
    assert_eq!(fx.distinct_inputs(), (64, 64));
}

#[test]
fn scaling_order_visits_each_core_before_smt_siblings() {
    let o = scaling_order();
    let cores = o
        .iter()
        .map(|c| c.core)
        .collect::<std::collections::HashSet<_>>()
        .len();
    assert!(o[..cores].iter().all(|c| c.smt == 0) && o[cores..].iter().all(|c| c.smt > 0));
}
