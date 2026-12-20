//! The TROPIC testbed: verdicts, accounting, pacing and the event recurrence.
use pqcbench::{pipeline::*, platform::*};
use serde_json::json;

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
        assert_eq!(o.stored_bytes, if c.persist == "pruned" { 65.0 } else { o.wire_bytes + 1.0 });
        assert_eq!(o.file_bytes > 0, matches!(c.storage.as_str(), "buffered" | "durable"));
    }
}

/// With a limit far below every other stage, throughput equals the limit.
#[test]
fn pacing_delivers_the_configured_limits() {
    let pool = scheme("ed25519").transactions(256, 1024, 1);
    let s = pool[0].bytes.len() as f64;
    let base = json!({"payload": 1024, "secs": 0.3, "block": 32});
    let with = |k: serde_json::Value| {
        let mut b = base.clone();
        for (n, v) in k.as_object().unwrap() {
            b[n] = v.clone();
        }
        config(b)
    };
    for (c, want) in [
        (with(json!({"id": "n", "net_bps": 2e7})), 2e7 / 8.0 / s),
        (with(json!({"id": "d", "storage": "emulated", "disk_bps": 2.5e6})), 2.5e6 / (s + 1.0)),
        (with(json!({"id": "a", "rate": 2000.0})), 2000.0),
        (with(json!({"id": "s", "net_bps": 2e7, "slow": "net", "slow_by": 1.25})), 2e7 / 10.0 / s),
    ] {
        let got = go(&c, &pool).tps;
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
    assert_eq!(rec(&[3.0], false).evaluate(), (vec![7.0, 13.0], vec![7.0, 13.0]));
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
