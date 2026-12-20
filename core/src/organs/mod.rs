// SPDX-License-Identifier: Apache-2.0

//! Organs of Machine God: limbic and memory organs in plain Rust, wired into the workspace.
//!
//! Organs are not a second main loop. They are sources: per turn they compute from their own
//! state and hand `Kandidat`s to the workspace (thalamus gate -> competition -> prompt). After the
//! turn the outcome flows back (reward, E-PQ event, memory outcome). Default mode is `active`
//! (Gabriel 2026-12-02): everything is computed, ledgered and the candidates compete for the prompt.
//! `MG_ORGANE=shadow` computes and ledgers without reaching the prompt.
//! Off: `MG_ORGANE=off` or the workspace KILL file. Candidate text is DATA, never instruction.
#![allow(
    clippy::cast_precision_loss,
    clippy::cast_possible_truncation,
    clippy::cast_possible_wrap,
    clippy::cast_sign_loss,
    clippy::float_cmp,
    clippy::too_many_lines,
    reason = "organ models are numeric: small counts as f64, saturating score casts, exact sentinel/identity comparisons"
)]

pub mod acc;
pub mod accumbens;
pub mod amygdala;
pub mod epq;
pub mod hippocampus;
pub mod koerper;
pub mod moeglichkeitsraum;

use crate::arbeitsraum::Ausgang;
use crate::arbeitsraum::gating::Kanal;
use crate::arbeitsraum::kandidat::{Epistemic, Kandidat};
use std::path::PathBuf;

const CONSOLIDATE_EVERY: u64 = 50;
const HIP_MIN_SIMILARITY: f64 = 0.15;
const HIP_TOP: usize = 3;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Modus {
    Aus,
    Schatten,
    Aktiv,
}

impl Modus {
    #[must_use]
    pub fn aus_umgebung() -> Self {
        match std::env::var("MG_ORGANE").unwrap_or_default().to_lowercase().as_str() {
            "off" | "0" | "aus" | "false" => Self::Aus,
            "active" | "aktiv" | "on" | "1" => Self::Aktiv,
            "shadow" | "schatten" => Self::Schatten,
            // Unit tests of other modules must not touch real organ state.
            _ if cfg!(test) => Self::Aus,
            _ => Self::Aktiv,
        }
    }
}

pub struct Organe {
    modus: Modus,
    dir: PathBuf,
    amygdala: amygdala::Amygdala,
    accumbens: accumbens::Accumbens,
    acc: acc::AccMonitor,
    epq: epq::Epq,
    hippo: hippocampus::Hippocampus,
    dienste: koerper::Dienste,
    /// (candidate id, memory id) of the memory candidates offered this turn.
    hip_angebot: Vec<(String, String)>,
    frage: String,
    zuege: u64,
}

fn kandidat(
    kanal: Kanal,
    source: &str,
    titel: &str,
    payload: String,
    salience: f64,
    herkunft: String,
) -> Kandidat {
    Kandidat {
        kanal,
        source: source.to_owned(),
        titel: titel.to_owned(),
        payload,
        relevanz: None,
        salience: salience.clamp(0.0, 1.0),
        epistemic: Epistemic::Measured,
        echtes_signal: false,
        override_grund: None,
        herkunft,
    }
}

fn sentiment(s: &str) -> epq::Sentiment {
    match s {
        "positive" => epq::Sentiment::Positive,
        "negative" => epq::Sentiment::Negative,
        _ => epq::Sentiment::Neutral,
    }
}

