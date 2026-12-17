//! Diagnostic only. Never a truth score or a gate override.
use super::{Measurement, Reason};
use serde::{Deserialize, Serialize};
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ResidualReadout {
    pub residuals: Vec<f64>,
    pub mass: Measurement<f64>,
    pub entropy: Measurement<f64>,
    pub normalized: Measurement<f64>,
}
pub fn shannon(p: &[f64]) -> Measurement<f64> {
    if p.is_empty()
        || p.iter().any(|x| !x.is_finite() || *x < 0.0)
        || (p.iter().sum::<f64>() - 1.0).abs() > 1e-9
    {
        return Measurement::Unknown(Reason::NonFinite);
    }
    Measurement::Known(p.iter().filter(|x| **x > 0.0).map(|x| -x * x.log2()).sum())
}
pub fn grf(
    base: &[Vec<f64>],
    plus: &[Vec<f64>],
    minus: &[Vec<f64>],
    delta: f64,
) -> ResidualReadout {
    let unknown = |r| ResidualReadout {
        residuals: vec![],
        mass: Measurement::Unknown(r),
        entropy: Measurement::Unknown(r),
        normalized: Measurement::Unknown(r),
    };
    if !delta.is_finite()
        || delta <= 0.0
        || base.is_empty()
        || base.len() != plus.len()
        || base.len() != minus.len()
    {
        return unknown(Reason::NonFinite);
    }
    let denom = 2.0 * delta * delta;
    if !denom.is_finite() || denom <= 0.0 {
        return unknown(Reason::NonFinite);
    }
    let mut residuals = Vec::new();
    for ((b, p), m) in base.iter().zip(plus).zip(minus) {
        if b.is_empty() || b.len() != p.len() || b.len() != m.len() {
            return unknown(Reason::Relation);
        }
        let r = b
            .iter()
            .zip(p)
            .zip(m)
            .map(|((b, p), m)| ((p + m - 2.0 * b) / denom).powi(2))
            .sum::<f64>()
            .sqrt();
        if !r.is_finite() {
            return unknown(Reason::NonFinite);
        }
        residuals.push(r);
    }
    let a = residuals.iter().sum::<f64>();
    if !a.is_finite() {
        return unknown(Reason::NonFinite);
    }
    let entropy = if a > 1e-12 {
        shannon(&residuals.iter().map(|r| r / a).collect::<Vec<_>>())
    } else {
        Measurement::Unknown(Reason::Unavailable)
    };
    let normalized = match &entropy {
        Measurement::Known(h) if residuals.len() >= 2 => {
            Measurement::Known(h / (residuals.len() as f64).log2())
        }
        _ => Measurement::Unknown(Reason::Unavailable),
    };
    ResidualReadout { residuals, mass: Measurement::Known(a), entropy, normalized }
}
pub fn interaction(y00: f64, y10: f64, y01: f64, y11: f64) -> Measurement<f64> {
    let v = y11 - y10 - y01 + y00;
    if v.is_finite() { Measurement::Known(v) } else { Measurement::Unknown(Reason::NonFinite) }
}
