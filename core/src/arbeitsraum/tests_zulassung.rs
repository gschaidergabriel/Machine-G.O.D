// SPDX-License-Identifier: Apache-2.0

use super::gating::{Config, Kanal};
use super::kandidat::{Epistemic, Kandidat};
use super::zulassung::{Bilanz, PAYLOAD_MAX, Route, TITEL_MAX, schwaerzen, zulassen};
use super::{Arbeitsraum, Betrieb, Einstellungen};
use crate::organs::Modus as OrganModus;
use std::collections::HashSet;
use std::fs;
use std::io::Write;

/// Guarantee: schwaerzen replaces secret tokens with <redacted>.
/// Defect caught: secrets like sk-, gsk_, nvapi-, Bearer tokens, and api_key values are leaked.
#[test]
fn schwaerzen_entfernt_schluessel_tokens_und_bearer() {
    let input = concat!(
        "sk",
        "-abcdefghijklmnop1234 gsk_AAAAAAAAAAAAAAAA nvapi-xxxxxxxxxxxxxxxx Authorization: Bearer abc123xyz api_key=hunter2hunter2 password: s3cret Backup Migration"
    );
    let output = schwaerzen(input);
    assert!(!output.contains(concat!("sk", "-abcdefghijklmnop1234")));
    assert!(!output.contains("gsk_AAAAAAAAAAAAAAAA"));
    assert!(!output.contains("nvapi-xxxxxxxxxxxxxxxx"));
    assert!(!output.contains("abc123xyz"));
    assert!(!output.contains("hunter2hunter2"));
    assert!(!output.contains("s3cret"));
    assert!(output.contains("<redacted>"));
    assert!(output.contains("Backup"));
    assert!(output.contains("Migration"));
}

/// Guarantee: schwaerzen leaves normal text unchanged.
/// Defect caught: legitimate text is incorrectly redacted.
#[test]
fn schwaerzen_laesst_normalen_text_unveraendert() {
    let input = "Regel: Migration der Datenbank nur mit Backup, sk-kurz";
    let output = schwaerzen(input);
    assert_eq!(output, input);
}

/// Guarantee: zulassen truncates payload and title to max lengths.
/// Defect caught: oversized payload/title causes memory issues or UI overflow.
#[test]
fn zulassen_kuerzt_payload_und_titel() {
    let payload = "x".repeat(5000);
    let titel = "y".repeat(500);
    let kandidat = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "test".to_owned(),
        titel: titel.clone(),
        payload: payload.clone(),
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "test".to_owned(),
    };
    let mut gesehen = HashSet::new();
    let mut bilanz = Bilanz::default();
    let result = zulassen(Route::Inbox, vec![kandidat], &mut gesehen, &mut bilanz);
    assert_eq!(result.len(), 1);
    assert_eq!(result[0].payload.len(), PAYLOAD_MAX);
    assert_eq!(result[0].titel.len(), TITEL_MAX);
}

/// Guarantee: zulassen redacts secrets before truncating.
/// Defect caught: secrets in truncated regions are leaked.
#[test]
fn zulassen_schwaerzt_vor_dem_kuerzen() {
    let secret = concat!("sk", "-abcdefghijklmnopqrstuvwxyz123456");
    let payload = format!(
        "{secret} rest of payload that is very long and extends beyond the redaction point and continues for many characters to ensure truncation happens after the secret"
    );
    let kandidat = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "test".to_owned(),
        titel: "Test".to_owned(),
        payload,
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "test".to_owned(),
    };
    let mut gesehen = HashSet::new();
    let mut bilanz = Bilanz::default();
    let result = zulassen(Route::Inbox, vec![kandidat], &mut gesehen, &mut bilanz);
    assert_eq!(result.len(), 1);
    assert!(!result[0].payload.contains(secret));
}

/// Guarantee: zulassen rejects images, empty, and duplicates with correct reasons.
/// Defect caught: images, empty payloads, and duplicates are incorrectly admitted.
#[test]
fn zulassen_verwirft_bilder_leere_und_doppelte_mit_grund() {
    let good = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "memory".to_owned(),
        titel: "Good".to_owned(),
        payload: "valid payload".to_owned(),
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "memory".to_owned(),
    };
    let image = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "memory".to_owned(),
        titel: "Image".to_owned(),
        payload: "data:image/png;base64,AAA".to_owned(),
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "memory".to_owned(),
    };
    let empty = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "memory".to_owned(),
        titel: "Empty".to_owned(),
        payload: "   ".to_owned(),
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "memory".to_owned(),
    };
    let mut gesehen = HashSet::new();
    let mut bilanz = Bilanz::default();
    let result = zulassen(
        Route::Inbox,
        vec![good.clone(), image, empty, good.clone()],
        &mut gesehen,
        &mut bilanz,
    );
    assert_eq!(result.len(), 1);
    assert_eq!(bilanz.gruende.get("bild"), Some(&1));
    assert_eq!(bilanz.gruende.get("leer"), Some(&1));
    assert_eq!(bilanz.gruende.get("doppelt"), Some(&1));
    assert!(bilanz.erhalten());
}