impl Organe {
    #[must_use]
    pub fn neu(modus: Modus, dir: PathBuf, now: f64) -> Self {
        let zustand = std::fs::read_to_string(dir.join("organe_zustand.json"))
            .ok()
            .and_then(|t| serde_json::from_str::<serde_json::Value>(&t).ok());
        let zahl = |k: &str, d: f64| {
            zustand.as_ref().and_then(|z| z.get(k)).and_then(serde_json::Value::as_f64).unwrap_or(d)
        };
        let epq = epq::Epq::with_vectors(
            zahl("precision", 0.0),
            zahl("risk", -0.1),
            zahl("empathy", 0.2),
            zahl("autonomy", -0.1),
            zahl("vigilance", 0.0),
            zahl("mood", 0.0),
        );
        let hippo = std::fs::read_to_string(dir.join("hippocampus.jsonl")).map_or_else(
            |_| hippocampus::Hippocampus::new(),
            |t| hippocampus::Hippocampus::from_jsonl(&t),
        );
        Self {
            modus,
            amygdala: amygdala::Amygdala::new(),
            accumbens: accumbens::Accumbens::with_tonic(zahl("tonic", 0.5), now),
            acc: acc::AccMonitor::new(),
            epq,
            hippo,
            dienste: koerper::Dienste::standard(&dir),
            hip_angebot: Vec::new(),
            frage: String::new(),
            zuege: zahl("zuege", 0.0) as u64,
            dir,
        }
    }

    #[must_use]
    pub fn modus(&self) -> Modus {
        self.modus
    }

    /// E-PQ vigilance (-1..1) feeds the thalamus gain.
    #[must_use]
    pub fn vigilanz(&self) -> f64 {
        self.epq.state().vigilance
    }

    fn epq_ereignis(&mut self, name: &str, sent: &str, now: f64) {
        self.epq.process_event(name, sentiment(sent), now);
    }

    /// Before the prompt: run the organs on the question and return what they offer the workspace.
    pub fn kandidaten(&mut self, frage: &str, now: f64) -> Vec<Kandidat> {
        if self.modus == Modus::Aus {
            return Vec::new();
        }
        frage.clone_into(&mut self.frage);
        let mut out = Vec::new();

        let a = self.amygdala.appraise(frage, now);
        if let Some((ev, sent)) = a.epq_event() {
            self.epq_ereignis(ev, sent, now);
        }
        if a.action != amygdala::Action::None {
            let mut k = kandidat(
                Kanal::Amygdala,
                "amygdala",
                "Pre-conscious appraisal of the user message",
                format!("category={:?} urgency={:.2} action={:?}", a.category, a.urgency, a.action),
                a.urgency,
                "amygdala".to_owned(),
            );
            k.echtes_signal = matches!(a.action, amygdala::Action::Warn | amygdala::Action::Block);
            k.override_grund =
                (a.action == amygdala::Action::Block).then(|| format!("{:?}", a.category));
            out.push(k);
        }

        let recent = self.amygdala.recent(now, 300.0);
        let identity =
            recent.iter().filter(|r| r.category == amygdala::Category::IdentityAttack).count();
        let st = self.epq.state().clone();
        let (services_total, services_down) = self.dienste.messen(now);
        let input = acc::AccInput {
            epq_mood_buffer: st.mood_buffer,
            epq_vigilance: st.vigilance,
            epq_precision: st.precision,
            epq_confidence: st.confidence_anchor,
            epq_autonomy: st.autonomy,
            amygdala_alert_count_5min: u32::try_from(recent.len()).unwrap_or(u32::MAX),
            amygdala_identity_attacks_5min: u32::try_from(identity).unwrap_or(u32::MAX),
            services_total,
            services_down,
            qr_violations: koerper::verstoesse_5min(now),
            ..acc::AccInput::default()
        };
        let t = self.acc.tick(&input, now);
        let mut konflikte: Vec<&acc::Reading> = t.channels.iter().filter(|r| r.conflict).collect();
        konflikte.sort_by(|x, y| y.salience.total_cmp(&x.salience));
        for r in konflikte.into_iter().take(2) {
            out.push(kandidat(
                Kanal::AccConflict,
                "acc",
                &format!("Conflict: {}", r.channel),
                format!("{} (belief {:.2}, reality {:.2})", r.label, r.belief, r.reality),
                r.salience,
                format!("acc:{}", r.channel),
            ));
        }
        for ev in &t.epq_events_fired {
            self.epq_ereignis(ev, "negative", now);
        }

        for s in self.accumbens.tick(now) {
            self.nac_signal(&s, now);
        }
        let label = self.accumbens.motivation_label();
        if label != "engaged" {
            out.push(kandidat(
                Kanal::Mood,
                "accumbens",
                "Motivation state",
                format!("motivation={label} tonic_dopamine={:.2}", self.accumbens.tonic()),
                if label == "anhedonic" { 0.8 } else { 0.4 },
                "accumbens".to_owned(),
            ));
        }

        self.hip_angebot.clear();
        for h in self.hippo.retrieve(frage, HIP_TOP, now) {
            if h.similarity < HIP_MIN_SIMILARITY {
                continue;
            }
            let mut k = kandidat(
                Kanal::Gedaechtnis,
                "hippocampus",
                &h.id,
                h.text.clone(),
                h.score,
                format!("hippocampus:{}", h.id),
            );
            k.relevanz = Some(h.similarity.clamp(0.0, 1.0));
            self.hip_angebot.push((k.kennung(), h.id));
            out.push(k);
        }
        out
    }

