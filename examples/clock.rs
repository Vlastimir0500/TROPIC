//! Drift of the per-verification time with the load history. Usage: clock DUTY SECONDS
//! Bursts of 0.7 s on 4 P- and 8 E-cores, separated by pauses that give the requested duty cycle.
use pqcbench::{pipeline::*, platform::*, workload::parse_tx};
use std::time::{Duration, Instant};
fn main() {
    let a: Vec<f64> = std::env::args()
        .skip(1)
        .map(|x| x.parse().unwrap())
        .collect();
    let (duty, total) = (a[0], a[1]);
    set_power_throttling(Some(false));
    raise_priority();
    let l = layout().unwrap();
    let s = scheme("falcon-512");
    let txs = s.transactions(512, 256, 1);
    let burst = 0.7;
    let t0 = Instant::now();
    let mut last = -10.0;
    while t0.elapsed().as_secs_f64() < total {
        let r: Vec<f64> = std::thread::scope(|sc| {
            let hs: Vec<_> = l
                .workers_p
                .iter()
                .chain(&l.workers_e)
                .map(|&c| {
                    let txs = &txs;
                    sc.spawn(move || {
                        pin(c);
                        let (t, mut i) = (Instant::now(), 0usize);
                        while t.elapsed().as_secs_f64() < burst {
                            let v = parse_tx(&txs[i % 512].bytes).unwrap();
                            std::hint::black_box(s.verifiers[0].1(v.pk, v.payload, v.sig));
                            i += 1;
                        }
                        t.elapsed().as_secs_f64() / i as f64 * 1e6
                    })
                })
                .collect();
            hs.into_iter().map(|h| h.join().unwrap()).collect()
        });
        let t = t0.elapsed().as_secs_f64();
        if t - last > 6.0 {
            println!(
                "t={t:.0} P={:.1} E={:.1}",
                r[..4].iter().sum::<f64>() / 4.0,
                r[4..].iter().sum::<f64>() / 8.0
            );
            last = t;
        }
        std::thread::sleep(Duration::from_secs_f64(burst * (1.0 - duty) / duty));
    }
}
