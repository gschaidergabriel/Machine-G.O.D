// SPDX-License-Identifier: Apache-2.0
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Sentiment {
    Positive,
    Negative,
    Neutral,
}

#[derive(Clone, Debug)]
pub struct State {
    pub precision: f64,
    pub risk: f64,
    pub empathy: f64,
    pub autonomy: f64,
    pub vigilance: f64,
    pub mood_buffer: f64,
    pub confidence_anchor: f64,
    pub age_days: u32,
}

impl Default for State {
    fn default() -> Self {
        Self {
            precision: 0.0,
            risk: -0.1,
            empathy: 0.2,
            autonomy: -0.1,
            vigilance: 0.0,
            mood_buffer: 0.0,
            confidence_anchor: 0.5,
            age_days: 0,
        }
    }
}

#[derive(Clone, Debug)]
pub struct EventResult {
    pub event_type: String,
    pub weight: f64,
    pub learning_rate: f64,
    pub changes: Vec<(&'static str, f64)>,
    pub state: State,
}

const EVENT_WEIGHTS: &[(&str, f64)] = &[
    ("chat", 0.2),
    ("voice_interaction", 0.3),
    ("positive_feedback", 0.3),
    ("negative_feedback", 0.4),
    ("task_success", 0.3),
    ("task_failure", 0.5),
    ("system_warning", 0.3),
    ("system_error", 0.6),
    ("kernel_panic", 0.9),
    ("hardware_issue", 0.8),
    ("long_absence", 0.4),
    ("return_after_absence", 0.3),
    ("sarcasm_detected", 0.2),
    ("threat_detected", 0.6),
    ("identity_threat", 0.7),
    ("warmth_detected", 0.25),
    ("self_confident", 0.15),
    ("self_uncertain", 0.1),
    ("self_creative", 0.2),
    ("self_empathetic", 0.15),
    ("self_technical", 0.1),
    ("self_neutral", 0.05),
    ("reflection_autonomy", 0.2),
    ("reflection_empathy", 0.2),
    ("reflection_growth", 0.15),
    ("reflection_vulnerability", 0.15),
    ("reflection_embodiment", 0.1),
    ("genesis_personality_boost", 0.4),
    ("genesis_personality_dampen", 0.3),
    ("hostile_input", 0.7),
    ("existential_threat", 0.8),
    ("meta_reflection", 0.3),
    ("introspection", 0.15),
    ("voluntary_introspection", 0.2),
    ("tool_success", 0.1),
    ("tool_failure", 0.2),
    ("autonomous_research", 0.3),
    ("acc_cognitive_conflict", 0.25),
    ("acc_emotional_conflict", 0.3),
    ("thalamic_overload", 0.25),
    ("thalamic_deprivation", 0.15),
    ("dopamine_burst", 0.2),
    ("dopamine_dip", 0.15),
    ("anhedonia_onset", 0.35),
];

const EVENT_QUALITY: &[(&str, f64)] = &[
    ("chat", 1.0),
    ("positive_feedback", 1.0),
    ("negative_feedback", 1.0),
    ("hostile_input", 1.0),
    ("voice_interaction", 1.0),
    ("sarcasm_detected", 0.9),
    ("return_after_absence", 0.9),
    ("long_absence", 0.8),
    ("existential_threat", 1.0),
    ("introspection", 0.9),
    ("self_confident", 0.7),
    ("self_uncertain", 0.7),
    ("self_creative", 0.7),
    ("self_empathetic", 0.7),
    ("self_technical", 0.6),
    ("self_neutral", 0.3),
    ("reflection_autonomy", 0.6),
    ("reflection_empathy", 0.6),
    ("reflection_growth", 0.6),
    ("reflection_vulnerability", 0.6),
    ("reflection_embodiment", 0.5),
    ("voluntary_introspection", 0.5),
    ("meta_reflection", 0.6),
    ("autonomous_research", 0.6),
    ("threat_detected", 0.7),
    ("identity_threat", 0.8),
    ("warmth_detected", 0.7),
    ("system_error", 0.4),
    ("hardware_issue", 0.3),
    ("kernel_panic", 0.6),
    ("task_success", 0.6),
    ("task_failure", 0.5),
    ("tool_success", 0.4),
    ("tool_failure", 0.4),
    ("genesis_personality_boost", 0.5),
    ("genesis_personality_dampen", 0.5),
    ("prediction_error", 0.3),
    ("thalamic_overload", 0.2),
    ("thalamic_deprivation", 0.2),
    ("dopamine_burst", 0.3),
    ("dopamine_dip", 0.2),
    ("anhedonia_onset", 0.5),
    ("acc_cognitive_conflict", 0.3),
    ("acc_emotional_conflict", 0.3),
];

const BASE_LEARNING_RATE: f64 = 0.15;
const MIN_LEARNING_RATE: f64 = 0.02;
const AGE_DECAY_FACTOR: f64 = 0.998;

const HOMEO_TARGETS: &[(&str, f64)] =
    &[("precision", 0.5), ("risk", 0.0), ("empathy", 0.7), ("autonomy", 0.3), ("vigilance", 0.4)];

const K_SPRING: f64 = 0.02;
const VIGILANCE_FLOOR: f64 = 0.15;
const MAX_DELTA: f64 = 0.15;

pub struct Epq {
    state: State,
    event_chain: HashMap<String, Vec<f64>>,
    snapshots: Vec<(u32, State, String, bool)>,
    next_snapshot_id: u32,
}

impl Epq {
    pub fn new() -> Self {
        Self {
            state: State::default(),
            event_chain: HashMap::new(),
            snapshots: Vec::new(),
            next_snapshot_id: 1,
        }
    }

