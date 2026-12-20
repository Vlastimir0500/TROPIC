//! Functional correctness of every adapter and interoperability between libraries.
use pqcbench::harness::verify_wire;
use pqcbench::schemes::*;
use pqcbench::workload::Rng;

fn sign<I: Imp>(k: &KeyPair, m: &[u8]) -> Vec<u8> {
    let mut out = vec![];
    I::encode_sig(
        &I::sign(&mut I::decode_sk(&k.sk, &k.pk).expect("sk decodes"), m),
        &mut out,
    );
    out
}
fn keys<I: Imp>() -> KeyPair {
    I::encode_keys(&I::generate())
}

macro_rules! per_imp {
    ($($t:ident => $m:ident),* $(,)?) => {$(
        mod $m {
            use super::*;
            type I = $t;

            #[test]
            fn round_trip_and_message_lengths() {
                let k = keys::<I>();
                let mut rng = Rng(1);
                let lens: &[usize] = if I::INFO.slow { &[0, 1, 32, 1000, 65536] }
                    else { &[0, 1, 31, 32, 33, 63, 64, 111, 112, 128, 135, 136, 137, 256, 1024, 4096, 16384, 65536] };
                for &n in lens {
                    let m = rng.bytes(n);
                    let s = sign::<I>(&k, &m);
                    assert!(verify_wire::<I>(&k.pk, &m, &s), "length {n}");
                }
            }

            #[test]
            fn sizes_match_specification() {
                let k = keys::<I>();
                assert_eq!(k.pk.len(), I::INFO.spec_pk);
                let s = sign::<I>(&k, b"size");
                if I::INFO.variable_sig { assert!(s.len() > 41 && s.len() <= I::INFO.spec_sig_max) }
                else { assert_eq!(s.len(), I::INFO.spec_sig_max) }
            }

            #[test]
            fn rejects_modified_message_signature_and_wrong_key() {
                let (k, other) = (keys::<I>(), keys::<I>());
                assert_ne!(k.pk, other.pk);
                let m = Rng(2).bytes(200);
                let s = sign::<I>(&k, &m);
                assert!(verify_wire::<I>(&k.pk, &m, &s));
                for i in [0, 99, 199] {
                    let mut x = m.clone();
                    x[i] ^= 0x10;
                    assert!(!verify_wire::<I>(&k.pk, &x, &s), "message byte {i}");
                }
                assert!(!verify_wire::<I>(&k.pk, &m[..199], &s), "truncated message");
                assert!(!verify_wire::<I>(&k.pk, &[&m[..], &[0]].concat(), &s), "extended message");
                assert!(!verify_wire::<I>(&other.pk, &m, &s), "wrong key");
                for j in 0..24 {
                    let i = j * (s.len() - 1) / 23;
                    let mut x = s.clone();
                    x[i] ^= 0x01;
                    assert!(!verify_wire::<I>(&k.pk, &m, &x), "signature byte {i} of {}", s.len());
                }
            }

            #[test]
            fn rejects_malformed_encodings() {
                let k = keys::<I>();
                let s = sign::<I>(&k, b"m");
                assert!(!verify_wire::<I>(&k.pk, b"m", &[]));
                assert!(!verify_wire::<I>(&k.pk, b"m", &s[..s.len() - 1]));
                assert!(!verify_wire::<I>(&k.pk, b"m", &[&s[..], &[1]].concat()));
                assert!(!verify_wire::<I>(&k.pk[..k.pk.len() - 1], b"m", &s));
                assert!(!verify_wire::<I>(&[&k.pk[..], &[0]].concat(), b"m", &s));
            }

            #[test]
            fn repeated_and_concurrent_execution_is_consistent() {
                let k = keys::<I>();
                let n = if I::INFO.slow { 4 } else { 32 };
                let set: Vec<_> = (0..n as u64).map(|i| { let m = Rng(i).bytes(64); let s = sign::<I>(&k, &m); (m, s) }).collect();
                std::thread::scope(|sc| for t in 0..8usize {
                    let (set, k) = (&set, &k);
                    sc.spawn(move || for r in 0..40usize {
                        let (m, s) = &set[(t + r) % set.len()];
                        assert!(verify_wire::<I>(&k.pk, m, s));
                        assert!(!verify_wire::<I>(&k.pk, &set[(t + r + 1) % set.len()].0, s));
                    });
                });
            }
        }
    )*};
}
per_imp!(
    Ed25519Dalek => ed25519_dalek_lib, Ed25519AwsLc => ed25519_aws, Secp256k1Lib => secp256k1_c, K256 => secp256k1_rust,
    P256AwsLc => p256_aws, P256 => p256_rust, Falcon512Avx2 => falcon512_avx2, Falcon512Clean => falcon512_ref,
    FalconPadded512Avx2 => falcon_padded512_avx2, FalconPornin512 => falcon_padded512_rust, FnDsa512 => fndsa512,
    Falcon1024Avx2 => falcon1024_avx2, Falcon1024Clean => falcon1024_ref, FalconPadded1024Avx2 => falcon_padded1024_avx2,
    FalconPornin1024 => falcon_padded1024_rust, FnDsa1024 => fndsa1024, MlDsa44Libcrux => mldsa44_libcrux,
    MlDsa44AwsLc => mldsa44_aws, MlDsa44Clean => mldsa44_ref, MlDsa44Rc => mldsa44_rust, MlDsa65Libcrux => mldsa65_libcrux,
    MlDsa65AwsLc => mldsa65_aws, MlDsa65Clean => mldsa65_ref, MlDsa65Rc => mldsa65_rust, MlDsa87Libcrux => mldsa87_libcrux,
    MlDsa87AwsLc => mldsa87_aws, MlDsa87Clean => mldsa87_ref, MlDsa87Rc => mldsa87_rust,
    SlhSha2128s => slh128s, SlhSha2128f => slh128f,
);

