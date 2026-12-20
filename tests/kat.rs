//! Official known-answer tests. Sources and hashes: tests/vectors/PROVENANCE.json.
use pqcbench::schemes::*;
use serde_json::Value;

fn load(name: &str) -> Vec<Value> {
    let p = format!("{}/tests/vectors/{name}.json", env!("CARGO_MANIFEST_DIR"));
    match serde_json::from_str(&std::fs::read_to_string(&p).expect(&p)).expect(&p) {
        Value::Array(v) => v,
        o => vec![o],
    }
}
fn hx(v: &Value, k: &str) -> Vec<u8> {
    hex::decode(v[k].as_str().unwrap_or_else(|| panic!("missing {k}"))).expect("hex")
}
fn st<'a>(v: &'a Value, k: &str) -> &'a str {
    v[k].as_str().unwrap()
}

fn sign_enc<I: Imp>(sk: &[u8], pk: &[u8], m: &[u8]) -> Vec<u8> {
    let mut out = vec![];
    I::encode_sig(
        &I::sign(&mut I::decode_sk(sk, pk).expect("sk"), m),
        &mut out,
    );
    out
}
fn verify<I: Imp>(pk: &[u8], m: &[u8], s: &[u8]) -> bool {
    pqcbench::harness::verify_wire::<I>(pk, m, s)
}

// ------------------------------------------------------------------ classical

#[test]
fn rfc8032_ed25519_signatures_match() {
    let v = load("rfc8032");
    assert_eq!(v.len(), 5);
    for t in &v {
        let (sk, pk, m, s) = (hx(t, "sk"), hx(t, "pk"), hx(t, "msg"), hx(t, "sig"));
        assert_eq!(
            sign_enc::<Ed25519Dalek>(&sk, &pk, &m),
            s,
            "{}",
            st(t, "name")
        );
        assert_eq!(
            sign_enc::<Ed25519AwsLc>(&sk, &pk, &m),
            s,
            "{}",
            st(t, "name")
        );
        assert!(verify::<Ed25519Dalek>(&pk, &m, &s) && verify::<Ed25519AwsLc>(&pk, &m, &s));
        let k = ed25519_dalek::SigningKey::from_bytes(&sk.try_into().unwrap());
        assert_eq!(k.verifying_key().to_bytes().to_vec(), pk);
    }
}

#[test]
fn rfc6979_p256_signatures_match() {
    let t = &load("rfc6979_p256")[0];
    let (x, mut pk) = (hx(t, "x"), vec![4u8]);
    pk.extend(hx(t, "ux"));
    pk.extend(hx(t, "uy"));
    for c in t["tests"].as_array().unwrap() {
        let m = st(c, "msg").as_bytes();
        let want = [hx(c, "r"), hx(c, "s")].concat();
        // RFC 6979 is deterministic, so the Rust implementation must match byte for byte.
        let got = sign_enc::<P256>(&x, &pk, m);
        assert_eq!(got[..32], want[..32], "r");
        assert!(
            got == want || low_s_p256(&want) == got,
            "s up to low-S normalisation"
        );
        assert!(verify::<P256>(&pk, m, &want) && verify::<P256AwsLc>(&pk, m, &want));
    }
}
fn low_s_p256(sig: &[u8]) -> Vec<u8> {
    p256::ecdsa::Signature::from_slice(sig)
        .unwrap()
        .normalize_s()
        .to_bytes()
        .to_vec()
}

/// Returns (checked, disagreements, "acceptable" cases skipped).
fn wycheproof(file: &str, f: impl Fn(&Value) -> bool) -> (usize, Vec<String>, usize) {
    let (mut n, mut bad, mut skipped) = (0, vec![], 0);
    for t in load(file) {
        let want = match st(&t, "result") {
            "valid" => true,
            "invalid" => false,
            _ => {
                skipped += 1;
                continue;
            }
        };
        n += 1;
        if f(&t) != want {
            bad.push(format!(
                "tc{} want={want} {} {}",
                t["tcId"],
                st(&t, "comment"),
                t["flags"]
            ));
        }
    }
    (n, bad, skipped)
}
fn assert_wycheproof(label: &str, r: (usize, Vec<String>, usize), min: usize) {
    println!("{label}: {} checked, {} skipped as 'acceptable'", r.0, r.2);
    assert!(r.0 >= min, "{label}: only {} cases", r.0);
    assert!(r.1.is_empty(), "{label}: {:#?}", r.1);
}