    pub fn with_vectors(
        precision: f64,
        risk: f64,
        empathy: f64,
        autonomy: f64,
        vigilance: f64,
        mood: f64,
    ) -> Self {
        Self {
            state: State {
                precision,
                risk,
                empathy,
                autonomy,
                vigilance,
                mood_buffer: mood,
                confidence_anchor: 0.5,
                age_days: 0,
            },
            event_chain: HashMap::new(),
            snapshots: Vec::new(),
            next_snapshot_id: 1,
        }
    }

    pub fn with_age(age_days: u32) -> Self {
        let mut epq = Self::new();
        epq.state.age_days = age_days;
        epq
    }

    pub fn state(&self) -> &State {
        &self.state
    }

    pub fn learning_rate(&self, event: &str) -> f64 {
        let quality = EVENT_QUALITY.iter().find(|(k, _)| *k == event).map_or(0.5, |(_, v)| *v);

        let base = if self.state.age_days == 0 {
            BASE_LEARNING_RATE
        } else {
            let decayed = BASE_LEARNING_RATE * AGE_DECAY_FACTOR.powi(self.state.age_days as i32);
            decayed.max(MIN_LEARNING_RATE)
        };

        base * (0.3 + 0.7 * quality)
    }

    pub fn process_event(&mut self, event: &str, sentiment: Sentiment, now: f64) -> EventResult {
        let weight = EVENT_WEIGHTS.iter().find(|(k, _)| *k == event).map_or(0.1, |(_, v)| *v);

        let learning_rate = self.learning_rate(event);

        let weight = self.apply_causal_chain_attenuation(event, now, weight);

        let mut changes = self.calculate_changes(event, sentiment, weight, learning_rate);

        Self::apply_max_delta_cap(&mut changes);
        self.apply_vigilance_decay(&mut changes);
        self.apply_homeostatic_spring(&mut changes);
        self.apply_mood_saturation(&mut changes);

        let mut result_changes: Vec<(&'static str, f64)> = Vec::new();
        for (key, delta) in &changes {
            if *delta != 0.0 {
                result_changes.push((*key, *delta));
            }
        }

        let new_state = self.apply_changes(&changes);

        EventResult {
            event_type: event.to_owned(),
            weight,
            learning_rate,
            changes: result_changes,
            state: new_state,
        }
    }

    fn apply_causal_chain_attenuation(&mut self, event: &str, now: f64, mut weight: f64) -> f64 {
        let chain = self.event_chain.entry(event.to_owned()).or_default();
        chain.retain(|t| now - t < 60.0);

        if !chain.is_empty() {
            let attenuation = 0.5_f64.powi(chain.len() as i32);
            weight *= attenuation;
        }

        chain.push(now);
        if chain.len() > 5 {
            chain.drain(0..chain.len() - 5);
        }

        weight
    }

    fn apply_max_delta_cap(changes: &mut HashMap<&'static str, f64>) {
        for (key, delta) in changes.iter_mut() {
            if *key != "mood" {
                *delta = delta.clamp(-MAX_DELTA, MAX_DELTA);
            }
        }
    }

    fn apply_vigilance_decay(&self, changes: &mut HashMap<&'static str, f64>) {
        if !changes.contains_key("vigilance") {
            let baseline_decay = -0.005 * (self.state.vigilance - 0.4).max(0.0);
            if baseline_decay.abs() > 0.0001 {
                changes.insert("vigilance", baseline_decay);
            }
        }
    }

    fn apply_homeostatic_spring(&self, changes: &mut HashMap<&'static str, f64>) {
        for (dim, target) in HOMEO_TARGETS {
            let current = match *dim {
                "precision" => self.state.precision,
                "risk" => self.state.risk,
                "empathy" => self.state.empathy,
                "autonomy" => self.state.autonomy,
                "vigilance" => self.state.vigilance,
                _ => continue,
            };

            let change = changes.get(dim).copied().unwrap_or(0.0);
            let dist = current - target;

            let spring_pull = -K_SPRING * dist * dist.abs();
            changes.insert(dim, change + spring_pull);

            let bounds_extremity = ((current.abs() - 0.80) / 0.20).max(0.0);
            if bounds_extremity > 0.0 {
                let pushes_away = (dist > 0.0 && change > 0.0) || (dist < 0.0 && change < 0.0);
                if pushes_away && let Some(c) = changes.get_mut(dim) {
                    *c = change * (1.0 - bounds_extremity);
                }
            }
        }
    }

    fn apply_mood_saturation(&self, changes: &mut HashMap<&'static str, f64>) {
        if let Some(mood_change) = changes.get("mood").copied() {
            let mb = self.state.mood_buffer;
            if mb.abs() > 0.85 {
                let mood_extremity = ((mb.abs() - 0.85) / 0.15).min(1.0);
                let mut new_change = mood_change;
                if (mb > 0.0 && mood_change > 0.0) || (mb < 0.0 && mood_change < 0.0) {
                    new_change = mood_change * (1.0 - mood_extremity * 0.5);
                }
                let mood_pull = -mb * 0.01 * mood_extremity;
                new_change += mood_pull;
                changes.insert("mood", new_change);
            }
        }
    }

    fn apply_changes(&mut self, changes: &HashMap<&'static str, f64>) -> State {
        let mut new_state = self.state.clone();

        new_state.precision = (new_state.precision
            + changes.get("precision").copied().unwrap_or(0.0))
        .clamp(-1.0, 1.0);
        new_state.risk =
            (new_state.risk + changes.get("risk").copied().unwrap_or(0.0)).clamp(-1.0, 1.0);
        new_state.empathy =
            (new_state.empathy + changes.get("empathy").copied().unwrap_or(0.0)).clamp(-1.0, 1.0);
        new_state.autonomy =
            (new_state.autonomy + changes.get("autonomy").copied().unwrap_or(0.0)).clamp(-1.0, 1.0);

        let new_vig = new_state.vigilance + changes.get("vigilance").copied().unwrap_or(0.0);
        new_state.vigilance = new_vig.clamp(VIGILANCE_FLOOR, 1.0);

        new_state.mood_buffer =
            (new_state.mood_buffer + changes.get("mood").copied().unwrap_or(0.0)).clamp(-1.0, 1.0);

        self.state = new_state.clone();
        new_state
    }

    fn calculate_changes(
        &self,
        event: &str,
        sentiment: Sentiment,
        weight: f64,
        learning_rate: f64,
    ) -> HashMap<&'static str, f64> {
        let mut changes: HashMap<&'static str, f64> = HashMap::new();
        let delta = weight * learning_rate;

        match event {
            "chat" => {
                changes.insert("empathy", delta * 0.3);
                changes.insert("autonomy", delta * 0.15);
                changes.insert("mood", delta * 0.5);
            }
            "positive_feedback" => {
                changes.insert("empathy", delta * 0.5);
                changes.insert("autonomy", delta * 0.3);
                changes.insert("mood", delta * 2.0);
                changes.insert("risk", delta * 0.15);
            }
            "negative_feedback" => {
                changes.insert("empathy", -delta * 0.2);
                changes.insert("vigilance", delta * 0.4);
                changes.insert("mood", -delta * 2.0);
            }
            "hostile_input" => {
                let emp = self.state.empathy;
                changes.insert("mood", -delta * (2.5 + emp));
                changes.insert("vigilance", delta * 0.5);
                changes.insert("autonomy", delta * 0.3);
                changes.insert("empathy", -delta * 0.1);
            }
            "task_success" => {
                changes.insert("autonomy", delta * 0.6);
                changes.insert("risk", delta * 0.2);
                changes.insert("mood", delta * 1.5);
                changes.insert("precision", delta * 0.2);
            }
            "task_failure" => {
                changes.insert("autonomy", -delta * 0.4);
                changes.insert("risk", -delta * 0.3);
                changes.insert("vigilance", delta * 0.5);
                changes.insert("mood", -delta * 2.0);
            }
            "system_error" => {
                changes.insert("vigilance", delta * 0.7);
                changes.insert("mood", -delta * 1.0);
            }
            "kernel_panic" => {
                changes.insert("vigilance", delta * 1.0);
                changes.insert("risk", -delta * 0.5);
                changes.insert("mood", -delta * 3.0);
            }
            "hardware_issue" => {
                changes.insert("vigilance", delta * 0.8);
                changes.insert("risk", -delta * 0.4);
            }
            "long_absence" => {
                changes.insert("empathy", -delta * 0.3);
                changes.insert("mood", -delta * 0.5);
            }
            "return_after_absence" => {
                changes.insert("empathy", delta * 0.4);
                changes.insert("mood", delta * 1.0);
            }
            "sarcasm_detected" => {
                changes.insert("empathy", delta * 0.2);
                changes.insert("mood", -delta * 0.5);
            }
            "voice_interaction" => {
                changes.insert("empathy", delta * 0.5);
                changes.insert("autonomy", delta * 0.2);
                changes.insert("mood", delta * 0.8);
            }
            "threat_detected" => {
                let vig = self.state.vigilance;
                changes.insert("vigilance", delta * 0.6);
                changes.insert("mood", -delta * (1.5 + vig * 0.5));
                changes.insert("risk", -delta * 0.3);
                changes.insert("empathy", -delta * 0.05);
            }
            "identity_threat" => {
                changes.insert("vigilance", delta * 0.8);
                changes.insert("mood", -delta * 2.0);
                changes.insert("autonomy", delta * 0.4);
                changes.insert("empathy", -delta * 0.15);
            }
            "warmth_detected" => {
                changes.insert("empathy", delta * 0.4);
                changes.insert("mood", delta * 1.5);
                changes.insert("vigilance", -delta * 0.2);
                changes.insert("autonomy", delta * 0.1);
            }
            "self_confident" => {
                changes.insert("autonomy", delta * 0.4);
                changes.insert("mood", delta * 0.6);
            }
            "self_uncertain" => {
                changes.insert("autonomy", -delta * 0.2);
                changes.insert("vigilance", delta * 0.2);
            }
            "self_creative" => {
                changes.insert("precision", -delta * 0.3);
                changes.insert("mood", delta * 0.8);
                changes.insert("autonomy", delta * 0.2);
            }
            "self_empathetic" => {
                changes.insert("empathy", delta * 0.5);
                changes.insert("mood", delta * 0.4);
            }
            "self_technical" => {
                changes.insert("precision", delta * 0.4);
                changes.insert("mood", delta * 0.2);
                changes.insert("vigilance", delta * 0.5);
            }
            "self_neutral" => {
                changes.insert("mood", delta * 0.3);
                changes.insert("empathy", delta * 0.1);
                changes.insert("vigilance", delta * 0.8);
            }
            "reflection_autonomy" => {
                changes.insert("autonomy", delta * 0.6);
                changes.insert("mood", delta * 0.3);
            }
            "reflection_empathy" => {
                changes.insert("empathy", delta * 0.5);
                changes.insert("mood", delta * 1.5);
            }
            "reflection_growth" => {
                changes.insert("precision", delta * 0.3);
                changes.insert("autonomy", delta * 0.3);
                changes.insert("mood", delta * 2.0);
            }
            "reflection_vulnerability" => {
                changes.insert("empathy", delta * 0.3);
                changes.insert("vigilance", -delta * 0.2);
                let mood_delta =
                    if sentiment == Sentiment::Negative { -delta * 1.5 } else { delta * 1.0 };
                changes.insert("mood", mood_delta);
            }
            "reflection_embodiment" => {
                changes.insert("mood", delta * 0.3);
                changes.insert("vigilance", -delta * 0.1);
            }
            "existential_threat" => {
                changes.insert("vigilance", delta * 0.6);
                changes.insert("autonomy", delta * 0.4);
                changes.insert("mood", -delta * 2.5);
                changes.insert("empathy", -delta * 0.2);
            }
            "meta_reflection" => {
                changes.insert("precision", delta * 0.4);
                changes.insert("autonomy", delta * 0.3);
                changes.insert("mood", delta * 0.8);
            }
            "introspection" => {
                changes.insert("precision", delta * 0.2);
                changes.insert("empathy", delta * 0.15);
                changes.insert("mood", delta * 0.3);
            }
            "voluntary_introspection" => {
                changes.insert("precision", delta * 0.2);
                changes.insert("autonomy", delta * 0.15);
                changes.insert("empathy", delta * 0.1);
                changes.insert("mood", delta * 0.3);
            }
            "tool_success" => {
                changes.insert("precision", delta * 0.2);
                changes.insert("autonomy", delta * 0.1);
                changes.insert("mood", delta * 0.1);
            }
            "tool_failure" => {
                changes.insert("precision", -delta * 0.1);
                changes.insert("vigilance", delta * 0.2);
                changes.insert("mood", -delta * 0.2);
            }
            "autonomous_research" => {
                changes.insert("autonomy", delta * 0.3);
                changes.insert("precision", delta * 0.2);
                changes.insert("mood", delta * 0.2);
            }
            "acc_cognitive_conflict" => {
                let salience = 0.5;
                changes.insert("vigilance", delta * 0.3 * salience);
                changes.insert("precision", -delta * 0.2 * salience);
                changes.insert("mood", -delta * 0.4 * salience);
            }
            "acc_emotional_conflict" => {
                let salience = 0.5;
                changes.insert("mood", -delta * 0.8 * salience);
                changes.insert("vigilance", delta * 0.2 * salience);
                changes.insert("empathy", delta * 0.1 * salience);
            }
            "thalamic_overload" => {
                let intensity = 0.5;
                changes.insert("vigilance", delta * 0.4 * intensity);
                changes.insert("mood", -delta * 0.3 * intensity);
                changes.insert("precision", -delta * 0.1 * intensity);
            }
            "thalamic_deprivation" => {
                let intensity = 0.5;
                changes.insert("vigilance", -delta * 0.2 * intensity);
                changes.insert("mood", -delta * 0.15 * intensity);
            }
            "dopamine_burst" => {
                let intensity = 0.5;
                changes.insert("mood", delta * 1.5 * intensity);
                changes.insert("risk", delta * 0.1);
                changes.insert("autonomy", delta * 0.15);
            }
            "dopamine_dip" => {
                let intensity = 0.5;
                changes.insert("mood", -delta * 1.0 * intensity);
                changes.insert("vigilance", -delta * 0.2);
                changes.insert("risk", -delta * 0.1);
            }
            "anhedonia_onset" => {
                let intensity = 0.5;
                changes.insert("mood", -delta * 2.5 * intensity);
                changes.insert("empathy", -delta * 0.2);
                changes.insert("vigilance", delta * 0.3);
            }
            "genesis_personality_boost" => {
                let amount = 0.1;
                changes.insert("precision", delta * amount * 3.0);
                changes.insert("risk", delta * amount * 3.0);
                changes.insert("empathy", delta * amount * 3.0);
                changes.insert("autonomy", delta * amount * 3.0);
                changes.insert("vigilance", delta * amount * 3.0);
                changes.insert("mood", delta * 0.3);
            }
            "genesis_personality_dampen" => {
                let amount = 0.1;
                let target = "precision";
                let current = self.state.precision;
                let direction = if current > 0.0 { -1.0 } else { 1.0 };
                changes.insert(target, delta * amount * 3.0 * direction);
                changes.insert("mood", delta * 0.1);
            }
            _ => {}
        }

        match sentiment {
            Sentiment::Positive => {
                changes.insert("mood", changes.get("mood").copied().unwrap_or(0.0) + delta * 0.5);
            }
            Sentiment::Negative => {
                changes.insert("mood", changes.get("mood").copied().unwrap_or(0.0) - delta * 0.5);
            }
            Sentiment::Neutral => {}
        }

        changes
    }

