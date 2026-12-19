// SPDX-License-Identifier: Apache-2.0
use machine_god::organs::epq::{Epq, Sentiment};

fn within(x: f64) -> bool {
    (-1.0..=1.0).contains(&x)
}

#[test]
fn defaults_match_original() {
    let e = Epq::new();
    let s = e.state();
    assert!((s.precision - 0.0).abs() < 1e-9 && (s.risk + 0.1).abs() < 1e-9);
    assert!((s.empathy - 0.2).abs() < 1e-9 && (s.autonomy + 0.1).abs() < 1e-9);
    assert!(s.vigilance.abs() < 1e-9 && s.mood_buffer.abs() < 1e-9);
    assert!((s.confidence_anchor - 0.5).abs() < 1e-9);
}

#[test]
fn event_weights_and_unknown_default() {
    let mut e = Epq::new();
    assert!(
        (e.process_event("identity_threat", Sentiment::Negative, 0.0).weight - 0.7).abs() < 1e-9
    );
    assert!(
        (e.process_event("kernel_panic", Sentiment::Negative, 1000.0).weight - 0.9).abs() < 1e-9
    );
    assert!(
        (e.process_event("zzz_unknown_event", Sentiment::Neutral, 2000.0).weight - 0.1).abs()
            < 1e-9
    );
}

#[test]
fn causal_chain_halves_repeats_within_60s() {
    let mut e = Epq::new();
    let w1 = e.process_event("task_failure", Sentiment::Negative, 0.0).weight;
    let w2 = e.process_event("task_failure", Sentiment::Negative, 10.0).weight;
    let w3 = e.process_event("task_failure", Sentiment::Negative, 20.0).weight;
    assert!((w2 - w1 * 0.5).abs() < 1e-9);
    assert!((w3 - w1 * 0.25).abs() < 1e-9);
    let w4 = e.process_event("task_failure", Sentiment::Negative, 500.0).weight;
    assert!((w4 - w1).abs() < 1e-9);
}

#[test]
fn per_event_change_is_capped() {
    let mut e = Epq::new();
    let r = e.process_event("kernel_panic", Sentiment::Negative, 0.0);
    for (dim, d) in &r.changes {
        if *dim != "mood" {
            assert!(d.abs() <= 0.2, "{dim} changed by {d}");
        }
    }
}

#[test]
fn vigilance_has_floor_and_everything_stays_in_range() {
    let mut e = Epq::new();
    e.process_event("chat", Sentiment::Neutral, 0.0);
    assert!(e.state().vigilance >= 0.15 - 1e-9);
    let kinds = [
        "chat",
        "kernel_panic",
        "positive_feedback",
        "negative_feedback",
        "threat_detected",
        "warmth_detected",
        "task_success",
        "task_failure",
        "dopamine_burst",
        "anhedonia_onset",
    ];
    let sent = [Sentiment::Positive, Sentiment::Negative, Sentiment::Neutral];
    for i in 0..3000_u32 {
        let idx = i as usize;
        e.process_event(kinds[idx % kinds.len()], sent[idx % 3], f64::from(i) * 7.0);
        let s = e.state();
        for v in [s.precision, s.risk, s.empathy, s.autonomy, s.vigilance, s.mood_buffer] {
            assert!(within(v), "out of range {v} at {i}");
        }
        assert!(s.vigilance >= 0.15 - 1e-9);
    }
}

#[test]
fn feedback_moves_mood_in_the_right_direction() {
    let mut e = Epq::new();
    e.process_event("positive_feedback", Sentiment::Positive, 0.0);
    let up = e.state().mood_buffer;
    assert!(up > 0.0, "mood {up}");
    let mut e = Epq::new();
    e.process_event("negative_feedback", Sentiment::Negative, 0.0);
    assert!(e.state().mood_buffer < 0.0);
}

#[test]
fn homeostatic_spring_pulls_extremes_back() {
    let mut e = Epq::with_vectors(0.95, 0.0, 0.7, 0.3, 0.4, 0.0);
    for i in 0..200 {
        e.process_event("zzz_unknown_event", Sentiment::Neutral, f64::from(i) * 100.0);
    }
    let p = e.state().precision;
    assert!(p < 0.95 && p > 0.5 - 1e-9, "precision {p}");
}

#[test]
fn learning_rate_shrinks_with_age_but_has_floor() {
    let young = Epq::with_age(0).learning_rate("chat");
    let old = Epq::with_age(5000).learning_rate("chat");
    assert!(old < young);
    assert!(old >= 0.02 - 1e-9);
    assert!(young <= 0.15 + 1e-9);
}

#[test]
fn snapshot_and_restore() {
    let mut e = Epq::new();
    let id = e.create_snapshot("before", false);
    for i in 0..20 {
        e.process_event("threat_detected", Sentiment::Negative, f64::from(i) * 100.0);
    }
    let changed = e.state().clone();
    assert!(e.restore_from_snapshot(Some(id)));
    let back = e.state();
    assert!((back.vigilance - 0.0).abs() < 1e-9);
    assert!((back.mood_buffer - 0.0).abs() < 1e-9);
    assert!(changed.vigilance > back.vigilance);
    assert!(!e.restore_from_snapshot(Some(9999)));
}
