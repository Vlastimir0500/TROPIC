//! Measurement harness used for every reported result.
//!
//! Timing loops are monomorphised per implementation, so the only indirect call is
//! one per *cell*, never one per operation. Inputs are prepared before the timed
//! region, outputs are passed through `black_box` and dropped after it, and every
//! verification verdict is checked after the clock has stopped.
use crate::platform::{begin, end};
use crate::schemes::{Imp, Info, KeyPair};
use crate::workload::{parse_tx, write_tx, Rng};
use serde::{Deserialize, Serialize};
use std::hint::black_box;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Op {
    /// Library key generation, native output.
    Keygen,
    /// Signing with a loaded key, native signature.
    Sign,
    /// Load private key, sign, encode the signature.
    SignWire,
    /// Verification with parsed key and parsed signature.
    Verify,
    /// Decode public key and signature from bytes, then verify.
    VerifyWire,
    /// Sign with a loaded key, build the transaction, parse it and verify from bytes.
    AuthE2e,
    // Components, timed in batches because one call may be shorter than the timer resolution.
    DecodePk,
    DecodeSk,
    DecodeSig,
    EncodeSig,
    EncodeKeys,
}

pub const MAIN_OPS: [Op; 6] = [
    Op::Keygen,
    Op::Sign,
    Op::SignWire,
    Op::Verify,
    Op::VerifyWire,
    Op::AuthE2e,
];
pub const COMPONENT_OPS: [Op; 5] = [
    Op::DecodePk,
    Op::DecodeSk,
    Op::DecodeSig,
    Op::EncodeSig,
    Op::EncodeKeys,
];