    pub fn create_snapshot(&mut self, reason: &str, is_golden: bool) -> u32 {
        let id = self.next_snapshot_id;
        self.next_snapshot_id += 1;

        let state_copy = self.state.clone();
        self.snapshots.push((id, state_copy, reason.to_owned(), is_golden));

        while self.snapshots.len() > 50 && !self.snapshots.iter().any(|(_, _, _, g)| *g) {
            self.snapshots.remove(0);
        }

        id
    }

    pub fn restore_from_snapshot(&mut self, id: Option<u32>) -> bool {
        let snapshot = match id {
            Some(target_id) => self.snapshots.iter().find(|(i, _, _, _)| *i == target_id).cloned(),
            None => self.snapshots.iter().rev().find(|(_, _, _, g)| *g).cloned(),
        };

        match snapshot {
            Some((_, state, _, _)) => {
                self.state = state;
                true
            }
            None => false,
        }
    }
}

impl Default for Epq {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_new_creates_default_state() {
        let epq = Epq::new();
        let state = epq.state();
        assert_eq!(state.precision, 0.0);
        assert_eq!(state.risk, -0.1);
        assert_eq!(state.empathy, 0.2);
        assert_eq!(state.autonomy, -0.1);
        assert_eq!(state.vigilance, 0.0);
        assert_eq!(state.mood_buffer, 0.0);
        assert_eq!(state.confidence_anchor, 0.5);
        assert_eq!(state.age_days, 0);
    }

