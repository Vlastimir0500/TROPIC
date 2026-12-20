//! First verification in a fresh process against the steady state (library initialisation cost).
//!
//! coldstart --emit DIR              write one key, message and signature per implementation
//! coldstart --imp ALG:IMP --dir DIR measure calls 1..=200 in this process, print one JSON line
use pqcbench::{for_each_imp, harness::verify_wire, platform::*, schemes::*, stats::median};
use serde_json::json;
use std::hint::black_box;
use std::path::Path;

fn name<I: Imp>() -> String {
    format!("{}:{}", I::INFO.alg, I::INFO.imp)
}
fn file<I: Imp>(dir: &str) -> std::path::PathBuf {
    Path::new(dir).join(format!("{}.json", name::<I>().replace(':', "_")))
}

fn emit<I: Imp>(dir: &str) {
    let k = I::encode_keys(&I::generate());
    let msg = vec![7u8; 32];
    let mut sig = vec![];
    let mut sk = I::decode_sk(&k.sk, &k.pk).expect("sk");
    I::encode_sig(&I::sign(&mut sk, &msg), &mut sig);
    std::fs::write(file::<I>(dir), json!([k.pk, msg, sig]).to_string()).expect("write");
}

fn cold<I: Imp>(dir: &str, hz: f64) {
    let t = std::fs::read_to_string(file::<I>(dir)).expect("run --emit first");
    let [pk, msg, sig]: [Vec<u8>; 3] = serde_json::from_str(&t).expect("fixture");
    let us: Vec<f64> = (0..200)
        .map(|_| {
            let t = begin();
            let ok = verify_wire::<I>(black_box(&pk), black_box(&msg), black_box(&sig));
            let d = end() - t;
            assert!(ok);
            d as f64 / hz * 1e6
        })
        .collect();
    println!(
        "{}",
        json!({"type": "coldstart", "alg": I::INFO.alg, "imp": I::INFO.imp, "first_us": us[0],
        "second_us": us[1], "steady_us": median(&us[100..])})
    );
}

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let get = |k: &str| {
        a.iter()
            .position(|x| x == k)
            .and_then(|i| a.get(i + 1).cloned())
    };
    if let Some(dir) = get("--emit") {
        std::fs::create_dir_all(&dir).expect("dir");
        macro_rules! go {
            ($t:ident) => {
                emit::<$t>(&dir);
            };
        }
        for_each_imp!(go);
        return;
    }
    let (imp, dir) = (get("--imp").expect("--imp"), get("--dir").expect("--dir"));
    if let Some(c) = pick_cpu(CoreClass::P) {
        pin(c);
    }
    raise_priority();
    set_power_throttling(Some(false));
    let hz = calibrate_tsc();
    macro_rules! go {
        ($t:ident) => {
            if name::<$t>() == imp {
                cold::<$t>(&dir, hz);
            }
        };
    }
    for_each_imp!(go);
}