#[test]
fn wycheproof_ed25519() {
    assert_wycheproof(
        "dalek",
        super_w(|t| verify::<Ed25519Dalek>(&hx(t, "pk"), &hx(t, "msg"), &hx(t, "sig"))),
        150,
    );
    assert_wycheproof(
        "aws-lc",
        super_w(|t| verify::<Ed25519AwsLc>(&hx(t, "pk"), &hx(t, "msg"), &hx(t, "sig"))),
        150,
    );
    fn super_w(f: impl Fn(&Value) -> bool) -> (usize, Vec<String>, usize) {
        wycheproof("wycheproof_ed25519", f)
    }
}

#[test]
fn wycheproof_secp256k1_bitcoin_rules() {
    // Vectors are DER encoded and require low-S, the rule libsecp256k1 enforces.
    let lib = wycheproof("wycheproof_secp256k1", |t| {
        let Ok(sig) = secp256k1::ecdsa::Signature::from_der(&hx(t, "sig")) else {
            return false;
        };
        Secp256k1Lib::verify(
            &Secp256k1Lib::decode_pk(&hx(t, "pk")).unwrap(),
            &hx(t, "msg"),
            &sig,
        )
    });
    assert_wycheproof("libsecp256k1", lib, 400);
    let rc = wycheproof("wycheproof_secp256k1", |t| {
        let Ok(d) = k256::ecdsa::DerSignature::from_bytes(&hx(t, "sig")) else {
            return false;
        };
        let Ok(sig) = k256::ecdsa::Signature::try_from(d) else {
            return false;
        };
        // k256 accepts either S; apply the Bitcoin low-S rule explicitly.
        sig.normalize_s() == sig
            && K256::verify(&K256::decode_pk(&hx(t, "pk")).unwrap(), &hx(t, "msg"), &sig)
    });
    assert_wycheproof("k256", rc, 400);
}

#[test]
fn wycheproof_p256() {
    let aws = wycheproof("wycheproof_p256", |t| {
        aws_lc_rs::signature::UnparsedPublicKey::new(
            &aws_lc_rs::signature::ECDSA_P256_SHA256_ASN1,
            hx(t, "pk"),
        )
        .verify(&hx(t, "msg"), &hx(t, "sig"))
        .is_ok()
    });
    assert_wycheproof("aws-lc", aws, 400);
    let rc = wycheproof("wycheproof_p256", |t| {
        let Ok(d) = p256::ecdsa::DerSignature::from_bytes(&hx(t, "sig")) else {
            return false;
        };
        let Ok(sig) = p256::ecdsa::Signature::try_from(d) else {
            return false;
        };
        P256::verify(&P256::decode_pk(&hx(t, "pk")).unwrap(), &hx(t, "msg"), &sig)
    });
    assert_wycheproof("p256", rc, 400);
}

// ------------------------------------------------------------------ ML-DSA

/// Context-string verification through each library, keyed by parameter set.
fn mldsa_verify_all(
    set: &str,
    pk: &[u8],
    m: &[u8],
    ctx: &[u8],
    s: &[u8],
) -> Vec<(&'static str, bool)> {
    use pqcrypto_mldsa::ffi as c;
    macro_rules! set {
        ($lm:ident, $vk:ident, $sg:ident, $rc:ident, $aws:ident, $cv:ident, $pkn:literal) => {{
            let lib = match (pk.try_into(), s.try_into()) {
                (Ok(p), Ok(q)) => libcrux_ml_dsa::$lm::verify(
                    &libcrux_ml_dsa::$lm::$vk::new(p),
                    m,
                    ctx,
                    &libcrux_ml_dsa::$lm::$sg::new(q),
                )
                .is_ok(),
                _ => false,
            };
            let rc = match (pk.try_into(), s.try_into()) {
                (Ok(p), Ok(q)) => ml_dsa::Signature::<ml_dsa::$rc>::decode(&q).is_some_and(|q| {
                    ml_dsa::VerifyingKey::<ml_dsa::$rc>::decode(&p).verify_with_context(m, ctx, &q)
                }),
                _ => false,
            };
            let aws = aws_lc_rs::signature::UnparsedPublicKey::new(&aws_lc_rs::signature::$aws, pk)
                .parse()
                .ok()
                .and_then(|p| aws_lc_rs::signature::PqdsaVerifier::new(&p).ok())
                .is_some_and(|v| v.verify_with_context(m, ctx, s).is_ok());
            // The C API trusts the caller on public-key length, so it is checked here.
            // SAFETY: lengths passed are those of live slices.
            let pqc = pk.len() == $pkn
                && unsafe {
                    c::$cv(
                        s.as_ptr(),
                        s.len(),
                        m.as_ptr(),
                        m.len(),
                        ctx.as_ptr(),
                        ctx.len(),
                        pk.as_ptr(),
                    ) == 0
                };
            vec![
                ("libcrux", lib),
                ("rustcrypto", rc),
                ("aws-lc", aws),
                ("pqclean", pqc),
            ]
        }};
    }
    match set {
        "ML-DSA-44" => set!(
            ml_dsa_44,
            MLDSA44VerificationKey,
            MLDSA44Signature,
            MlDsa44,
            ML_DSA_44,
            PQCLEAN_MLDSA44_CLEAN_crypto_sign_verify_ctx,
            1312
        ),
        "ML-DSA-65" => set!(
            ml_dsa_65,
            MLDSA65VerificationKey,
            MLDSA65Signature,
            MlDsa65,
            ML_DSA_65,
            PQCLEAN_MLDSA65_CLEAN_crypto_sign_verify_ctx,
            1952
        ),
        "ML-DSA-87" => set!(
            ml_dsa_87,
            MLDSA87VerificationKey,
            MLDSA87Signature,
            MlDsa87,
            ML_DSA_87,
            PQCLEAN_MLDSA87_CLEAN_crypto_sign_verify_ctx,
            2592
        ),
        o => panic!("{o}"),
    }
}

