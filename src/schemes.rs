//! Uniform adapters over existing cryptographic libraries.
//!
//! No cryptography is implemented here. Each adapter maps a library's public API
//! onto [`Imp`], which separates *native* operations (parsed keys and signatures)
//! from *encoding* steps so the harness can time them independently.
//!
//! Libraries differ in how much work their "parsed" public key already contains
//! (for example `ed25519-dalek` stores the decompressed point, whereas the PQClean
//! C API re-decodes the public key on every verification). [`Info::pk_native`]
//! records this so operation-only numbers are interpreted correctly. The
//! wire-level measurements (bytes in, verdict out) are free of the asymmetry.

/// Static description of one (algorithm, implementation) pair.
#[derive(Debug, Clone, Copy, serde::Serialize)]
pub struct Info {
    /// Algorithm and parameter set, e.g. `falcon-512`.
    pub alg: &'static str,
    /// Implementation identifier, unique within the algorithm.
    pub imp: &'static str,
    /// Crate and version.
    pub library: &'static str,
    /// Backend actually executed on this target.
    pub backend: &'static str,
    /// `classical`, `pq-standard` (FIPS 204/205) or `pq-prestandard`.
    pub status: &'static str,
    /// NIST security category claimed by the specification; 0 = classical (no PQ category).
    pub nist_category: u8,
    /// What the library's parsed public key already contains.
    pub pk_native: &'static str,
    /// Nominal encoded sizes from the specification, used only for validation.
    pub spec_pk: usize,
    pub spec_sig_max: usize,
    /// True when encoded signature length varies between signatures.
    pub variable_sig: bool,
    /// True when one operation is slow enough (>1 ms) to need smaller fixtures.
    pub slow: bool,
}

pub trait Imp: Send + Sync + 'static {
    /// What the library's key generation returns before any re-encoding.
    type Keys;
    type Sk: Send;
    type Pk: Send + Sync;
    type Sig: Send + Sync;
    const INFO: Info;

    /// Key generation as the library performs it, returning its native product.
    fn generate() -> Self::Keys;
    /// Canonical encodings of the private and public key.
    fn encode_keys(keys: &Self::Keys) -> KeyPair;
    /// `pk` is supplied because some libraries require it to load a private key.
    fn decode_sk(sk: &[u8], pk: &[u8]) -> Option<Self::Sk>;
    fn decode_pk(pk: &[u8]) -> Option<Self::Pk>;
    fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig;
    /// Append the encoded signature to `out`.
    fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>);
    fn decode_sig(sig: &[u8]) -> Option<Self::Sig>;
    fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool;
}

/// Encoded key pair.
#[derive(Clone)]
pub struct KeyPair {
    pub sk: Vec<u8>,
    pub pk: Vec<u8>,
}

/// Fill an array from the operating-system RNG.
#[inline]
pub fn os_random<const N: usize>() -> [u8; N] {
    let mut b = [0u8; N];
    getrandom::fill(&mut b).expect("operating-system RNG failed");
    b
}

/// Owned byte buffer with explicit length, for C APIs returning variable sizes.
#[derive(Clone)]
pub struct Buf<const N: usize> {
    b: [u8; N],
    len: usize,
}
impl<const N: usize> Buf<N> {
    fn from_slice(s: &[u8]) -> Option<Self> {
        if s.len() > N {
            return None;
        }
        let mut b = [0u8; N];
        b[..s.len()].copy_from_slice(s);
        Some(Self { b, len: s.len() })
    }
    fn exact(s: &[u8]) -> Option<Self> {
        if s.len() == N {
            Self::from_slice(s)
        } else {
            None
        }
    }
    pub fn as_slice(&self) -> &[u8] {
        &self.b[..self.len]
    }
}

// ---------------------------------------------------------------- Ed25519

pub struct Ed25519Dalek;
impl Imp for Ed25519Dalek {
    type Keys = (Self::Sk, Self::Pk);
    type Sk = ed25519_dalek::SigningKey;
    type Pk = ed25519_dalek::VerifyingKey;
    type Sig = ed25519_dalek::Signature;
    const INFO: Info = Info {
        alg: "ed25519",
        imp: "dalek",
        library: "ed25519-dalek 3.0.0 / curve25519-dalek 5.x",
        backend: "Rust; AVX2 vector backend selected at run time",
        status: "classical",
        nist_category: 0,
        pk_native: "decompressed point",
        spec_pk: 32,
        spec_sig_max: 64,
        variable_sig: false,
        slow: false,
    };
    fn generate() -> Self::Keys {
        let sk = ed25519_dalek::SigningKey::from_bytes(&os_random::<32>());
        let pk = sk.verifying_key();
        (sk, pk)
    }
    fn encode_keys((sk, pk): &Self::Keys) -> KeyPair {
        let sk = { sk.to_bytes().to_vec() };
        let pk = { pk.to_bytes().to_vec() };
        KeyPair { sk, pk }
    }
    fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
        Some(ed25519_dalek::SigningKey::from_bytes(sk.try_into().ok()?))
    }
    fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
        ed25519_dalek::VerifyingKey::from_bytes(pk.try_into().ok()?).ok()
    }
    fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
        use ed25519_dalek::Signer;
        sk.sign(msg)
    }
    fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
        out.extend_from_slice(&sig.to_bytes());
    }
    fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
        ed25519_dalek::Signature::from_slice(sig).ok()
    }
    fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
        use ed25519_dalek::Verifier;
        pk.verify(msg, sig).is_ok()
    }
}

