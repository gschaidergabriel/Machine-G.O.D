// SPDX-License-Identifier: Apache-2.0

//! Thalamus gating, ported from the original Frankenstein `thalamus.py` (formula and constants
//! verbatim), applied to the channels of the shared workspace.
//!
//! gain = base x (1 - 0.8 x habituation) x attention(mode) x vigilance(0.7..1.3)
//!        x novelty/burst (2.0 on burst, else 1 + 0.5 x novelty) x (1 + feedback)
//!        x (1 + min(0.5 x prediction_error, 0.4)),  clamped to 0..1, salience override = 1.0.
//! A channel below `RELAY_SCHWELLE` is not relayed.
//!
//! Two deliberate deviations from the original, both switchable off with `Config::original()`
//! (the faithful original stays available as the test oracle):
//!  A. Recovery. The original habituation only grows (fixed point 1.0, measured on 2263 gates over
//!     3027 h). Here it decays with `tau_recovery = 4 x tau`, and one presentation counts as at
//!     most one `tau` of exposure, so after a pause of 3 x tau it is below 0.5.
//!  B. Burst/override only from real signals (`Signal::echtes_signal`), edge-triggered with a
//!     cooldown, never from a permanent status (measured: override=user_presence in 90.6 %).

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

pub const RELAY_SCHWELLE: f64 = 0.25;
pub const WARMUP_CALLS: u32 = 5;
pub const FEEDBACK_ZERFALL: f64 = 0.87;
pub const FEEDBACK_BOOST: f64 = 0.15;
pub const FEEDBACK_SUPPRESS: f64 = -0.05;
pub const EMA_ALPHA: f64 = 0.3;
pub const ERHOLUNG_FAKTOR: f64 = 4.0;
pub const OVERRIDE_COOLDOWN_S: f64 = 300.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kanal {
    Hardware,
    Mood,
    UserPresence,
    Swarm,
    QrCoherence,
    PerceptionEvents,
    ServiceHealth,
    Amygdala,
    AccConflict,
    /// New (not in the original): workspace channels without a thalamus counterpart.
    Gedaechtnis,
    Welt,
    Ziele,
}

pub const ALLE: [Kanal; 12] = [
    Kanal::Hardware,
    Kanal::Mood,
    Kanal::UserPresence,
    Kanal::Swarm,
    Kanal::QrCoherence,
    Kanal::PerceptionEvents,
    Kanal::ServiceHealth,
    Kanal::Amygdala,
    Kanal::AccConflict,
    Kanal::Gedaechtnis,
    Kanal::Welt,
    Kanal::Ziele,
];

