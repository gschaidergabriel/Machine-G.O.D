// SPDX-License-Identifier: Apache-2.0

//! The workspace competition, ported from Zero (`wettbewerb.py`): candidates compete, at most
//! `ANGEBOT_MAX` win, "nothing ignites" is a reachable state, and a feedback channel rewards what
//! the answer actually cited. The thalamus gain scales every candidate's value.
//!
//! value = (0.70 x relevance + 0.10 x novelty + 0.20 x learned) x channel gain.
//! Unused shares (no history yet) fall back to relevance so the sum stays 1.0 (as in Zero).

use super::gating::{GateResult, RELAY_SCHWELLE};
use super::kandidat::Kandidat;
use serde::Serialize;
use std::collections::{HashMap, VecDeque};

pub const GEWICHT_RELEVANZ: f64 = 0.70;
pub const GEWICHT_NEUHEIT: f64 = 0.10;
pub const GEWICHT_LERNEN: f64 = 0.20;
pub const SCHWELLE_RELATIV: f64 = 0.50;
pub const BODEN: f64 = 0.08;
pub const ANGEBOT_MAX: usize = 3;
/// Budget for the whole block in payload characters (about 300 tokens), as the bus has for its line.
pub const BLOCK_BUDGET_ZEICHEN: usize = 1200;
pub const EIGEN_MIN: f64 = 0.30;
pub const MIN_GEDECKT: usize = 2;
pub const NEUHEIT_K: f64 = 0.6;
pub const NEUHEIT_FENSTER: usize = 50;
pub const ALPHA_HOCH: f64 = 0.30;
pub const ALPHA_RUNTER: f64 = 0.15;
pub const VERFALL: f64 = 0.98;
pub const LERN_MIN: f64 = 0.02;

const STOPWORTE: &[&str] = &[
    "der", "die", "das", "und", "ist", "ein", "eine", "mit", "nicht", "the", "and", "for", "with",
    "that", "this", "was", "wie", "auf", "von", "den", "dem", "zu", "ich", "du", "es", "to", "of",
    "in", "is", "it",
];

#[must_use]
pub fn worte(text: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for w in text.to_lowercase().split(|c: char| !c.is_alphanumeric()) {
        if w.chars().count() >= 3 && !STOPWORTE.contains(&w) && !out.iter().any(|x| x == w) {
            out.push(w.to_owned());
        }
    }
    out
}

fn deckt(frage_wort: &str, payload_wort: &str) -> bool {
    frage_wort == payload_wort
        || (frage_wort.chars().count() >= 4
            && payload_wort.chars().count() >= 4
            && (payload_wort.starts_with(frage_wort) || frage_wort.starts_with(payload_wort)))
}

/// (share of the question words covered by the payload, number of covered words)
#[must_use]
pub fn relevanz(frage: &[String], payload: &[String]) -> (f64, usize) {
    if frage.is_empty() {
        return (0.0, 0);
    }
    let gedeckt = frage.iter().filter(|f| payload.iter().any(|p| deckt(f, p))).count();
    (gedeckt as f64 / frage.len() as f64, gedeckt)
}

/// Share of the payload words the question does not already contain (excludes the echo).
#[must_use]
pub fn eigenanteil(frage: &[String], payload: &[String]) -> f64 {
    if payload.is_empty() {
        return 0.0;
    }
    let eigen = payload.iter().filter(|p| !frage.iter().any(|f| deckt(f, p))).count();
    eigen as f64 / payload.len() as f64
}

#[derive(Clone, Debug, Serialize)]
pub struct Bewertung {
    pub kennung: String,
    pub kanal: String,
    pub source: String,
    pub relevanz: f64,
    pub neuheit: f64,
    pub gelernt: f64,
    pub eigenanteil: f64,
    pub gain: f64,
    pub wert: f64,
    pub zugelassen: bool,
    pub grund: String,
    pub rang: usize,
    /// Payload size in characters; the block budget is spent in these.
    pub zeichen: usize,
}

/// Learned boosts per `kanal:source` and the recent broadcast window for novelty.
#[derive(Debug, Default)]
pub struct Lernen {
    boost: HashMap<String, f64>,
    fenster: VecDeque<String>,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct LernErgebnis {
    pub belohnt: Vec<String>,
    pub leer: Vec<String>,
}

impl Lernen {
    #[must_use]
    pub fn gelernt(&self, schluessel: &str) -> f64 {
        self.boost.get(schluessel).copied().unwrap_or(0.0)
    }

    #[must_use]
    pub fn neuheit(&self, kennung: &str) -> f64 {
        let n = self.fenster.iter().filter(|k| *k == kennung).count();
        1.0 / (1.0 + NEUHEIT_K * n as f64)
    }

    #[must_use]
    pub fn hat_historie(&self) -> (bool, bool) {
        (!self.fenster.is_empty(), !self.boost.is_empty())
    }