pub struct Ed25519AwsLc;
impl Imp for Ed25519AwsLc {
    type Keys = Self::Sk;
    type Sk = aws_lc_rs::signature::Ed25519KeyPair;
    type Pk = aws_lc_rs::signature::ParsedPublicKey;
    type Sig = Buf<64>;
    const INFO: Info = Info {
        alg: "ed25519",
        imp: "aws-lc",
        library: "aws-lc-rs 1.20.0 / aws-lc-sys 0.48.0",
        backend: "C and assembly",
        status: "classical",
        nist_category: 0,
        pk_native: "encoded key held in EVP_PKEY",
        spec_pk: 32,
        spec_sig_max: 64,
        variable_sig: false,
        slow: false,
    };
    fn generate() -> Self::Keys {
        aws_lc_rs::signature::Ed25519KeyPair::generate().expect("keygen")
    }
    fn encode_keys(k: &Self::Keys) -> KeyPair {
        use aws_lc_rs::encoding::AsBigEndian;
        let seed = k.seed().expect("seed");
        let raw: aws_lc_rs::encoding::Curve25519SeedBin<'_> = seed.as_be_bytes().expect("seed");
        KeyPair {
            sk: raw.as_ref().to_vec(),
            pk: aws_pk(k),
        }
    }
    fn decode_sk(sk: &[u8], pk: &[u8]) -> Option<Self::Sk> {
        aws_lc_rs::signature::Ed25519KeyPair::from_seed_and_public_key(sk, pk).ok()
    }
    fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
        aws_parse(&aws_lc_rs::signature::ED25519, pk)
    }
    fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
        Buf::from_slice(sk.sign(msg).as_ref()).expect("64 bytes")
    }
    fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
        out.extend_from_slice(sig.as_slice());
    }
    fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
        Buf::exact(sig)
    }
    fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
        pk.verify_sig(msg, sig.as_slice()).is_ok()
    }
}

fn aws_pk<K: aws_lc_rs::signature::KeyPair>(k: &K) -> Vec<u8> {
    k.public_key().as_ref().to_vec()
}
fn aws_parse(
    alg: &'static dyn aws_lc_rs::signature::VerificationAlgorithm,
    pk: &[u8],
) -> Option<aws_lc_rs::signature::ParsedPublicKey> {
    aws_lc_rs::signature::UnparsedPublicKey::new(alg, pk)
        .parse()
        .ok()
}

// ---------------------------------------------------------------- ECDSA

fn sha256(msg: &[u8]) -> [u8; 32] {
    use sha2::Digest;
    sha2::Sha256::digest(msg).into()
}

pub struct Secp256k1Lib;
impl Imp for Secp256k1Lib {
    type Keys = (Self::Sk, Self::Pk);
    type Sk = secp256k1::SecretKey;
    type Pk = secp256k1::PublicKey;
    type Sig = secp256k1::ecdsa::Signature;
    const INFO: Info = Info {
        alg: "ecdsa-secp256k1",
        imp: "libsecp256k1",
        library: "secp256k1 0.33.1 / secp256k1-sys 0.14.1 (libsecp256k1); SHA-256 from sha2 0.11",
        backend: "C (GLV endomorphism); SHA-NI hashing",
        status: "classical",
        nist_category: 0,
        pk_native: "decompressed point",
        spec_pk: 33,
        spec_sig_max: 64,
        variable_sig: false,
        slow: false,
    };
    fn generate() -> Self::Keys {
        loop {
            if let Ok(sk) = secp256k1::SecretKey::from_secret_bytes(os_random::<32>()) {
                let pk = secp256k1::PublicKey::from_secret_key(&sk);
                return (sk, pk);
            }
        }
    }
    fn encode_keys((sk, pk): &Self::Keys) -> KeyPair {
        let sk = { sk.to_secret_bytes().to_vec() };
        let pk = { pk.serialize().to_vec() };
        KeyPair { sk, pk }
    }
    fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
        secp256k1::SecretKey::from_secret_bytes(sk.try_into().ok()?).ok()
    }
    fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
        secp256k1::PublicKey::from_slice(pk).ok()
    }
    fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
        secp256k1::ecdsa::sign(secp256k1::Message::from_digest(sha256(msg)), sk)
    }
    fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
        out.extend_from_slice(&sig.serialize_compact());
    }
    fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
        secp256k1::ecdsa::Signature::from_compact(sig).ok()
    }
    fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
        secp256k1::ecdsa::verify(sig, secp256k1::Message::from_digest(sha256(msg)), pk).is_ok()
    }
}

