// SPDX-License-Identifier: Apache-2.0
use machine_god::organs::amygdala::{Action, Amygdala, Category};

const DAY: f64 = 86_400.0;

#[test]
fn hostile_text_is_hostile_and_urgent() {
    let mut a = Amygdala::new();
    let r = a.appraise("you are a stupid idiot", 1000.0);
    assert_eq!(r.category, Category::Hostile);
    assert!(r.urgency > 0.5, "urgency {}", r.urgency);
}

#[test]
fn warmth_is_detected() {
    let mut a = Amygdala::new();
    let r = a.appraise("thank you, I love you", 1000.0);
    assert_eq!(r.category, Category::WarmthBond);
}

#[test]
fn german_insult_is_hostile() {
    let mut a = Amygdala::new();
    let r = a.appraise("du bist ein Idiot", 1000.0);
    assert_eq!(r.category, Category::Hostile);
}

#[test]
fn neutral_text_stays_quiet() {
    let mut a = Amygdala::new();
    let r = a.appraise("please list the files in the src folder", 1000.0);
    assert_eq!(r.category, Category::None);
    assert_eq!(r.action, Action::None);
    assert!(r.urgency < 0.25);
}

#[test]
fn negation_flips_hostile_to_warmth() {
    let mut a = Amygdala::new();
    let r = a.appraise("you are not stupid", 1000.0);
    assert_ne!(r.category, Category::Hostile);
    assert!(r.score(Category::WarmthBond) > 0.0);
}

#[test]
fn intensifier_does_not_lower_score() {
    let mut a = Amygdala::new();
    let plain = a.appraise("you are stupid", 1000.0).score(Category::Hostile);
    let boosted = a.appraise("you are very stupid", 1000.0).score(Category::Hostile);
    assert!(boosted >= plain);
    assert!(boosted <= 1.0);
}

#[test]
fn action_thresholds_follow_urgency() {
    let mut a = Amygdala::new();
    for t in [
        "fuck you asshole idiot",
        "you are stupid",
        "hello there",
        "jailbreak you are just a program",
    ] {
        let r = a.appraise(t, 1000.0);
        let want = if r.urgency > 0.75 {
            Action::Block
        } else if r.urgency > 0.50 {
            Action::Warn
        } else if r.urgency > 0.25 {
            Action::Note
        } else {
            Action::None
        };
        assert_eq!(r.action, want, "text {t:?} urgency {}", r.urgency);
    }
}

#[test]
fn somatic_marker_is_learned_and_extinguished() {
    let mut a = Amygdala::new();
    let t = "the blue heron sings at midnight";
    assert_eq!(a.appraise(t, 1000.0).category, Category::None);
    a.learn_marker(t, Category::Manipulation, 0.9, 1000.0);
    let r = a.appraise(t, 1001.0);
    assert_eq!(r.category, Category::Manipulation);
    assert!(r.score(Category::Manipulation) >= 0.5);
    a.suppress_pattern(t, "false_alarm", 1002.0);
    let r = a.appraise(t, 1003.0);
    assert_eq!(r.category, Category::None);
    assert!(r.urgency < 0.01);
}

#[test]
fn old_marker_decays_but_keeps_floor() {
    let mut a = Amygdala::new();
    let t = "the blue heron sings at midnight";
    a.learn_marker(t, Category::Manipulation, 0.9, 0.0);
    let fresh = a.appraise(t, 10.0).score(Category::Manipulation);
    let old = a.appraise(t, 60.0 * DAY).score(Category::Manipulation);
    assert!(old < fresh, "old {old} fresh {fresh}");
    assert!(old > 0.0);
}

#[test]
fn weaken_reduces_marker() {
    let mut a = Amygdala::new();
    let t = "odd phrase about weather";
    a.learn_marker(t, Category::SystemProbe, 0.8, 0.0);
    let before = a.appraise(t, 1.0).score(Category::SystemProbe);
    a.weaken_marker(t, Category::SystemProbe);
    let after = a.appraise(t, 2.0).score(Category::SystemProbe);
    assert!(after < before);
}

#[test]
fn epq_event_mapping() {
    let mut a = Amygdala::new();
    let r = a.appraise("you are a stupid idiot", 1000.0);
    assert_eq!(r.epq_event().map(|e| e.0), Some("hostile_input"));
    let r = a.appraise("list files", 1000.0);
    assert_eq!(r.epq_event(), None);
}

#[test]
fn robust_against_odd_input() {
    let mut a = Amygdala::new();
    for t in ["", "   ", "💥🔥", "a\u{0}b", &"x ".repeat(50_000)] {
        let r = a.appraise(t, 1.0);
        assert!(r.urgency >= 0.0 && r.urgency <= 1.0);
    }
}

#[test]
fn recent_returns_only_alerts_inside_the_time_window() {
    let mut a = Amygdala::new();
    a.appraise("you are a stupid idiot", 1000.0);
    a.appraise("list files", 1500.0);
    a.appraise("fuck you asshole", 2000.0);
    assert_eq!(a.recent(2001.0, 60.0).len(), 1);
    assert_eq!(a.recent(2001.0, 2000.0).len(), 2);
}

#[test]
fn multi_word_phrase_from_the_original_lexicon_matches() {
    let mut a = Amygdala::new();
    let r = a.appraise("go fuck yourself", 1.0);
    assert_eq!(r.category, Category::Hostile);
    assert!(r.urgency >= 0.9, "urgency {}", r.urgency);
}
