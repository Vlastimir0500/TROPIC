//! Criterion cross-check of the custom harness on the primary implementations.
//! Criterion times batches and reports means of batches, so its distribution is not an
//! operation-latency distribution; only its central estimate is compared.
use criterion::{criterion_group, criterion_main, Criterion};
use pqcbench::{harness::DEFAULT_POOL, schemes::*, workload::Rng};
use std::hint::black_box;

fn one<I: Imp>(c: &mut Criterion) {
    let mut g = c.benchmark_group(format!("{}/{}", I::INFO.alg, I::INFO.imp));
    g.sample_size(30)
        .warm_up_time(std::time::Duration::from_millis(300))
        .measurement_time(std::time::Duration::from_millis(1200));
    let k = I::encode_keys(&I::generate());
    let mut sk = I::decode_sk(&k.sk, &k.pk).unwrap();
    let pk = I::decode_pk(&k.pk).unwrap();
    let mut rng = Rng(99);
    let pool = if I::INFO.alg == "slh-dsa-sha2-128s" {
        8
    } else {
        DEFAULT_POOL
    };
    let inputs: Vec<_> = (0..pool)
        .map(|_| {
            let m = rng.bytes(32);
            let s = I::sign(&mut sk, &m);
            (m, s)
        })
        .collect();
    let mut i = 0;
    g.bench_function("sign", |b| {
        b.iter(|| {
            i = (i + 1) % pool;
            I::sign(&mut sk, black_box(&inputs[i].0))
        })
    });
    g.bench_function("verify", |b| {
        b.iter(|| {
            i = (i + 1) % pool;
            let (m, s) = &inputs[i];
            assert!(I::verify(black_box(&pk), black_box(m), black_box(s)));
        })
    });
    g.finish();
}

fn benches(c: &mut Criterion) {
    // Same core placement as the main harness.
    use pqcbench::platform::*;
    if let Some(cpu) = pick_cpu(CoreClass::P).or_else(|| pick_cpu(CoreClass::Uniform)) {
        pin(cpu);
    }
    raise_priority();
    set_power_throttling(Some(false));
    one::<Ed25519Dalek>(c);
    one::<Secp256k1Lib>(c);
    one::<P256AwsLc>(c);
    one::<Falcon512Avx2>(c);
    one::<FalconPornin512>(c);
    one::<Falcon1024Avx2>(c);
    one::<MlDsa44Libcrux>(c);
    one::<MlDsa65Libcrux>(c);
    one::<MlDsa87Libcrux>(c);
    one::<SlhSha2128s>(c);
}
criterion_group!(g, benches);
criterion_main!(g);