impl Kanal {
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::Hardware => "hardware",
            Self::Mood => "mood",
            Self::UserPresence => "user_presence",
            Self::Swarm => "swarm",
            Self::QrCoherence => "qr_coherence",
            Self::PerceptionEvents => "perception_events",
            Self::ServiceHealth => "service_health",
            Self::Amygdala => "amygdala",
            Self::AccConflict => "acc_conflict",
            Self::Gedaechtnis => "gedaechtnis",
            Self::Welt => "welt",
            Self::Ziele => "ziele",
        }
    }

    #[must_use]
    pub fn from_name(s: &str) -> Option<Self> {
        ALLE.into_iter().find(|k| k.name() == s)
    }

    /// Original values for the first nine channels; the last three are new and documented as such.
    #[must_use]
    pub fn base_gain(self) -> f64 {
        match self {
            Self::Hardware => 0.5,
            Self::Mood => 0.7,
            Self::UserPresence => 0.9,
            Self::Swarm => 0.05,
            Self::QrCoherence => 0.4,
            Self::PerceptionEvents => 0.6,
            Self::ServiceHealth => 0.5,
            Self::Amygdala => 0.8,
            Self::AccConflict => 0.6,
            Self::Gedaechtnis => 0.7,
            Self::Welt => 0.5,
            Self::Ziele => 0.6,
        }
    }

    #[must_use]
    pub fn tau(self) -> f64 {
        match self {
            Self::Hardware => 120.0,
            Self::Mood | Self::ServiceHealth | Self::Welt => 300.0,
            Self::UserPresence | Self::Amygdala => 60.0,
            Self::Swarm | Self::QrCoherence => 180.0,
            Self::PerceptionEvents => 30.0,
            Self::AccConflict | Self::Gedaechtnis | Self::Ziele => 120.0,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Modus {
    ChatActive,
    IdleFocus,
    IdleDiffuse,
    Consolidation,
    Reflecting,
    Gaming,
    EntitySession,
}

impl Modus {
    /// Attention weight per channel (original profiles, order: hardware, mood, user_presence,
    /// swarm, qr_coherence, perception_events, service_health, amygdala, acc_conflict). The new
    /// channels have no original profile and weigh 1.0 in every mode.
    #[must_use]
    pub fn gewicht(self, k: Kanal) -> f64 {
        let w: [f64; 9] = match self {
            Self::ChatActive => [0.3, 1.3, 1.5, 0.05, 0.1, 0.8, 0.4, 1.2, 0.8],
            Self::IdleFocus => [0.6, 0.8, 1.0, 0.05, 0.6, 0.4, 0.5, 0.7, 0.8],
            Self::IdleDiffuse => [0.8, 0.7, 1.0, 0.05, 0.7, 0.7, 0.6, 0.6, 0.5],
            Self::Consolidation => [0.2, 0.5, 1.2, 0.05, 0.3, 0.3, 0.3, 0.5, 0.4],
            Self::Reflecting => [0.2, 1.0, 1.0, 0.05, 0.5, 0.2, 0.2, 0.8, 0.7],
            Self::Gaming => [0.8, 0.3, 0.5, 0.0, 0.0, 0.3, 0.3, 0.4, 0.2],
            Self::EntitySession => [0.2, 1.2, 0.3, 0.05, 0.4, 0.3, 0.3, 0.9, 0.6],
        };
        match k {
            Kanal::Hardware => w[0],
            Kanal::Mood => w[1],
            Kanal::UserPresence => w[2],
            Kanal::Swarm => w[3],
            Kanal::QrCoherence => w[4],
            Kanal::PerceptionEvents => w[5],
            Kanal::ServiceHealth => w[6],
            Kanal::Amygdala => w[7],
            Kanal::AccConflict => w[8],
            Kanal::Gedaechtnis | Kanal::Welt | Kanal::Ziele => 1.0,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Config {
    /// Deviation A (recovery).
    pub erholung: bool,
    /// Deviation B (burst/override only from real signals).
    pub burst_streng: bool,
}

impl Config {
    #[must_use]
    pub fn neu() -> Self {
        Self { erholung: true, burst_streng: true }
    }

    /// Faithful original (including its measured defects); used as the test oracle.
    #[must_use]
    pub fn original() -> Self {
        Self { erholung: false, burst_streng: false }
    }
}

/// What a source reports for one channel in one gate call.
#[derive(Clone, Debug)]
pub struct Signal {
    pub kanal: Kanal,
    pub hash: u64,
    pub wert: f64,
    /// A real event (threat, user return, reality flag), not a permanent status.
    pub echtes_signal: bool,
    pub override_grund: Option<String>,
}

#[derive(Clone, Debug, Default)]
struct Zustand {
    habit: f64,
    last_relayed_hash: u64,
    last_relayed_value: f64,
    last_relayed_ts: f64,
    last_change_ts: f64,
    last_seen_ts: f64,
    gesehen: bool,
    predicted: f64,
    pred_err: f64,
    override_prev: bool,
    last_override_ts: f64,
}

#[derive(Clone, Debug, Default)]
pub struct GateResult {
    pub gains: Vec<(Kanal, f64)>,
    pub bursts: Vec<Kanal>,
    pub overrides: Vec<(Kanal, String)>,
    pub warmup: bool,
}

impl GateResult {
    #[must_use]
    pub fn gain(&self, k: Kanal) -> Option<f64> {
        self.gains.iter().find(|(c, _)| *c == k).map(|(_, g)| *g)
    }

    #[must_use]
    pub fn relayed(&self, k: Kanal) -> bool {
        self.gain(k).is_some_and(|g| g >= RELAY_SCHWELLE)
    }
}

#[derive(Clone, Debug)]
pub struct Gating {
    cfg: Config,
    zustaende: HashMap<Kanal, Zustand>,
    feedback: HashMap<Kanal, f64>,
    gate_count: u32,
}

#[must_use]
fn clamp01(x: f64) -> f64 {
    x.clamp(0.0, 1.0)
}

/// The original final-gain formula, pure (no state), so it can be compared against the Python
/// reference values. `vig_mod` is the already derived 0.7..1.3 modifier.
#[must_use]
#[allow(clippy::too_many_arguments)]
pub fn endgain(
    kanal: Kanal,
    habit: f64,
    burst: bool,
    novelty: f64,
    attention: f64,
    vig_mod: f64,
    feedback: f64,
    pred_err: f64,
) -> f64 {
    let nb = if burst { 2.0 } else { 1.0 + novelty * 0.5 };
    let pred = 1.0 + (pred_err * 0.5).min(0.4);
    clamp01(
        kanal.base_gain()
            * (1.0 - habit * 0.8)
            * attention
            * vig_mod
            * nb
            * (1.0 + feedback)
            * pred,
    )
}

impl Gating {
    #[must_use]
    pub fn new(cfg: Config) -> Self {
        Self { cfg, zustaende: HashMap::new(), feedback: HashMap::new(), gate_count: 0 }
    }

    /// Habituation of a channel (0 if never seen); exposed for tests and the ledger.
    #[must_use]
    pub fn habituierung(&self, k: Kanal) -> f64 {
        self.zustaende.get(&k).map_or(0.0, |z| z.habit)
    }

    #[must_use]
    pub fn feedback_bias(&self, k: Kanal) -> f64 {
        self.feedback.get(&k).copied().unwrap_or(0.0)
    }

    /// Top-down feedback after an answer: referenced channels get +0.15, the others -0.05 (only
    /// when not already boosted). Closes the loop that never had a caller on the original.
    pub fn rueckkanal(&mut self, referenziert: &[Kanal]) {
        for k in ALLE {
            if referenziert.contains(&k) {
                self.feedback.insert(k, FEEDBACK_BOOST);
            } else if self.feedback_bias(k) <= 0.0 {
                self.feedback.insert(k, FEEDBACK_SUPPRESS);
            }
        }
    }

    fn novelty(z: &Zustand, s: &Signal, now: f64, cfg: Config) -> (f64, bool) {
        if z.last_relayed_hash == 0 {
            return (1.0, false);
        }
        if s.hash == z.last_relayed_hash {
            return (0.0, false);
        }
        let delta = (s.wert - z.last_relayed_value).abs();
        let since_relay = now - z.last_relayed_ts;
        let stabil_dann_aenderung =
            if cfg.burst_streng { s.echtes_signal } else { now - z.last_change_ts < 2.0 };
        let burst = stabil_dann_aenderung && since_relay > 120.0 && delta > 0.15;
        let time_factor = (since_relay / 300.0).min(1.0);
        ((delta * 2.0 + time_factor * 0.3).min(1.0), burst)
    }

    fn habituieren(z: &mut Zustand, s: &Signal, tau: f64, now: f64, cfg: Config) {
        let dt = if z.gesehen { (now - z.last_seen_ts).max(0.0) } else { 0.0 };
        if z.last_relayed_hash == 0 {
            // never relayed: fresh signal, no habituation yet
        } else if s.hash != z.last_relayed_hash {
            z.habit *= 0.5;
            z.last_change_ts = now;
        } else if dt > 0.0 && tau > 0.0 {
            let exposition = if cfg.erholung { dt.min(tau) } else { dt };
            z.habit = 1.0 - (1.0 - z.habit) * (-exposition / tau).exp();
        }
        if cfg.erholung && dt > 0.0 && tau > 0.0 {
            z.habit *= (-dt / (ERHOLUNG_FAKTOR * tau)).exp();
        }
    }

    /// One gate call. Channels without a signal in this call keep their state (recovery applies
    /// lazily at their next presentation, based on the time gap).
    pub fn gate(
        &mut self,
        now: f64,
        modus: Modus,
        vigilanz: f64,
        signale: &[Signal],
    ) -> GateResult {
        self.gate_count += 1;
        let warmup = self.gate_count <= WARMUP_CALLS;
        self.feedback.retain(|_, fb| {
            *fb *= FEEDBACK_ZERFALL;
            fb.abs() >= 0.005
        });
        let vig_mod = 1.0 + vigilanz.clamp(-1.0, 1.0) * 0.3;
        let mut res = GateResult { warmup, ..GateResult::default() };
        for s in signale {
            let cfg = self.cfg;
            let fb = self.feedback_bias(s.kanal);
            let z = self.zustaende.entry(s.kanal).or_default();
            let (neu_w, burst) = Self::novelty(z, s, now, cfg);
            if burst {
                res.bursts.push(s.kanal);
            }
            Self::habituieren(z, s, s.kanal.tau(), now, cfg);
            z.pred_err = (s.wert - z.predicted).abs();
            z.predicted += EMA_ALPHA * (s.wert - z.predicted);

            let mut override_aktiv = false;
            if let Some(grund) = &s.override_grund {
                let flanke = !z.override_prev && now - z.last_override_ts >= OVERRIDE_COOLDOWN_S;
                if !cfg.burst_streng || (s.echtes_signal && flanke) {
                    override_aktiv = true;
                    z.last_override_ts = now;
                    res.overrides.push((s.kanal, grund.clone()));
                }
            }
            z.override_prev = s.override_grund.is_some();

            let gain = if warmup || override_aktiv {
                1.0
            } else {
                endgain(
                    s.kanal,
                    z.habit,
                    burst,
                    neu_w,
                    modus.gewicht(s.kanal),
                    vig_mod,
                    fb,
                    z.pred_err,
                )
            };
            if gain >= RELAY_SCHWELLE {
                z.last_relayed_hash = s.hash;
                z.last_relayed_value = s.wert;
                z.last_relayed_ts = now;
            }
            z.last_seen_ts = now;
            z.gesehen = true;
            res.gains.push((s.kanal, gain));
        }
        res
    }
}
