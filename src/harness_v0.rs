//! First version of the measurement harness, preserved as the engineering baseline.
//!
//! Kept deliberately unchanged so later improvements can be measured against it.
//! Not used for any reported cryptographic result.
use crate::schemes::Imp;
use std::sync::{Arc, Mutex};
use std::time::Instant;

#[derive(serde::Serialize)]
pub struct Record {
    pub alg: String,
    pub imp: String,
    pub op: String,
    pub samples_ns: Vec<f64>,
}

fn sign_bytes<I: Imp>(sk: &[u8], pk: &[u8], msg: &[u8]) -> Vec<u8> {
    let mut k = I::decode_sk(sk, pk).unwrap();
    let mut out = Vec::new();
    I::encode_sig(&I::sign(&mut k, msg), &mut out);
    out
}

fn verify_bytes<I: Imp>(pk: &[u8], msg: &[u8], sig: &[u8]) -> bool {
    let pk = I::decode_pk(pk).unwrap();
    let sig = I::decode_sig(sig).unwrap();
    I::verify(&pk, msg, &sig)
}

pub fn run<I: Imp>(n: usize, msg: &[u8]) -> Vec<Record> {
    let mut out = Vec::new();
    let mut push = |op: &str, samples_ns: Vec<f64>| {
        out.push(Record {
            alg: I::INFO.alg.to_string(),
            imp: I::INFO.imp.to_string(),
            op: op.to_string(),
            samples_ns,
        })
    };
    let n = if I::INFO.slow { n / 20 } else { n }.max(5);
    let mut s = Vec::new();
    for _ in 0..n {
        let t = Instant::now();
        let k = I::generate();
        s.push(t.elapsed().as_nanos() as f64);
        drop(k);
    }
    push("keygen", s);
    let keys = I::encode_keys(&I::generate());
    let mut s = Vec::new();
    for _ in 0..n {
        let t = Instant::now();
        let sig = sign_bytes::<I>(&keys.sk, &keys.pk, msg);
        s.push(t.elapsed().as_nanos() as f64);
        drop(sig);
    }
    push("sign", s);
    let sig = sign_bytes::<I>(&keys.sk, &keys.pk, msg);
    let mut s = Vec::new();
    for _ in 0..n {
        let t = Instant::now();
        verify_bytes::<I>(&keys.pk, msg, &sig);
        s.push(t.elapsed().as_nanos() as f64);
    }
    push("verify", s);
    out
}

/// Verify `total` signatures on `threads` threads; returns operations per second.
pub fn concurrent<I: Imp>(threads: usize, total: usize, batch: usize, msg: &[u8]) -> f64 {
    let keys = I::encode_keys(&I::generate());
    let sig = sign_bytes::<I>(&keys.sk, &keys.pk, msg);
    let results = Arc::new(Mutex::new(Vec::new()));
    let start = Instant::now();
    let mut done = 0;
    while done < total {
        let mut handles = Vec::new();
        for _ in 0..threads {
            let (pk, sig, msg) = (keys.pk.clone(), sig.clone(), msg.to_vec());
            let results = Arc::clone(&results);
            handles.push(std::thread::spawn(move || {
                for _ in 0..batch / threads {
                    let t = Instant::now();
                    let ok = verify_bytes::<I>(&pk, &msg, &sig);
                    results.lock().unwrap().push((ok, t.elapsed().as_nanos()));
                }
            }));
        }
        for h in handles {
            h.join().unwrap();
        }
        done += (batch / threads) * threads;
    }
    done as f64 / start.elapsed().as_secs_f64()
}
