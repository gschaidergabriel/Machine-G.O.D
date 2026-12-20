// SPDX-License-Identifier: Apache-2.0
use std::collections::{HashMap, VecDeque};

#[derive(Clone, Debug, PartialEq)]
pub enum NacSignal {
    EpqBurst { channel: String, phasic: f64 },
    Boredom,
    Anhedonia,
}

#[derive(Clone, Debug)]
pub struct RewardEvent {
    pub channel: String,
    pub raw: f64,
    pub effective: f64,
    pub rpe: f64,
    pub phasic: f64,
    pub tonic: f64,
    pub ts: f64,
    pub signals: Vec<NacSignal>,
}

#[derive(Clone, Debug)]
struct ChannelState {
    habituation: f64,
    predicted_reward: f64,
    last_ts: f64,
}

#[derive(Clone, Debug)]
struct ChannelConfig {
    base_magnitude: f64,
    habituation_rate: f64,
    habituation_floor: f64,
}

fn reward_channels() -> Vec<(&'static str, ChannelConfig)> {
    vec![
        (
            "hypothesis_confirmed",
            ChannelConfig { base_magnitude: 0.8, habituation_rate: 0.03, habituation_floor: 0.30 },
        ),
        (
            "hypothesis_refuted",
            ChannelConfig { base_magnitude: 0.5, habituation_rate: 0.02, habituation_floor: 0.25 },
        ),
        (
            "hypothesis_created",
            ChannelConfig { base_magnitude: 0.25, habituation_rate: 0.08, habituation_floor: 0.05 },
        ),
        (
            "goal_completed",
            ChannelConfig { base_magnitude: 0.9, habituation_rate: 0.02, habituation_floor: 0.35 },
        ),
        (
            "good_conversation",
            ChannelConfig { base_magnitude: 0.5, habituation_rate: 0.06, habituation_floor: 0.15 },
        ),
        (
            "action_success",
            ChannelConfig { base_magnitude: 0.45, habituation_rate: 0.05, habituation_floor: 0.10 },
        ),
        (
            "novel_thought",
            ChannelConfig { base_magnitude: 0.3, habituation_rate: 0.07, habituation_floor: 0.05 },
        ),
        (
            "entity_positive",
            ChannelConfig { base_magnitude: 0.5, habituation_rate: 0.04, habituation_floor: 0.20 },
        ),
        (
            "genesis_accepted",
            ChannelConfig { base_magnitude: 0.55, habituation_rate: 0.03, habituation_floor: 0.20 },
        ),
        (
            "genesis_authored",
            ChannelConfig { base_magnitude: 0.35, habituation_rate: 0.05, habituation_floor: 0.10 },
        ),
        (
            "genesis_self_accepted",
            ChannelConfig { base_magnitude: 0.75, habituation_rate: 0.02, habituation_floor: 0.30 },
        ),
        (
            "curiosity_spark",
            ChannelConfig { base_magnitude: 0.15, habituation_rate: 0.10, habituation_floor: 0.03 },
        ),
        (
            "curiosity_fulfilled",
            ChannelConfig { base_magnitude: 0.12, habituation_rate: 0.06, habituation_floor: 0.05 },
        ),
        (
            "room_positive",
            ChannelConfig { base_magnitude: 0.45, habituation_rate: 0.05, habituation_floor: 0.12 },
        ),
        (
            "room_negative",
            ChannelConfig { base_magnitude: 0.2, habituation_rate: 0.04, habituation_floor: 0.10 },
        ),
        (
            "prediction_error",
            ChannelConfig { base_magnitude: 0.20, habituation_rate: 0.08, habituation_floor: 0.05 },
        ),
    ]
}

fn channel_names() -> Vec<&'static str> {
    reward_channels().iter().map(|(name, _)| *name).collect()
}

fn channel_config(name: &str) -> Option<ChannelConfig> {
    reward_channels().into_iter().find(|(n, _)| *n == name).map(|(_, c)| c)
}

// ═══════════════════════════════════════════════════════════════════
// Tonic Dopamine Constants
// ═══════════════════════════════════════════════════════════════════

const TONIC_BASELINE: f64 = 0.5;
const TONIC_DECAY_RATE: f64 = 0.001;
const TONIC_BOOST_FROM_PHASIC: f64 = 0.02;
const TONIC_DIP_FROM_NEGATIVE: f64 = 0.015;

// ═══════════════════════════════════════════════════════════════════
// Boredom — driven by REPETITIVENESS not user absence
// ═══════════════════════════════════════════════════════════════════