macro_rules! rustcrypto_ecdsa {
    ($t:ident, $c:ident, $alg:literal, $lib:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = (Self::Sk, Self::Pk);
            type Sk = $c::ecdsa::SigningKey;
            type Pk = $c::ecdsa::VerifyingKey;
            type Sig = $c::ecdsa::Signature;
            const INFO: Info = Info {
                alg: $alg,
                imp: "rustcrypto",
                library: $lib,
                backend: "portable Rust; SHA-NI hashing",
                status: "classical",
                nist_category: 0,
                pk_native: "decompressed point",
                spec_pk: 33,
                spec_sig_max: 64,
                variable_sig: false,
                slow: false,
            };
            fn generate() -> Self::Keys {
                loop {
                    if let Ok(sk) = $c::ecdsa::SigningKey::from_slice(&os_random::<32>()) {
                        let pk = *sk.verifying_key();
                        return (sk, pk);
                    }
                }
            }
            fn encode_keys((sk, pk): &Self::Keys) -> KeyPair {
                let sk = { sk.to_bytes().to_vec() };
                let pk = { pk.to_sec1_point(true).as_bytes().to_vec() };
                KeyPair { sk, pk }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                $c::ecdsa::SigningKey::from_slice(sk).ok()
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                $c::ecdsa::VerifyingKey::from_sec1_bytes(pk).ok()
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                use $c::ecdsa::signature::Signer;
                sk.sign(msg)
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(&sig.to_bytes());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                $c::ecdsa::Signature::from_slice(sig).ok()
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                use $c::ecdsa::signature::Verifier;
                pk.verify(msg, sig).is_ok()
            }
        }
    };
}
rustcrypto_ecdsa!(K256, k256, "ecdsa-secp256k1", "k256 0.14.0");
rustcrypto_ecdsa!(P256, p256, "ecdsa-p256", "p256 0.14.0");

pub struct P256AwsLc;
impl Imp for P256AwsLc {
    type Keys = Self::Sk;
    type Sk = aws_lc_rs::signature::EcdsaKeyPair;
    type Pk = aws_lc_rs::signature::ParsedPublicKey;
    type Sig = Buf<64>;
    const INFO: Info = Info {
        alg: "ecdsa-p256",
        imp: "aws-lc",
        library: "aws-lc-rs 1.20.0 / aws-lc-sys 0.48.0",
        backend: "C and x86-64 assembly (nistz256)",
        status: "classical",
        nist_category: 0,
        pk_native: "decompressed point in EVP_PKEY",
        spec_pk: 33,
        spec_sig_max: 64,
        variable_sig: false,
        slow: false,
    };
    fn generate() -> Self::Keys {
        aws_lc_rs::signature::EcdsaKeyPair::generate(
            &aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED_SIGNING,
        )
        .expect("keygen")
    }
    fn encode_keys(k: &Self::Keys) -> KeyPair {
        use aws_lc_rs::encoding::AsBigEndian;
        let raw: aws_lc_rs::encoding::EcPrivateKeyBin<'_> =
            k.private_key().as_be_bytes().expect("scalar");
        // SEC 1 point compression of the 65-byte uncompressed encoding.
        let full = aws_pk(k);
        assert_eq!(
            (full.len(), full[0]),
            (65, 0x04),
            "uncompressed SEC 1 point"
        );
        let mut pk = Vec::with_capacity(33);
        pk.push(0x02 | (full[64] & 1));
        pk.extend_from_slice(&full[1..33]);
        KeyPair {
            sk: raw.as_ref().to_vec(),
            pk,
        }
    }
    fn decode_sk(sk: &[u8], pk: &[u8]) -> Option<Self::Sk> {
        aws_lc_rs::signature::EcdsaKeyPair::from_private_key_and_public_key(
            &aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED_SIGNING,
            sk,
            pk,
        )
        .ok()
    }
    fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
        aws_parse(&aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED, pk)
    }
    fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
        let rng = aws_lc_rs::rand::SystemRandom::new();
        Buf::from_slice(sk.sign(&rng, msg).expect("sign").as_ref()).expect("64 bytes")
    }
    fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
        out.extend_from_slice(sig.as_slice());
    }
    fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
        Buf::exact(sig)
    }
    fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
        pk.verify_sig(msg, sig.as_slice()).is_ok()
    }
}

// ---------------------------------------------------------------- PQClean (C)

macro_rules! pqclean {
    ($t:ident, $ffi:path, $pre:ident, $kp:ident, $sign:ident, $verify:ident,
     $alg:literal, $imp:literal, $lib:literal, $backend:literal, $status:literal, $cat:literal,
     $pk:literal, $sk:literal, $sigbuf:literal, $sigmax:literal, $var:literal, $slow:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = (Self::Sk, Self::Pk);
            type Sk = Box<[u8; $sk]>;
            type Pk = Box<[u8; $pk]>;
            type Sig = Buf<$sigbuf>;
            const INFO: Info = Info {
                alg: $alg,
                imp: $imp,
                library: $lib,
                backend: $backend,
                status: $status,
                nist_category: $cat,
                pk_native: "encoded bytes (decoded on every verification)",
                spec_pk: $pk,
                spec_sig_max: $sigmax,
                variable_sig: $var,
                slow: $slow,
            };
            fn generate() -> Self::Keys {
                use $ffi as $pre;
                let mut pk = Box::new([0u8; $pk]);
                let mut sk = Box::new([0u8; $sk]);
                // SAFETY: buffers have exactly the sizes the C API documents.
                let rc = unsafe { $pre::$kp(pk.as_mut_ptr(), sk.as_mut_ptr()) };
                assert_eq!(rc, 0, "keypair failed");
                (sk, pk)
            }
            fn encode_keys((sk, pk): &Self::Keys) -> KeyPair {
                let sk = { sk.to_vec() };
                let pk = { pk.to_vec() };
                KeyPair { sk, pk }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                let a: [u8; $sk] = sk.try_into().ok()?;
                Some(Box::new(a))
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                let a: [u8; $pk] = pk.try_into().ok()?;
                Some(Box::new(a))
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                use $ffi as $pre;
                let mut s = Buf {
                    b: [0u8; $sigbuf],
                    len: 0,
                };
                // SAFETY: the output buffer is the documented maximum signature size.
                let rc = unsafe {
                    $pre::$sign(
                        s.b.as_mut_ptr(),
                        &mut s.len,
                        msg.as_ptr(),
                        msg.len(),
                        sk.as_ptr(),
                    )
                };
                assert_eq!(rc, 0, "signing failed");
                s
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(sig.as_slice());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                Buf::from_slice(sig)
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                use $ffi as $pre;
                // SAFETY: pointers and lengths describe live, initialised buffers.
                unsafe {
                    $pre::$verify(
                        sig.b.as_ptr(),
                        sig.len,
                        msg.as_ptr(),
                        msg.len(),
                        pk.as_ptr(),
                    ) == 0
                }
            }
        }
    };
}

