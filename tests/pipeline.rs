//! The TROPIC testbed: verdicts, accounting, pacing and the event recurrence.
use pqcbench::{pipeline::*, platform::*};
use serde_json::json;

/// Every test here runs several spinning threads, so tests that overlap would disturb each other.
fn alone() -> std::sync::MutexGuard<'static, ()> {
    static LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());
    LOCK.lock().unwrap_or_else(|e| e.into_inner())
}

fn config(extra: serde_json::Value) -> Config {
    let mut v = json!({"id": "t", "scheme": "ed25519", "verifier": 1, "payload": 64, "block": 64,
        "p": 2, "e": 1, "placement": "os", "secs": 0.05});
    for (k, x) in extra.as_object().unwrap() {
        v[k] = x.clone();
    }
    serde_json::from_value(v).unwrap()
}
fn go(c: &Config, pool: &[Tx]) -> Outcome {
    let dir = std::env::temp_dir().join(format!("tropic-{}-{}", std::process::id(), c.id));
    let o = run(c, pool, calibrate_tsc(), &dir);
    let _ = std::fs::remove_file(dir);
    o
}

/// Both libraries of a scheme accept the same valid transactions and reject the same tampered ones.
#[test]
fn paired_libraries_agree_on_every_transaction() {
    let _alone = alone();
    for s in schemes() {
        for payload in [32, 4096] {
            let txs = s.transactions(256, payload, 7);
            assert_eq!(txs.iter().filter(|t| !t.valid).count(), 2);
            for t in &txs {
                let v = pqcbench::workload::parse_tx(&t.bytes).unwrap();
                for (name, f) in &s.verifiers {
                    assert_eq!(f(v.pk, v.payload, v.sig), t.valid, "{} {name}", s.name);
                }
            }
        }
    }
}

#[test]
fn every_mode_records_each_transaction_once_with_the_right_verdict() {
    let _alone = alone();
    let pool = scheme("ed25519").transactions(256, 64, 1);
    for (i, extra) in [
        json!({}),
        json!({"policy": "round_robin"}),
        json!({"policy": "spawn"}),
        json!({"mode": "sequential"}),
        json!({"persist": "pruned"}),
        json!({"storage": "buffered"}),
        json!({"storage": "durable"}),
        json!({"storage": "emulated", "disk_bps": 5e6}),
        json!({"net_bps": 5e7}),
        json!({"rate": 20000.0}),
        json!({"verifier": 0, "slow": "cpu", "slow_by": 1.5}),
    ]
    .into_iter()
    .enumerate()
    {
        let mut c = config(extra);
        c.id = i.to_string();
        let o = go(&c, &pool);
        assert_eq!(o.verdict_errors, 0, "{c:?}");
        assert_eq!(o.transactions, o.blocks * 64);
        assert_eq!(o.worker_tx.iter().sum::<u64>(), o.transactions);
        assert_eq!(o.rejected, o.transactions / 128, "one in 128 is invalid");
        assert!(o.recorded_s.windows(2).all(|w| w[0] <= w[1]));
        assert!(o.recorded_s.iter().zip(&o.stored_s).all(|(a, b)| a <= b));
        assert_eq!(
            o.stored_bytes,
            if c.persist == "pruned" {
                65.0
            } else {
                o.wire_bytes + 1.0
            }
        );
        assert_eq!(
            o.file_bytes > 0,
            matches!(c.storage.as_str(), "buffered" | "durable")
        );
    }
}