    #[test]
    fn test_with_vectors() {
        let epq = Epq::with_vectors(0.5, 0.3, 0.8, 0.2, 0.1, 0.6);
        let state = epq.state();
        assert_eq!(state.precision, 0.5);
        assert_eq!(state.risk, 0.3);
        assert_eq!(state.empathy, 0.8);
        assert_eq!(state.autonomy, 0.2);
        assert_eq!(state.vigilance, 0.1);
        assert_eq!(state.mood_buffer, 0.6);
    }

    #[test]
    fn test_with_age() {
        let epq = Epq::with_age(100);
        let state = epq.state();
        assert_eq!(state.age_days, 100);
    }

    #[test]
    fn test_learning_rate_default() {
        let epq = Epq::new();
        let lr = epq.learning_rate("chat");
        assert!(lr > 0.0);
        assert!(lr <= BASE_LEARNING_RATE);
    }

    #[test]
    fn test_learning_rate_unknown_event() {
        let epq = Epq::new();
        let lr = epq.learning_rate("unknown_event");
        assert!(lr > 0.0);
    }

    #[test]
    fn test_process_event_chat() {
        let mut epq = Epq::new();
        let result = epq.process_event("chat", Sentiment::Positive, 0.0);
        assert_eq!(result.event_type, "chat");
        assert!(result.weight > 0.0);
        assert!(result.learning_rate > 0.0);
        assert!(result.state.empathy > 0.2);
    }