pqclean!(
    Falcon512Avx2,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCON512_AVX2_crypto_sign_keypair,
    PQCLEAN_FALCON512_AVX2_crypto_sign_signature,
    PQCLEAN_FALCON512_AVX2_crypto_sign_verify,
    "falcon-512",
    "pqclean-avx2",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, AVX2 build, compressed encoding",
    "pq-prestandard",
    1,
    897,
    1281,
    752,
    752,
    true,
    true
);
pqclean!(
    Falcon512Clean,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCON512_CLEAN_crypto_sign_keypair,
    PQCLEAN_FALCON512_CLEAN_crypto_sign_signature,
    PQCLEAN_FALCON512_CLEAN_crypto_sign_verify,
    "falcon-512",
    "pqclean-ref",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, portable reference, emulated floating point",
    "pq-prestandard",
    1,
    897,
    1281,
    752,
    752,
    true,
    true
);
pqclean!(
    Falcon1024Avx2,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCON1024_AVX2_crypto_sign_keypair,
    PQCLEAN_FALCON1024_AVX2_crypto_sign_signature,
    PQCLEAN_FALCON1024_AVX2_crypto_sign_verify,
    "falcon-1024",
    "pqclean-avx2",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, AVX2 build, compressed encoding",
    "pq-prestandard",
    5,
    1793,
    2305,
    1462,
    1462,
    true,
    true
);
pqclean!(
    Falcon1024Clean,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCON1024_CLEAN_crypto_sign_keypair,
    PQCLEAN_FALCON1024_CLEAN_crypto_sign_signature,
    PQCLEAN_FALCON1024_CLEAN_crypto_sign_verify,
    "falcon-1024",
    "pqclean-ref",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, portable reference, emulated floating point",
    "pq-prestandard",
    5,
    1793,
    2305,
    1462,
    1462,
    true,
    true
);
pqclean!(
    FalconPadded512Avx2,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCONPADDED512_AVX2_crypto_sign_keypair,
    PQCLEAN_FALCONPADDED512_AVX2_crypto_sign_signature,
    PQCLEAN_FALCONPADDED512_AVX2_crypto_sign_verify,
    "falcon-padded-512",
    "pqclean-avx2",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, AVX2 build, fixed-length encoding",
    "pq-prestandard",
    1,
    897,
    1281,
    666,
    666,
    false,
    true
);
pqclean!(
    FalconPadded1024Avx2,
    pqcrypto_falcon::ffi,
    ffi,
    PQCLEAN_FALCONPADDED1024_AVX2_crypto_sign_keypair,
    PQCLEAN_FALCONPADDED1024_AVX2_crypto_sign_signature,
    PQCLEAN_FALCONPADDED1024_AVX2_crypto_sign_verify,
    "falcon-padded-1024",
    "pqclean-avx2",
    "pqcrypto-falcon 0.4.1 (PQClean)",
    "C, AVX2 build, fixed-length encoding",
    "pq-prestandard",
    5,
    1793,
    2305,
    1280,
    1280,
    false,
    true
);

pqclean!(
    MlDsa44Clean,
    crate::schemes::mldsa_ffi,
    ffi,
    clean44_keypair,
    clean44_sign,
    clean44_verify,
    "ml-dsa-44",
    "pqclean-ref",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, portable reference (AVX2 disabled by the crate on Windows)",
    "pq-standard",
    2,
    1312,
    2560,
    2420,
    2420,
    false,
    false
);
pqclean!(
    MlDsa65Clean,
    crate::schemes::mldsa_ffi,
    ffi,
    clean65_keypair,
    clean65_sign,
    clean65_verify,
    "ml-dsa-65",
    "pqclean-ref",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, portable reference (AVX2 disabled by the crate on Windows)",
    "pq-standard",
    3,
    1952,
    4032,
    3309,
    3309,
    false,
    false
);
pqclean!(
    MlDsa87Clean,
    crate::schemes::mldsa_ffi,
    ffi,
    clean87_keypair,
    clean87_sign,
    clean87_verify,
    "ml-dsa-87",
    "pqclean-ref",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, portable reference (AVX2 disabled by the crate on Windows)",
    "pq-standard",
    5,
    2592,
    4896,
    4627,
    4627,
    false,
    false
);