impl Op {
    pub fn batch(self) -> u32 {
        if COMPONENT_OPS.contains(&self) {
            20
        } else {
            1
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct Budget {
    pub max_samples: usize,
    pub min_samples: usize,
    pub max_time: Duration,
    pub warmup_time: Duration,
}

/// Raw result of one cell: the cost in TSC ticks of each batch of `batch` operations.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Samples {
    pub batch: u32,
    pub warmup_ops: u64,
    pub ticks: Vec<u64>,
}

/// One independently keyed, encoded signature.
struct Wire {
    keys: KeyPair,
    msg: Vec<u8>,
    sig: Vec<u8>,
}

/// Inputs for one implementation at one message length.
pub struct Fixture<I: Imp> {
    keys: KeyPair,
    sk: I::Sk,
    pk: I::Pk,
    /// Distinct messages signed under one key, with parsed and encoded signatures.
    same_key: Vec<(Vec<u8>, I::Sig, Vec<u8>)>,
    /// Independent keys, one signature each.
    wires: Vec<Wire>,
}

impl<I: Imp> Fixture<I> {
    /// Build inputs: `pool` distinct signatures under one key, and `pool` distinct
    /// signatures spread over several independent keys.
    ///
    /// The pool must be large. With few distinct inputs the branch predictor learns the
    /// data-dependent branches of a verification and understates its cost
    /// (reports/BUG_REPORT.md, B2).
    pub fn new(msg_len: usize, seed: u64, pool: usize) -> Self {
        assert!(pool >= 1);
        let n_key = if I::INFO.slow { 8 } else { 32 }.min(pool);
        // Only the hash-based schemes, whose signing takes up to a fifth of a second, may
        // end up with a smaller pool. The size reached is recorded with every cell.
        let limit = if I::INFO.slow {
            Duration::from_secs(1)
        } else {
            Duration::MAX
        };
        let mut rng = Rng(seed);
        let keys = I::encode_keys(&I::generate());
        let mut sk = I::decode_sk(&keys.sk, &keys.pk).expect("own private key decodes");
        let pk = I::decode_pk(&keys.pk).expect("own public key decodes");
        let t = Instant::now();
        let mut same_key = Vec::with_capacity(pool);
        while same_key.len() < pool && (same_key.len() < 2 || t.elapsed() < limit) {
            let msg = rng.bytes(msg_len);
            let sig = I::sign(&mut sk, &msg);
            let mut enc = Vec::new();
            I::encode_sig(&sig, &mut enc);
            let sig = I::decode_sig(&enc).expect("own signature decodes");
            assert!(I::verify(&pk, &msg, &sig), "fixture signature must verify");
            same_key.push((msg, sig, enc));
        }
        let wire_keys: Vec<KeyPair> = (0..n_key).map(|_| I::encode_keys(&I::generate())).collect();
        let t = Instant::now();
        let mut wires = Vec::with_capacity(pool);
        while wires.len() < pool && (wires.len() < 2 || t.elapsed() < limit) {
            let keys = wire_keys[wires.len() % n_key].clone();
            let msg = rng.bytes(msg_len);
            let mut sk = I::decode_sk(&keys.sk, &keys.pk).expect("decodes");
            let mut sig = Vec::new();
            I::encode_sig(&I::sign(&mut sk, &msg), &mut sig);
            assert!(verify_wire::<I>(&keys.pk, &msg, &sig), "fixture verifies");
            wires.push(Wire { keys, msg, sig });
        }
        Self {
            keys,
            sk,
            pk,
            same_key,
            wires,
        }
    }
}

impl<I: Imp> Fixture<I> {
    /// Distinct signatures in the single-key pool and in the many-key pool.
    pub fn distinct_inputs(&self) -> (usize, usize) {
        use std::collections::HashSet;
        (
            self.same_key
                .iter()
                .map(|x| &x.2)
                .collect::<HashSet<_>>()
                .len(),
            self.wires
                .iter()
                .map(|w| &w.sig)
                .collect::<HashSet<_>>()
                .len(),
        )
    }
}

/// Verify from encoded public key and signature.
#[inline]
pub fn verify_wire<I: Imp>(pk: &[u8], msg: &[u8], sig: &[u8]) -> bool {
    match (I::decode_pk(pk), I::decode_sig(sig)) {
        (Some(pk), Some(sig)) => I::verify(&pk, msg, &sig),
        _ => false,
    }
}

/// Run `f(i)` under the budget. `f` returns the elapsed ticks of its own timed region.
fn collect(budget: &Budget, batch: u32, mut f: impl FnMut(usize) -> u64) -> Samples {
    let mut i = 0usize;
    let t = Instant::now();
    while i < 3 || (t.elapsed() < budget.warmup_time && i < 10_000) {
        f(i);
        i += 1;
    }
    let warmup_ops = i as u64 * batch as u64;
    // Reserve up front so the measurement loop never reallocates.
    let mut ticks = Vec::with_capacity(budget.max_samples);
    let t = Instant::now();
    while ticks.len() < budget.max_samples
        && (ticks.len() < budget.min_samples || t.elapsed() < budget.max_time)
    {
        ticks.push(f(i));
        i += 1;
    }
    Samples {
        batch,
        warmup_ops,
        ticks,
    }
}

macro_rules! timed {
    ($e:expr) => {{
        let t0 = begin();
        let r = black_box($e);
        let t1 = end();
        (t1.saturating_sub(t0), r)
    }};
}

pub fn measure<I: Imp>(fx: &mut Fixture<I>, op: Op, budget: &Budget) -> Samples {
    let batch = op.batch();
    let Fixture {
        keys,
        sk,
        pk,
        same_key,
        wires,
    } = fx;
    let mut buf: Vec<u8> = Vec::with_capacity(I::INFO.spec_sig_max);
    match op {
        Op::Keygen => collect(budget, batch, |_| timed!(I::generate()).0),
        Op::Sign => collect(budget, batch, |i| {
            let msg = &same_key[i % same_key.len()].0;
            timed!(I::sign(sk, black_box(msg))).0
        }),
        Op::SignWire => collect(budget, batch, |i| {
            let w = &wires[i % wires.len()];
            buf.clear();
            timed!({
                let mut sk = I::decode_sk(black_box(&w.keys.sk), &w.keys.pk).expect("decodes");
                I::encode_sig(&I::sign(&mut sk, &w.msg), &mut buf);
            })
            .0
        }),
        Op::Verify => collect(budget, batch, |i| {
            let (msg, sig, _) = &same_key[i % same_key.len()];
            let (t, ok) = timed!(I::verify(black_box(pk), black_box(msg), black_box(sig)));
            assert!(ok, "valid signature rejected during measurement");
            t
        }),
        Op::VerifyWire => collect(budget, batch, |i| {
            let w = &wires[i % wires.len()];
            let (t, ok) = timed!(verify_wire::<I>(
                black_box(&w.keys.pk),
                black_box(&w.msg),
                black_box(&w.sig)
            ));
            assert!(ok, "valid signature rejected during measurement");
            t
        }),
        Op::AuthE2e => {
            let mut tx = Vec::with_capacity(64 * 1024 + 8192);
            collect(budget, batch, |i| {
                let msg = &same_key[i % same_key.len()].0;
                let (t, ok) = timed!({
                    buf.clear();
                    I::encode_sig(&I::sign(sk, black_box(msg)), &mut buf);
                    write_tx(&mut tx, msg, &keys.pk, &buf);
                    let v = parse_tx(black_box(&tx)).expect("well formed");
                    verify_wire::<I>(v.pk, v.payload, v.sig)
                });
                assert!(ok, "end-to-end verification failed");
                t
            })
        }
        Op::DecodePk => collect(budget, batch, |i| {
            let b = &wires[i % wires.len()].keys.pk;
            rep(batch, || I::decode_pk(black_box(b)))
        }),
        Op::DecodeSk => collect(budget, batch, |i| {
            let k = &wires[i % wires.len()].keys;
            rep(batch, || I::decode_sk(black_box(&k.sk), &k.pk))
        }),
        Op::DecodeSig => collect(budget, batch, |i| {
            let b = &same_key[i % same_key.len()].2;
            rep(batch, || I::decode_sig(black_box(b)))
        }),
        Op::EncodeSig => collect(budget, batch, |i| {
            let s = &same_key[i % same_key.len()].1;
            rep(batch, || {
                buf.clear();
                I::encode_sig(black_box(s), &mut buf);
            })
        }),
        Op::EncodeKeys => {
            let k = I::generate();
            collect(budget, batch, |_| {
                rep(batch, || I::encode_keys(black_box(&k)))
            })
        }
    }
}

#[inline(always)]
fn rep<R>(n: u32, mut f: impl FnMut() -> R) -> u64 {
    let t0 = begin();
    for _ in 0..n {
        black_box(f());
    }
    end() - t0
}

/// Observed encoded sizes over `n` fresh signatures (and the key pair that made them).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Sizes {
    pub pk: usize,
    pub sk: usize,
    pub sig: Vec<usize>,
}

/// Distinct inputs per cell unless overridden; chosen from the input-diversity study.
pub const DEFAULT_POOL: usize = 256;

/// Object-safe view of a benchmarkable implementation.
pub trait Bench {
    fn info(&self) -> Info;
    /// Build the fixture for a message length; replaces any previous fixture.
    fn prepare(&mut self, msg_len: usize, seed: u64, pool: usize);
    fn measure(&mut self, op: Op, budget: &Budget) -> Samples;
    /// See [`Fixture::distinct_inputs`].
    fn distinct_inputs(&self) -> (usize, usize);
    fn sizes(&self, n: usize, seed: u64) -> Sizes;
    /// Verify in a loop from wire bytes until `stop`; returns completed operations.
    fn verify_until(&self, stop: &std::sync::atomic::AtomicBool, offset: usize) -> u64;
}

pub struct Runner<I: Imp>(Option<Fixture<I>>);
impl<I: Imp> Default for Runner<I> {
    fn default() -> Self {
        Self(None)
    }
}
impl<I: Imp> Bench for Runner<I> {
    fn info(&self) -> Info {
        I::INFO
    }
    fn prepare(&mut self, msg_len: usize, seed: u64, pool: usize) {
        self.0 = Some(Fixture::new(msg_len, seed, pool));
    }
    fn measure(&mut self, op: Op, budget: &Budget) -> Samples {
        measure(self.0.as_mut().expect("prepare() first"), op, budget)
    }
    fn distinct_inputs(&self) -> (usize, usize) {
        self.0.as_ref().expect("prepare() first").distinct_inputs()
    }
    fn sizes(&self, n: usize, seed: u64) -> Sizes {
        let mut rng = Rng(seed);
        let k = I::encode_keys(&I::generate());
        let mut sk = I::decode_sk(&k.sk, &k.pk).expect("decodes");
        let sig = (0..n)
            .map(|_| {
                let mut out = Vec::new();
                I::encode_sig(&I::sign(&mut sk, &rng.bytes(32)), &mut out);
                out.len()
            })
            .collect();
        Sizes {
            pk: k.pk.len(),
            sk: k.sk.len(),
            sig,
        }
    }
    fn verify_until(&self, stop: &std::sync::atomic::AtomicBool, offset: usize) -> u64 {
        let fx = self.0.as_ref().expect("prepare() first");
        let mut n = 0u64;
        let mut i = offset;
        while !stop.load(std::sync::atomic::Ordering::Relaxed) {
            let w = &fx.wires[i % fx.wires.len()];
            assert!(verify_wire::<I>(
                black_box(&w.keys.pk),
                &w.msg,
                black_box(&w.sig)
            ));
            n += 1;
            i += 1;
        }
        n
    }
}

/// All implementations available on this target.
pub fn all() -> Vec<Box<dyn Bench + Send + Sync>> {
    use crate::schemes::*;
    let mut v: Vec<Box<dyn Bench + Send + Sync>> = Vec::new();
    macro_rules! add {
        ($t:ident) => {
            v.push(Box::new(Runner::<$t>::default()));
        };
    }
    crate::for_each_imp!(add);
    v
}