#[test]
fn acvp_mldsa_keygen() {
    for t in load("mldsa_keygen") {
        let seed: [u8; 32] = hx(&t, "seed").try_into().unwrap();
        let (pk, sk) = (hx(&t, "pk"), hx(&t, "sk"));
        macro_rules! go {
            ($lm:ident, $rc:ident, $aws:ident) => {{
                let k = libcrux_ml_dsa::$lm::generate_key_pair(seed);
                assert_eq!(k.verification_key.as_slice(), pk);
                assert_eq!(k.signing_key.as_slice(), sk);
                let k = ml_dsa::SigningKey::<ml_dsa::$rc>::from_seed(&seed.into());
                assert_eq!(k.expanded_key().verifying_key().encode().to_vec(), pk);
                use aws_lc_rs::{encoding::AsRawBytes, signature::KeyPair};
                let k = aws_lc_rs::signature::PqdsaKeyPair::from_seed(
                    &aws_lc_rs::signature::$aws,
                    &seed,
                )
                .unwrap();
                assert_eq!(k.public_key().as_ref(), pk);
                assert_eq!(k.private_key().as_raw_bytes().unwrap().as_ref(), sk);
            }};
        }
        match st(&t, "set") {
            "ML-DSA-44" => go!(ml_dsa_44, MlDsa44, ML_DSA_44_SIGNING),
            "ML-DSA-65" => go!(ml_dsa_65, MlDsa65, ML_DSA_65_SIGNING),
            _ => go!(ml_dsa_87, MlDsa87, ML_DSA_87_SIGNING),
        }
    }
}

#[test]
fn acvp_mldsa_siggen() {
    let v = load("mldsa_siggen");
    assert_eq!(v.len(), 48);
    for t in &v {
        let (m, ctx, sig) = (hx(t, "message"), hx(t, "context"), hx(t, "signature"));
        let rnd: [u8; 32] = hx(t, "rnd").try_into().unwrap();
        macro_rules! go {
            ($lm:ident, $sk:ident) => {{
                let sk = libcrux_ml_dsa::$lm::$sk::new(hx(t, "sk").try_into().unwrap());
                libcrux_ml_dsa::$lm::sign(&sk, &m, &ctx, rnd)
                    .ok()
                    .expect("sign")
                    .as_slice()
                    .to_vec()
            }};
        }
        let got = match st(t, "set") {
            "ML-DSA-44" => go!(ml_dsa_44, MLDSA44SigningKey),
            "ML-DSA-65" => go!(ml_dsa_65, MLDSA65SigningKey),
            _ => go!(ml_dsa_87, MLDSA87SigningKey),
        };
        assert_eq!(got, sig, "tc {}", t["tcId"]);
        for (lib, ok) in mldsa_verify_all(st(t, "set"), &hx(t, "pk"), &m, &ctx, &sig) {
            assert!(ok, "{lib} rejects NIST signature tc {}", t["tcId"]);
        }
    }
}