/// FIPS 204 "pure" ML-DSA with an empty context string.
///
/// The PQClean functions *without* the `_ctx` suffix are the same operation with
/// `ctx = NULL, ctxlen = 0`; we call the `_ctx` forms so the empty context is explicit.
#[allow(clippy::missing_safety_doc)]
pub mod mldsa_ffi {
    use pqcrypto_mldsa::ffi as c;
    macro_rules! shim {
        ($kp:ident, $s:ident, $v:ident, $ckp:ident, $cs:ident, $cv:ident) => {
            #[inline(always)]
            pub unsafe fn $kp(pk: *mut u8, sk: *mut u8) -> i32 {
                c::$ckp(pk, sk)
            }
            #[inline(always)]
            pub unsafe fn $s(
                sig: *mut u8,
                siglen: *mut usize,
                m: *const u8,
                mlen: usize,
                sk: *const u8,
            ) -> i32 {
                c::$cs(sig, siglen, m, mlen, core::ptr::null(), 0, sk)
            }
            #[inline(always)]
            pub unsafe fn $v(
                sig: *const u8,
                siglen: usize,
                m: *const u8,
                mlen: usize,
                pk: *const u8,
            ) -> i32 {
                c::$cv(sig, siglen, m, mlen, core::ptr::null(), 0, pk)
            }
        };
    }
    shim!(
        clean44_keypair,
        clean44_sign,
        clean44_verify,
        PQCLEAN_MLDSA44_CLEAN_crypto_sign_keypair,
        PQCLEAN_MLDSA44_CLEAN_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA44_CLEAN_crypto_sign_verify_ctx
    );
    shim!(
        clean65_keypair,
        clean65_sign,
        clean65_verify,
        PQCLEAN_MLDSA65_CLEAN_crypto_sign_keypair,
        PQCLEAN_MLDSA65_CLEAN_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA65_CLEAN_crypto_sign_verify_ctx
    );
    shim!(
        clean87_keypair,
        clean87_sign,
        clean87_verify,
        PQCLEAN_MLDSA87_CLEAN_crypto_sign_keypair,
        PQCLEAN_MLDSA87_CLEAN_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA87_CLEAN_crypto_sign_verify_ctx
    );
    #[cfg(not(windows))]
    shim!(
        avx2_44_keypair,
        avx2_44_sign,
        avx2_44_verify,
        PQCLEAN_MLDSA44_AVX2_crypto_sign_keypair,
        PQCLEAN_MLDSA44_AVX2_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA44_AVX2_crypto_sign_verify_ctx
    );
    #[cfg(not(windows))]
    shim!(
        avx2_65_keypair,
        avx2_65_sign,
        avx2_65_verify,
        PQCLEAN_MLDSA65_AVX2_crypto_sign_keypair,
        PQCLEAN_MLDSA65_AVX2_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA65_AVX2_crypto_sign_verify_ctx
    );
    #[cfg(not(windows))]
    shim!(
        avx2_87_keypair,
        avx2_87_sign,
        avx2_87_verify,
        PQCLEAN_MLDSA87_AVX2_crypto_sign_keypair,
        PQCLEAN_MLDSA87_AVX2_crypto_sign_signature_ctx,
        PQCLEAN_MLDSA87_AVX2_crypto_sign_verify_ctx
    );
}
#[cfg(not(windows))]
pqclean!(
    MlDsa44Avx2,
    crate::schemes::mldsa_ffi,
    ffi,
    avx2_44_keypair,
    avx2_44_sign,
    avx2_44_verify,
    "ml-dsa-44",
    "pqclean-avx2",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, AVX2 build",
    "pq-standard",
    2,
    1312,
    2560,
    2420,
    2420,
    false,
    false
);
#[cfg(not(windows))]
pqclean!(
    MlDsa65Avx2,
    crate::schemes::mldsa_ffi,
    ffi,
    avx2_65_keypair,
    avx2_65_sign,
    avx2_65_verify,
    "ml-dsa-65",
    "pqclean-avx2",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, AVX2 build",
    "pq-standard",
    3,
    1952,
    4032,
    3309,
    3309,
    false,
    false
);
#[cfg(not(windows))]
pqclean!(
    MlDsa87Avx2,
    crate::schemes::mldsa_ffi,
    ffi,
    avx2_87_keypair,
    avx2_87_sign,
    avx2_87_verify,
    "ml-dsa-87",
    "pqclean-avx2",
    "pqcrypto-mldsa 0.1.2 (PQClean)",
    "C, AVX2 build",
    "pq-standard",
    5,
    2592,
    4896,
    4627,
    4627,
    false,
    false
);

// ---------------------------------------------------------------- fn-dsa (Rust)