/// With a limit far below every other stage, throughput equals the limit. The median of three runs is
/// judged and runs last 2 s: the threads are not pinned here, and one interruption of 20 ms would
/// take more than the tolerance from a run of 0.3 s, of which half is warm-up. The verifier is the
/// precompiled library: unoptimised Rust code verifies only 200 to 400 transactions per second, which
/// is no more than the limit itself. Debug builds also use a tenth of the limits.
#[test]
fn pacing_delivers_the_configured_limits() {
    let _alone = alone();
    let k = if cfg!(debug_assertions) { 0.1 } else { 1.0 };
    let pool = scheme("ed25519").transactions(256, 1024, 1);
    let s = pool[0].bytes.len() as f64;
    let with = |id: &str, key: &str, limit: f64, more: serde_json::Value| {
        let mut b = json!({"id": id, "verifier": 0, "payload": 1024, "secs": 2.0, "block": 32});
        b[key] = json!(limit * k);
        for (n, v) in more.as_object().unwrap() {
            b[n] = v.clone();
        }
        config(b)
    };
    let slow = json!({"slow": "net", "slow_by": 1.25});
    for (c, want) in [
        (with("n", "net_bps", 2e7, json!({})), 2e7 / 8.0 / s),
        (
            with("d", "disk_bps", 2.5e6, json!({"storage": "emulated"})),
            2.5e6 / (s + 1.0),
        ),
        (with("a", "rate", 2000.0, json!({})), 2000.0),
        (with("s", "net_bps", 2e7, slow), 2e7 / 10.0 / s),
    ] {
        let mut runs = [0; 3].map(|_| go(&c, &pool).tps);
        runs.sort_by(f64::total_cmp);
        let (got, want) = (runs[1], want * k);
        assert!((got / want - 1.0).abs() < 0.05, "{}: {got} vs {want}", c.id);
    }
}

fn rec(service: &[f64], rr: bool) -> Recurrence<'_> {
    Recurrence {
        blocks: 2,
        block: 2,
        window: 100,
        buffers: 2,
        round_robin: rr,
        link: 1.0,
        service,
        record: 0.0,
        store: 0.0,
    }
}

/// Worked by hand: link 1, one worker of 3, two blocks of two.
#[test]
fn recurrence_matches_hand_calculation() {
    // x1 = 1 2 3 4; x2 = 4 7 10 13
    assert_eq!(
        rec(&[3.0], false).evaluate(),
        (vec![7.0, 13.0], vec![7.0, 13.0])
    );
    // Workers 2 and 6: shared queue gives x2 = 3 8 5 7 and in-order x3 = 3 8 8 8.
    assert_eq!(rec(&[2.0, 6.0], false).evaluate().0, vec![8.0, 8.0]);
    // Round robin: x2 = 3 8 5 14.
    assert_eq!(rec(&[2.0, 6.0], true).evaluate().0, vec![8.0, 14.0]);
    // Storage of 10 per block with two buffers: y = 17 27.
    let mut r = rec(&[3.0], false);
    r.store = 10.0;
    assert_eq!(r.evaluate().1, vec![17.0, 27.0]);
}

/// Theorem 1: the interval is the largest stage time, for random constant stage times.
#[test]
fn recurrence_grows_at_the_bottleneck_rate() {
    let mut rng = pqcbench::workload::Rng(5);
    for _ in 0..200 {
        let mut u = || 0.05 + (rng.next_u64() % 1000) as f64 / 1000.0;
        let service: Vec<f64> = (0..5).map(|_| 5.0 * u()).collect();
        let rr = u() > 0.5;
        let r = Recurrence {
            blocks: 400,
            block: 8,
            window: 512,
            buffers: 2,
            round_robin: rr,
            link: u(),
            service: &service,
            record: u(),
            store: 8.0 * u(),
        };
        let cpu = if rr {
            service.iter().cloned().fold(0.0, f64::max) / 5.0
        } else {
            1.0 / service.iter().map(|t| 1.0 / t).sum::<f64>()
        };
        let m = r.link.max(cpu).max(r.record).max(r.store / 8.0);
        let h = r.link + 5.0 * m + service.iter().cloned().fold(0.0, f64::max) + r.record + r.store;
        let n = 3200.0;
        let last = *r.evaluate().1.last().unwrap();
        assert!(last <= n * m + h + 1e-6, "upper bound of Theorem 1");
        assert!(last >= n * m - 40.0 * m - 1e-6, "lower bound of Theorem 1");
    }
}
