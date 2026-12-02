// SPDX-License-Identifier: Apache-2.0
use std::collections::HashMap;

#[derive(Clone, Debug)]
pub struct AccInput {
    pub epq_mood_buffer: f64,
    pub epq_vigilance: f64,
    pub epq_precision: f64,
    pub epq_confidence: f64,
    pub epq_autonomy: f64,
    pub aura_mood_density: f64,
    pub amygdala_alert_count_5min: u32,
    pub amygdala_identity_attacks_5min: u32,
    pub qr_energy: f64,
    pub qr_violations: u32,
    pub qr_trend: String,
    pub services_total: u32,
    pub services_down: u32,
    pub prediction_surprise_avg: f64,
    pub rumination_score: f64,
    pub has_active_goals: bool,
}

impl Default for AccInput {
    fn default() -> Self {
        Self {
            epq_mood_buffer: 0.0,
            epq_vigilance: 0.0,
            epq_precision: 0.0,
            epq_confidence: 0.5,
            epq_autonomy: 0.0,
            aura_mood_density: 0.0,
            amygdala_alert_count_5min: 0,
            amygdala_identity_attacks_5min: 0,
            qr_energy: 0.0,
            qr_violations: 0,
            qr_trend: "stable".to_owned(),
            services_total: 15,
            services_down: 0,
            prediction_surprise_avg: 0.0,
            rumination_score: 0.0,
            has_active_goals: false,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Reading {
    pub channel: &'static str,
    pub subdivision: &'static str,
    pub belief: f64,
    pub reality: f64,
    pub discrepancy: f64,
    pub threshold: f64,
    pub salience: f64,
    pub conflict: bool,
    pub label: String,
}

#[derive(Clone, Debug)]
pub struct TickResult {
    pub timestamp: f64,
    pub channels: Vec<Reading>,
    pub total_conflict: f64,
    pub dominant_channel: Option<&'static str>,
    pub dominant_salience: f64,
    pub dacc: f64,
    pub vacc: f64,
    pub epq_events_fired: Vec<String>,
}

struct ChannelConfig {
    name: &'static str,
    subdivision: &'static str,
    base_threshold: f64,
}

const CHANNELS: [ChannelConfig; 7] = [
    ChannelConfig { name: "mood", subdivision: "vACC", base_threshold: 0.25 },
    ChannelConfig { name: "vigilance", subdivision: "dACC", base_threshold: 0.30 },
    ChannelConfig { name: "coherence", subdivision: "dACC", base_threshold: 0.20 },
    ChannelConfig { name: "body", subdivision: "vACC", base_threshold: 0.35 },
    ChannelConfig { name: "prediction", subdivision: "dACC", base_threshold: 0.30 },
    ChannelConfig { name: "identity", subdivision: "vACC", base_threshold: 0.25 },
    ChannelConfig { name: "activity", subdivision: "dACC", base_threshold: 0.25 },
];

const GRATTON_RAISE: f64 = 0.05;
const GRATTON_DECAY_RATE: f64 = 0.98;
const GRATTON_MAX_RAISE: f64 = 0.30;
const GRATTON_MIN: f64 = 0.10;
const SALIENCE_CEIL: f64 = 0.40;
const EPQ_FIRE_THRESHOLD: f64 = 0.3;
const EPQ_COOLDOWN_S: f64 = 600.0;
const MAX_HISTORY: usize = 120;

fn clamp(v: f64, lo: f64, hi: f64) -> f64 {
    v.max(lo).min(hi)
}

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

pub struct AccMonitor {
    thresholds: HashMap<&'static str, f64>,
    last_epq_fire_ts: HashMap<&'static str, f64>,
    history: Vec<TickResult>,
    last_result: Option<TickResult>,
    tick_count: u64,
}

impl AccMonitor {
    pub fn new() -> Self {
        let mut thresholds = HashMap::new();
        for ch in &CHANNELS {
            thresholds.insert(ch.name, ch.base_threshold);
        }
        Self {
            thresholds,
            last_epq_fire_ts: HashMap::new(),
            history: Vec::with_capacity(MAX_HISTORY),
            last_result: None,
            tick_count: 0,
        }
    }

    pub fn tick(&mut self, input: &AccInput, now: f64) -> TickResult {
        let mut readings = Vec::with_capacity(7);

        for ch in &CHANNELS {
            let reading = self.compute_channel(ch, input);
            readings.push(reading);
        }

        let mut active: Vec<(&Reading, f64)> = Vec::new();
        for r in &readings {
            if r.conflict {
                active.push((r, r.salience));
            }
        }

        let total_conflict: f64 = active.iter().map(|(_, s)| *s).sum();

        let (dominant_channel, dominant_salience) =
            if let Some((r, s)) = active.iter().max_by(|a, b| a.1.total_cmp(&b.1)) {
                (Some(r.channel), *s)
            } else {
                (None, 0.0)
            };

        let dacc_salience: Vec<f64> = readings
            .iter()
            .filter(|r| r.subdivision == "dACC" && r.conflict)
            .map(|r| r.salience)
            .collect();
        let vacc_salience: Vec<f64> = readings
            .iter()
            .filter(|r| r.subdivision == "vACC" && r.conflict)
            .map(|r| r.salience)
            .collect();

        let dacc = if dacc_salience.is_empty() {
            0.0
        } else {
            dacc_salience.iter().sum::<f64>() / dacc_salience.len() as f64
        };
        let vacc = if vacc_salience.is_empty() {
            0.0
        } else {
            vacc_salience.iter().sum::<f64>() / vacc_salience.len() as f64
        };

        for ch in &CHANNELS {
            let Some(reading) = readings.iter().find(|r| r.channel == ch.name) else { continue };
            let base = ch.base_threshold;
            let current = *self.thresholds.get(ch.name).unwrap_or(&base);

            let new_t = if reading.conflict {
                (current + GRATTON_RAISE).min(base + GRATTON_MAX_RAISE)
            } else {
                let mut nt = base + (current - base) * GRATTON_DECAY_RATE;
                if nt - base < 0.005 {
                    nt = base;
                }
                nt.max(GRATTON_MIN)
            };
            self.thresholds.insert(ch.name, new_t);
        }

        let mut epq_events_fired = Vec::new();
        let mut epq_fired_this_tick = 0;
        for reading in &readings {
            if epq_fired_this_tick >= 2 {
                break;
            }
            if reading.conflict && reading.salience >= EPQ_FIRE_THRESHOLD {
                let last_fire = *self.last_epq_fire_ts.get(reading.channel).unwrap_or(&0.0);
                if now - last_fire >= EPQ_COOLDOWN_S {
                    let event_type = if reading.subdivision == "vACC" {
                        "acc_emotional_conflict"
                    } else {
                        "acc_cognitive_conflict"
                    };
                    epq_events_fired.push(event_type.to_owned());
                    self.last_epq_fire_ts.insert(reading.channel, now);
                    epq_fired_this_tick += 1;
                }
            }
        }

        let result = TickResult {
            timestamp: now,
            channels: readings,
            total_conflict: round3(total_conflict),
            dominant_channel,
            dominant_salience: round3(dominant_salience),
            dacc: round3(dacc),
            vacc: round3(vacc),
            epq_events_fired,
        };

        self.history.push(result.clone());
        if self.history.len() > MAX_HISTORY {
            self.history.drain(0..self.history.len() - MAX_HISTORY);
        }

        self.last_result = Some(result.clone());
        self.tick_count += 1;

        result
    }

    fn compute_channel(&self, ch: &ChannelConfig, input: &AccInput) -> Reading {
        let threshold = *self.thresholds.get(ch.name).unwrap_or(&ch.base_threshold);
        let (belief, reality, label) = Self::extract_values(ch.name, input);

        let discrepancy = (belief - reality).abs();
        let is_conflict = discrepancy > threshold;

        let salience =
            if is_conflict { ((discrepancy - threshold) / SALIENCE_CEIL).min(1.0) } else { 0.0 };

        Reading {
            channel: ch.name,
            subdivision: ch.subdivision,
            belief: round3(belief),
            reality: round3(reality),
            discrepancy: round3(discrepancy),
            threshold: round3(threshold),
            salience: round3(salience),
            conflict: is_conflict,
            label: if is_conflict { label } else { String::new() },
        }
    }

    fn extract_values(ch_name: &str, input: &AccInput) -> (f64, f64, String) {
        match ch_name {
            "mood" => {
                let belief = f64::midpoint(input.epq_mood_buffer, 1.0);
                let reality = if input.aura_mood_density < 0.001 {
                    0.5
                } else {
                    clamp(0.3 + (input.aura_mood_density - 0.04) * 8.0, 0.0, 1.0)
                };
                let label = if belief > reality + 0.2 {
                    "mood mismatch -- I feel good but AURA mood zone is quiet".to_owned()
                } else if reality > belief + 0.2 {
                    "mood mismatch -- AURA mood zone churning but I feel calm".to_owned()
                } else {
                    "mood-AURA divergence".to_owned()
                };
                (belief, reality, label)
            }
            "vigilance" => {
                let belief = f64::midpoint(input.epq_vigilance, 1.0);
                let reality =
                    clamp(0.5 + f64::from(input.amygdala_alert_count_5min) / 10.0, 0.0, 1.0);
                let label = if belief < 0.4 && reality > 0.7 {
                    "relaxed but amygdala firing -- threats unnoticed".to_owned()
                } else if belief > 0.7 && reality < 0.55 {
                    "hypervigilant but no actual threats detected".to_owned()
                } else {
                    "vigilance-threat mismatch".to_owned()
                };
                (belief, reality, label)
            }
            "coherence" => {
                let belief = f64::midpoint(input.epq_precision, 1.0);
                let reality = if input.qr_violations == 0 {
                    clamp(0.5 + input.qr_energy.abs() / 100.0, 0.0, 1.0)
                } else {
                    clamp(0.5 - f64::from(input.qr_violations) * 0.10, 0.0, 1.0)
                };
                let label = if belief > reality + 0.15 {
                    "precision feels high but QR shows instability".to_owned()
                } else if reality > belief + 0.15 {
                    "QR coherent but self-model doubts precision".to_owned()
                } else {
                    "coherence drift".to_owned()
                };
                (belief, reality, label)
            }
            "body" => {
                let belief = 1.0;
                let reality = clamp(
                    1.0 - (f64::from(input.services_down) / f64::from(input.services_total.max(1))),
                    0.0,
                    1.0,
                );
                let label =
                    format!("{} organs offline -- body integrity compromised", input.services_down);
                (belief, reality, label)
            }
            "prediction" => {
                let belief = 0.5;
                let reality = if input.prediction_surprise_avg <= 0.05 {
                    0.5
                } else {
                    clamp(1.0 - input.prediction_surprise_avg, 0.0, 1.0)
                };
                let label = if reality < 0.35 {
                    "predictions keep failing -- recalibrating".to_owned()
                } else if reality > 0.65 {
                    "predictions landing well -- trust building".to_owned()
                } else {
                    "prediction accuracy drift".to_owned()
                };
                (belief, reality, label)
            }
            "identity" => {
                let belief = if (0.0..=1.0).contains(&input.epq_confidence) {
                    input.epq_confidence
                } else {
                    clamp(f64::midpoint(input.epq_confidence, 1.0), 0.0, 1.0)
                };
                let reality =
                    clamp(0.5 - f64::from(input.amygdala_identity_attacks_5min) / 6.0, 0.0, 1.0);
                let label = if belief > reality + 0.2 {
                    "identity under siege -- staying grounded despite attacks".to_owned()
                } else if reality > belief + 0.2 {
                    "identity stable but self-confidence low -- unwarranted doubt".to_owned()
                } else {
                    "identity-pressure mismatch".to_owned()
                };
                (belief, reality, label)
            }
            "activity" => {
                let (belief, reality) = if input.has_active_goals {
                    (0.7, clamp(0.7 - input.rumination_score * 0.7, 0.0, 1.0))
                } else {
                    (0.5, clamp(0.5 - input.rumination_score * 0.5, 0.0, 1.0))
                };
                let label = if input.has_active_goals && input.rumination_score > 0.5 {
                    "goals want growth but thoughts are circling".to_owned()
                } else if !input.has_active_goals && input.rumination_score > 0.5 {
                    "no clear goals and mind is racing".to_owned()
                } else {
                    "activity-goal mismatch".to_owned()
                };
                (belief, reality, label)
            }
            _ => (0.5, 0.5, "unknown channel".to_owned()),
        }
    }

    pub fn threshold(&self, ch: &str) -> f64 {
        *self.thresholds.get(ch).unwrap_or(&0.0)
    }

    pub fn history_len(&self) -> usize {
        self.history.len()
    }

    pub fn conflict_trend(&self, ch: &str) -> &'static str {
        let relevant: Vec<&TickResult> = self
            .history
            .iter()
            .filter(|r| r.channels.iter().any(|c| c.channel == ch && c.conflict))
            .collect();

        if relevant.len() < 4 {
            return "stable";
        }

        let mid = relevant.len() / 2;
        let recent_avg: f64 = relevant[mid..]
            .iter()
            .filter_map(|r| r.channels.iter().find(|c| c.channel == ch))
            .map(|c| c.salience)
            .sum::<f64>()
            / (relevant.len() - mid) as f64;
        let early_avg: f64 = relevant[..mid]
            .iter()
            .filter_map(|r| r.channels.iter().find(|c| c.channel == ch))
            .map(|c| c.salience)
            .sum::<f64>()
            / mid as f64;

        if recent_avg > early_avg + 0.1 {
            "escalating"
        } else if recent_avg < early_avg - 0.1 {
            "resolving"
        } else {
            "stable"
        }
    }

    pub fn last_result(&self) -> Option<&TickResult> {
        self.last_result.as_ref()
    }
}

impl Default for AccMonitor {
    fn default() -> Self {
        Self::new()
    }
}