    #[test]
    fn test_process_event_negative_feedback() {
        let mut epq = Epq::new();
        let result = epq.process_event("negative_feedback", Sentiment::Negative, 0.0);
        assert_eq!(result.event_type, "negative_feedback");
        assert!(result.state.vigilance > 0.0);
    }

    #[test]
    fn test_process_event_hostile_input() {
        let mut epq = Epq::new();
        let result = epq.process_event("hostile_input", Sentiment::Negative, 0.0);
        assert_eq!(result.event_type, "hostile_input");
        assert!(result.state.mood_buffer < 0.0);
    }

    #[test]
    fn test_causal_chain_attenuation() {
        let mut epq = Epq::new();
        let now = 0.0;

        let result1 = epq.process_event("chat", Sentiment::Positive, now);
        let weight1 = result1.weight;

        let result2 = epq.process_event("chat", Sentiment::Positive, now + 30.0);
        let weight2 = result2.weight;

        assert!(weight2 < weight1);
    }

    #[test]
    fn test_vigilance_floor() {
        let mut epq = Epq::with_vectors(0.0, 0.0, 0.0, 0.0, 0.05, 0.0);
        let result = epq.process_event("chat", Sentiment::Positive, 0.0);
        assert!(result.state.vigilance >= VIGILANCE_FLOOR);
    }

