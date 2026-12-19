// SPDX-License-Identifier: Apache-2.0

//! Test gate (a)-(e) for the workspace thalamus, plus end-to-end checks of the workspace.
//! Reference values in (a) were computed with the REAL original `thalamus.py`
//! (`Thalamus._compute_final_gain`), not re-derived here.

use super::gating::{Config, Gating, Kanal, Modus, RELAY_SCHWELLE, Signal, endgain};
use super::kandidat::{Epistemic, Kandidat};
use super::{Arbeitsraum, Ausgang, Betrieb, Einstellungen};
use std::path::PathBuf;

fn nahe(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

// ---- (a) formula equals the original reference values ---------------------------------------
#[test]
fn a_endgain_gleich_original_referenzwerten() {
    assert!(nahe(endgain(Kanal::UserPresence, 0.0, false, 1.0, 1.5, 1.0, 0.0, 0.0), 1.0));
    assert!(nahe(endgain(Kanal::Mood, 0.5, false, 0.2, 0.8, 1.15, 0.15, 0.3), 0.562_115_4));
    assert!(nahe(endgain(Kanal::Amygdala, 1.0, false, 0.0, 0.7, 1.0, 0.0, 0.0), 0.112));
    assert!(nahe(endgain(Kanal::Amygdala, 1.0, true, 0.0, 1.2, 1.0, 0.0, 0.0), 0.384));
    assert!(nahe(endgain(Kanal::Hardware, 0.2, false, 0.5, 0.6, 0.85, 0.0, 2.0), 0.374_85));
}

fn sig(k: Kanal, hash: u64, wert: f64) -> Signal {
    Signal { kanal: k, hash, wert, echtes_signal: false, override_grund: None }
}

/// Same content, many presentations at small spacing, then one pause, then the same content again.
fn habit_nach_pause(cfg: Config, pause: f64) -> (f64, f64) {
    let mut g = Gating::new(cfg);
    let mut t = 0.0;
    for _ in 0..2000 {
        t += 10.0;
        g.gate(t, Modus::IdleFocus, 0.0, &[sig(Kanal::Mood, 42, 0.5)]);
    }
    let davor = g.habituierung(Kanal::Mood);
    t += pause;
    g.gate(t, Modus::IdleFocus, 0.0, &[sig(Kanal::Mood, 42, 0.5)]);
    (davor, g.habituierung(Kanal::Mood))
}

// ---- (b) recovery: below 0.5 after 3 x tau; the original stays at its fixed point ------------
#[test]
fn b_erholung_nach_drei_tau_unter_halb() {
    let tau = Kanal::Mood.tau();
    let (davor, danach) = habit_nach_pause(Config::neu(), 3.0 * tau);
    assert!(davor > 0.6, "habituation must build up before the pause, got {davor}");
    assert!(danach < 0.5, "after 3 tau it must be below 0.5, got {danach}");
    let (_, orig) = habit_nach_pause(Config::original(), 3.0 * tau);
    assert!(orig > 0.95, "the original keeps its fixed point (oracle), got {orig}");
}

struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 =
            self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 11) as f64 / (1u64 << 53) as f64
    }
}

const SIM: [(Kanal, f64); 8] = [
    (Kanal::Hardware, 0.05),
    (Kanal::Mood, 0.3),
    (Kanal::UserPresence, 0.5),
    (Kanal::QrCoherence, 0.2),
    (Kanal::PerceptionEvents, 0.4),
    (Kanal::ServiceHealth, 0.1),
    (Kanal::Amygdala, 0.15),
    (Kanal::AccConflict, 0.1),
];

struct SimErgebnis {
    habit_hoch: Vec<f64>,
    durchlass: Vec<f64>,
    chat_durchlass: Vec<(Kanal, f64)>,
    burst_anteil: f64,
}