#[test]
fn acvp_mldsa_sigver() {
    let v = load("mldsa_sigver");
    assert!(
        v.iter().any(|t| t["testPassed"] == true) && v.iter().any(|t| t["testPassed"] == false)
    );
    for t in &v {
        for (lib, ok) in mldsa_verify_all(
            st(t, "set"),
            &hx(t, "pk"),
            &hx(t, "message"),
            &hx(t, "context"),
            &hx(t, "signature"),
        ) {
            assert_eq!(
                ok,
                t["testPassed"] == true,
                "{lib} tc {} ({})",
                t["tcId"],
                st(t, "reason")
            );
        }
    }
}

#[test]
fn wycheproof_mldsa() {
    for n in [44, 65, 87] {
        let set = format!("ML-DSA-{n}");
        for i in 0..4 {
            let r = wycheproof(&format!("wycheproof_mldsa{n}"), |t| {
                mldsa_verify_all(
                    &set,
                    &hx(t, "pk"),
                    &hx(t, "msg"),
                    &hx(t, "ctx"),
                    &hx(t, "sig"),
                )[i]
                    .1
            });
            assert_wycheproof(&format!("{set} library {i}"), r, 100);
        }
    }
}

// ------------------------------------------------------------------ SLH-DSA

#[test]
fn acvp_slhdsa_keygen() {
    for t in load("slhdsa_keygen") {
        macro_rules! go {
            ($p:ident, $i:ident) => {{
                let k = slh_dsa::SigningKey::<slh_dsa::$p>::slh_keygen_internal(
                    &hx(&t, "skSeed"),
                    &hx(&t, "skPrf"),
                    &hx(&t, "pkSeed"),
                );
                let e = $i::encode_keys(&k);
                assert_eq!((e.sk, e.pk), (hx(&t, "sk"), hx(&t, "pk")));
            }};
        }
        if st(&t, "set").ends_with("128s") {
            go!(Sha2_128s, SlhSha2128s)
        } else {
            go!(Sha2_128f, SlhSha2128f)
        }
    }
}

#[test]
fn acvp_slhdsa_sigver() {
    for t in load("slhdsa_sigver") {
        let (pk, m, ctx, s) = (
            hx(&t, "pk"),
            hx(&t, "message"),
            hx(&t, "context"),
            hx(&t, "signature"),
        );
        macro_rules! go {
            ($i:ident) => {
                match ($i::decode_pk(&pk), $i::decode_sig(&s)) {
                    (Some(p), Some(q)) => p.try_verify_with_context(&m, &ctx, &q).is_ok(),
                    _ => false,
                }
            };
        }
        let ok = if st(&t, "set").ends_with("128s") {
            go!(SlhSha2128s)
        } else {
            go!(SlhSha2128f)
        };
        assert_eq!(
            ok,
            t["testPassed"] == true,
            "tc {} ({})",
            t["tcId"],
            st(&t, "reason")
        );
    }
}

// ------------------------------------------------------------------ Falcon (round-3 submission KATs)

/// The KAT file stores `nonce | message | esig` with a 0x20-type header; the detached
/// PQClean encoding is `0x30+logn | nonce | compressed s2`.
fn falcon_detached(t: &Value, logn: u8) -> Vec<u8> {
    let esig = hx(t, "esig");
    assert_eq!(esig[0], 0x20 + logn);
    [&[0x30 + logn][..], &hx(t, "nonce"), &esig[1..]].concat()
}

#[test]
fn falcon_round3_kat_verify() {
    fn go<A: Imp, B: Imp, P: Imp>(file: &str, logn: u8) {
        let v = load(file);
        assert_eq!(v.len(), 40);
        for t in &v {
            let (pk, m, mut s) = (hx(t, "pk"), hx(t, "msg"), falcon_detached(t, logn));
            assert!(
                verify::<A>(&pk, &m, &s) && verify::<B>(&pk, &m, &s),
                "count {}",
                t["count"]
            );
            // The fixed-length format is the same encoding zero-padded to the nominal size.
            if s.len() <= P::INFO.spec_sig_max {
                let mut p = s.clone();
                p.resize(P::INFO.spec_sig_max, 0);
                assert!(verify::<P>(&pk, &m, &p), "padded count {}", t["count"]);
            }
            s[60] ^= 1;
            assert!(!verify::<A>(&pk, &m, &s) && !verify::<B>(&pk, &m, &s));
        }
    }
    go::<Falcon512Avx2, Falcon512Clean, FalconPornin512>("falcon512_kat", 9);
    go::<Falcon1024Avx2, Falcon1024Clean, FalconPornin1024>("falcon1024_kat", 10);
}