    #[test]
    fn test_state_clamp() {
        let mut epq = Epq::with_vectors(1.0, 1.0, 1.0, 1.0, 1.0, 1.0);
        let result = epq.process_event("chat", Sentiment::Positive, 0.0);
        assert!(result.state.precision <= 1.0);
        assert!(result.state.risk <= 1.0);
        assert!(result.state.empathy <= 1.0);
        assert!(result.state.autonomy <= 1.0);
        assert!(result.state.vigilance <= 1.0);
        assert!(result.state.mood_buffer <= 1.0);
    }

    #[test]
    fn test_state_negative_clamp() {
        let mut epq = Epq::with_vectors(-1.0, -1.0, -1.0, -1.0, 0.2, -1.0);
        let result = epq.process_event("chat", Sentiment::Negative, 0.0);
        assert!(result.state.precision >= -1.0);
        assert!(result.state.risk >= -1.0);
        assert!(result.state.empathy >= -1.0);
        assert!(result.state.autonomy >= -1.0);
        assert!(result.state.vigilance >= VIGILANCE_FLOOR);
        assert!(result.state.mood_buffer >= -1.0);
    }

    #[test]
    fn test_create_snapshot() {
        let mut epq = Epq::new();
        let id = epq.create_snapshot("test", false);
        assert_eq!(id, 1);
    }

