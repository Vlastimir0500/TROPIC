//! Descriptive statistics and interval estimates.
//!
//! Two kinds of quantity are kept apart throughout:
//! * *operation percentiles* are quantiles of individually timed operations;
//! * *confidence intervals* treat each independent process run as one observation.

pub fn mean(x: &[f64]) -> f64 {
    x.iter().sum::<f64>() / x.len() as f64
}

/// Sample standard deviation (n - 1 denominator); NaN for fewer than two values.
pub fn std_dev(x: &[f64]) -> f64 {
    if x.len() < 2 {
        return f64::NAN;
    }
    let m = mean(x);
    (x.iter().map(|v| (v - m).powi(2)).sum::<f64>() / (x.len() - 1) as f64).sqrt()
}

/// Linear-interpolation quantile (Hyndman-Fan type 7) of an ascending slice.
pub fn quantile_sorted(s: &[f64], p: f64) -> f64 {
    assert!(!s.is_empty() && (0.0..=1.0).contains(&p));
    let h = (s.len() - 1) as f64 * p;
    let (lo, hi) = (h.floor() as usize, h.ceil() as usize);
    s[lo] + (h - lo as f64) * (s[hi] - s[lo])
}

pub fn sorted(x: &[f64]) -> Vec<f64> {
    let mut s = x.to_vec();
    s.sort_by(f64::total_cmp);
    s
}

pub fn median(x: &[f64]) -> f64 {
    quantile_sorted(&sorted(x), 0.5)
}

/// A percentile is reported only if at least ten observations lie beyond it.
pub fn supported_quantile(s: &[f64], p: f64) -> Option<f64> {
    (s.len() as f64 * (1.0 - p) >= 10.0 - 1e-9).then(|| quantile_sorted(s, p))
}

fn ln_gamma(x: f64) -> f64 {
    // Lanczos approximation, g = 7, n = 9.
    const C: [f64; 9] = [
        0.999_999_999_999_809_9,
        676.520_368_121_885_1,
        -1_259.139_216_722_402_8,
        771.323_428_777_653_1,
        -176.615_029_162_140_6,
        12.507_343_278_686_905,
        -0.138_571_095_265_720_12,
        9.984_369_578_019_572e-6,
        1.505_632_735_149_311_6e-7,
    ];
    let x = x - 1.0;
    let t = x + 7.5;
    let a = (1..9).fold(C[0], |a, i| a + C[i] / (x + i as f64));
    0.5 * (2.0 * std::f64::consts::PI).ln() + (x + 0.5) * t.ln() - t + a.ln()
}

/// Regularised incomplete beta function by Lentz's continued fraction.
fn inc_beta(a: f64, b: f64, x: f64) -> f64 {
    if x <= 0.0 {
        return 0.0;
    }
    if x >= 1.0 {
        return 1.0;
    }
    if x > (a + 1.0) / (a + b + 2.0) {
        return 1.0 - inc_beta(b, a, 1.0 - x);
    }
    let front =
        (ln_gamma(a + b) - ln_gamma(a) - ln_gamma(b) + a * x.ln() + b * (1.0 - x).ln()).exp() / a;
    let tiny = 1e-300;
    let (mut c, mut d) = (1.0f64, 1.0 - (a + b) * x / (a + 1.0));
    d = 1.0 / if d.abs() < tiny { tiny } else { d };
    let mut h = d;
    for m in 1..500 {
        let m = m as f64;
        let mut step = |num: f64| {
            d = 1.0 + num * d;
            d = 1.0 / if d.abs() < tiny { tiny } else { d };
            c = 1.0 + num / c;
            if c.abs() < tiny {
                c = tiny;
            }
            h *= d * c;
            (d * c - 1.0).abs()
        };
        step(m * (b - m) * x / ((a + 2.0 * m - 1.0) * (a + 2.0 * m)));
        if step(-(a + m) * (a + b + m) * x / ((a + 2.0 * m) * (a + 2.0 * m + 1.0))) < 1e-15 {
            break;
        }
    }
    front * h
}

/// Two-sided 95 % critical value of Student's t distribution.
pub fn t95(df: usize) -> f64 {
    let v = df as f64;
    let two_sided = |t: f64| inc_beta(v / 2.0, 0.5, v / (v + t * t));
    let (mut lo, mut hi) = (0.0, 1000.0);
    for _ in 0..200 {
        let mid = 0.5 * (lo + hi);
        if two_sided(mid) > 0.05 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    0.5 * (lo + hi)
}

#[derive(Debug, Clone, Copy, serde::Serialize)]
pub struct Interval {
    pub estimate: f64,
    pub lo: f64,
    pub hi: f64,
    pub runs: usize,
}

/// Mean of independent per-run values with a 95 % t interval.
pub fn run_interval(per_run: &[f64]) -> Interval {
    let m = mean(per_run);
    let n = per_run.len();
    let half = if n < 2 {
        f64::NAN
    } else {
        t95(n - 1) * std_dev(per_run) / (n as f64).sqrt()
    };
    Interval {
        estimate: m,
        lo: m - half,
        hi: m + half,
        runs: n,
    }
}

/// Geometric-mean ratio `a/b` from run-paired values, with a 95 % t interval on the log scale.
pub fn paired_ratio(a: &[f64], b: &[f64]) -> Interval {
    assert_eq!(a.len(), b.len());
    let l: Vec<f64> = a.iter().zip(b).map(|(x, y)| (x / y).ln()).collect();
    let i = run_interval(&l);
    Interval {
        estimate: i.estimate.exp(),
        lo: i.lo.exp(),
        hi: i.hi.exp(),
        runs: i.runs,
    }
}