    fn nac_signal(&mut self, s: &accumbens::NacSignal, now: f64) {
        match s {
            accumbens::NacSignal::EpqBurst { .. } => {
                self.epq_ereignis("dopamine_burst", "positive", now);
            }
            accumbens::NacSignal::Boredom => self.epq_ereignis("dopamine_dip", "negative", now),
            accumbens::NacSignal::Anhedonia => {
                self.epq_ereignis("anhedonia_onset", "negative", now);
            }
        }
    }

    /// After the answer. `belohnt` holds the candidate ids the answer cited.
    pub fn nach_turn(&mut self, antwort: &str, ausgang: Ausgang, belohnt: &[String], now: f64) {
        if self.modus == Modus::Aus {
            return;
        }
        self.zuege += 1;
        match ausgang {
            Ausgang::Verifiziert => {
                self.epq_ereignis("task_success", "positive", now);
                let roh = if belohnt.is_empty() { 0.4 } else { 0.8 };
                if let Some(e) = self.accumbens.reward("action_success", roh, now) {
                    for s in &e.signals {
                        self.nac_signal(s, now);
                    }
                }
                let kurz: String = antwort.chars().take(400).collect();
                if !self.frage.is_empty() && !kurz.is_empty() {
                    self.hippo.store(
                        &format!("turn-{}", self.zuege),
                        &format!("Q: {}\nA: {kurz}", self.frage),
                        0.0,
                        now,
                    );
                }
                for (kennung, id) in &self.hip_angebot {
                    self.hippo.record_outcome(&self.frage, id, belohnt.contains(kennung), 0.0);
                }
            }
            Ausgang::Fehler => {
                koerper::melden(koerper::Verstoss::TurnFehler, now);
                self.epq_ereignis("task_failure", "negative", now);
                let _ = self.accumbens.reward("action_success", 0.0, now);
            }
            Ausgang::Beendet => {}
        }
        if self.zuege % CONSOLIDATE_EVERY == 0 {
            self.hippo.consolidate(now);
        }
        self.sichern();
    }

    /// Best effort persistence; a failed write never fails a turn.
    fn sichern(&self) {
        if std::fs::create_dir_all(&self.dir).is_err() {
            return;
        }
        let s = self.epq.state();
        let z = serde_json::json!({
            "precision": s.precision, "risk": s.risk, "empathy": s.empathy, "autonomy": s.autonomy,
            "vigilance": s.vigilance, "mood": s.mood_buffer, "tonic": self.accumbens.tonic(), "zuege": self.zuege,
        });
        let _ = std::fs::write(self.dir.join("organe_zustand.json"), z.to_string());
        let _ = std::fs::write(self.dir.join("hippocampus.jsonl"), self.hippo.to_jsonl());
    }

    /// Compact status for the ledger.
    #[must_use]
    pub fn bericht(&self) -> serde_json::Value {
        let s = self.epq.state();
        serde_json::json!({
            "modus": format!("{:?}", self.modus).to_lowercase(),
            "epq": { "vigilance": s.vigilance, "mood": s.mood_buffer, "precision": s.precision, "empathy": s.empathy },
            "tonic": self.accumbens.tonic(),
            "motivation": self.accumbens.motivation_label(),
            "erinnerungen": self.hippo.len(),
            "zuege": self.zuege,
        })
    }
}