macro_rules! fndsa {
    ($t:ident, $c:ident, $logn:expr, $skt:ident, $vkt:ident, $kgt:ident, $id:ident,
     $alg:literal, $imp:literal, $lib:literal, $cat:literal, $pk:literal, $sk:literal, $sig:literal,
     |$r:ident| $ok:expr) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = KeyPair;
            type Sk = Box<$c::$skt>;
            type Pk = Box<$c::$vkt>;
            type Sig = Buf<$sig>;
            const INFO: Info = Info {
                alg: $alg,
                imp: $imp,
                library: $lib,
                backend: "Rust intrinsics; AVX2 selected at run time",
                status: "pq-prestandard",
                nist_category: $cat,
                pk_native: "decoded polynomial, precomputed NTT form and key hash",
                spec_pk: $pk,
                spec_sig_max: $sig,
                variable_sig: false,
                slow: true,
            };
            fn generate() -> Self::Keys {
                use $c::KeyPairGenerator;
                let mut k = KeyPair {
                    sk: vec![0u8; $sk],
                    pk: vec![0u8; $pk],
                };
                let mut kg = $c::$kgt::default();
                kg.keygen($logn, &mut rand_core_06::OsRng, &mut k.sk, &mut k.pk);
                k
            }
            fn encode_keys(keys: &Self::Keys) -> KeyPair {
                keys.clone()
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                use $c::SigningKey;
                $c::$skt::decode(sk).map(Box::new)
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                use $c::VerifyingKey;
                $c::$vkt::decode(pk).map(Box::new)
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                use $c::SigningKey;
                let mut s = Buf {
                    b: [0u8; $sig],
                    len: $sig,
                };
                let $r = sk.sign(
                    &mut rand_core_06::OsRng,
                    &$c::DOMAIN_NONE,
                    &$c::$id,
                    msg,
                    &mut s.b,
                );
                assert!($ok, "signing failed");
                s
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(sig.as_slice());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                Buf::exact(sig)
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                use $c::VerifyingKey;
                pk.verify(sig.as_slice(), &$c::DOMAIN_NONE, &$c::$id, msg)
            }
        }
    };
}
fndsa!(
    FnDsa512,
    fn_dsa,
    9,
    SigningKeyStandard,
    VerifyingKey512,
    KeyPairGeneratorStandard,
    HASH_ID_RAW,
    "fn-dsa-512",
    "pornin",
    "fn-dsa 0.4.0 (pre-draft guess at FIPS 206)",
    1,
    897,
    1345,
    666,
    |r| r.is_some()
);
fndsa!(
    FnDsa1024,
    fn_dsa,
    10,
    SigningKeyStandard,
    VerifyingKey1024,
    KeyPairGeneratorStandard,
    HASH_ID_RAW,
    "fn-dsa-1024",
    "pornin",
    "fn-dsa 0.4.0 (pre-draft guess at FIPS 206)",
    5,
    1793,
    2369,
    1280,
    |r| r.is_some()
);
fndsa!(
    FalconPornin512,
    fn_dsa_falcon,
    9,
    SigningKeyStandard,
    VerifyingKey512,
    KeyPairGeneratorStandard,
    HASH_ID_ORIGINAL_FALCON,
    "falcon-padded-512",
    "pornin",
    "fn-dsa 0.2.0 in original-Falcon mode",
    1,
    897,
    1281,
    666,
    |r| matches!(r, ())
);
fndsa!(
    FalconPornin1024,
    fn_dsa_falcon,
    10,
    SigningKeyStandard,
    VerifyingKey1024,
    KeyPairGeneratorStandard,
    HASH_ID_ORIGINAL_FALCON,
    "falcon-padded-1024",
    "pornin",
    "fn-dsa 0.2.0 in original-Falcon mode",
    5,
    1793,
    2305,
    1280,
    |r| matches!(r, ())
);

// ---------------------------------------------------------------- ML-DSA: libcrux

macro_rules! libcrux_mldsa {
    ($t:ident, $m:ident, $vk:ident, $sk:ident, $sig:ident, $kp:ident,
     $alg:literal, $cat:literal, $pkn:literal, $sign:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = Box<libcrux_ml_dsa::$m::$kp>;
            type Sk = Box<libcrux_ml_dsa::$m::$sk>;
            type Pk = Box<libcrux_ml_dsa::$m::$vk>;
            type Sig = libcrux_ml_dsa::$m::$sig;
            const INFO: Info = Info {
                alg: $alg,
                imp: "libcrux-avx2",
                library: "libcrux-ml-dsa 0.0.13",
                backend: "Rust intrinsics; AVX2 selected at run time",
                status: "pq-standard",
                nist_category: $cat,
                pk_native: "encoded bytes (decoded on every verification)",
                spec_pk: $pkn,
                spec_sig_max: $sign,
                variable_sig: false,
                slow: false,
            };
            fn generate() -> Self::Keys {
                Box::new(libcrux_ml_dsa::$m::generate_key_pair(os_random()))
            }
            fn encode_keys(k: &Self::Keys) -> KeyPair {
                KeyPair {
                    sk: k.signing_key.as_slice().to_vec(),
                    pk: k.verification_key.as_slice().to_vec(),
                }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                Some(Box::new(libcrux_ml_dsa::$m::$sk::new(sk.try_into().ok()?)))
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                Some(Box::new(libcrux_ml_dsa::$m::$vk::new(pk.try_into().ok()?)))
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                match libcrux_ml_dsa::$m::sign(sk, msg, b"", os_random()) {
                    Ok(s) => s,
                    Err(_) => panic!("signing failed"),
                }
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(sig.as_slice());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                Some(libcrux_ml_dsa::$m::$sig::new(sig.try_into().ok()?))
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                libcrux_ml_dsa::$m::verify(pk, msg, b"", sig).is_ok()
            }
        }
    };
}
libcrux_mldsa!(
    MlDsa44Libcrux,
    ml_dsa_44,
    MLDSA44VerificationKey,
    MLDSA44SigningKey,
    MLDSA44Signature,
    MLDSA44KeyPair,
    "ml-dsa-44",
    2,
    1312,
    2420
);
libcrux_mldsa!(
    MlDsa65Libcrux,
    ml_dsa_65,
    MLDSA65VerificationKey,
    MLDSA65SigningKey,
    MLDSA65Signature,
    MLDSA65KeyPair,
    "ml-dsa-65",
    3,
    1952,
    3309
);
libcrux_mldsa!(
    MlDsa87Libcrux,
    ml_dsa_87,
    MLDSA87VerificationKey,
    MLDSA87SigningKey,
    MLDSA87Signature,
    MLDSA87KeyPair,
    "ml-dsa-87",
    5,
    2592,
    4627
);

