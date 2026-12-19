// SPDX-License-Identifier: Apache-2.0
#![allow(clippy::unwrap_used, reason = "test helper in an integration test crate")]
use machine_god::organs::acc::{AccInput, AccMonitor};

fn reading<'a>(
    r: &'a machine_god::organs::acc::TickResult,
    ch: &str,
) -> &'a machine_god::organs::acc::Reading {
    r.channels.iter().find(|c| c.channel == ch).unwrap()
}

#[test]
fn calm_input_has_no_conflict() {
    let mut m = AccMonitor::new();
    let r = m.tick(&AccInput::default(), 1000.0);
    assert_eq!(r.channels.len(), 7);
    assert!(r.total_conflict.abs() < 1e-9);
    assert_eq!(r.dominant_channel, None);
    assert!(r.epq_events_fired.is_empty());
}

#[test]
fn body_channel_matches_original_math() {
    let mut m = AccMonitor::new();
    let inp = AccInput { services_total: 15, services_down: 6, ..AccInput::default() };
    let r = m.tick(&inp, 1000.0);
    let b = reading(&r, "body");
    assert!((b.belief - 1.0).abs() < 1e-9);
    assert!((b.reality - 0.6).abs() < 1e-9);
    assert!(b.conflict);
    assert!((b.salience - 0.125).abs() < 1e-3, "salience {}", b.salience);
    assert_eq!(b.subdivision, "vACC");
}

#[test]
fn vigilance_conflict_fires_epq_with_cooldown() {
    let mut m = AccMonitor::new();
    let inp = AccInput { epq_vigilance: 0.9, ..AccInput::default() };
    let r1 = m.tick(&inp, 1000.0);
    assert!(reading(&r1, "vigilance").conflict);
    assert_eq!(r1.epq_events_fired.len(), 1);
    let r2 = m.tick(&inp, 1010.0);
    assert!(r2.epq_events_fired.is_empty(), "cooldown 600 s");
    let mut fired = 0;
    for i in 0..3 {
        fired += m.tick(&inp, 1700.0 + f64::from(i)).epq_events_fired.len();
    }
    assert!(fired <= 1);
}

#[test]
fn gratton_raises_then_relaxes_threshold() {
    let mut m = AccMonitor::new();
    let base = m.threshold("vigilance");
    assert!((base - 0.30).abs() < 1e-9);
    let hot = AccInput { epq_vigilance: 0.9, ..AccInput::default() };
    m.tick(&hot, 1000.0);
    assert!((m.threshold("vigilance") - 0.35).abs() < 1e-9);
    for i in 0..10 {
        m.tick(&hot, 1001.0 + f64::from(i));
    }
    assert!(m.threshold("vigilance") <= 0.60 + 1e-9);
    for i in 0..600 {
        m.tick(&AccInput::default(), 2000.0 + f64::from(i));
    }
    assert!((m.threshold("vigilance") - base).abs() < 1e-9);
}

#[test]
fn at_most_two_epq_events_per_tick() {
    let mut m = AccMonitor::new();
    let inp = AccInput {
        epq_vigilance: 0.9,
        services_total: 15,
        services_down: 15,
        epq_precision: 0.9,
        qr_violations: 4,
        ..AccInput::default()
    };
    let r = m.tick(&inp, 1000.0);
    let big = r.channels.iter().filter(|c| c.conflict && c.salience >= 0.3).count();
    assert!(big >= 3, "need 3 salient channels, got {big}");
    assert_eq!(r.epq_events_fired.len(), 2);
}

#[test]
fn dominant_channel_and_total() {
    let mut m = AccMonitor::new();
    let inp = AccInput {
        epq_vigilance: 0.9,
        services_total: 15,
        services_down: 15,
        ..AccInput::default()
    };
    let r = m.tick(&inp, 1000.0);
    assert_eq!(r.dominant_channel, Some("body"));
    let sum: f64 = r.channels.iter().filter(|c| c.conflict).map(|c| c.salience).sum();
    assert!((r.total_conflict - sum).abs() < 1e-6);
    assert!(r.dominant_salience >= reading(&r, "vigilance").salience);
}

#[test]
fn history_is_bounded_and_trend_available() {
    let mut m = AccMonitor::new();
    for i in 0..500 {
        m.tick(&AccInput::default(), f64::from(i));
    }
    assert!(m.history_len() <= 120);
    let _ = m.conflict_trend("body");
}