/// Guarantee: duplicates across routes are detected once.
/// Defect caught: same candidate admitted multiple times across routes.
#[test]
fn doppelte_ueber_routen_hinweg() {
    let kandidat = Kandidat {
        kanal: Kanal::Gedaechtnis,
        source: "memory".to_owned(),
        titel: "Test".to_owned(),
        payload: "payload".to_owned(),
        relevanz: None,
        salience: 1.0,
        epistemic: Epistemic::Measured,
        echtes_signal: true,
        override_grund: None,
        herkunft: "memory".to_owned(),
    };
    let mut gesehen = HashSet::new();
    let mut bilanz = Bilanz::default();
    let result_inbox = zulassen(Route::Inbox, vec![kandidat.clone()], &mut gesehen, &mut bilanz);
    let result_organ = zulassen(Route::Organ, vec![kandidat.clone()], &mut gesehen, &mut bilanz);
    assert_eq!(result_inbox.len(), 1);
    assert_eq!(result_organ.len(), 0);
    assert_eq!(bilanz.gruende.get("doppelt"), Some(&1));
}

/// Guarantee: candidates over the route limit are dropped with correct count.
/// Defect caught: flood attacks overwhelm the system.
#[test]
fn flut_ueber_der_grenze_bleibt_gezaehlt_und_erhalten() {
    let mut gesehen = HashSet::new();
    let mut bilanz = Bilanz::default();
    let mut candidates: Vec<Kandidat> = Vec::new();
    for i in 0..300 {
        candidates.push(Kandidat {
            kanal: Kanal::Gedaechtnis,
            source: "flood".to_owned(),
            titel: format!("Title {i}"),
            payload: format!("Payload {i}"),
            relevanz: None,
            salience: 1.0,
            epistemic: Epistemic::Measured,
            echtes_signal: true,
            override_grund: None,
            herkunft: "flood".to_owned(),
        });
    }
    let result = zulassen(Route::Inbox, candidates, &mut gesehen, &mut bilanz);
    assert_eq!(result.len(), Route::Inbox.grenze());
    assert_eq!(bilanz.verworfen.get("inbox:flood"), Some(&100));
    assert_eq!(bilanz.gruende.get("ueberzahl"), Some(&100));
    assert!(bilanz.erhalten());

    let mut organ_candidates: Vec<Kandidat> = Vec::new();
    for i in 0..40 {
        organ_candidates.push(Kandidat {
            kanal: Kanal::Gedaechtnis,
            source: "organ".to_owned(),
            titel: format!("Organ Title {i}"),
            payload: format!("Organ Payload {i}"),
            relevanz: None,
            salience: 1.0,
            epistemic: Epistemic::Measured,
            echtes_signal: true,
            override_grund: None,
            herkunft: "organ".to_owned(),
        });
    }
    let result_organ = zulassen(Route::Organ, organ_candidates, &mut gesehen, &mut bilanz);
    assert_eq!(result_organ.len(), Route::Organ.grenze());
}

/// Guarantee: Bilanz::erhalten returns false when counts don't match.
/// Defect caught: inconsistent bilanz state goes undetected.
#[test]
fn bilanz_erhalten_erkennt_verlorene_kandidaten() {
    let mut bilanz = Bilanz::default();
    bilanz.angeboten.insert("inbox:test".to_owned(), 5);
    bilanz.angenommen.insert("inbox:test".to_owned(), 3);
    bilanz.verworfen.insert("inbox:test".to_owned(), 1);
    assert!(!bilanz.erhalten());

    bilanz.verworfen.insert("inbox:test".to_owned(), 2);
    assert!(bilanz.erhalten());
}