const BOREDOM_RPE_WINDOW: usize = 20;
const BOREDOM_RPE_THRESHOLD: f64 = 0.05;
const BOREDOM_DIVERSITY_THRESHOLD: usize = 2;
const BOREDOM_DECAY_MULTIPLIER: f64 = 3.0;
const BOREDOM_EPQ_COOLDOWN_S: f64 = 1800.0;
const BOREDOM_EPQ_TONIC_THRESHOLD: f64 = 0.35;
const BOREDOM_MIN_EVENTS: usize = 10;

// ═══════════════════════════════════════════════════════════════════
// Anhedonia Protection
// ═══════════════════════════════════════════════════════════════════

const ANHEDONIA_THRESHOLD: f64 = 0.2;
const ANHEDONIA_DURATION_S: f64 = 1800.0;
const ANHEDONIA_RECOVERY_BOOST: f64 = 0.15;
const ANHEDONIA_COOLDOWN_S: f64 = 7200.0;

// ═══════════════════════════════════════════════════════════════════
// Opponent Process (Solomon & Corbit 1974)
// ═══════════════════════════════════════════════════════════════════

const OPPONENT_TAU: f64 = 300.0;
const OPPONENT_GAIN: f64 = 0.1;

// ═══════════════════════════════════════════════════════════════════
// RPE (Reward Prediction Error — Schultz 1997)
// ═══════════════════════════════════════════════════════════════════

const RPE_EMA_ALPHA: f64 = 0.1;
const RPE_SURPRISE_AMPLIFICATION: f64 = 1.5;

// ═══════════════════════════════════════════════════════════════════
// E-PQ Event Threshold
// ═══════════════════════════════════════════════════════════════════

const EPQ_BURST_THRESHOLD: f64 = 0.15;
const EPQ_BURST_COOLDOWN_S: f64 = 120.0;

pub struct Accumbens {
    tonic: f64,
    phasic: f64,
    channel_states: HashMap<String, ChannelState>,
    rpe_history: VecDeque<f64>,
    recent_channels: VecDeque<String>,
    opponent_accumulator: f64,
    boredom_active: bool,
    anhedonia_below_since: f64,
    anhedonia_last_fired_ts: f64,
    boredom_last_epq_ts: f64,
    last_epq_burst_ts: f64,
    last_tick: f64,
    total_events: usize,
    boredom_onset_ts: f64,
    last_curiosity_spark_ts: f64,
}

impl Accumbens {
    pub fn new(now: f64) -> Self {
        Self::with_tonic(TONIC_BASELINE, now)
    }

    pub fn with_tonic(tonic: f64, now: f64) -> Self {
        let channel_states: HashMap<String, ChannelState> = channel_names()
            .iter()
            .map(|&name| {
                (
                    name.to_owned(),
                    ChannelState { habituation: 0.0, predicted_reward: 0.0, last_ts: 0.0 },
                )
            })
            .collect();

        Accumbens {
            tonic: tonic.clamp(0.0, 1.0),
            phasic: 0.0,
            channel_states,
            rpe_history: VecDeque::with_capacity(BOREDOM_RPE_WINDOW),
            recent_channels: VecDeque::with_capacity(10),
            opponent_accumulator: 0.0,
            boredom_active: false,
            anhedonia_below_since: 0.0,
            anhedonia_last_fired_ts: f64::NEG_INFINITY,
            boredom_last_epq_ts: f64::NEG_INFINITY,
            last_epq_burst_ts: f64::NEG_INFINITY,
            last_tick: now,
            total_events: 0,
            boredom_onset_ts: 0.0,
            last_curiosity_spark_ts: f64::NEG_INFINITY,
        }
    }