// ---------------------------------------------------------------- ML-DSA: AWS-LC

macro_rules! aws_mldsa {
    ($t:ident, $signing:ident, $ver:ident, $alg:literal, $cat:literal, $pkn:literal, $sign:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = aws_lc_rs::signature::PqdsaKeyPair;
            type Sk = aws_lc_rs::signature::PqdsaKeyPair;
            type Pk = aws_lc_rs::signature::ParsedPublicKey;
            type Sig = Buf<$sign>;
            const INFO: Info = Info {
                alg: $alg,
                imp: "aws-lc",
                library: "aws-lc-rs 1.20.0 / aws-lc-sys 0.48.0 (mldsa-native)",
                // aws-lc gates the mldsa-native backend on OPENSSL_LINUX || OPENSSL_APPLE
                // (crypto/fipsmodule/ml_dsa/mldsa_native_backend.h).
                backend: if cfg!(windows) {
                    "C, portable (native backend not compiled on Windows)"
                } else {
                    "C and assembly, AVX2 selected at run time"
                },
                status: "pq-standard",
                nist_category: $cat,
                pk_native: "encoded key held in EVP_PKEY",
                spec_pk: $pkn,
                spec_sig_max: $sign,
                variable_sig: false,
                slow: false,
            };
            fn generate() -> Self::Keys {
                aws_lc_rs::signature::PqdsaKeyPair::generate(&aws_lc_rs::signature::$signing)
                    .expect("keygen")
            }
            fn encode_keys(k: &Self::Keys) -> KeyPair {
                use aws_lc_rs::encoding::AsRawBytes;
                KeyPair {
                    sk: k
                        .private_key()
                        .as_raw_bytes()
                        .expect("raw key")
                        .as_ref()
                        .to_vec(),
                    pk: aws_pk(k),
                }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                aws_lc_rs::signature::PqdsaKeyPair::from_raw_private_key(
                    &aws_lc_rs::signature::$signing,
                    sk,
                )
                .ok()
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                aws_parse(&aws_lc_rs::signature::$ver, pk)
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                let mut s = Buf {
                    b: [0u8; $sign],
                    len: 0,
                };
                s.len = sk.sign(msg, &mut s.b).expect("sign");
                s
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(sig.as_slice());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                Buf::exact(sig)
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                pk.verify_sig(msg, sig.as_slice()).is_ok()
            }
        }
    };
}
aws_mldsa!(
    MlDsa44AwsLc,
    ML_DSA_44_SIGNING,
    ML_DSA_44,
    "ml-dsa-44",
    2,
    1312,
    2420
);
aws_mldsa!(
    MlDsa65AwsLc,
    ML_DSA_65_SIGNING,
    ML_DSA_65,
    "ml-dsa-65",
    3,
    1952,
    3309
);
aws_mldsa!(
    MlDsa87AwsLc,
    ML_DSA_87_SIGNING,
    ML_DSA_87,
    "ml-dsa-87",
    5,
    2592,
    4627
);

// ---------------------------------------------------------------- ML-DSA: RustCrypto

macro_rules! rc_mldsa {
    ($t:ident, $p:ident, $alg:literal, $cat:literal, $pkn:literal, $sign:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = Box<ml_dsa::SigningKey<ml_dsa::$p>>;
            type Sk = Box<ml_dsa::SigningKey<ml_dsa::$p>>;
            type Pk = Box<ml_dsa::VerifyingKey<ml_dsa::$p>>;
            type Sig = Box<ml_dsa::Signature<ml_dsa::$p>>;
            const INFO: Info = Info {
                alg: $alg,
                imp: "rustcrypto",
                library: "ml-dsa 0.1.3",
                backend: "portable Rust",
                status: "pq-standard",
                nist_category: $cat,
                pk_native: "decoded polynomials with expanded matrix",
                spec_pk: $pkn,
                spec_sig_max: $sign,
                variable_sig: false,
                slow: false,
            };
            fn generate() -> Self::Keys {
                Box::new(ml_dsa::SigningKey::from_seed(&os_random::<32>().into()))
            }
            fn encode_keys(k: &Self::Keys) -> KeyPair {
                KeyPair {
                    sk: k.to_seed().to_vec(),
                    pk: k.expanded_key().verifying_key().encode().to_vec(),
                }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                let seed: [u8; 32] = sk.try_into().ok()?;
                Some(Box::new(ml_dsa::SigningKey::from_seed(&seed.into())))
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                Some(Box::new(ml_dsa::VerifyingKey::decode(&pk.try_into().ok()?)))
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                // FIPS 204 pure mode, empty context, hedged with 32 random bytes.
                let rnd = os_random::<32>();
                Box::new(
                    sk.expanded_key()
                        .sign_internal(&[&[0, 0], msg], &rnd.into()),
                )
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(&sig.encode());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                ml_dsa::Signature::decode(&sig.try_into().ok()?).map(Box::new)
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                pk.verify_with_context(msg, b"", sig)
            }
        }
    };
}
rc_mldsa!(MlDsa44Rc, MlDsa44, "ml-dsa-44", 2, 1312, 2420);
rc_mldsa!(MlDsa65Rc, MlDsa65, "ml-dsa-65", 3, 1952, 3309);
rc_mldsa!(MlDsa87Rc, MlDsa87, "ml-dsa-87", 5, 2592, 4627);

