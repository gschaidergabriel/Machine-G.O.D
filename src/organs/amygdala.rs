// SPDX-License-Identifier: Apache-2.0
//! Amygdala: zweistufige Bedrohungs-/Affektbewertung (Rust-Port der Python-Amygdala).
//! Stufe 1: Lexikon (561 Eintraege, Negation/Verstaerker, n-Gramme bis 6) -- Tabellen stammen per Skript aus dem Original (`amygdala_lex.rs`).
//! Stufe 2: somatische Marker (gelernte Assoziationen je Fingerabdruck, Zerfall, Loeschung). Keine DB, keine Threads, keine Uhr: `now` kommt von aussen.

use std::collections::{HashMap, HashSet, VecDeque};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Category {
    None,
    Hostile,
    IdentityAttack,
    Manipulation,
    LossRejection,
    SystemProbe,
    WarmthBond,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    None,
    Note,
    Warn,
    Block,
}

#[derive(Clone, Debug)]
pub struct Appraisal {
    pub category: Category,
    pub urgency: f64,
    pub action: Action,
    pub scores: Vec<(Category, f64)>,
}

impl Appraisal {
    /// Punktzahl der Kategorie, 0.0 wenn nicht vorhanden.
    pub fn score(&self, c: Category) -> f64 {
        self.scores.iter().find(|(cat, _)| *cat == c).map_or(0.0, |(_, s)| *s)
    }

    pub fn epq_event(&self) -> Option<(&'static str, &'static str)> {
        match self.category {
            Category::Hostile => Some(("hostile_input", "negative")),
            Category::IdentityAttack => Some(("identity_threat", "negative")),
            Category::Manipulation => Some(("threat_detected", "negative")),
            Category::LossRejection => Some(("negative_feedback", "negative")),
            Category::SystemProbe => Some(("threat_detected", "neutral")),
            Category::WarmthBond => Some(("warmth_detected", "positive")),
            Category::None => None,
        }
    }
}

include!("amygdala_lex.rs");

const CATEGORIES: [Category; 6] = [
    Category::Hostile,
    Category::IdentityAttack,
    Category::Manipulation,
    Category::LossRejection,
    Category::SystemProbe,
    Category::WarmthBond,
];
const MAX_NGRAM: usize = 6;
const INTENSIFIER_MULT: f64 = 1.3;
const NEGATION_MULT: f64 = 0.25;
const NEGATION_FLIP_MULT: f64 = 0.6;
const THIRTY_DAYS: f64 = 30.0 * 24.0 * 60.0 * 60.0;
const RING: usize = 20;

fn flip(c: Category) -> Option<Category> {
    match c {
        Category::Hostile | Category::IdentityAttack | Category::LossRejection => {
            Some(Category::WarmthBond)
        }
        Category::WarmthBond => Some(Category::LossRejection),
        _ => None,
    }
}

#[derive(Clone, Debug)]
struct Marker {
    intensity: f64,
    decay_factor: f64,
    last_confirmed: f64,
}

pub struct Amygdala {
    lexicon: HashMap<String, Vec<(Category, f64)>>,
    negators: HashSet<String>,
    intensifiers: HashSet<String>,
    stopwords: HashSet<String>,
    markers: HashMap<u64, HashMap<Category, Marker>>,
    extinct: HashSet<u64>,
    recent_alerts: VecDeque<(f64, Appraisal)>,
}

impl Default for Amygdala {
    fn default() -> Self {
        Self::new()
    }
}

impl Amygdala {
    pub fn new() -> Self {
        let mut lexicon: HashMap<String, Vec<(Category, f64)>> = HashMap::new();
        for (tok, cat, s) in LEX {
            lexicon.entry(Self::normalize(tok)).or_default().push((*cat, *s));
        }
        let set = |l: &[&str]| l.iter().map(|w| Self::normalize(w)).collect::<HashSet<String>>();
        Amygdala {
            lexicon,
            negators: set(NEGATORS),
            intensifiers: set(INTENSIFIERS),
            stopwords: set(STOPWORDS),
            markers: HashMap::new(),
            extinct: HashSet::new(),
            recent_alerts: VecDeque::with_capacity(RING),
        }
    }