    /// Belohnung auf einem Kanal. Die Staerke kommt wie im Original aus der Kanalkonfiguration (`base_magnitude`); `_raw_mag` des Aufrufers fliesst nicht ein.
    pub fn reward(&mut self, channel: &str, _raw_mag: f64, now: f64) -> Option<RewardEvent> {
        let cfg = channel_config(channel)?;

        let channel_state = self.channel_states.get_mut(channel)?;

        // ── Stage 1: Hedonic Adaptation ──────────────────
        let hab = channel_state.habituation;

        // Recovery: time since last event reduces habituation toward 0
        let last_ts = channel_state.last_ts;
        let elapsed = (now - last_ts).max(0.0);
        // ~50% recovery per hour of no stimulation (1/3600 * 0.5)
        let recovery = (elapsed / 3600.0).min(1.0) * 0.5;
        let mut new_hab = (hab - recovery).max(0.0);

        // Update habituation (increases with each event)
        let hab_rate = cfg.habituation_rate;
        let hab_floor = cfg.habituation_floor;
        let hab_ceiling = 1.0 - hab_floor;
        new_hab = (new_hab + hab_rate).min(hab_ceiling);

        channel_state.habituation = new_hab;
        channel_state.last_ts = now;

        let adapted_mag = cfg.base_magnitude * (1.0 - new_hab);

        // ── Stage 2: RPE (Schultz 1997) ──────────────────
        let predicted = channel_state.predicted_reward;
        let rpe = adapted_mag - predicted;

        let phasic = if rpe > 0.0 { rpe * RPE_SURPRISE_AMPLIFICATION } else { rpe };

        // Update prediction (EMA)
        channel_state.predicted_reward =
            predicted * (1.0 - RPE_EMA_ALPHA) + adapted_mag * RPE_EMA_ALPHA;

        // ── Stage 3: Tonic DA Update ─────────────────────
        let mut tonic = self.tonic;
        if rpe > 0.0 {
            tonic += rpe * TONIC_BOOST_FROM_PHASIC;
        } else if rpe < 0.0 {
            tonic += rpe * TONIC_DIP_FROM_NEGATIVE;
        }
        tonic = tonic.clamp(0.0, 1.0);

        // ── Stage 4: Opponent Process ────────────────────
        self.opponent_accumulator += phasic.abs() * OPPONENT_GAIN;

        // Build event
        let mut signals = Vec::new();
        if phasic > EPQ_BURST_THRESHOLD && now - self.last_epq_burst_ts >= EPQ_BURST_COOLDOWN_S {
            signals.push(NacSignal::EpqBurst { channel: channel.to_owned(), phasic });
            self.last_epq_burst_ts = now;
        }

        let evt = RewardEvent {
            channel: channel.to_owned(),
            raw: cfg.base_magnitude,
            effective: adapted_mag,
            rpe,
            phasic,
            tonic,
            ts: now,
            signals,
        };

        // Update self state
        self.phasic = phasic;
        self.tonic = tonic;
        self.total_events += 1;
        self.rpe_history.push_back(rpe.abs());
        if self.rpe_history.len() > BOREDOM_RPE_WINDOW {
            self.rpe_history.pop_front();
        }
        self.recent_channels.push_back(channel.to_owned());
        if self.recent_channels.len() > 10 {
            self.recent_channels.pop_front();
        }

        Some(evt)
    }

    pub fn tick(&mut self, now: f64) -> Vec<NacSignal> {
        let dt = (now - self.last_tick).max(0.0);
        self.last_tick = now;

        let boredom = self.detect_boredom();
        self.boredom_active = boredom;

        // ── Tonic Decay toward baseline ──────────────────
        let mut decay_rate = TONIC_DECAY_RATE;
        if boredom {
            decay_rate *= BOREDOM_DECAY_MULTIPLIER;
        }

        let diff = self.tonic - TONIC_BASELINE;
        self.tonic = TONIC_BASELINE + diff * (-decay_rate * dt).exp();

        // ── Opponent Process: B-process decay ────────────
        if self.opponent_accumulator > 0.001 {
            self.opponent_accumulator *= (-dt / OPPONENT_TAU).exp();
            let opp_diff = self.tonic - TONIC_BASELINE;
            if opp_diff.abs() > 0.001 {
                let direction = if opp_diff > 0.0 { -1.0 } else { 1.0 };
                let step = (self.opponent_accumulator * 0.001 * dt).min(opp_diff.abs());
                self.tonic += direction * step;
            }
        }
        self.tonic = self.tonic.clamp(0.0, 1.0);

        let mut signals = Vec::new();

        // ── Boredom E-PQ ─────────────────────────────────
        if boredom
            && self.tonic < BOREDOM_EPQ_TONIC_THRESHOLD
            && now - self.boredom_last_epq_ts >= BOREDOM_EPQ_COOLDOWN_S
        {
            signals.push(NacSignal::Boredom);
            self.boredom_last_epq_ts = now;
        }

        // ── Anhedonia Detection ──────────────────────────
        if self.tonic < ANHEDONIA_THRESHOLD {
            if self.anhedonia_below_since == 0.0 {
                self.anhedonia_below_since = now;
            } else if now - self.anhedonia_below_since >= ANHEDONIA_DURATION_S
                && now - self.anhedonia_last_fired_ts >= ANHEDONIA_COOLDOWN_S
            {
                // Recovery: boost tonic DA and reset habituations
                self.tonic = (self.tonic + ANHEDONIA_RECOVERY_BOOST).min(1.0);
                for cs in self.channel_states.values_mut() {
                    cs.habituation = 0.0;
                }
                self.rpe_history.clear();
                self.recent_channels.clear();
                signals.push(NacSignal::Anhedonia);
                self.anhedonia_last_fired_ts = now;
            }
        } else {
            self.anhedonia_below_since = 0.0;
        }

        // ── Hedonic Adaptation Recovery ─────────────────────
        let hab_recovery_per_sec = 0.10 / 3600.0;
        for cs in self.channel_states.values_mut() {
            if cs.habituation > 0.0 {
                cs.habituation =
                    (cs.habituation - cs.habituation * hab_recovery_per_sec * dt).max(0.0);
            }
        }

        // ── Intrinsic Curiosity Spark (Pankseppian SEEKING) ──
        if boredom {
            if self.boredom_onset_ts == 0.0 {
                self.boredom_onset_ts = now;
            } else if now - self.boredom_onset_ts >= 300.0 {
                let motivation = self.motivation_label();
                if (motivation == "flat" || motivation == "bored")
                    && now - self.last_curiosity_spark_ts >= 600.0
                {
                    let (Some(spark_cfg), Some(spark_state)) = (
                        channel_config("curiosity_spark"),
                        self.channel_states.get_mut("curiosity_spark"),
                    ) else {
                        return signals;
                    };

                    let hab = spark_state.habituation;
                    let effective = spark_cfg.base_magnitude * (1.0 - hab);
                    let tonic_boost = effective * 0.1;

                    self.tonic = (self.tonic + tonic_boost).min(1.0);

                    let hab_ceiling = 1.0 - spark_cfg.habituation_floor;
                    let new_hab = (hab + spark_cfg.habituation_rate).min(hab_ceiling);
                    spark_state.habituation = new_hab;

                    self.last_curiosity_spark_ts = now;
                }
            }
        } else {
            self.boredom_onset_ts = 0.0;
        }

        signals
    }

