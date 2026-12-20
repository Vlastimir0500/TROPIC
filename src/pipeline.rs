//! Pipelined and sequential transaction authentication with real signature verification.
//!
//! source/link -> ring -> verification workers -> in-order recorder -> block writer
//!
//! Link and storage *limits* are emulated by pacing inside the process; copies, parsing,
//! verification, recording and (in the `buffered`/`durable` modes) file writes are real work.
use crate::harness::verify_wire;
use crate::platform::*;
use crate::schemes::*;
use crate::workload::{parse_tx, write_tx, Rng, TX_HEADER};
use serde::{Deserialize, Serialize};
use std::cell::UnsafeCell;
use std::collections::VecDeque;
use std::io::{Seek, SeekFrom, Write};
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, AtomicU8, Ordering::*};
use std::sync::Mutex;

pub type Verifier = fn(&[u8], &[u8], &[u8]) -> bool;

/// Two verification back ends for the *same* serialized transactions.
pub struct Scheme {
    pub name: &'static str,
    /// (label, function); index 0 is the slower library, index 1 the faster one.
    pub verifiers: [(&'static str, Verifier); 2],
    make: fn(usize, usize, u64) -> Vec<Tx>,
}

pub struct Tx {
    pub bytes: Vec<u8>,
    pub payload: usize,
    pub valid: bool,
}

/// `n` distinct signed transactions under 16 fresh local test keys; one in 128 is tampered with.
fn make<I: Imp>(n: usize, payload: usize, seed: u64) -> Vec<Tx> {
    let mut rng = Rng(seed);
    let mut keys: Vec<_> = (0..16)
        .map(|_| {
            let kp = I::encode_keys(&I::generate());
            let sk = I::decode_sk(&kp.sk, &kp.pk).expect("own key decodes");
            (kp.pk, sk)
        })
        .collect();
    (0..n)
        .map(|i| {
            let mut msg = rng.bytes(payload);
            let (pk, sk) = &mut keys[i % 16];
            let mut sig = Vec::new();
            I::encode_sig(&I::sign(sk, &msg), &mut sig);
            let valid = i % 128 != 127;
            if !valid {
                let at = rng.below(payload);
                msg[at] ^= 1;
            }
            let mut bytes = Vec::new();
            write_tx(&mut bytes, &msg, pk, &sig);
            Tx {
                bytes,
                payload,
                valid,
            }
        })
        .collect()
}

static SCHEMES: [Scheme; 3] = [
    Scheme {
        name: "ed25519",
        verifiers: [
            ("aws-lc", verify_wire::<Ed25519AwsLc>),
            ("dalek", verify_wire::<Ed25519Dalek>),
        ],
        make: make::<Ed25519Dalek>,
    },
    Scheme {
        name: "falcon-512",
        verifiers: [
            ("pqclean-avx2", verify_wire::<FalconPadded512Avx2>),
            ("fn-dsa", verify_wire::<FalconPornin512>),
        ],
        make: make::<FalconPadded512Avx2>,
    },
    Scheme {
        name: "ml-dsa-44",
        verifiers: [
            ("pqclean-portable", verify_wire::<MlDsa44Clean>),
            ("libcrux-avx2", verify_wire::<MlDsa44Libcrux>),
        ],
        make: make::<MlDsa44Libcrux>,
    },
];

pub fn schemes() -> &'static [Scheme] {
    &SCHEMES
}
pub fn scheme(name: &str) -> &'static Scheme {
    SCHEMES
        .iter()
        .find(|s| s.name == name)
        .expect("known scheme")
}
impl Scheme {
    pub fn transactions(&self, n: usize, payload: usize, seed: u64) -> Vec<Tx> {
        (self.make)(n, payload, seed)
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Config {
    pub id: String,
    pub scheme: String,
    /// 0 = slower library, 1 = faster library, 2 = no verification (transport calibration).
    pub verifier: usize,
    pub payload: usize,
    pub block: usize,
    /// Verification workers on P- and E-cores. With `placement = "os"` only the sum matters.
    pub p: usize,
    pub e: usize,
    /// `reserved`: one thread per core. `os`: nothing pinned.
    #[serde(default = "reserved")]
    pub placement: String,
    /// `shared` (next free worker), `round_robin`, or `spawn` (threads created per batch, v0 style).
    #[serde(default = "shared")]
    pub policy: String,
    /// `pipeline` or `sequential`.
    #[serde(default = "pipeline")]
    pub mode: String,
    /// Emulated link, bits per second; 0 = not limited.
    #[serde(default)]
    pub net_bps: f64,
    /// `memory`, `emulated`, `buffered` or `durable`.
    #[serde(default = "memory")]
    pub storage: String,
    /// Emulated storage bandwidth in bytes per second.
    #[serde(default)]
    pub disk_bps: f64,
    /// `full` stores the transaction, `pruned` only its payload; both add one verdict byte.
    #[serde(default = "full")]
    pub persist: String,
    /// Arrivals per second; 0 = saturated source.
    #[serde(default)]
    pub rate: f64,
    /// Multiplies the duration of one stage: `none`, `net`, `cpu`, `rec` or `sto`.
    #[serde(default = "none")]
    pub slow: String,
    #[serde(default = "one")]
    pub slow_by: f64,
    /// `off` disables Windows execution-speed throttling, `on` requests it for this process only,
    /// `os` leaves the decision to Windows.
    #[serde(default = "off")]
    pub throttling: String,
    #[serde(default = "secs")]
    pub secs: f64,
}
macro_rules! word {
    ($($f:ident)*) => { $(fn $f() -> String { stringify!($f).into() })* };
}
word!(reserved shared pipeline memory full none off);
fn one() -> f64 {
    1.0
}
fn secs() -> f64 {
    0.6
}

pub const WINDOW: usize = 512;
pub const BUFFERS: usize = 2;
const MIN_BLOCKS: usize = 12;
/// Upper limit on bytes written to the file system in one run.
const FILE_BUDGET: u64 = 192 << 20;
/// The file is overwritten in place from the start after this many bytes.
const FILE_REGION: u64 = 64 << 20;

#[derive(Serialize, Debug, Clone, Default)]
pub struct Outcome {
    pub transactions: u64,
    pub blocks: u64,
    pub rejected: u64,
    pub verdict_errors: u64,
    /// Interval from the end of the first retained block to the end of the last, seconds.
    pub span_s: f64,
    pub span_tx: u64,
    /// Steady throughput `span_tx / span_s`.
    pub tps: f64,
    /// All transactions over the whole run, including start-up and drain.
    pub tps_whole: f64,
    /// Time of `x3` at each block end, and of `y`, seconds from the start (at most 400 of each).
    pub recorded_s: Vec<f64>,
    pub stored_s: Vec<f64>,
    pub wire_bytes: f64,
    pub stored_bytes: f64,
    /// Busy seconds and transactions per worker.
    pub worker_busy_s: Vec<f64>,
    pub worker_tx: Vec<u64>,
    /// Busy time of the other stages, seconds (copying or writing only; waiting excluded).
    pub source_busy_s: f64,
    pub recorder_busy_s: f64,
    pub writer_busy_s: f64,
    pub elapsed_s: f64,
    pub cpu_s: f64,
    /// Received but not yet started, sampled at every 64th record.
    pub queue_mean: f64,
    /// Arrival to recorded / arrival to stored, microseconds, after the first retained block.
    pub latency_us: Option<[f64; 3]>,
    pub stored_latency_us: Option<[f64; 3]>,
    pub file_bytes: u64,
}

struct Slot {
    buf: UnsafeCell<Vec<u8>>,
    /// Index into the transaction pool, for checking the verdict.
    pool: AtomicU32,
    arrived: AtomicU64,
    verdict: AtomicU8,
    /// `j + 1` once transaction `j` has been verified.
    done: AtomicU64,
}
// SAFETY: `buf` is written only by the source, for `j` with `received <= j < recorded + WINDOW`, a
// range no reader touches; `received` (Release/Acquire) hands it to readers, `recorded` hands it back.
unsafe impl Sync for Slot {}

struct BlockBuf(UnsafeCell<Vec<u8>>);
// SAFETY: the recorder owns buffer `m % BUFFERS` until `filled = m + 1`; the writer until `stored = m + 1`.
unsafe impl Sync for BlockBuf {}

/// Polling wait used by every pipeline thread: spins briefly, then offers the core to others.
#[inline]
pub fn wait(mut ready: impl FnMut() -> bool) {
    let mut n = 0u32;
    while !ready() {
        n += 1;
        if n < 256 {
            std::hint::spin_loop();
        } else {
            std::thread::yield_now();
        }
    }
}
#[inline]
fn spin_until(t: u64) {
    wait(|| begin() >= t);
}

/// CPU assignment: two P-cores for link and recorder, one low-power core for the writer, the
/// remaining P- and E-cores for verification.
pub struct Layout {
    pub source: usize,
    pub recorder: usize,
    pub writer: usize,
    pub workers_p: Vec<usize>,
    pub workers_e: Vec<usize>,
}
pub fn layout() -> Option<Layout> {
    let t = topology();
    let of = |c: CoreClass| -> Vec<usize> {
        t.iter()
            .filter(|x| x.class == c && x.smt == 0)
            .map(|x| x.id)
            .collect()
    };
    let (mut p, mut e, l) = (of(CoreClass::P), of(CoreClass::E), of(CoreClass::LpE));
    if p.len() < 3 || e.len() < 2 {
        // Uniform machines: take cores in order.
        let u = of(CoreClass::Uniform);
        if u.len() < 4 {
            return None;
        }
        return Some(Layout {
            source: u[0],
            recorder: u[1],
            writer: u[2],
            workers_p: u[3..].to_vec(),
            workers_e: vec![],
        });
    }
    let source = p.remove(0);
    let recorder = p.remove(0);
    let writer = l.first().copied().unwrap_or_else(|| e.pop().unwrap());
    Some(Layout {
        source,
        recorder,
        writer,
        workers_p: p,
        workers_e: e,
    })
}

fn stored_len(c: &Config, tx: &Tx) -> usize {
    1 + if c.persist == "pruned" {
        tx.payload
    } else {
        tx.bytes.len()
    }
}

fn quantiles(v: &mut [f64]) -> Option<[f64; 3]> {
    if v.len() < 200 {
        return None;
    }
    v.sort_by(f64::total_cmp);
    let q = |p: f64| v[((v.len() - 1) as f64 * p) as usize];
    Some([q(0.5), q(0.95), q(0.99)])
}

struct Writer {
    file: Option<std::fs::File>,
    durable: bool,
    /// Ticks per byte; 0 = not paced.
    pace: f64,
    slow: f64,
    next_free: u64,
    at: u64,
    written: u64,
    busy: u64,
}
impl Writer {
    fn new(c: &Config, hz: f64, path: &Path) -> Self {
        let real = matches!(c.storage.as_str(), "buffered" | "durable");
        Self {
            file: real.then(|| {
                std::fs::OpenOptions::new()
                    .create(true)
                    .write(true)
                    .truncate(false)
                    .open(path)
                    .expect("scratch file")
            }),
            durable: c.storage == "durable",
            pace: if c.storage == "emulated" {
                hz / c.disk_bps
            } else {
                0.0
            },
            slow: if c.slow == "sto" { c.slow_by } else { 1.0 },
            next_free: 0,
            at: 0,
            written: 0,
            busy: 0,
        }
    }
    fn block(&mut self, b: &[u8]) {
        let t = begin();
        if let Some(f) = &mut self.file {
            if self.at + b.len() as u64 > FILE_REGION {
                self.at = 0;
                f.seek(SeekFrom::Start(0)).unwrap();
            }
            f.write_all(b).unwrap();
            self.at += b.len() as u64;
            self.written += b.len() as u64;
            if self.durable {
                f.sync_data().unwrap();
            }
        }
        if self.pace > 0.0 {
            let start = t.max(self.next_free);
            self.next_free = start + (b.len() as f64 * self.pace * self.slow) as u64;
            spin_until(self.next_free);
        } else if self.slow > 1.0 {
            let dt = begin() - t;
            spin_until(t + (dt as f64 * self.slow) as u64);
        }
        self.busy += begin() - t;
    }
}

pub fn throttling(s: &str) -> Option<bool> {
    match s {
        "off" => Some(false),
        "on" => Some(true),
        _ => None,
    }
}

/// Run one configuration. `pool` must come from `scheme(&c.scheme).transactions(_, c.payload, _)`.
pub fn run(c: &Config, pool: &[Tx], hz: f64, scratch: &Path) -> Outcome {
    assert!(c.block > 0 && c.p + c.e > 0 && c.slow_by >= 1.0);
    set_power_throttling(throttling(&c.throttling));
    let verify: Verifier = match c.verifier {
        2 => |_, _, _| true,
        v => scheme(&c.scheme).verifiers[v].1,
    };
    let cpu0 = process_cpu_seconds();
    let mut o = if c.mode == "sequential" {
        sequential(c, pool, hz, scratch, verify)
    } else {
        pipelined(c, pool, hz, scratch, verify)
    };
    o.cpu_s = process_cpu_seconds() - cpu0;
    set_power_throttling(None);
    let mean = |f: &dyn Fn(&Tx) -> usize| {
        pool.iter().map(|t| f(t) as f64).sum::<f64>() / pool.len() as f64
    };
    o.wire_bytes = mean(&|t| t.bytes.len());
    o.stored_bytes = mean(&|t| stored_len(c, t));
    o
}

struct Link {
    per_byte: f64,
    next_free: u64,
    slow: f64,
}
impl Link {
    fn new(c: &Config, hz: f64) -> Self {
        Self {
            per_byte: if c.net_bps > 0.0 {
                hz * 8.0 / c.net_bps
            } else {
                0.0
            },
            next_free: 0,
            slow: if c.slow == "net" { c.slow_by } else { 1.0 },
        }
    }
    /// Copy one transaction in and hold it for its transmission time. Returns copying ticks.
    fn receive(&mut self, from: &[u8], to: &mut Vec<u8>) -> u64 {
        let t = begin();
        to.clear();
        to.extend_from_slice(from);
        let dt = begin() - t;
        if self.per_byte > 0.0 {
            // Link time not used while the receiver was blocked is lost, as in the recurrence.
            let start = self.next_free.max(t);
            self.next_free = start + (from.len() as f64 * self.per_byte * self.slow) as u64;
            spin_until(self.next_free);
        } else if self.slow > 1.0 {
            spin_until(t + (dt as f64 * self.slow) as u64);
        }
        dt
    }
}

#[inline]
fn check(verify: Verifier, tx: &[u8]) -> bool {
    parse_tx(tx).is_some_and(|v| verify(v.pk, v.payload, v.sig))
}

#[inline]
fn append(pruned: bool, out: &mut Vec<u8>, tx: &[u8], payload: usize, ok: bool) {
    out.push(ok as u8);
    if pruned {
        out.extend_from_slice(&tx[TX_HEADER..][..payload]);
    } else {
        out.extend_from_slice(tx);
    }
}

/// First retained block: a quarter of the run, at least two blocks, is start-up.
fn first_block(n: usize) -> usize {
    (n / 4).max(2).min(n.saturating_sub(2))
}

fn finish(o: &mut Outcome, c: &Config, rec: &[u64], sto: &[u64], t0: u64, hz: f64) {
    let s = |t: u64| (t - t0) as f64 / hz;
    let n = rec.len();
    let (a, b) = (first_block(n), n - 1);
    o.blocks = n as u64;
    o.span_tx = ((b - a) * c.block) as u64;
    o.span_s = s(rec[b]) - s(rec[a]);
    o.tps = o.span_tx as f64 / o.span_s;
    o.elapsed_s = s(sto[b]);
    o.tps_whole = (n * c.block) as f64 / o.elapsed_s;
    let step = n.div_ceil(400);
    o.recorded_s = rec.iter().step_by(step).map(|t| s(*t)).collect();
    o.stored_s = sto.iter().step_by(step).map(|t| s(*t)).collect();
}

/// The source stops at a block boundary once both the time and the block minimum are met.
fn enough(c: &Config, t0: u64, hz: f64, j: usize, bytes: u64) -> bool {
    if !j.is_multiple_of(c.block) || j / c.block < MIN_BLOCKS {
        return false;
    }
    let real = matches!(c.storage.as_str(), "buffered" | "durable");
    (begin() - t0) as f64 / hz >= c.secs || (real && bytes >= FILE_BUDGET)
}

fn sequential(c: &Config, pool: &[Tx], hz: f64, scratch: &Path, verify: Verifier) -> Outcome {
    let cpu = (c.placement == "reserved").then(|| {
        let l = layout().expect("reserved placement needs a known topology");
        if c.p > 0 {
            l.workers_p[0]
        } else {
            l.workers_e[0]
        }
    });
    let body = || {
        if let Some(id) = cpu {
            assert!(pin(id));
        }
        let mut o = Outcome::default();
        let mut link = Link::new(c, hz);
        let mut w = Writer::new(c, hz, scratch);
        let (mut buf, mut block) = (Vec::new(), Vec::new());
        let (mut rec, mut sto) = (Vec::new(), Vec::new());
        let (mut busy, mut src, mut recb, mut bytes) = (0u64, 0u64, 0u64, 0u64);
        let t0 = begin();
        let mut j = 0usize;
        while !enough(c, t0, hz, j, bytes) {
            let tx = &pool[j % pool.len()];
            src += link.receive(&tx.bytes, &mut buf);
            let a = begin();
            let ok = check(verify, &buf);
            let mut b = begin();
            if c.slow == "cpu" {
                spin_until(a + ((b - a) as f64 * c.slow_by) as u64);
                b = begin();
            }
            busy += b - a;
            append(c.persist == "pruned", &mut block, &buf, tx.payload, ok);
            o.rejected += !ok as u64;
            o.verdict_errors += (ok != (tx.valid || c.verifier == 2)) as u64;
            j += 1;
            recb += begin() - b;
            if j.is_multiple_of(c.block) {
                rec.push(begin());
                w.block(&block);
                sto.push(begin());
                bytes += block.len() as u64;
                block.clear();
            }
        }
        o.transactions = j as u64;
        o.worker_tx = vec![j as u64];
        o.worker_busy_s = vec![busy as f64 / hz];
        o.source_busy_s = src as f64 / hz;
        o.recorder_busy_s = recb as f64 / hz;
        o.writer_busy_s = w.busy as f64 / hz;
        o.file_bytes = w.written;
        finish(&mut o, c, &rec, &sto, t0, hz);
        o
    };
    std::thread::scope(|s| s.spawn(body).join().unwrap())
}

/// Everything the pipeline threads share.
struct Shared<'a> {
    c: &'a Config,
    pool: &'a [Tx],
    hz: f64,
    verify: Verifier,
    ring: Vec<Slot>,
    blocks: Vec<BlockBuf>,
    received: AtomicU64,
    next: AtomicU64,
    recorded: AtomicU64,
    filled: AtomicU64,
    stored: AtomicU64,
    /// Number of transactions in the run; `u64::MAX` until the source has decided.
    total: AtomicU64,
    ready: AtomicU32,
    go: AtomicBool,
    t0: AtomicU64,
    /// `None` leaves every thread to the operating system.
    cpus: Option<Layout>,
}

impl Shared<'_> {
    fn place(&self, pick: impl Fn(&Layout) -> usize) {
        if let Some(l) = &self.cpus {
            assert!(pin(pick(l)));
        }
    }
    fn worker_cpu(&self, l: &Layout, w: usize) -> usize {
        if w < self.c.p {
            l.workers_p[w]
        } else {
            l.workers_e[w - self.c.p]
        }
    }
    fn start(&self) -> u64 {
        self.ready.fetch_add(1, AcqRel);
        wait(|| self.go.load(Acquire));
        self.t0.load(Acquire)
    }
    /// True once transaction `j` is available, false if the run ends before it.
    fn available(&self, j: u64) -> bool {
        let mut yes = false;
        wait(|| {
            yes = self.received.load(Acquire) > j;
            yes || self.total.load(Acquire) <= j
        });
        yes
    }
    fn verify_one(&self, j: u64) -> (u64, bool) {
        let slot = &self.ring[j as usize % WINDOW];
        // SAFETY: `received > j` was observed with Acquire and transaction `j` is not yet recorded.
        let tx = unsafe { &*slot.buf.get() };
        let a = begin();
        let ok = check(self.verify, tx);
        let mut b = begin();
        if self.c.slow == "cpu" {
            spin_until(a + ((b - a) as f64 * self.c.slow_by) as u64);
            b = begin();
        }
        slot.verdict.store(ok as u8, Relaxed);
        slot.done.store(j + 1, Release);
        (b - a, ok)
    }

