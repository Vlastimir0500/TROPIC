//! Runs the preserved first-version harness over every implementation.
use pqcbench::{for_each_imp, harness_v0, schemes::*};
fn main() {
    let msg = vec![0x42u8; 256];
    let mut all = Vec::new();
    macro_rules! go {
        ($t:ident) => {
            all.extend(harness_v0::run::<$t>(1000, &msg));
        };
    }
    for_each_imp!(go);
    for r in &all {
        let mut s = r.samples_ns.clone();
        s.sort_by(f64::total_cmp);
        eprintln!(
            "{:20} {:14} {:7} n={:5} median={:12.1} us",
            r.alg,
            r.imp,
            r.op,
            s.len(),
            s[s.len() / 2] / 1e3
        );
    }
    println!("{}", serde_json::to_string_pretty(&all).unwrap());
}