    /// Feedback after an answer. A block is rewarded iff the answer cites its id; a broadcast
    /// block that was not cited carried nothing (the control without which every broadcast would
    /// confirm itself).
    pub fn buchen(&mut self, gewaehlt: &[(String, String)], antwort: &str) -> LernErgebnis {
        let mut erg = LernErgebnis::default();
        let text = antwort.to_lowercase();
        for b in self.boost.values_mut() {
            *b *= VERFALL;
        }
        for (kennung, schluessel) in gewaehlt {
            let belohnt = text.contains(&kennung.to_lowercase());
            let alt = self.gelernt(schluessel);
            let neu =
                if belohnt { alt + ALPHA_HOCH * (1.0 - alt) } else { alt - ALPHA_RUNTER * alt };
            self.boost.insert(schluessel.clone(), neu.clamp(0.0, 1.0));
            self.fenster.push_back(kennung.clone());
            if belohnt {
                erg.belohnt.push(kennung.clone());
            } else {
                erg.leer.push(kennung.clone());
            }
        }
        self.boost.retain(|_, b| *b >= LERN_MIN);
        while self.fenster.len() > NEUHEIT_FENSTER {
            self.fenster.pop_front();
        }
        erg
    }
}

/// Evaluate all candidates against the question and the gate result. Order of the result: rank.
#[must_use]
pub fn bewerten(
    frage: &str,
    kand: &[Kandidat],
    gate: &GateResult,
    lernen: &Lernen,
) -> Vec<Bewertung> {
    let fw = worte(frage);
    let (hat_neu, hat_lern) = lernen.hat_historie();
    let (mut gr, mut gn, mut gl) = (GEWICHT_RELEVANZ, GEWICHT_NEUHEIT, GEWICHT_LERNEN);
    if !hat_neu {
        gr += gn;
        gn = 0.0;
    }
    if !hat_lern {
        gr += gl;
        gl = 0.0;
    }
    let mut roh: Vec<Bewertung> = Vec::with_capacity(kand.len());
    for k in kand {
        let pw = worte(&k.payload);
        let lexikalisch = k.relevanz.is_none();
        let (rel, gedeckt) = match k.relevanz {
            Some(r) => (r.clamp(0.0, 1.0), usize::MAX),
            None => relevanz(&fw, &pw),
        };
        let eig = if lexikalisch { eigenanteil(&fw, &pw) } else { 1.0 };
        let kennung = k.kennung();
        let neu = lernen.neuheit(&kennung);
        let gel = lernen.gelernt(&k.lernschluessel());
        let gain = gate.gain(k.kanal).unwrap_or(0.0);
        let basis = gr * rel + gn * neu + gl * gel;
        let mut grund = String::new();
        // Zero's hurdles 0-2 plus the thalamus relay threshold; the relative one comes later.
        if lexikalisch && eig < EIGEN_MIN {
            grund = "echo".into();
        } else if rel <= 0.0 {
            grund = "keine_passung".into();
        } else if lexikalisch && gedeckt < MIN_GEDECKT && fw.len() >= MIN_GEDECKT {
            grund = "zu_wenig_gedeckt".into();
        } else if lexikalisch && fw.len() < MIN_GEDECKT {
            // single-word question: no rarity table here, so nothing ignites (missing information
            // is no licence; same rule as UNKNOWN != SATISFIED)
            grund = "einwortfrage_ohne_seltenheit".into();
        } else if basis < BODEN {
            grund = "unter_boden".into();
        } else if gain < RELAY_SCHWELLE {
            grund = "thalamus_unter_schwelle".into();
        }
        roh.push(Bewertung {
            kennung,
            kanal: k.kanal.name().to_owned(),
            source: k.source.clone(),
            relevanz: rel,
            neuheit: neu,
            gelernt: gel,
            eigenanteil: eig,
            gain,
            wert: basis * gain,
            zugelassen: grund.is_empty(),
            grund,
            rang: 0,
            zeichen: k.payload.chars().count(),
        });
    }
    // ties: input order decides (stable sort), as a tiebreak, not as a share of the value
    roh.sort_by(|a, b| b.wert.partial_cmp(&a.wert).unwrap_or(std::cmp::Ordering::Equal));
    let bester = roh.iter().filter(|b| b.zugelassen).map(|b| b.wert).fold(0.0, f64::max);
    for (i, b) in roh.iter_mut().enumerate() {
        b.rang = i + 1;
        if b.zugelassen && b.wert < SCHWELLE_RELATIV * bester {
            b.zugelassen = false;
            b.grund = "unter_relativer_schwelle".into();
        }
    }
    roh
}

/// Indices (into the ranked result) that may be broadcast: at most `ANGEBOT_MAX`, and together
/// within `BLOCK_BUDGET_ZEICHEN`. One that does not fit is skipped, a smaller one below may still fit.
#[must_use]
pub fn gewinner(b: &[Bewertung]) -> Vec<usize> {
    let mut genutzt = 0;
    let mut out = Vec::new();
    for (i, x) in b.iter().enumerate().filter(|(_, x)| x.zugelassen) {
        if out.len() >= ANGEBOT_MAX {
            break;
        }
        if genutzt + x.zeichen > BLOCK_BUDGET_ZEICHEN {
            continue;
        }
        genutzt += x.zeichen;
        out.push(i);
    }
    out
}