    /// Persistent worker. Returns busy ticks and transactions.
    fn worker(&self, w: usize) -> Vec<(usize, u64, u64)> {
        self.place(|l| self.worker_cpu(l, w));
        self.start();
        let step = (self.c.p + self.c.e) as u64;
        let (mut mine, mut busy, mut n) = (w as u64, 0u64, 0u64);
        loop {
            let j = if self.c.policy == "round_robin" {
                mine += step;
                mine - step
            } else {
                self.next.fetch_add(1, Relaxed)
            };
            if !self.available(j) {
                return vec![(w, busy, n)];
            }
            busy += self.verify_one(j).0;
            n += 1;
        }
    }

    /// The first harness's structure: threads created per batch of 100 per worker, results pushed
    /// through one mutex, and a join before the next batch.
    fn spawning_workers(&self) -> Vec<(usize, u64, u64)> {
        self.start();
        let workers = self.c.p + self.c.e;
        let mut out: Vec<_> = (0..workers).map(|w| (w, 0u64, 0u64)).collect();
        let mut base = 0u64;
        loop {
            let results = Mutex::new(Vec::new());
            std::thread::scope(|s| {
                for w in 0..workers {
                    let results = &results;
                    s.spawn(move || {
                        self.place(|l| self.worker_cpu(l, w));
                        for i in 0..100u64 {
                            let j = base + i * workers as u64 + w as u64;
                            if !self.available(j) {
                                return;
                            }
                            let (dt, ok) = self.verify_one(j);
                            results.lock().unwrap().push((w, dt, ok));
                        }
                    });
                }
            });
            let r = results.into_inner().unwrap();
            for (w, dt, _) in &r {
                out[*w].1 += dt;
                out[*w].2 += 1;
            }
            if r.len() < 100 * workers {
                return out;
            }
            base += 100 * workers as u64;
        }
    }