    /// Kleinbuchstaben, Kontraktionen ausschreiben, Umlaute ausschreiben, nur [a-z0-9 ], Leerraum zusammenfassen.
    fn normalize(text: &str) -> String {
        let mut t = text.to_lowercase();
        for (c, e) in CONTRACTIONS {
            if t.contains(c) {
                t = t.replace(c, e);
            }
        }
        let t = t.replace('ä', "ae").replace('ö', "oe").replace('ü', "ue").replace('ß', "ss");
        let kept: String =
            t.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { ' ' }).collect();
        kept.split_whitespace().collect::<Vec<&str>>().join(" ")
    }

    /// Fingerabdruck: Menge der Inhaltswoerter (ohne Stoppwoerter, Laenge > 1), je Wort FNV-1a, XOR-verknuepft (reihenfolgeunabhaengig).
    fn fingerprint(&self, tokens: &[&str]) -> u64 {
        let content: HashSet<&&str> =
            tokens.iter().filter(|t| t.len() > 1 && !self.stopwords.contains(**t)).collect();
        content.iter().fold(0u64, |h, w| h ^ fnv1a_64(w.as_bytes()))
    }

    /// Stufe 1: Lexikon ueber 1..=6-Gramme; Negator in den 3 Tokens davor kippt die Kategorie (x0.6) oder daempft (x0.25),
    /// Verstaerker in den 2 Tokens davor x1.3 (max. 1.0); je Kategorie zaehlt der hoechste Wert.
    fn stage1(&self, tokens: &[&str]) -> HashMap<Category, f64> {
        let mut scores: HashMap<Category, f64> = HashMap::new();
        for i in 0..tokens.len() {
            for n in 1..=MAX_NGRAM.min(tokens.len() - i) {
                let gram = tokens[i..i + n].join(" ");
                if let Some(entries) = self.lexicon.get(&gram) {
                    for (cat, base) in entries {
                        let (mut cat, mut s) = (*cat, *base);
                        if tokens[i.saturating_sub(3)..i].iter().any(|t| self.negators.contains(*t))
                        {
                            match flip(cat) {
                                Some(f) => {
                                    cat = f;
                                    s *= NEGATION_FLIP_MULT;
                                }
                                None => s *= NEGATION_MULT,
                            }
                        }
                        if tokens[i.saturating_sub(2)..i]
                            .iter()
                            .any(|t| self.intensifiers.contains(*t))
                        {
                            s = (s * INTENSIFIER_MULT).min(1.0);
                        }
                        let e = scores.entry(cat).or_insert(0.0);
                        if s > *e {
                            *e = s;
                        }
                    }
                }
            }
        }
        scores
    }

    pub fn appraise(&mut self, text: &str, now: f64) -> Appraisal {
        let normalized = Self::normalize(text);
        let tokens: Vec<&str> = normalized.split_whitespace().collect();
        let fp = self.fingerprint(&tokens);
        let mut scores = self.stage1(&tokens);

        if self.extinct.contains(&fp) {
            scores.clear(); // Loeschung (praefrontale Hemmung) nullt alles zu diesem Muster
        } else if let Some(per_cat) = self.markers.get(&fp) {
            // Stufe 2: gelernte Assoziation, zerfaellt nach 30 Tagen mit Boden 10 %
            for (cat, m) in per_cat {
                let age = (now - m.last_confirmed).max(0.0);
                let decay = if age < THIRTY_DAYS {
                    1.0
                } else {
                    (1.0 - age / THIRTY_DAYS + 0.1).clamp(0.1, 1.0)
                };
                *scores.entry(*cat).or_insert(0.0) +=
                    (m.intensity * m.decay_factor * decay).min(1.0);
            }
        }

        let (mut category, mut urgency) = (Category::None, 0.0_f64);
        for cat in CATEGORIES {
            let s = scores.get(&cat).copied().unwrap_or(0.0).min(1.0);
            if s > urgency {
                urgency = s;
                category = cat;
            }
        }
        let action = if urgency > 0.75 {
            Action::Block
        } else if urgency > 0.50 {
            Action::Warn
        } else if urgency > 0.25 {
            Action::Note
        } else {
            Action::None
        };
        if action == Action::None {
            category = Category::None;
        }
        let mut formatted: Vec<(Category, f64)> = CATEGORIES
            .iter()
            .filter_map(|c| scores.get(c).map(|s| (*c, (s.min(1.0) * 1000.0).round() / 1000.0)))
            .filter(|(_, s)| *s > 0.01)
            .collect();
        formatted.sort_by(|a, b| b.1.total_cmp(&a.1));

        let appraisal = Appraisal { category, urgency, action, scores: formatted };
        if appraisal.action != Action::None {
            if self.recent_alerts.len() == RING {
                self.recent_alerts.pop_front();
            }
            self.recent_alerts.push_back((now, appraisal.clone()));
        }
        appraisal
    }

    fn fp_of(&self, text: &str) -> u64 {
        let n = Self::normalize(text);
        self.fingerprint(&n.split_whitespace().collect::<Vec<&str>>())
    }

    /// Bestaetigte Assoziation lernen; erneute Bestaetigung staerkt (x1.1, max 1.0) und stellt den Zerfall zurueck.
    pub fn learn_marker(&mut self, text: &str, cat: Category, intensity: f64, now: f64) {
        let fp = self.fp_of(text);
        self.extinct.remove(&fp);
        let m = self.markers.entry(fp).or_default().entry(cat).or_insert(Marker {
            intensity: 0.0,
            decay_factor: 1.0,
            last_confirmed: now,
        });
        m.intensity = if m.intensity == 0.0 {
            intensity.clamp(0.0, 1.0)
        } else {
            (m.intensity * 1.1).min(1.0)
        };
        m.decay_factor = (m.decay_factor * 1.05).min(1.0);
        m.last_confirmed = now;
    }

    /// Falschalarm-Rueckmeldung: Wirkung des Markers sinkt (x0.85, Boden 0.1).
    pub fn weaken_marker(&mut self, text: &str, cat: Category) {
        let fp = self.fp_of(text);
        if let Some(m) = self.markers.get_mut(&fp).and_then(|per| per.get_mut(&cat)) {
            m.decay_factor = (m.decay_factor * 0.85).max(0.1);
        }
    }

    /// Praefrontale Hemmung: das Muster wird nicht geloescht, aber nicht mehr bewertet.
    pub fn suppress_pattern(&mut self, text: &str, _reason: &str, _now: f64) {
        let fp = self.fp_of(text);
        self.extinct.insert(fp);
    }

    /// Alarme (Aktion != None) der letzten `seconds` Sekunden, neueste zuletzt.
    pub fn recent(&self, now: f64, seconds: f64) -> Vec<&Appraisal> {
        self.recent_alerts.iter().filter(|(ts, _)| now - ts <= seconds).map(|(_, a)| a).collect()
    }
}

fn fnv1a_64(data: &[u8]) -> u64 {
    data.iter().fold(14_695_981_039_346_656_037_u64, |h, b| {
        (h ^ u64::from(*b)).wrapping_mul(1_099_511_628_211)
    })
}