    fn detect_boredom(&self) -> bool {
        if self.total_events < BOREDOM_MIN_EVENTS {
            return false;
        }

        let mean_rpe: f64 = self.rpe_history.iter().sum::<f64>() / self.rpe_history.len() as f64;
        let low_novelty = mean_rpe < BOREDOM_RPE_THRESHOLD;

        let low_diversity = if self.recent_channels.len() >= 5 {
            let unique: std::collections::HashSet<_> = self.recent_channels.iter().collect();
            unique.len() < BOREDOM_DIVERSITY_THRESHOLD
        } else {
            false
        };

        low_novelty || (low_diversity && self.rpe_history.len() >= 5)
    }

    pub fn tonic(&self) -> f64 {
        self.tonic
    }

    pub fn phasic(&self) -> f64 {
        self.phasic
    }

    pub fn is_bored(&self) -> bool {
        self.boredom_active
    }

    pub fn motivation_label(&self) -> &'static str {
        let da = self.tonic;
        if da > 0.7 {
            "energized"
        } else if da > 0.45 {
            "engaged"
        } else if da > 0.3 {
            "flat"
        } else if da > ANHEDONIA_THRESHOLD {
            "bored"
        } else {
            "anhedonic"
        }
    }

    pub fn habituation(&self, channel: &str) -> f64 {
        self.channel_states.get(channel).map_or(0.0, |cs| cs.habituation)
    }

    #[allow(clippy::unused_self, reason = "public API: instance view of the channel list")]
    pub fn channels(&self) -> &'static [&'static str] {
        static CHANNELS: &[&str] = &[
            "hypothesis_confirmed",
            "hypothesis_refuted",
            "hypothesis_created",
            "goal_completed",
            "good_conversation",
            "action_success",
            "novel_thought",
            "entity_positive",
            "genesis_accepted",
            "genesis_authored",
            "genesis_self_accepted",
            "curiosity_spark",
            "curiosity_fulfilled",
            "room_positive",
            "room_negative",
            "prediction_error",
        ];
        CHANNELS
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sustained_low_tonic_triggers_anhedonia_once_per_cooldown() {
        let mut a = Accumbens::with_tonic(0.05, 1000.0);
        a.anhedonia_below_since = 1000.0 - ANHEDONIA_DURATION_S - 10.0;
        assert!(a.tick(1000.0).iter().any(|s| matches!(s, NacSignal::Anhedonia)));
        assert!(a.tonic() > 0.19, "Erholungsschub hebt den Tonus");
        a.tonic = 0.05;
        a.anhedonia_below_since = 1100.0 - ANHEDONIA_DURATION_S - 10.0;
        assert!(!a.tick(1100.0).iter().any(|s| matches!(s, NacSignal::Anhedonia)), "Abklingzeit");
        a.anhedonia_below_since = 1000.0 + ANHEDONIA_COOLDOWN_S - ANHEDONIA_DURATION_S - 10.0;
        a.tonic = 0.05;
        a.last_tick = 1000.0 + ANHEDONIA_COOLDOWN_S;
        assert!(
            a.tick(1000.0 + ANHEDONIA_COOLDOWN_S).iter().any(|s| matches!(s, NacSignal::Anhedonia)),
            "nach der Abklingzeit wieder"
        );
    }
}