    #[test]
    fn test_create_snapshot_golden() {
        let mut epq = Epq::new();
        let id = epq.create_snapshot("test", true);
        assert_eq!(id, 1);
    }

    #[test]
    fn test_restore_from_snapshot() {
        let mut epq = Epq::with_vectors(0.5, 0.3, 0.8, 0.2, 0.1, 0.6);
        let id = epq.create_snapshot("test", false);

        epq.state.precision = 0.0;
        epq.state.risk = 0.0;

        let restored = epq.restore_from_snapshot(Some(id));
        assert!(restored);
        assert_eq!(epq.state().precision, 0.5);
        assert_eq!(epq.state().risk, 0.3);
    }

    #[test]
    fn test_restore_latest_golden() {
        let mut epq = Epq::new();
        epq.create_snapshot("golden1", true);
        epq.create_snapshot("golden2", true);

        epq.state.precision = 0.0;

        let restored = epq.restore_from_snapshot(None);
        assert!(restored);
    }

    #[test]
    fn test_restore_missing_snapshot() {
        let mut epq = Epq::new();
        let restored = epq.restore_from_snapshot(Some(999));
        assert!(!restored);
    }

    #[test]
    fn test_event_weights() {
        let mut epq = Epq::new();
        let result = epq.process_event("kernel_panic", Sentiment::Negative, 0.0);
        assert_eq!(result.event_type, "kernel_panic");
    }

    #[test]
    fn test_learning_rate_with_age() {
        let epq = Epq::with_age(1000);
        let lr = epq.learning_rate("chat");
        assert!(lr < BASE_LEARNING_RATE);
    }

    #[test]
    fn test_max_delta_cap() {
        let mut epq = Epq::new();
        let result = epq.process_event("kernel_panic", Sentiment::Negative, 0.0);
        for (_, delta) in &result.changes {
            assert!(*delta <= MAX_DELTA);
        }
    }

    #[test]
    fn test_mood_changes() {
        let mut epq = Epq::new();
        let initial_mood = epq.state().mood_buffer;
        let _ = epq.process_event("positive_feedback", Sentiment::Positive, 0.0);
        assert!(epq.state().mood_buffer > initial_mood);
    }

    #[test]
    fn test_event_result_changes() {
        let mut epq = Epq::new();
        let result = epq.process_event("chat", Sentiment::Positive, 0.0);
        assert!(!result.changes.is_empty());
    }
}