/// Signatures made by `A` must verify under `B` for many keys and messages.
fn cross<A: Imp, B: Imp>(n: u64) {
    for i in 0..n {
        let k = keys::<A>();
        let m = Rng(i).bytes((i * 13) as usize);
        let s = sign::<A>(&k, &m);
        assert!(
            verify_wire::<B>(&k.pk, &m, &s),
            "{}:{} -> {}:{} case {i}",
            A::INFO.alg,
            A::INFO.imp,
            B::INFO.alg,
            B::INFO.imp
        );
    }
}
macro_rules! matrix {
    ($name:ident, $n:literal, [$($a:ident),*], $bs:tt) => {
        #[test]
        fn $name() { $( matrix!(@row $n, $a, $bs); )* }
    };
    (@row $n:literal, $a:ident, [$($b:ident),*]) => { $( cross::<$a, $b>($n); )* };
}
matrix!(
    interop_ed25519,
    40,
    [Ed25519Dalek, Ed25519AwsLc],
    [Ed25519Dalek, Ed25519AwsLc]
);
matrix!(
    interop_secp256k1,
    60,
    [Secp256k1Lib, K256],
    [Secp256k1Lib, K256]
);
matrix!(interop_p256, 40, [P256AwsLc, P256], [P256AwsLc, P256]);
matrix!(
    interop_falcon512,
    4,
    [Falcon512Avx2, Falcon512Clean],
    [Falcon512Avx2, Falcon512Clean]
);
matrix!(
    interop_falcon1024,
    3,
    [Falcon1024Avx2, Falcon1024Clean],
    [Falcon1024Avx2, Falcon1024Clean]
);
matrix!(
    interop_falcon_padded512,
    8,
    [FalconPadded512Avx2, FalconPornin512],
    [FalconPadded512Avx2, FalconPornin512]
);
matrix!(
    interop_falcon_padded1024,
    4,
    [FalconPadded1024Avx2, FalconPornin1024],
    [FalconPadded1024Avx2, FalconPornin1024]
);
matrix!(
    interop_mldsa44,
    15,
    [MlDsa44Libcrux, MlDsa44AwsLc, MlDsa44Clean, MlDsa44Rc],
    [MlDsa44Libcrux, MlDsa44AwsLc, MlDsa44Clean, MlDsa44Rc]
);
matrix!(
    interop_mldsa65,
    15,
    [MlDsa65Libcrux, MlDsa65AwsLc, MlDsa65Clean, MlDsa65Rc],
    [MlDsa65Libcrux, MlDsa65AwsLc, MlDsa65Clean, MlDsa65Rc]
);
matrix!(
    interop_mldsa87,
    15,
    [MlDsa87Libcrux, MlDsa87AwsLc, MlDsa87Clean, MlDsa87Rc],
    [MlDsa87Libcrux, MlDsa87AwsLc, MlDsa87Clean, MlDsa87Rc]
);

/// The 0.4 release implements a guess at the future FN-DSA draft, which hashes the public
/// key into the message representative. It must *not* be presented as interoperable Falcon.
#[test]
fn pre_draft_fndsa_is_not_round3_falcon() {
    let k = keys::<FalconPornin512>();
    let s = sign::<FalconPornin512>(&k, b"m");
    assert!(verify_wire::<FalconPornin512>(&k.pk, b"m", &s));
    assert!(!verify_wire::<FnDsa512>(&k.pk, b"m", &s));
}

#[test]
fn deterministic_schemes_repeat_and_hedged_schemes_do_not() {
    let k = keys::<Ed25519Dalek>();
    assert_eq!(
        sign::<Ed25519Dalek>(&k, b"m"),
        sign::<Ed25519Dalek>(&k, b"m")
    );
    let k = keys::<Secp256k1Lib>();
    assert_eq!(
        sign::<Secp256k1Lib>(&k, b"m"),
        sign::<Secp256k1Lib>(&k, b"m")
    );
    let k = keys::<MlDsa44Libcrux>();
    assert_ne!(
        sign::<MlDsa44Libcrux>(&k, b"m"),
        sign::<MlDsa44Libcrux>(&k, b"m")
    );
    let k = keys::<Falcon512Avx2>();
    assert_ne!(
        sign::<Falcon512Avx2>(&k, b"m"),
        sign::<Falcon512Avx2>(&k, b"m")
    );
}
