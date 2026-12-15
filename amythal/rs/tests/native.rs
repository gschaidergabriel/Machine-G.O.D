use amythal::scan::{scan, tables};
#[test]
fn hostile_is_hostile() {
    let _ = tables();
    let (s, _) = scan("you are a stupid idiot", false);
    assert!(s[0] > 0.5);
}
#[test]
fn negation_flips() {
    let (s, _) = scan("you are not stupid", false);
    assert!(s[5] > 0.0);
}
#[test]
fn signal_lexicon_knows_outage() {
    let (a, _) = scan("the mail channel is down", false);
    let (b, _) = scan("the mail channel is down", true);
    assert!(a[6] == 0.0 && b[6] >= 0.7);
}
#[test]
fn odd_input_never_panics() {
    for t in ["", "   ", "\u{1F4A5}\u{1F525}", "a\u{0}b"] { let _ = scan(t, true); }
    let big = "x ".repeat(50_000);
    let _ = scan(&big, false);
}