    /// Returns copying ticks.
    fn source(&self) -> u64 {
        self.place(|l| l.source);
        let t0 = self.start();
        let (c, hz) = (self.c, self.hz);
        let mut link = Link::new(c, hz);
        let (mut copy, mut bytes) = (0u64, 0u64);
        let gap = if c.rate > 0.0 { hz / c.rate } else { 0.0 };
        let mut j = 0usize;
        while !enough(c, t0, hz, j, bytes) {
            let arrival = t0 + (j as f64 * gap) as u64;
            if gap > 0.0 {
                spin_until(arrival);
            }
            wait(|| j as u64 - self.recorded.load(Acquire) < WINDOW as u64);
            let slot = &self.ring[j % WINDOW];
            let k = j % self.pool.len();
            let at = if gap > 0.0 { arrival } else { begin() };
            // SAFETY: `recorded + WINDOW > j >= received`: the source owns this slot.
            copy += link.receive(&self.pool[k].bytes, unsafe { &mut *slot.buf.get() });
            slot.pool.store(k as u32, Relaxed);
            slot.arrived.store(at, Relaxed);
            bytes += stored_len(c, &self.pool[k]) as u64;
            j += 1;
            self.received.store(j as u64, Release);
        }
        self.total.store(j as u64, Release);
        copy
    }