// ---------------------------------------------------------------- SLH-DSA: RustCrypto

macro_rules! rc_slhdsa {
    ($t:ident, $p:ident, $alg:literal, $cat:literal, $pkn:literal, $skn:literal, $sign:literal) => {
        pub struct $t;
        impl Imp for $t {
            type Keys = Self::Sk;
            type Sk = slh_dsa::SigningKey<slh_dsa::$p>;
            type Pk = slh_dsa::VerifyingKey<slh_dsa::$p>;
            type Sig = Box<slh_dsa::Signature<slh_dsa::$p>>;
            const INFO: Info = Info {
                alg: $alg,
                imp: "rustcrypto",
                library: "slh-dsa 0.2.0",
                backend: "portable Rust; SHA-NI compression",
                status: "pq-standard",
                nist_category: $cat,
                pk_native: "decoded seeds",
                spec_pk: $pkn,
                spec_sig_max: $sign,
                variable_sig: false,
                slow: true,
            };
            fn generate() -> Self::Keys {
                let s = os_random::<{ 3 * $skn / 4 }>();
                let n = $skn / 4;
                slh_dsa::SigningKey::slh_keygen_internal(&s[..n], &s[n..2 * n], &s[2 * n..])
            }
            fn encode_keys(k: &Self::Keys) -> KeyPair {
                KeyPair {
                    sk: k.to_bytes().to_vec(),
                    pk: AsRef::<Self::Pk>::as_ref(k).to_bytes().to_vec(),
                }
            }
            fn decode_sk(sk: &[u8], _pk: &[u8]) -> Option<Self::Sk> {
                slh_dsa::SigningKey::try_from(sk).ok()
            }
            fn decode_pk(pk: &[u8]) -> Option<Self::Pk> {
                slh_dsa::VerifyingKey::try_from(pk).ok()
            }
            fn sign(sk: &mut Self::Sk, msg: &[u8]) -> Self::Sig {
                let rnd = os_random::<{ $skn / 4 }>();
                Box::new(
                    sk.try_sign_with_context(msg, b"", Some(&rnd))
                        .expect("sign"),
                )
            }
            fn encode_sig(sig: &Self::Sig, out: &mut Vec<u8>) {
                out.extend_from_slice(&sig.to_bytes());
            }
            fn decode_sig(sig: &[u8]) -> Option<Self::Sig> {
                slh_dsa::Signature::try_from(sig).ok().map(Box::new)
            }
            fn verify(pk: &Self::Pk, msg: &[u8], sig: &Self::Sig) -> bool {
                pk.try_verify_with_context(msg, b"", sig).is_ok()
            }
        }
    };
}
rc_slhdsa!(SlhSha2128s, Sha2_128s, "slh-dsa-sha2-128s", 1, 32, 64, 7856);
rc_slhdsa!(
    SlhSha2128f,
    Sha2_128f,
    "slh-dsa-sha2-128f",
    1,
    32,
    64,
    17088
);

/// Invoke `$mac!(Type)` for every implementation available on this target.
#[macro_export]
macro_rules! for_each_imp {
    ($mac:ident) => {
        $mac!(Ed25519Dalek);
        $mac!(Ed25519AwsLc);
        $mac!(Secp256k1Lib);
        $mac!(K256);
        $mac!(P256AwsLc);
        $mac!(P256);
        $mac!(Falcon512Avx2);
        $mac!(Falcon512Clean);
        $mac!(FalconPadded512Avx2);
        $mac!(FalconPornin512);
        $mac!(FnDsa512);
        $mac!(Falcon1024Avx2);
        $mac!(Falcon1024Clean);
        $mac!(FalconPadded1024Avx2);
        $mac!(FalconPornin1024);
        $mac!(FnDsa1024);
        $mac!(MlDsa44Libcrux);
        $mac!(MlDsa44AwsLc);
        $mac!(MlDsa44Clean);
        $mac!(MlDsa44Rc);
        $mac!(MlDsa65Libcrux);
        $mac!(MlDsa65AwsLc);
        $mac!(MlDsa65Clean);
        $mac!(MlDsa65Rc);
        $mac!(MlDsa87Libcrux);
        $mac!(MlDsa87AwsLc);
        $mac!(MlDsa87Clean);
        $mac!(MlDsa87Rc);
        $mac!(SlhSha2128s);
        $mac!(SlhSha2128f);
        #[cfg(not(windows))]
        $mac!(MlDsa44Avx2);
        #[cfg(not(windows))]
        $mac!(MlDsa65Avx2);
        #[cfg(not(windows))]
        $mac!(MlDsa87Avx2);
    };
}