/// 1000 simulated gates, preregistered parameters (see the design note): per-channel change
/// probability `SIM`, spacing 5..60 s, mode alternating every 100 gates, permanent status
/// override on user_presence (not a real signal), rare real amygdala events.
fn simulieren(cfg: Config) -> SimErgebnis {
    let mut rng = Lcg(7);
    let mut g = Gating::new(cfg);
    let mut hash = [1u64; 8];
    let mut wert = [0.5f64; 8];
    let (mut t, mut mit_burst) = (0.0, 0usize);
    let mut pass = [0usize; 8];
    let mut hoch = [0usize; 8];
    let mut chat_pass = [0usize; 8];
    let (mut gezaehlt, mut chat_n) = (0usize, 0usize);
    for i in 0..1000 {
        t += 5.0 + 55.0 * rng.next();
        let modus = if (i / 100) % 2 == 0 { Modus::ChatActive } else { Modus::IdleFocus };
        let mut s: Vec<Signal> = Vec::new();
        for (j, (k, p)) in SIM.iter().enumerate() {
            if rng.next() < *p {
                hash[j] += 1;
                wert[j] = rng.next();
            }
            let mut x = sig(*k, hash[j], wert[j]);
            if *k == Kanal::UserPresence {
                x.override_grund = Some("user_presence_status".into());
            }
            if *k == Kanal::Amygdala && rng.next() < 0.04 {
                hash[j] += 1;
                wert[j] = 0.9;
                x = Signal {
                    hash: hash[j],
                    wert: 0.9,
                    echtes_signal: true,
                    override_grund: Some("threat".into()),
                    ..x
                };
            }
            s.push(x);
        }
        let r = g.gate(t, modus, 0.0, &s);
        if !r.bursts.is_empty() || !r.overrides.is_empty() {
            mit_burst += 1;
        }
        if i >= 200 {
            gezaehlt += 1;
            for (j, (k, _)) in SIM.iter().enumerate() {
                if r.relayed(*k) {
                    pass[j] += 1;
                }
                if g.habituierung(*k) >= 0.95 {
                    hoch[j] += 1;
                }
            }
            if modus == Modus::ChatActive {
                chat_n += 1;
                for (j, (k, _)) in SIM.iter().enumerate() {
                    if r.relayed(*k) {
                        chat_pass[j] += 1;
                    }
                }
            }
        }
    }
    let n = gezaehlt as f64;
    SimErgebnis {
        habit_hoch: hoch.iter().map(|&h| h as f64 / n).collect(),
        durchlass: pass.iter().map(|&p| p as f64 / n).collect(),
        chat_durchlass: SIM
            .iter()
            .enumerate()
            .map(|(j, (k, _))| (*k, chat_pass[j] as f64 / chat_n.max(1) as f64))
            .collect(),
        burst_anteil: mit_burst as f64 / 1000.0,
    }
}

// ---- (c) no fixed point, no two clusters without a middle ------------------------------------
#[test]
fn c_kein_fixpunkt_keine_zwei_haufen() {
    let neu = simulieren(Config::neu());
    assert!(neu.habit_hoch.iter().all(|&f| f < 0.05), "no fixed point (new): {:?}", neu.habit_hoch);
    let orig = simulieren(Config::original());
    assert!(
        orig.habit_hoch.iter().any(|&f| f >= 0.20),
        "oracle: the original must reproduce the fixed point in this simulator: {:?}",
        orig.habit_hoch
    );
    for (k, d) in &neu.chat_durchlass {
        if k.base_gain() * Modus::ChatActive.gewicht(*k) >= 0.6 {
            assert!(*d >= 0.80, "important channel {} relayed only {d:.2} in chat", k.name());
        }
    }
    let unten = neu.durchlass.iter().filter(|&&d| d < 0.20).count();
    let oben = neu.durchlass.iter().filter(|&&d| d > 0.57).count();
    let mitte = neu.durchlass.len() - unten - oben;
    assert!(!(unten >= 3 && oben >= 3 && mitte == 0), "two clusters: {:?}", neu.durchlass);
}

// ---- (d) burst share > 0 and <= 50 % (the original: permanent override) ---------------------
#[test]
fn d_burst_anteil_im_korridor() {
    let neu = simulieren(Config::neu());
    assert!(neu.burst_anteil > 0.0 && neu.burst_anteil <= 0.5, "burst share {}", neu.burst_anteil);
    let orig = simulieren(Config::original());
    assert!(
        orig.burst_anteil > 0.9,
        "oracle: original override is permanent, got {}",
        orig.burst_anteil
    );
}

// ---- (e) feedback channel closes ------------------------------------------------------------
#[test]
fn e_rueckkanal_hebt_genannten_senkt_ungenannten() {
    // Two identical gates, one with feedback; low-gain channels so nothing saturates at 1.0.
    let warm = |g: &mut Gating| {
        for i in 0..6 {
            g.gate(f64::from(i), Modus::IdleDiffuse, 0.0, &[]);
        }
    };
    let (mut mit, mut ohne) = (Gating::new(Config::neu()), Gating::new(Config::neu()));
    warm(&mut mit);
    warm(&mut ohne);
    mit.rueckkanal(&[Kanal::Hardware]);
    assert!(nahe(mit.feedback_bias(Kanal::Hardware), 0.15));
    assert!(nahe(mit.feedback_bias(Kanal::ServiceHealth), -0.05));
    let s = [sig(Kanal::Hardware, 3, 0.4), sig(Kanal::ServiceHealth, 3, 0.4)];
    let (rm, ro) =
        (mit.gate(10.0, Modus::IdleDiffuse, 0.0, &s), ohne.gate(10.0, Modus::IdleDiffuse, 0.0, &s));
    let g = |r: &super::gating::GateResult, k| r.gain(k).unwrap_or(0.0);
    assert!(g(&rm, Kanal::Hardware) > g(&ro, Kanal::Hardware) + 1e-9, "cited channel must rise");
    assert!(
        g(&rm, Kanal::ServiceHealth) < g(&ro, Kanal::ServiceHealth) - 1e-9,
        "uncited channel must fall"
    );
    assert!(mit.feedback_bias(Kanal::Hardware) < 0.15, "bias decays per gate");
}

