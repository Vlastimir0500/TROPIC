//! Unit conversions. Decimal (SI) prefixes are used everywhere.
pub const SECONDS_PER_DAY: f64 = 86_400.0;

pub fn ticks_to_us(ticks: f64, tsc_hz: f64) -> f64 {
    ticks / tsc_hz * 1e6
}
pub fn bytes_to_gb(b: f64) -> f64 {
    b / 1e9
}
pub fn bytes_per_s_to_mbit_per_s(b: f64) -> f64 {
    b * 8.0 / 1e6
}
/// Operations per second from a mean latency in microseconds.
pub fn per_second(us: f64) -> f64 {
    1e6 / us
}