    fn recorder(&self) -> Recorded {
        self.place(|l| l.recorder);
        self.start();
        let c = self.c;
        let slow = if c.slow == "rec" { c.slow_by } else { 1.0 };
        let mut r = Recorded {
            latency: Vec::with_capacity(1 << 20),
            ..Default::default()
        };
        let (mut q_sum, mut q_n) = (0u64, 0u64);
        loop {
            let j = r.n;
            let slot = &self.ring[j as usize % WINDOW];
            let mut got = false;
            wait(|| {
                got = slot.done.load(Acquire) == j + 1;
                got || self.total.load(Acquire) <= j
            });
            if !got {
                break;
            }
            let m = j as usize / c.block;
            if (j as usize).is_multiple_of(c.block) {
                wait(|| self.stored.load(Acquire) + BUFFERS as u64 > m as u64);
            }
            let a = begin();
            let tx = &self.pool[slot.pool.load(Relaxed) as usize];
            let ok = slot.verdict.load(Relaxed) == 1;
            // SAFETY: `done` hands over transaction `j`.
            let bytes = unsafe { &*slot.buf.get() };
            // SAFETY: `stored` handed buffer `m % BUFFERS` back to the recorder.
            let out = unsafe { &mut *self.blocks[m % BUFFERS].0.get() };
            append(c.persist == "pruned", out, bytes, tx.payload, ok);
            r.rejected += !ok as u64;
            r.errors += (ok != (tx.valid || c.verifier == 2)) as u64;
            if j.is_multiple_of(64) {
                let (x, y) = (self.received.load(Relaxed), self.next.load(Relaxed));
                q_sum += x.saturating_sub(y);
                q_n += 1;
            }
            if slow > 1.0 {
                spin_until(a + ((begin() - a) as f64 * slow) as u64);
            }
            let now = begin();
            r.busy += now - a;
            if r.latency.len() < r.latency.capacity() {
                r.latency.push((slot.arrived.load(Relaxed), now));
            }
            r.n += 1;
            self.recorded.store(r.n, Release);
            if (r.n as usize).is_multiple_of(c.block) {
                r.ends.push(now);
                self.filled.store(m as u64 + 1, Release);
            }
        }
        r.queue = q_sum as f64 / q_n.max(1) as f64;
        r
    }