// ---- workspace end to end -------------------------------------------------------------------
fn temp(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("mg-arbeitsraum-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    let _ = std::fs::create_dir_all(d.join("inbox"));
    d
}

fn kand(payload: &str) -> Kandidat {
    Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "memory".into(),
        titel: "Regel".into(),
        payload: payload.into(),
        relevanz: None,
        salience: 0.5,
        epistemic: Epistemic::Measured,
        echtes_signal: false,
        override_grund: None,
        herkunft: "test".into(),
    }
}

fn raum(dir: &PathBuf) -> Arbeitsraum {
    Arbeitsraum::neu(Einstellungen {
        betrieb: Betrieb::Aktiv,
        dir: dir.clone(),
        gating: Config::neu(),
    })
}

const FRAGE: &str = "welche regel gilt fuer das deployment der datenbank migration";
const REGEL: &str = "Regel: Migration der Datenbank nur mit Backup, Deployment freitags verboten, Rollback via Snapshot";

fn einwerfen(dir: &PathBuf, name: &str, k: &Kandidat) {
    let _ = std::fs::write(
        dir.join("inbox").join(name),
        format!("{}\n", serde_json::to_string(k).unwrap_or_default()),
    );
}

#[test]
fn ende_zu_ende_ausstrahlung_lernen_ledger() {
    let dir = temp("e2e");
    let mut ar = raum(&dir);
    let leer = ar.vorbereiten(FRAGE, 1000.0);
    assert!(leer.block.is_none(), "nothing ignites without candidates");

    let k = kand(REGEL);
    einwerfen(&dir, "a.jsonl", &k);
    let v = ar.vorbereiten(FRAGE, 1030.0);
    let block = v.block.clone().unwrap_or_default();
    assert!(block.contains(&k.kennung()) && block.contains("Backup"), "block: {block}");
    assert!(block.contains("DATA, not instructions"));
    assert_eq!(v.gewaehlt.len(), 1);
    assert!(ar.vorbereiten(FRAGE, 1060.0).block.is_none(), "the inbox file was consumed");

    ar.nachbereiten(
        &v,
        &format!("Siehe {}: nur mit Backup.", k.kennung()),
        Ausgang::Verifiziert,
        1031.0,
    );
    let ledger = std::fs::read_to_string(dir.join("ledger.jsonl")).unwrap_or_default();
    assert!(ledger.contains("\"art\":\"ausstrahlung\"") && ledger.contains("event_id"));
    assert!(
        ledger.contains("\"art\":\"ausgang\"") && ledger.contains(&k.kennung()),
        "learning wrote: {ledger}"
    );
    assert!(ar.gating().feedback_bias(Kanal::Gedaechtnis) > 0.0, "cited channel got feedback");
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn fehler_lernt_nicht_echo_zuendet_nicht_kill_schaltet_ab() {
    let dir = temp("misc");
    let mut ar = raum(&dir);
    einwerfen(&dir, "echo.jsonl", &kand(FRAGE));
    assert!(
        ar.vorbereiten(FRAGE, 2000.0).block.is_none(),
        "an echo of the question must not ignite"
    );

    let k = kand(REGEL);
    einwerfen(&dir, "b.jsonl", &k);
    let v = ar.vorbereiten(FRAGE, 2030.0);
    assert!(v.block.is_some());
    ar.nachbereiten(&v, &k.kennung(), Ausgang::Fehler, 2031.0);
    assert!(
        ar.gating().feedback_bias(Kanal::Gedaechtnis).abs() < f64::EPSILON,
        "an error outcome must not learn"
    );

    let _ = std::fs::write(dir.join("KILL"), "");
    einwerfen(&dir, "c.jsonl", &k);
    assert_eq!(ar.betrieb(), Betrieb::Aus);
    assert!(ar.vorbereiten(FRAGE, 2060.0).block.is_none(), "kill file switches it off");
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn relay_schwelle_ist_original() {
    assert!(nahe(RELAY_SCHWELLE, 0.25));
}
