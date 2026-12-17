// SPDX-License-Identifier: Apache-2.0
use machine_god::organs::accumbens::{Accumbens, NacSignal};

#[test]
fn fresh_state() {
    let a = Accumbens::new(0.0);
    assert!((a.tonic() - 0.5).abs() < 1e-9);
    assert_eq!(a.motivation_label(), "engaged");
    assert!(!a.is_bored());
    assert!(a.channels().len() >= 14);
}

#[test]
fn unknown_channel_is_rejected_not_panic() {
    let mut a = Accumbens::new(0.0);
    assert!(a.reward("no_such_channel", 1.0, 1.0).is_none());
}

#[test]
fn surprise_reward_lifts_tonic_and_is_phasic() {
    let mut a = Accumbens::new(0.0);
    let e = a.reward("hypothesis_confirmed", 1.0, 1.0).unwrap();
    assert!(e.rpe > 0.0 && e.phasic > 0.0);
    assert!(a.tonic() > 0.5);
    assert!(a.tonic() <= 1.0);
}

#[test]
fn epq_burst_fires_once_inside_cooldown() {
    let mut a = Accumbens::new(0.0);
    let e1 = a.reward("hypothesis_confirmed", 1.0, 1.0).unwrap();
    assert!(e1.signals.iter().any(|s| matches!(s, NacSignal::EpqBurst { .. })));
    let e2 = a.reward("hypothesis_confirmed", 1.0, 2.0).unwrap();
    assert!(!e2.signals.iter().any(|s| matches!(s, NacSignal::EpqBurst { .. })));
}

#[test]
fn habituation_grows_and_shrinks_effect() {
    let mut a = Accumbens::new(0.0);
    let first = a.reward("good_conversation", 1.0, 1.0).unwrap().effective;
    let h1 = a.habituation("good_conversation");
    for i in 0..40 {
        a.reward("good_conversation", 1.0, 2.0 + f64::from(i));
    }
    let h2 = a.habituation("good_conversation");
    let last = a.reward("good_conversation", 1.0, 100.0).unwrap().effective;
    assert!(h2 > h1);
    assert!(last < first, "last {last} first {first}");
    assert!(h2 <= 1.0);
}

#[test]
fn negative_rpe_dips_tonic() {
    let mut a = Accumbens::new(0.0);
    for i in 0..30 {
        a.reward("hypothesis_confirmed", 1.0, f64::from(i));
    }
    let before = a.tonic();
    let e = a.reward("hypothesis_confirmed", 0.0, 40.0).unwrap();
    assert!(e.rpe < 0.0 && e.phasic < 0.0);
    assert!(a.tonic() < before);
}

#[test]
fn tonic_decays_back_toward_baseline() {
    let mut a = Accumbens::new(0.0);
    for i in 0..30 {
        a.reward("hypothesis_confirmed", 1.0, f64::from(i) * 200.0);
    }
    let high = a.tonic();
    assert!(high > 0.5);
    a.tick(30.0 * 200.0);
    a.tick(30.0 * 200.0 + 3000.0);
    assert!(a.tonic() < high);
    assert!(a.tonic() >= 0.5 - 1e-9);
}

#[test]
fn labels_follow_tonic() {
    for (t, l) in
        [(0.8, "energized"), (0.5, "engaged"), (0.35, "flat"), (0.25, "bored"), (0.1, "anhedonic")]
    {
        assert_eq!(Accumbens::with_tonic(t, 0.0).motivation_label(), l, "tonic {t}");
    }
}

#[test]
fn monotony_triggers_boredom() {
    let mut a = Accumbens::new(0.0);
    for i in 0..80 {
        a.reward("action_success", 0.0, f64::from(i));
    }
    a.tick(100.0);
    assert!(a.is_bored());
}

#[test]
fn tonic_always_within_unit_interval() {
    let mut a = Accumbens::new(0.0);
    for i in 0..500 {
        let raw = if i % 3 == 0 { 5.0 } else { -5.0 };
        a.reward("prediction_error", raw, f64::from(i));
        assert!((0.0..=1.0).contains(&a.tonic()));
    }
}