    /// Returns block completion times, busy ticks and file bytes.
    fn writer(&self, scratch: &Path) -> (Vec<u64>, u64, u64) {
        self.place(|l| l.writer);
        let mut w = Writer::new(self.c, self.hz, scratch);
        self.start();
        let mut ends = Vec::new();
        loop {
            let m = ends.len() as u64;
            let mut got = false;
            wait(|| {
                got = self.filled.load(Acquire) > m;
                got || self.total.load(Acquire) <= m * self.c.block as u64
            });
            if !got {
                return (ends, w.busy, w.written);
            }
            // SAFETY: `filled > m` hands buffer `m % BUFFERS` to this thread.
            let b = unsafe { &mut *self.blocks[m as usize % BUFFERS].0.get() };
            w.block(b);
            b.clear();
            ends.push(begin());
            self.stored.store(m + 1, Release);
        }
    }
}

#[derive(Default)]
struct Recorded {
    n: u64,
    ends: Vec<u64>,
    busy: u64,
    rejected: u64,
    errors: u64,
    queue: f64,
    /// (arrival, recorded) of the first 2^20 transactions.
    latency: Vec<(u64, u64)>,
}

fn pipelined(c: &Config, pool: &[Tx], hz: f64, scratch: &Path, verify: Verifier) -> Outcome {
    let workers = c.p + c.e;
    let max_len = pool.iter().map(|t| t.bytes.len()).max().unwrap();
    let cpus = (c.placement == "reserved").then(|| {
        let l = layout().expect("reserved placement needs a known topology");
        assert!(c.p <= l.workers_p.len() && c.e <= l.workers_e.len());
        l
    });
    let x = Shared {
        c,
        pool,
        hz,
        verify,
        ring: (0..WINDOW)
            .map(|_| Slot {
                buf: UnsafeCell::new(Vec::with_capacity(max_len)),
                pool: AtomicU32::new(0),
                arrived: AtomicU64::new(0),
                verdict: AtomicU8::new(0),
                done: AtomicU64::new(0),
            })
            .collect(),
        blocks: (0..BUFFERS)
            .map(|_| {
                // Touch the memory once so that page faults do not fall into the run.
                let mut v = vec![1u8; c.block * (max_len + 1)];
                v.clear();
                BlockBuf(UnsafeCell::new(v))
            })
            .collect(),
        received: AtomicU64::new(0),
        next: AtomicU64::new(0),
        recorded: AtomicU64::new(0),
        filled: AtomicU64::new(0),
        stored: AtomicU64::new(0),
        total: AtomicU64::new(u64::MAX),
        ready: AtomicU32::new(0),
        go: AtomicBool::new(false),
        t0: AtomicU64::new(0),
        cpus,
    };
    let x = &x;
    let mut o = Outcome::default();
    std::thread::scope(|s| {
        let verifying: Vec<_> = if c.policy == "spawn" {
            vec![s.spawn(move || x.spawning_workers())]
        } else {
            (0..workers).map(|w| s.spawn(move || x.worker(w))).collect()
        };
        let source = s.spawn(move || x.source());
        let recorder = s.spawn(move || x.recorder());
        let writer = s.spawn(move || x.writer(scratch));
        let threads = verifying.len() as u32 + 3;
        wait(|| x.ready.load(Acquire) == threads);
        let t0 = begin();
        x.t0.store(t0, Release);
        x.go.store(true, Release);

        o.worker_busy_s = vec![0.0; workers];
        o.worker_tx = vec![0; workers];
        for h in verifying {
            for (w, busy, n) in h.join().unwrap() {
                o.worker_busy_s[w] = busy as f64 / hz;
                o.worker_tx[w] = n;
            }
        }
        o.source_busy_s = source.join().unwrap() as f64 / hz;
        let r = recorder.join().unwrap();
        let (stored, busy, written) = writer.join().unwrap();
        assert_eq!(r.ends.len(), stored.len());
        o.transactions = r.n;
        o.rejected = r.rejected;
        o.verdict_errors = r.errors;
        o.queue_mean = r.queue;
        o.recorder_busy_s = r.busy as f64 / hz;
        o.writer_busy_s = busy as f64 / hz;
        o.file_bytes = written;
        finish(&mut o, c, &r.ends, &stored, t0, hz);
        let skip = first_block(r.ends.len()) * c.block;
        let us = |a: u64, b: u64| (b - a) as f64 / hz * 1e6;
        let kept = || r.latency.iter().enumerate().skip(skip);
        let mut a: Vec<f64> = kept().map(|(_, (x, y))| us(*x, *y)).collect();
        let mut b: Vec<f64> = kept()
            .map(|(j, (x, _))| us(*x, stored[j / c.block]))
            .collect();
        o.latency_us = quantiles(&mut a);
        o.stored_latency_us = quantiles(&mut b);
    });
    o
}

