//! Analytical transaction, storage, bandwidth and verification cost model.
//!
//! Inputs are measured sizes and latencies; outputs are projections, never
//! demonstrations of blockchain throughput. Equation numbers refer to the report.
use crate::units::*;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Deserialize)]
pub struct Config {
    pub tps: Vec<f64>,
    pub payload_bytes: Vec<f64>,
    pub default_payload_bytes: f64,
    pub signatures_per_tx: Vec<f64>,
    pub new_account_fraction: Vec<f64>,
    pub default_new_account_fraction: f64,
    pub reference_bytes: f64,
    pub registration_overhead_bytes: f64,
    pub state_entry_overhead_bytes: f64,
    pub block_bytes: Vec<f64>,
    pub block_interval_s: Vec<f64>,
    pub block_header_bytes: f64,
    pub verification_share_of_interval: f64,
    pub target_core_utilisation: f64,
    pub days_per_month: f64,
    pub days_per_year: f64,
}

/// Measured inputs for one scheme.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Scheme {
    pub alg: String,
    pub imp: String,
    pub pk: f64,
    /// Mean encoded signature length over observed signatures.
    pub sig: f64,
    /// Mean time to verify from encoded bytes on one P-core, microseconds.
    pub verify_us: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KeyMode {
    /// Scenario A: the public key travels with every signature.
    Inline,
    /// Scenario B: the key is registered once and referenced afterwards.
    Registered,
}

#[derive(Debug, Clone, Copy)]
pub struct Workload {
    pub mode: KeyMode,
    pub tps: f64,
    pub payload: f64,
    pub sigs_per_tx: f64,
    pub new_fraction: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct Projection {
    pub auth_bytes_per_tx: f64,
    pub tx_bytes: f64,
    pub auth_share: f64,
    pub auth_mbit_s: f64,
    pub total_mbit_s: f64,
    pub chain_gb_day: f64,
    pub chain_gb_month: f64,
    pub chain_gb_year: f64,
    pub auth_gb_day: f64,
    pub auth_gb_year: f64,
    pub state_gb_day: f64,
    pub state_gb_year: f64,
    pub verify_core_seconds_per_s: f64,
    pub cores_required: f64,
}

/// Expected authentication bytes per transaction.
///
/// Inline: `k (|pk| + |sig|)`.
/// Registered: `k (|sig| + f (|pk| + h) + (1 - f) r)`.
pub fn auth_bytes(s: &Scheme, w: &Workload, c: &Config) -> f64 {
    let per_sig = match w.mode {
        KeyMode::Inline => s.pk + s.sig,
        KeyMode::Registered => {
            s.sig
                + w.new_fraction * (s.pk + c.registration_overhead_bytes)
                + (1.0 - w.new_fraction) * c.reference_bytes
        }
    };
    w.sigs_per_tx * per_sig
}

/// Permanent account state created per transaction (registered mode only).
pub fn state_bytes_per_tx(s: &Scheme, w: &Workload, c: &Config) -> f64 {
    match w.mode {
        KeyMode::Inline => 0.0,
        KeyMode::Registered => {
            w.sigs_per_tx * w.new_fraction * (s.pk + c.state_entry_overhead_bytes)
        }
    }
}

pub fn project(s: &Scheme, w: &Workload, c: &Config) -> Projection {
    let auth = auth_bytes(s, w, c);
    let tx = w.payload + auth;
    let day = |b: f64| bytes_to_gb(b * w.tps * SECONDS_PER_DAY);
    let load = w.tps * w.sigs_per_tx * s.verify_us * 1e-6;
    let state = state_bytes_per_tx(s, w, c);
    Projection {
        auth_bytes_per_tx: auth,
        tx_bytes: tx,
        auth_share: auth / tx,
        auth_mbit_s: bytes_per_s_to_mbit_per_s(auth * w.tps),
        total_mbit_s: bytes_per_s_to_mbit_per_s(tx * w.tps),
        chain_gb_day: day(tx),
        chain_gb_month: day(tx) * c.days_per_month,
        chain_gb_year: day(tx) * c.days_per_year,
        auth_gb_day: day(auth),
        auth_gb_year: day(auth) * c.days_per_year,
        state_gb_day: day(state),
        state_gb_year: day(state) * c.days_per_year,
        verify_core_seconds_per_s: load,
        cores_required: (load / c.target_core_utilisation).ceil(),
    }
}

/// Mean public-key bytes per signature for an account that signs `n` times.
pub fn amortised_key_bytes(pk: f64, n: f64, c: &Config) -> f64 {
    (pk + c.registration_overhead_bytes + (n - 1.0) * c.reference_bytes) / n
}

/// Smallest whole number of signatures for which registration (including its state
/// entry) costs fewer total bytes than sending the key every time. None if never.
pub fn break_even_signatures(pk: f64, c: &Config, count_state: bool) -> Option<u64> {
    if pk <= c.reference_bytes {
        return None;
    }
    let state = if count_state {
        pk + c.state_entry_overhead_bytes
    } else {
        0.0
    };
    let fixed = c.registration_overhead_bytes + pk - c.reference_bytes + state;
    // Registered < inline  <=>  n (pk - r) > fixed.
    Some((fixed / (pk - c.reference_bytes)).floor() as u64 + 1)
}

#[derive(Debug, Clone, Serialize)]
pub struct BlockLimits {
    pub tx_by_size: f64,
    pub tx_by_cpu: f64,
    pub tx_per_block: f64,
    pub tps: f64,
    pub binding: &'static str,
    pub auth_share_of_block: f64,
}

/// Transactions per block under a byte limit and a single-core verification budget.
pub fn block_limits(
    s: &Scheme,
    w: &Workload,
    c: &Config,
    block_bytes: f64,
    interval: f64,
) -> BlockLimits {
    let auth = auth_bytes(s, w, c);
    let tx = w.payload + auth;
    let by_size = ((block_bytes - c.block_header_bytes) / tx).floor();
    let by_cpu = (interval * c.verification_share_of_interval
        / (w.sigs_per_tx * s.verify_us * 1e-6))
        .floor();
    let n = by_size.min(by_cpu);
    BlockLimits {
        tx_by_size: by_size,
        tx_by_cpu: by_cpu,
        tx_per_block: n,
        tps: n / interval,
        binding: if by_size <= by_cpu { "bytes" } else { "cpu" },
        auth_share_of_block: n * auth / block_bytes,
    }
}
