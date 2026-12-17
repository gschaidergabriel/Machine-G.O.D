// SPDX-License-Identifier: Apache-2.0
use machine_god::organs::hippocampus::Hippocampus;

const DAY: f64 = 86_400.0;

fn corpus(h: &mut Hippocampus) {
    h.store("rust", "the rust borrow checker rejects a lifetime error in my function", 0.0, 0.0);
    h.store("cook", "recipe for tomato soup with basil and garlic", 0.0, 0.0);
    h.store("travel", "flights to Siem Reap leave from Bangkok every morning", 0.0, 0.0);
    h.store("music", "the guitar chord progression of the blues in E", 0.0, 0.0);
}

#[test]
fn closest_memory_comes_first() {
    let mut h = Hippocampus::new();
    corpus(&mut h);
    let hits = h.retrieve("rust borrow checker lifetime error", 3, 10.0);
    assert_eq!(hits[0].id, "rust");
    let hits = h.retrieve("how to cook a soup with tomato", 3, 10.0);
    assert_eq!(hits[0].id, "cook");
}

#[test]
fn near_duplicates_are_merged_not_stored() {
    let mut h = Hippocampus::new();
    assert!(h.store("a", "flights to Siem Reap leave from Bangkok every morning", 0.0, 0.0));
    assert!(!h.store("b", "flights to Siem Reap leave from Bangkok every morning!", 0.0, 5.0));
    assert_eq!(h.len(), 1);
}

#[test]
fn newer_wins_on_equal_similarity() {
    let mut h = Hippocampus::new();
    h.store("old", "deploy the staging server on friday", 0.0, 0.0);
    h.store("new", "deploy the staging server on monday", 0.0, 100.0 * DAY);
    let hits = h.retrieve("deploy staging server", 2, 100.0 * DAY + 1.0);
    assert_eq!(hits[0].id, "new");
}

#[test]
fn outcomes_teach_the_ranking() {
    let mut h = Hippocampus::new();
    h.store("x", "database migration notes plan budget freeze", 0.0, 0.0);
    h.store("y", "database migration notes timeline cutover weekend", 0.0, 0.0);
    assert_eq!(
        h.retrieve("database migration notes", 2, 0.0)[0].id,
        "x",
        "ohne Rueckmeldung liegt x vorn"
    );
    for i in 0..30 {
        let t = f64::from(i);
        let _ = h.retrieve("database migration notes", 2, t);
        h.record_outcome("database migration notes", "y", true, 1.0);
        h.record_outcome("database migration notes", "x", false, -0.5);
    }
    let hits = h.retrieve("database migration notes", 2, 100.0);
    assert_eq!(hits[0].id, "y");
}

#[test]
fn association_surfaces_unrelated_text() {
    let mut h = Hippocampus::new();
    h.store("a", "alpha beta gamma", 0.0, 0.0);
    h.store("b", "delta epsilon zeta", 0.0, 0.0);
    let before = h.retrieve("alpha", 5, 1.0);
    assert!(before.iter().all(|x| x.id != "b"));
    for i in 0..4 {
        let _ = h.retrieve("alpha delta", 5, 2.0 + f64::from(i));
        h.record_outcome("alpha delta", "a", true, 1.0);
        h.record_outcome("alpha delta", "b", true, 1.0);
    }
    let after = h.retrieve("alpha", 5, 20.0);
    assert!(
        after.iter().any(|x| x.id == "b"),
        "{:?}",
        after.iter().map(|x| &x.id).collect::<Vec<_>>()
    );
    let a = after.iter().position(|x| x.id == "a").unwrap();
    let b = after.iter().position(|x| x.id == "b").unwrap();
    assert!(a < b);
}

#[test]
fn consolidation_forgets_the_old_and_keeps_the_useful() {
    let mut h = Hippocampus::new();
    h.store("gone", "one off remark about the weather yesterday", 0.0, 0.0);
    h.store("kept", "important decision about the release schedule", 0.0, 0.0);
    let _ = h.retrieve("release schedule decision", 2, 1.0);
    h.record_outcome("release schedule decision", "kept", true, 1.0);
    let rep = h.consolidate(400.0 * DAY);
    assert!(rep.pruned >= 1);
    assert!(h.contains("kept"));
    assert!(!h.contains("gone"));
}

#[test]
fn context_string_respects_limits() {
    let mut h = Hippocampus::new();
    for i in 0..30 {
        h.store(
            &format!("m{i}"),
            &format!("memory number {i} about topic {i} {}", "word ".repeat(80)),
            0.0,
            0.0,
        );
    }
    let hits = h.retrieve("memory topic word", 30, 1.0);
    let s = Hippocampus::build_context_string(&hits, 2000);
    assert!(s.chars().count() <= 2000);
    assert!(s.lines().count() <= 10);
    assert!(s.lines().all(|l| l.chars().count() <= 200));
    assert!(!s.is_empty());
}

#[test]
fn cold_start_blend_follows_outcome_count() {
    let mut h = Hippocampus::new();
    h.store("a", "some text to be remembered", 0.0, 0.0);
    assert!((h.baseline_weight() - 1.0).abs() < 1e-9);
    for _ in 0..60 {
        h.record_outcome("q", "a", true, 1.0);
    }
    assert!((h.baseline_weight() - 0.5).abs() < 1e-9);
    for _ in 0..100 {
        h.record_outcome("q", "a", true, 1.0);
    }
    assert!((h.baseline_weight() - 0.25).abs() < 1e-9);
    for _ in 0..200 {
        h.record_outcome("q", "a", true, 1.0);
    }
    assert!((h.baseline_weight() - 0.05).abs() < 1e-9);
}

#[test]
fn empty_and_odd_inputs_do_not_panic() {
    let mut h = Hippocampus::new();
    assert!(h.retrieve("anything", 5, 0.0).is_empty());
    corpus(&mut h);
    assert!(h.retrieve("", 5, 0.0).len() <= 5);
    let _ = h.retrieve("💥🔥 \u{0}", 5, 0.0);
    h.record_outcome("q", "does-not-exist", true, 1.0);
}

#[test]
fn capacity_is_bounded() {
    let mut h = Hippocampus::new();
    for i in 0..6000 {
        h.store(
            &format!("n{i}"),
            &format!("unique token{i} alpha{i} beta{i} gamma{i}"),
            0.0,
            f64::from(i),
        );
    }
    assert!(h.len() <= 5000);
}

#[test]
fn jsonl_roundtrip_keeps_retrieval() {
    let mut h = Hippocampus::new();
    corpus(&mut h);
    let dump = h.to_jsonl();
    let mut g = Hippocampus::from_jsonl(&dump);
    assert_eq!(g.len(), 4);
    assert_eq!(g.retrieve("rust borrow checker lifetime error", 1, 10.0)[0].id, "rust");
}