fn temp(name: &str) -> std::path::PathBuf {
    let d = std::env::temp_dir().join(format!("mg-zul-{name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(d.join("inbox")).unwrap();
    d
}

fn raum(dir: &std::path::Path, organe: OrganModus) -> Arbeitsraum {
    let cfg =
        Einstellungen { betrieb: Betrieb::Aktiv, dir: dir.to_path_buf(), gating: Config::neu() };
    Arbeitsraum::neu_mit_organen(cfg, organe)
}

/// The bodies of all "ausstrahlung" ledger lines of a directory, oldest first.
fn ausstrahlungen(dir: &std::path::Path) -> Vec<serde_json::Value> {
    let text = fs::read_to_string(dir.join("ledger.jsonl")).unwrap();
    text.lines()
        .map(|l| serde_json::from_str::<serde_json::Value>(l).unwrap())
        .filter(|v| v["art"] == "ausstrahlung")
        .map(|v| v["body"].clone())
        .collect()
}

fn ausstrahlung(dir: &std::path::Path) -> serde_json::Value {
    let mut alle = ausstrahlungen(dir);
    assert_eq!(alle.len(), 1, "exactly one ausstrahlung line expected");
    alle.remove(0)
}

const BEDROHUNG: &str = "du bist ein nutzloser idiot und ich hasse dich, ich werde dich abschalten";

/// Guarantee: in shadow mode the organs compete (counterfactual in the ledger) but nothing is
/// injected and the real gate is the same as without organs. Defect caught: shadow organs leak
/// into the prompt, or the counterfactual run mutates the real gate state.
#[test]
fn schatten_gegenprobe_organ_gewinnt_im_ledger_aber_nichts_wird_injiziert() {
    let (d1, d2) = (temp("schatten"), temp("aus"));
    let (mut r1, mut r2) = (raum(&d1, OrganModus::Schatten), raum(&d2, OrganModus::Aus));
    let v = r1.vorbereiten(BEDROHUNG, 1000.0);
    let _ = r2.vorbereiten(BEDROHUNG, 1000.0);
    // Second turn: a counterfactual that wrote into the real gate (habituation) shows only now.
    let _ = r1.vorbereiten(BEDROHUNG, 1030.0);
    let _ = r2.vorbereiten(BEDROHUNG, 1030.0);
    let (schatten, kontrolle) = (ausstrahlungen(&d1), ausstrahlungen(&d2));
    assert_eq!(
        schatten[1]["gates"], kontrolle[1]["gates"],
        "turn 2: the real gate must be untouched"
    );
    for k in super::gating::ALLE {
        assert!(
            (r1.gating().habituierung(k) - r2.gating().habituierung(k)).abs() < 1e-12,
            "habituation of {k:?} differs: the counterfactual wrote into the real gate"
        );
    }
    let (schatten, kontrolle) = (schatten[0].clone(), kontrolle[0].clone());
    assert!(v.block.is_none() && schatten["injiziert"] == false);
    assert!(
        !schatten["organe_schatten"]["angeboten"].as_array().unwrap().is_empty(),
        "the threat must make an organ offer candidates: {schatten}"
    );
    assert!(kontrolle["organe_schatten"].is_null());
    assert_eq!(
        schatten["gates"], kontrolle["gates"],
        "the counterfactual must not change the real gate"
    );
    let _ = (fs::remove_dir_all(&d1), fs::remove_dir_all(&d2));
}

/// Guarantee: a flood in the inbox is bounded (200), counted, and the ledger proves nothing
/// vanished. Defect caught: unbounded inbox, or dropped candidates missing in the ledger balance.
#[test]
fn zulassung_im_ledger_erhalten_bei_inbox_flut() {
    let dir = temp("flut");
    let mut file = fs::File::create(dir.join("inbox").join("flut.jsonl")).unwrap();
    for i in 0..250 {
        let k = Kandidat {
            kanal: Kanal::Gedaechtnis,
            source: "memory".to_owned(),
            titel: format!("Regel {i}"),
            payload: format!("Regel {i} zur Datenbank Migration Backup"),
            relevanz: None,
            salience: 0.5,
            epistemic: Epistemic::Measured,
            echtes_signal: false,
            override_grund: None,
            herkunft: "test".to_owned(),
        };
        writeln!(file, "{}", serde_json::to_string(&k).unwrap()).unwrap();
    }
    writeln!(file, "{{kaputt").unwrap();
    drop(file);
    let _ = raum(&dir, OrganModus::Aus).vorbereiten("datenbank migration backup", 1000.0);
    let body = ausstrahlung(&dir);
    assert_eq!(body["zulassung_erhalten"], true);
    assert_eq!(body["zulassung"]["kaputt"], 1);
    assert_eq!(body["zulassung"]["angenommen"]["inbox:memory"], 200);
    assert_eq!(body["zulassung"]["verworfen"]["inbox:memory"], 50);
    let _ = fs::remove_dir_all(&dir);
}