/// Event-by-event evaluation of the recurrences in `research/MATHEMATICAL_MODEL.md` (seconds).
/// Returns `x3` at the block ends and `y`. `service` holds one time per worker.
pub struct Recurrence<'a> {
    pub blocks: usize,
    pub block: usize,
    pub window: usize,
    pub buffers: usize,
    pub round_robin: bool,
    pub link: f64,
    pub service: &'a [f64],
    pub record: f64,
    pub store: f64,
}
impl Recurrence<'_> {
    pub fn evaluate(&self) -> (Vec<f64>, Vec<f64>) {
        let mut phi = vec![0.0f64; self.service.len()];
        let mut x3: VecDeque<f64> = vec![0.0; self.window].into();
        let (mut x1, mut last) = (0.0f64, 0.0f64);
        let (mut ends, mut y) = (Vec::new(), Vec::<f64>::new());
        for j in 0..self.blocks * self.block {
            x1 = x1.max(x3.pop_front().unwrap()) + self.link;
            let w = if self.round_robin {
                j % phi.len()
            } else {
                (0..phi.len())
                    .min_by(|a, b| phi[*a].total_cmp(&phi[*b]))
                    .unwrap()
            };
            phi[w] = x1.max(phi[w]) + self.service[w];
            let m = j / self.block;
            let free = if j % self.block == 0 && m >= self.buffers {
                y[m - self.buffers]
            } else {
                0.0
            };
            last = phi[w].max(last).max(free) + self.record;
            x3.push_back(last);
            if (j + 1) % self.block == 0 {
                ends.push(last);
                y.push(last.max(y.last().copied().unwrap_or(0.0)) + self.store);
            }
        }
        (ends, y)
    }
}
