// Amygdala stage 1 (lexicon scan) + fingerprint: bit-identical to mgd_amygdala.py (which is the v1 Rust amygdala.rs plus the signal lexicon).
use crate::lex;
use std::collections::{HashMap, HashSet};
use std::sync::OnceLock;

pub const NCAT: usize = 10;
pub const MAX_NGRAM: usize = 6;
pub const TEXT_CAP: usize = 8000;
const INTENS_MULT: f64 = 1.3;
const NEG_MULT: f64 = 0.25;
const NEG_FLIP_MULT: f64 = 0.6;
// flip targets: hostile/identity_attack/loss_rejection -> warmth_bond(5); warmth_bond -> loss_rejection(3)
fn flip(c: u8) -> Option<u8> {
    match c {
        0 | 1 | 3 => Some(5),
        5 => Some(3),
        _ => None,
    }
}

pub fn normalize(text: &str) -> String {
    let capped: String = text.chars().take(TEXT_CAP).collect();
    let mut t = capped.to_lowercase();
    if t.contains('\'') {                                  // every contraction of the table contains an ASCII apostrophe
        for (c, e) in lex::CONTRACTIONS {
            if t.contains(c) {
                t = t.replace(c, e);
            }
        }
    }
    let t = t.replace('ä', "ae").replace('ö', "oe").replace('ü', "ue").replace('ß', "ss");
    let kept: String = t.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { ' ' }).collect();
    kept.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn fnv(b: &[u8]) -> u64 {
    b.iter().fold(14_695_981_039_346_656_037_u64, |h, x| (h ^ u64::from(*x)).wrapping_mul(1_099_511_628_211))
}

type Index = HashMap<String, Vec<(Vec<String>, u8, f64)>>;       // first token -> (remaining tokens, category, base)

pub struct Tables {
    lex: Index,
    sig: Index,
    neg: HashSet<String>,
    inten: HashSet<String>,
    stop: HashSet<String>,
}

pub fn tables() -> &'static Tables {
    static T: OnceLock<Tables> = OnceLock::new();
    T.get_or_init(|| {
        let add = |m: &mut Index, t: &str, c: u8, s: f64| {
            let n = normalize(t);
            let mut it = n.split_whitespace().map(str::to_owned);
            if let Some(first) = it.next() {
                m.entry(first).or_default().push((it.collect(), c, s));
            }
        };
        let mut l: Index = HashMap::new();
        for (t, c, s) in lex::LEX {
            add(&mut l, t, *c, *s);
        }
        let mut sg = l.clone();
        for (t, c, s) in lex::SIG_LEX {
            add(&mut sg, t, *c, *s);
        }
        let set = |a: &[&str]| a.iter().map(|w| normalize(w)).collect::<HashSet<String>>();
        Tables { lex: l, sig: sg, neg: set(lex::NEGATORS), inten: set(lex::INTENSIFIERS), stop: set(lex::STOPWORDS) }
    })
}

/// -> (scores[10] (0.0 = absent), fingerprint). Python counts len(t) > 1 in characters; all tokens are ascii so bytes == chars.
pub fn scan(text: &str, signal: bool) -> ([f64; NCAT], u64) {
    let tb = tables();
    let lexi = if signal { &tb.sig } else { &tb.lex };
    let norm = normalize(text);
    let tokens: Vec<&str> = norm.split_whitespace().collect();
    let mut fp = 0u64;
    let mut seen: HashSet<&str> = HashSet::new();
    for w in &tokens {
        if w.len() > 1 && !tb.stop.contains(*w) && seen.insert(w) {
            fp ^= fnv(w.as_bytes());
        }
    }
    let mut sc = [0.0f64; NCAT];
    let n_tok = tokens.len();
    for i in 0..n_tok {
        let Some(cands) = lexi.get(tokens[i]) else { continue };
        let neg = tokens[i.saturating_sub(3)..i].iter().any(|t| tb.neg.contains(*t));
        let inten = tokens[i.saturating_sub(2)..i].iter().any(|t| tb.inten.contains(*t));
        for (rest, cat, base) in cands {
            if rest.len() + 1 > MAX_NGRAM || i + 1 + rest.len() > n_tok || !rest.iter().zip(&tokens[i + 1..]).all(|(a, b)| a == b) {
                continue;
            }
            let (mut c, mut s) = (*cat, *base);
            if neg {
                match flip(c) {
                    Some(f) => {
                        c = f;
                        s *= NEG_FLIP_MULT;
                    }
                    None => s *= NEG_MULT,
                }
            }
            if inten {
                s = (s * INTENS_MULT).min(1.0);
            }
            if s > sc[c as usize] {
                sc[c as usize] = s;
            }
        }
    }
    (sc, fp)
}
