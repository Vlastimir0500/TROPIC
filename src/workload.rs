//! Deterministic message content and the transaction wire format used end to end.

/// SplitMix64: reproducible message bytes and shuffles. Not used for any key material.
#[derive(Clone)]
pub struct Rng(pub u64);
impl Rng {
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    /// Uniform integer in `0..n` by rejection.
    pub fn below(&mut self, n: usize) -> usize {
        let n = n as u64;
        let zone = u64::MAX - u64::MAX % n;
        loop {
            let v = self.next_u64();
            if v < zone {
                return (v % n) as usize;
            }
        }
    }
    pub fn shuffle<T>(&mut self, v: &mut [T]) {
        for i in (1..v.len()).rev() {
            v.swap(i, self.below(i + 1));
        }
    }
    pub fn bytes(&mut self, n: usize) -> Vec<u8> {
        let mut v = Vec::with_capacity(n + 8);
        while v.len() < n {
            v.extend_from_slice(&self.next_u64().to_le_bytes());
        }
        v.truncate(n);
        v
    }
}

/// Length-prefixed transaction: `u32 payload_len | u32 pk_len | u32 sig_len | payload | pk | sig`.
pub const TX_HEADER: usize = 12;

pub struct TxView<'a> {
    pub payload: &'a [u8],
    pub pk: &'a [u8],
    pub sig: &'a [u8],
}

pub fn write_tx(out: &mut Vec<u8>, payload: &[u8], pk: &[u8], sig: &[u8]) {
    out.clear();
    for l in [payload.len(), pk.len(), sig.len()] {
        out.extend_from_slice(&u32::try_from(l).expect("field < 4 GiB").to_le_bytes());
    }
    out.extend_from_slice(payload);
    out.extend_from_slice(pk);
    out.extend_from_slice(sig);
}

pub fn parse_tx(tx: &[u8]) -> Option<TxView<'_>> {
    let len = |i: usize| -> Option<usize> {
        Some(u32::from_le_bytes(tx.get(4 * i..4 * i + 4)?.try_into().ok()?) as usize)
    };
    let (a, b, c) = (len(0)?, len(1)?, len(2)?);
    let body = tx.get(TX_HEADER..)?;
    if body.len() != a.checked_add(b)?.checked_add(c)? {
        return None;
    }
    Some(TxView {
        payload: &body[..a],
        pk: &body[a..a + b],
        sig: &body[a + b..],
    })
}
