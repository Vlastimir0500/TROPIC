//! Heap allocations, peak heap and stack high-water mark per operation. No timing is done here.
use pqcbench::{for_each_imp, harness::verify_wire, memory::*, schemes::*};
use serde_json::json;
use std::hint::black_box;

#[global_allocator]
static A: Counting = Counting;

fn probe<I: Imp>(baseline: usize) {
    let k = I::encode_keys(&I::generate());
    let msg = vec![7u8; 32];
    let mut sk = I::decode_sk(&k.sk, &k.pk).unwrap();
    let pk = I::decode_pk(&k.pk).unwrap();
    let mut enc = Vec::with_capacity(20_000);
    I::encode_sig(&I::sign(&mut sk, &msg), &mut enc);
    let sig = I::decode_sig(&enc).unwrap();
    let emit = |op: &str, heap: Heap, stack: usize| {
        println!(
            "{}",
            json!({"type": "memory", "alg": I::INFO.alg, "imp": I::INFO.imp, "op": op,
            "heap": heap, "stack_bytes": stack.saturating_sub(baseline)})
        );
    };
    // One call first so lazily initialised library state is not charged to the operation.
    black_box(I::generate());
    let h = heap_during(|| drop(black_box(I::generate()))).0;
    emit("keygen", h, stack_during(|| drop(black_box(I::generate()))));
    let h = heap_during(|| drop(black_box(I::sign(&mut sk, &msg)))).0;
    // Signing retries a random number of times; the maximum over several calls is reported.
    let st = (0..8)
        .map(|_| stack_during(|| drop(black_box(I::sign(&mut sk, &msg)))))
        .max()
        .unwrap();
    emit("sign", h, st);
    let h = heap_during(|| black_box(I::verify(&pk, &msg, &sig))).0;
    emit(
        "verify",
        h,
        stack_during(|| assert!(I::verify(&pk, &msg, &sig))),
    );
    let h = heap_during(|| black_box(verify_wire::<I>(&k.pk, &msg, &enc))).0;
    emit(
        "verify_wire",
        h,
        stack_during(|| assert!(verify_wire::<I>(&k.pk, &msg, &enc))),
    );
}

fn main() {
    let baseline = stack_during(|| {
        black_box(());
    });
    println!(
        "{}",
        json!({"type": "header", "schema": 1, "stack_baseline": baseline})
    );
    macro_rules! go {
        ($t:ident) => {
            probe::<$t>(baseline);
        };
    }
    for_each_imp!(go);
}
