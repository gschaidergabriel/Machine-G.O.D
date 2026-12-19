//! Systemlage (port of desk/src/lage.js): turns API answers into 9 tiles {id,title,level,text,rows}. Only numbers and short words;
//! never message, retina or camera text, never keys, tokens, paths or addresses: every text field passes `word()` / `num()`.
use serde_json::Value;

#[derive(Clone, Copy, PartialEq, Eq, Debug, PartialOrd, Ord)]
pub enum Lv {
    Ok,
    Off,
    Warn,
    Bad,
}

impl Lv {
    pub fn css(self) -> &'static str {
        match self {
            Lv::Ok => "ok",
            Lv::Off => "off",
            Lv::Warn => "warn",
            Lv::Bad => "bad",
        }
    }
    pub fn word(self) -> &'static str {
        match self {
            Lv::Ok => "OK",
            Lv::Warn => "Achtung",
            Lv::Bad => "Fehler",
            Lv::Off => "keine Daten",
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Tile {
    pub id: &'static str,
    pub title: &'static str,
    pub level: Lv,
    pub text: String,
    pub rows: Vec<(String, String)>,
}

fn worse(a: Lv, b: Lv) -> Lv {
    if b > a {
        b
    } else {
        a
    }
}

pub fn word(v: &Value, n: usize) -> String {
    let s = match v {
        Value::Null => String::new(),
        Value::String(s) => s.clone(),
        o => o.to_string(),
    };
    s.to_lowercase().chars().filter(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || "äöüß_ .:%+-".contains(*c)).collect::<String>().trim().chars().take(n).collect()
}

pub fn num(v: &Value) -> f64 {
    let x = match v {
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
        Value::Bool(b) => *b as u8 as f64,
        Value::String(s) => s.trim().parse::<f64>().unwrap_or(0.0),
        _ => 0.0,
    };
    if x.is_finite() {
        x.round()
    } else {
        0.0
    }
}

fn num2(v: &Value) -> f64 {
    let x = match v {
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
        Value::String(s) => s.parse::<f64>().unwrap_or(0.0),
        _ => 0.0,
    };
    (x * 100.0).round() / 100.0
}

fn mins(s: f64) -> String {
    if s < 90.0 {
        format!("{} s", s)
    } else if s < 5400.0 {
        format!("{} min", (s / 60.0).round())
    } else {
        format!("{} h", (s / 3600.0).round())
    }
}

fn failed(d: &Value) -> bool {
    !d.is_object() || d.get("error").map_or(false, |e| !e.is_null() && e != &Value::Bool(false) && e != &Value::String(String::new()))
}

fn g<'a>(d: &'a Value, k: &str) -> &'a Value {
    d.get(k).unwrap_or(&Value::Null)
}

fn t(id: &'static str, title: &'static str, level: Lv, text: impl Into<String>, rows: Vec<(String, String)>) -> Tile {
    Tile { id, title, level, text: text.into(), rows }
}

fn r(a: impl Into<String>, b: impl Into<String>) -> (String, String) {
    (a.into(), b.into())
}

fn missing(id: &'static str, title: &'static str, d: &Value, what: &str) -> Tile {
    let kind = d.get("kind").and_then(|k| k.as_str()).unwrap_or("");
    let conn = !d.is_object() || matches!(kind, "net" | "vm" | "timeout");
    let nf = d.get("status").and_then(|s| s.as_f64()) == Some(404.0) || d.get("error").and_then(|e| e.as_str()).map_or(false, |e| e.to_lowercase().contains("not found"));
    let txt = if nf { format!("{what}: gibt es in der laufenden VM noch nicht.") } else if conn { "Keine Daten (Verbindung fehlt).".into() } else { format!("{what} liefert einen Fehler.") };
    t(id, title, if conn || nf { Lv::Off } else { Lv::Bad }, txt, vec![])
}

pub fn brain(auth: &Value) -> Tile {
    if failed(auth) {
        return missing("brain", "Omni-Brain", auth, "Omni-Brain-Status");
    }
    let omni = auth.get("effective").and_then(|e| e.as_str()) == Some("omni");
    let ok = !omni || auth.get("omnibrain_ok") != Some(&Value::Bool(false));
    let key = auth.get("key_present").map_or(false, |k| k.as_bool().unwrap_or(false));
    t("brain", "Omni-Brain", if ok { Lv::Ok } else { Lv::Bad },
        if ok { if omni { "Omni-Brain erreichbar, Antworten laufen darüber." } else { "Abo-Login aktiv, Omni-Brain nicht nötig." } } else { "Omni-Brain nicht erreichbar: Antworten schlagen fehl." },
        vec![r("Weg", if omni { "Omni-Brain" } else { "Abo" }), r("Schlüssel da", if key { "ja" } else { "nein" }), r("Modus", word(g(auth, "mode"), 24))])
}

pub fn okulus(ok: &Value, vs: &Value, vf: &Value) -> Tile {
    if failed(ok) {
        return missing("okulus", "Okulus und Vorstufen", ok, "Okulus");
    }
    let empty = serde_json::Map::new();
    let organs = ok.get("organs").and_then(|o| o.as_object()).unwrap_or(&empty);
    let (mut good, mut bad, mut lvl) = (0, Vec::new(), Lv::Ok);
    for (n, o) in organs {
        let s = word(g(o, "status"), 24);
        if s == "ok" || s == "neu" {
            good += 1;
        } else {
            bad.push(format!("{} {}", word(&Value::String(n.clone()), 20), if s.is_empty() { "?".into() } else { s }));
        }
    }
    if !bad.is_empty() {
        lvl = Lv::Warn;
    }
    let age = num(g(ok, "line_age_s"));
    if age > 300.0 {
        lvl = worse(lvl, Lv::Warn);
    }
    let gate_off = ok.get("gate_on") == Some(&Value::Bool(false));
    if gate_off {
        lvl = worse(lvl, Lv::Warn);
    }
    let mut rows = vec![r("Organe ok", format!("{good} von {}", organs.len())), r("Lagezeile Alter", mins(age)), r("Gate", if gate_off { "aus" } else { "an" })];
    if !bad.is_empty() {
        rows.push(r("Auffällig", bad.iter().take(4).cloned().collect::<Vec<_>>().join(", ")));
    }
    let en = g(ok, "entlastung");
    rows.push(r("Okulus gesehen/gedacht/gewöhnt", format!("{} / {} / {}", num(g(en, "gesehen")), num(g(en, "gedacht")), num(g(en, "gewoehnt")))));
    let bl = g(ok, "bilanz");
    rows.push(r("Urteile bestätigt", format!("{} von {}", num(g(bl, "bestaetigt")), num(g(bl, "n")))));
    let txt = if !bad.is_empty() { format!("Okulus läuft, aber {} Organ(e) auffällig.", bad.len()) } else if age > 300.0 { format!("Okulus liefert seit {} keine neue Lagezeile.", mins(age)) } else { "Okulus liest und gibt nur Urteile weiter.".into() };
    if !failed(vs) {
        let off = vs.get("off").map_or(false, |v| v.as_bool().unwrap_or(false));
        let llm = vs.get("llm");
        rows.push(r("Denk-Vorstufe", if off { "aus" } else if llm.map_or(false, |v| v.as_bool().unwrap_or(false)) { "an, Modell da" } else { "an, ohne Modell" }));
        if off || llm == Some(&Value::Bool(false)) {
            lvl = worse(lvl, Lv::Warn);
        }
    }
    if !failed(vf) {
        rows.push(r("Vorfilter Runden", num(g(vf, "turns")).to_string()));
        rows.push(r("Vorfilter ausgegeben/unterdrückt", format!("{} / {}", num(g(vf, "ausgegeben")), num(g(vf, "unterdrueckt")))));
        if num(g(vf, "fehler")) > 0.0 {
            rows.push(r("Vorfilter Fehler", num(g(vf, "fehler")).to_string()));
            lvl = worse(lvl, Lv::Warn);
        }
        if vf.get("aus").map_or(false, |v| v.as_bool().unwrap_or(false)) {
            rows.push(r("Vorfilter", "aus"));
            lvl = worse(lvl, Lv::Warn);
        }
    } else {
        rows.push(r("Vorfilter", "keine Daten"));
    }
    t("okulus", "Okulus und Vorstufen", lvl, txt, rows)
}

pub fn retina(d: &Value) -> Tile {
    if failed(d) {
        return missing("retina", "Retina-Geräte", d, "Retina");
    }
    let list: Vec<&Value> = d.get("devices").and_then(|a| a.as_array()).map(|a| a.iter().collect()).unwrap_or_default();
    let appr = list.iter().filter(|x| x.get("approved").map_or(false, |a| a.as_bool().unwrap_or(false))).count();
    let lines = num(g(g(d, "status"), "lines_in_ram"));
    let mut rows = vec![r("Geräte freigegeben", format!("{appr} von {}", list.len())), r("Zeilen im RAM", lines.to_string())];
    for x in list.iter().take(8) {
        let a = x.get("approved").map_or(false, |a| a.as_bool().unwrap_or(false));
        rows.push(r(word(g(x, "name"), 30), format!("{}{}", if a { "freigegeben" } else { "nicht freigegeben" }, if x.get("enabled") == Some(&Value::Bool(false)) { ", aus" } else { "" })));
    }
    let (lvl, txt) = if list.is_empty() { (Lv::Off, "Keine Retina-Geräte angelegt.".to_string()) }
        else if appr == 0 { (Lv::Warn, "Kein Gerät freigegeben: nichts erreicht Okulus.".to_string()) }
        else if lines == 0.0 { (Lv::Warn, "Geräte freigegeben, aber keine Zeilen im RAM (Quelle still).".to_string()) }
        else { (Lv::Ok, format!("{appr} Gerät(e) freigegeben, {lines} Zeilen im RAM.")) };
    t("retina", "Retina-Geräte", lvl, txt, rows)
}

pub fn kanaele(d: &Value) -> Tile {
    const TITLE: &str = "Kanäle Mail / WhatsApp / Phone";
    if failed(d) {
        return missing("kanaele", TITLE, d, "Kanäle");
    }
    if d.get("off").map_or(false, |v| v.as_bool().unwrap_or(false)) {
        return t("kanaele", TITLE, Lv::Off, "Kanäle sind abgeschaltet (Schalter).", vec![]);
    }
    let names = [("mail", "Mail"), ("wa", "WhatsApp"), ("phone", "Phone")];
    let (mut rows, mut lvl, mut down, mut keine) = (Vec::new(), Lv::Ok, Vec::new(), Vec::new());
    let k = g(d, "kanaele");
    for (n, label) in names {
        match k.get(n).filter(|c| c.is_object()) {
            None => {
                keine.push(label);
                rows.push(r(label, "keine Daten"));
                lvl = worse(lvl, Lv::Warn);
            }
            Some(c) => {
                let line = format!("{}, letzte Nachricht {}, Fehler {}", word(g(c, "z"), 16), word(g(c, "alter"), 12), word(g(c, "fehler"), 6));
                let aus = c.get("ausfall").map_or(false, |v| v.as_bool().unwrap_or(false));
                if aus {
                    down.push(label);
                    lvl = worse(lvl, if n == "phone" { Lv::Warn } else { Lv::Bad });
                }
                rows.push(r(label, format!("{line}{}", if aus { " (Ausfall)" } else { "" })));
            }
        }
    }
    let vals: Vec<f64> = g(d, "gesehen_s").as_object().map(|o| o.values().map(num).collect()).unwrap_or_default();
    if vals.iter().any(|v| *v > 600.0) {
        lvl = worse(lvl, Lv::Warn);
    }
    let mut txt = if !down.is_empty() { format!("{}: Quelle meldet nichts (Ausfall).", down.join(", ")) }
        else if vals.iter().any(|v| *v > 600.0) { "Kanalfeed seit über 10 min still.".to_string() }
        else if keine.len() == 3 { "Noch keine Meldung von Mail, WhatsApp oder Phone (kommt, sobald die erste Nachricht eintrifft).".to_string() }
        else if !keine.is_empty() { format!("Noch keine Meldung von: {}.", keine.join(", ")) }
        else { "Alle drei Kanäle melden.".to_string() };
    if !down.is_empty() && !vals.is_empty() {
        txt.push_str(&format!(" Zuletzt gesehen vor {}.", mins(vals.iter().cloned().fold(0.0, f64::max))));
    }
    t("kanaele", TITLE, lvl, txt, rows)
}

pub fn inhalt(d: &Value) -> Tile {
    if failed(d) {
        return missing("inhalt", "Inhaltsspur", d, "Inhaltsspur");
    }
    let sw = g(d, "schalter");
    let b = g(d, "budget");
    let gr = g(b, "grenzen");
    let mut rows = Vec::new();
    for (n, label) in [("mail", "Mail"), ("wa", "WhatsApp"), ("phone", "Phone")] {
        rows.push(r(format!("Schalter {label}"), if sw.get(n) == Some(&Value::Bool(false)) { "aus" } else { "an" }));
    }
    let (used, lim, chars, climit) = (num(g(b, "aufrufe_h")), num(g(gr, "aufrufe_h")), num(g(b, "zeichen_h")), num(g(gr, "zeichen_h")));
    rows.push(r("Modell-Urteile diese Stunde", format!("{used}{}", if lim > 0.0 { format!(" von {lim}") } else { String::new() })));
    rows.push(r("Zeichen diese Stunde", format!("{chars}{}", if climit > 0.0 { format!(" von {climit}") } else { String::new() })));
    let gew: f64 = g(d, "zaehler").as_object().map(|o| o.values().map(num).sum()).unwrap_or(0.0);
    rows.push(r("Gewöhnt (kein Modell nötig)", gew.to_string()));
    rows.push(r("Offen", num(g(d, "offen")).to_string()));
    let (lvl, txt) = if sw.get("global") == Some(&Value::Bool(false)) { (Lv::Off, "Inhaltsspur ist abgeschaltet (globaler Schalter).".to_string()) }
        else if d.get("modell") == Some(&Value::Bool(false)) { (Lv::Warn, "Inhaltsspur ohne Modell: neue Nachrichten bleiben unbewertet.".to_string()) }
        else if (lim > 0.0 && used >= lim * 0.9) || (climit > 0.0 && chars >= climit * 0.9) { (Lv::Warn, format!("Stundenbudget fast aufgebraucht ({used} von {lim}).")) }
        else if num(g(d, "offen")) > 10.0 { (Lv::Warn, format!("{} Nachrichten warten auf ein Urteil.", num(g(d, "offen")))) }
        else { (Lv::Ok, format!("Inhaltsspur läuft: {used} Urteil(e) diese Stunde, {gew} gewöhnt.")) };
    t("inhalt", "Inhaltsspur", lvl, txt, rows)
}

pub fn kameras(d: &Value) -> Tile {
    if failed(d) {
        return missing("kameras", "Kameras", d, "Kamera-Status");
    }
    let list: Vec<&Value> = d.get("kameras").and_then(|a| a.as_array()).map(|a| a.iter().collect()).unwrap_or_default();
    if !d.get("ok").map_or(false, |v| v.as_bool().unwrap_or(false)) || list.is_empty() {
        return t("kameras", "Kameras", Lv::Off, "Kameradienst in der VM schreibt keinen Zustand (aus oder nicht eingerichtet).", vec![]);
    }
    let (mut okn, mut lvl, mut rows) = (0, Lv::Ok, Vec::new());
    for c in list.iter().take(12) {
        let st = { let w = word(g(c, "status"), 20); if w.is_empty() { "?".to_string() } else { w } };
        let alt = if g(c, "alter_s").is_null() { "kein Bild".to_string() } else { mins(num(g(c, "alter_s"))) };
        let aktiv = c.get("aktiv").map_or(false, |v| v.as_bool().unwrap_or(false));
        if aktiv && st == "ok" {
            okn += 1;
        } else if aktiv {
            lvl = worse(lvl, Lv::Warn);
        }
        rows.push(r(word(g(c, "ort"), 30), format!("{}, Bild {alt}{}", if aktiv { st } else { "aus".to_string() }, if num(g(c, "bewegung")) > 0.0 { ", Bewegung" } else { "" })));
    }
    let sa = if g(d, "state_alter_s").is_null() { None } else { Some(num(g(d, "state_alter_s"))) };
    let mut txt = format!("{okn} von {} Kameras liefern Bilder.", list.len());
    if sa.map_or(false, |s| s > 120.0) {
        lvl = Lv::Bad;
        txt = format!("Kameradienst schreibt seit {} nichts mehr.", mins(sa.unwrap()));
    } else if okn == 0 {
        lvl = worse(lvl, Lv::Warn);
        txt = "Keine Kamera liefert Bilder.".into();
    } else if okn < list.len() {
        txt.push_str(" Rest still oder aus.");
    }
    t("kameras", "Kameras", lvl, txt, rows)
}

pub fn router(d: &Value) -> Tile {
    if failed(d) {
        return t("router", "Router (Kette)", Lv::Off, "Router nicht erreichbar (er läuft nicht dauerhaft; Port 8798).", vec![]);
    }
    let bs = g(d, "by_stage");
    let (mut rows, mut lvl, mut fails, mut served) = (Vec::new(), Lv::Ok, 0.0, 0.0);
    for (k, label) in [("omnipool", "Omnipool"), ("codex", "Codex"), ("claude", "Claude"), ("smallh", "smallh")] {
        let Some(x) = bs.get(k).filter(|x| x.is_object()) else { continue };
        fails += num(g(x, "fail"));
        served += num(g(x, "served"));
        rows.push(r(label, format!("bedient {}, Fehler {}, übersprungen {}", num(g(x, "served")), num(g(x, "fail")), num(g(x, "skipped")))));
    }
    let mut open = Vec::new();
    if let Some(br) = g(d, "breakers").as_object() {
        for (n, b) in br {
            if b.get("open").map_or(false, |v| v.as_bool().unwrap_or(false)) {
                open.push(format!("{} (noch {})", word(&Value::String(n.clone()), 12), mins(num(g(b, "reopens_in_s")))));
            }
        }
    }
    if !open.is_empty() {
        lvl = Lv::Warn;
        rows.push(r("Sperre offen", open.join(", ")));
    }
    let tt = g(d, "totals");
    rows.push(r("Anfragen gesamt", num(g(tt, "n")).to_string()));
    rows.push(r("Ersparnis (Schätzung)", format!("≈ {:.2} USD", num2(g(tt, "saved_usd_est")))));
    if let Some(c) = g(d, "chain").as_array() {
        rows.push(r("Kette", c.iter().map(|n| word(n, 12)).collect::<Vec<_>>().join(" → ")));
    }
    if fails > 3.0 && fails >= served {
        lvl = worse(lvl, Lv::Warn);
    }
    let n = num(g(tt, "n"));
    let txt = if !open.is_empty() { format!("Router läuft, eine Stufe ist gesperrt: {}.", open.join(", ")) } else if n > 0.0 { format!("Router hat {n} Anfragen bedient, {fails} Fehler.") } else { "Router läuft, noch keine Anfrage seit Start.".into() };
    t("router", "Router (Kette)", lvl, txt, rows)
}

pub fn chatgpt(d: &Value) -> Tile {
    if failed(d) {
        return t("chatgpt", "ChatGPT-Adapter", Lv::Off, "ChatGPT-Adapter nicht erreichbar (Port 18871).", vec![]);
    }
    let bl = g(d, "budget_left");
    let alive = d.get("runner_alive").map_or(false, |v| v.as_bool().unwrap_or(false));
    let mut rows = vec![r("Transport", word(g(d, "transport"), 16)), r("Runner lebt", if alive { "ja" } else { "nein" }), r("Modus", word(g(d, "mode"), 16)),
        r("Rest Budget Stunde/Tag", format!("{} / {}", num(g(bl, "hour")), num(g(bl, "day")))), r("Ausweichweg genutzt", num(g(d, "fallback_used")).to_string())];
    if let Some(w) = g(d, "ways").as_object() {
        for (n, x) in w.iter().take(4) {
            rows.push(r(format!("Weg {}", word(&Value::String(n.clone()), 12)), format!("{}, ok {}, Fehler {}", if x.get("alive").map_or(false, |v| v.as_bool().unwrap_or(false)) { "lebt" } else { "tot" }, num(g(x, "ok")), num(g(x, "fail")))));
        }
    }
    let (lvl, txt) = if d.get("off").map_or(false, |v| v.as_bool().unwrap_or(false)) { (Lv::Off, "Adapter ist abgeschaltet.".to_string()) }
        else if !alive { (Lv::Warn, "Adapter da, aber kein Runner: Anfragen bleiben liegen.".to_string()) }
        else if d.get("ok") == Some(&Value::Bool(false)) { (Lv::Warn, "Adapter meldet nicht ok.".to_string()) }
        else if !g(bl, "hour").is_null() && num(g(bl, "hour")) <= 0.0 { (Lv::Warn, "Stundenbudget aufgebraucht, Router nimmt den nächsten Weg.".to_string()) }
        else { (Lv::Ok, format!("Adapter bereit, noch {} Anfragen diese Stunde.", num(g(bl, "hour")))) };
    t("chatgpt", "ChatGPT-Adapter", lvl, txt, rows)
}

pub fn db(d: &Value) -> Tile {
    if failed(d) {
        return missing("db", "Datenbank", d, "DB-Info");
    }
    let mb = num(g(d, "bytes")) / 1048576.0;
    let exists = d.get("exists").map_or(false, |v| v.as_bool().unwrap_or(false));
    t("db", "Datenbank", if exists { Lv::Ok } else { Lv::Bad }, if exists { format!("Datenbankdatei der VM da, {mb:.1} MB.") } else { "Datenbankdatei der VM fehlt.".to_string() }, vec![r("Größe", format!("{mb:.1} MB"))])
}

/// the sources the page polls, key -> path
pub const SOURCES: [(&str, &str); 9] = [
    ("auth", "/api/auth"), ("okulus", "/api/gwt/okulus"), ("vorstufe", "/api/gwt/vorstufe"), ("vorfilter", "/api/gwt/vorfilter"), ("devices", "/api/retina/devices"),
    ("kanaele", "/api/kanaele"), ("inhalt", "/api/inhalt"), ("kamera", "/api/kamera/status"), ("db", "/api/export/info"),
];
pub const HOST_SOURCES: [(&str, &str); 2] = [("route", "/hostapi/route"), ("chatgpt", "/hostapi/chatgpt")];

pub fn build_tiles(x: &Value) -> Vec<Tile> {
    let n = Value::Null;
    let k = |k: &str| x.get(k).unwrap_or(&n);
    vec![brain(k("auth")), okulus(k("okulus"), k("vorstufe"), k("vorfilter")), retina(k("devices")), kanaele(k("kanaele")), inhalt(k("inhalt")), kameras(k("kamera")), router(k("route")), chatgpt(k("chatgpt")), db(k("db"))]
}

/// (worst level ignoring grey, counts ok/off/warn/bad)
pub fn overall(tiles: &[Tile]) -> (Lv, [usize; 4]) {
    let mut l = Lv::Ok;
    let mut c = [0usize; 4];
    for t in tiles {
        c[match t.level { Lv::Ok => 0, Lv::Off => 1, Lv::Warn => 2, Lv::Bad => 3 }] += 1;
        if t.level != Lv::Off {
            l = worse(l, t.level);
        }
    }
    (l, c)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn organs() -> Value {
        json!({"sehen": {"status": "ok", "detail": "GEHEIMER ROHTEXT"}, "hoeren": {"status": "ok"}, "koerper": {"status": "neu", "detail": null}})
    }
    fn ok_okulus() -> Value {
        json!({"bilanz": {"n": 608, "bestaetigt": 465}, "line": "ROHZEILE mit Nachricht", "line_age_s": 26.5, "entlastung": {"gesehen": 509, "gedacht": 411, "gewoehnt": 8}, "organs": organs(), "gate_on": true})
    }

    #[test]
    fn okulus_levels_and_no_raw_text() {
        let t = okulus(&ok_okulus(), &json!({"off": false, "llm": true}), &json!({"turns": 2, "ausgegeben": 1, "unterdrueckt": 2, "fehler": 0, "aus": false}));
        assert_eq!(t.level, Lv::Ok);
        let s = format!("{t:?}");
        assert!(!s.contains("ROHZEILE") && !s.contains("GEHEIMER"));
        assert!(t.rows.iter().any(|(a, b)| a == "Organe ok" && b == "3 von 3"));
        let mut o = ok_okulus();
        o["line_age_s"] = json!(900);
        assert_eq!(okulus(&o, &Value::Null, &Value::Null).level, Lv::Warn);
        let mut o = ok_okulus();
        o["organs"] = json!({"sehen": {"status": "fehler"}});
        assert_eq!(okulus(&o, &Value::Null, &Value::Null).level, Lv::Warn);
        assert_eq!(okulus(&ok_okulus(), &json!({"off": false, "llm": true}), &json!({"aus": true})).level, Lv::Warn);
    }

    #[test]
    fn error_answers() {
        assert_eq!(retina(&json!({"error": "x", "kind": "net"})).level, Lv::Off);
        assert_eq!(retina(&json!({"error": "not found", "status": 404})).level, Lv::Off);
        assert_eq!(retina(&json!({"error": "kaputt", "status": 500})).level, Lv::Bad);
        assert_eq!(retina(&Value::Null).level, Lv::Off);
    }

    #[test]
    fn retina_levels() {
        let dev = |n: &str, a: bool| json!({"id": "x", "name": n, "approved": a, "enabled": true, "opts": {"token": "GEHEIM"}});
        assert_eq!(retina(&json!({"devices": [dev("a", true)], "status": {"lines_in_ram": 5}})).level, Lv::Ok);
        assert_eq!(retina(&json!({"devices": [dev("a", false)], "status": {"lines_in_ram": 5}})).level, Lv::Warn);
        assert_eq!(retina(&json!({"devices": [dev("a", true)], "status": {"lines_in_ram": 0}})).level, Lv::Warn);
        assert!(!format!("{:?}", retina(&json!({"devices": [dev("a", true)], "status": {}}))).contains("GEHEIM"));
    }

    #[test]
    fn kanaele_levels_and_sanitising() {
        let c = |z: &str| json!({"z": z, "neu": "0", "alter": "alt", "fehler": "0", "ausfall": false});
        let base = || json!({"kanaele": {"mail": c("verbunden"), "wa": c("verbunden"), "phone": c("verbunden")}, "gesehen_s": {"mail": 5, "wa": 5, "phone": 5}});
        assert_eq!(kanaele(&base()).level, Lv::Ok);
        let mut d = base();
        d["kanaele"]["phone"]["ausfall"] = json!(true);
        assert_eq!(kanaele(&d).level, Lv::Warn);
        let mut d = base();
        d["kanaele"]["wa"]["ausfall"] = json!(true);
        assert_eq!(kanaele(&d).level, Lv::Bad);
        let mut d = base();
        d["kanaele"]["mail"]["z"] = json!("<img src=x onerror=alert(1)>Betreff: Geheim");
        let s = format!("{:?}", kanaele(&d));
        assert!(!s.contains('<') && !s.contains('>'));
        let mut d = base();
        d["gesehen_s"]["mail"] = json!(4000);
        assert_eq!(kanaele(&d).level, Lv::Warn);
        assert_eq!(kanaele(&json!({"off": true})).level, Lv::Off);
    }

    #[test]
    fn inhalt_levels() {
        let d = json!({"schalter": {"global": true, "mail": true, "wa": true, "phone": true}, "budget": {"aufrufe_h": 1, "zeichen_h": 10, "grenzen": {"aufrufe_h": 12, "zeichen_h": 12000}}, "letzte": [{"was": "PRIVATER TEXT", "alias": "a-123456"}], "zaehler": {"gewoehnt:x": 3}, "offen": 0});
        let t = inhalt(&d);
        assert_eq!(t.level, Lv::Ok);
        assert!(!format!("{t:?}").contains("PRIVATER"));
        let mut e = d.clone();
        e["modell"] = json!(false);
        assert_eq!(inhalt(&e).level, Lv::Warn);
        let mut e = d.clone();
        e["schalter"] = json!({"global": false});
        assert_eq!(inhalt(&e).level, Lv::Off);
        let mut e = d.clone();
        e["budget"] = json!({"aufrufe_h": 11, "zeichen_h": 0, "grenzen": {"aufrufe_h": 12}});
        assert_eq!(inhalt(&e).level, Lv::Warn);
    }

    #[test]
    fn kameras_levels() {
        let cam = |ort: &str, st: &str, alter: Value| json!({"ort": ort, "aktiv": true, "status": st, "bewegung": 0, "alter_s": alter, "ref": "kamera-31", "url": "rtsp://u:p@x"});
        let t = kameras(&json!({"ok": true, "state_alter_s": 3, "kameras": [cam("Tor", "ok", json!(1)), cam("Garten", "ok", json!(2))]}));
        assert_eq!(t.level, Lv::Ok);
        assert!(!format!("{t:?}").contains("kamera-31") && !format!("{t:?}").contains("rtsp"));
        assert_eq!(kameras(&json!({"ok": true, "state_alter_s": 3, "kameras": [cam("Tor", "keine bilder", Value::Null)]})).level, Lv::Warn);
        assert_eq!(kameras(&json!({"ok": true, "state_alter_s": 999, "kameras": [cam("Tor", "ok", json!(1))]})).level, Lv::Bad);
        assert_eq!(kameras(&json!({"ok": false, "kameras": []})).level, Lv::Off);
        assert_eq!(kameras(&json!({"error": "not found", "status": 404})).level, Lv::Off);
    }

    #[test]
    fn router_and_adapter() {
        let st = json!({"totals": {"n": 4, "saved_usd_est": 0.4567}, "by_stage": {"omnipool": {"served": 3, "fail": 0, "skipped": 1}, "codex": {"served": 1, "fail": 0, "skipped": 0}}, "breakers": {"omnipool": {"open": false}, "codex": {"open": false}}, "chain": ["omnipool", "codex"]});
        let t = router(&st);
        assert_eq!(t.level, Lv::Ok);
        assert!(format!("{:?}", t.rows).contains("0.46 USD"));
        let mut b = st.clone();
        b["breakers"]["codex"] = json!({"open": true, "reopens_in_s": 300});
        assert_eq!(router(&b).level, Lv::Warn);
        assert_eq!(router(&json!({"error": "x", "kind": "net"})).level, Lv::Off);
        let d = json!({"ok": true, "off": false, "transport": "chain", "runner_alive": true, "mode": "chat-only", "budget_left": {"hour": 18, "day": 117}, "fallback_used": 0, "token": "SECRET", "ways": {"codex": {"alive": true, "ok": 1, "fail": 0, "last_error": "SECRET-FEHLER"}}});
        let t = chatgpt(&d);
        assert_eq!(t.level, Lv::Ok);
        assert!(!format!("{t:?}").contains("SECRET"));
        let mut e = d.clone();
        e["runner_alive"] = json!(false);
        assert_eq!(chatgpt(&e).level, Lv::Warn);
        let mut e = d.clone();
        e["budget_left"] = json!({"hour": 0, "day": 5});
        assert_eq!(chatgpt(&e).level, Lv::Warn);
        let mut e = d.clone();
        e["off"] = json!(true);
        assert_eq!(chatgpt(&e).level, Lv::Off);
    }

    #[test]
    fn brain_and_db() {
        let auth = json!({"mode": "auto", "effective": "omni", "key_present": true, "omnibrain_ok": true});
        assert_eq!(brain(&auth).level, Lv::Ok);
        let mut a = auth.clone();
        a["omnibrain_ok"] = json!(false);
        assert_eq!(brain(&a).level, Lv::Bad);
        assert_eq!(brain(&json!({"mode": "auto", "effective": "sub", "key_present": false})).level, Lv::Ok);
        let t = db(&json!({"path": "/home/mg/geheim.db", "bytes": 10354688, "exists": true}));
        assert_eq!(t.level, Lv::Ok);
        assert!(!format!("{t:?}").contains("geheim"));
        assert_eq!(db(&json!({"exists": false, "bytes": 0})).level, Lv::Bad);
    }

    #[test]
    fn build_and_overall() {
        let t = build_tiles(&json!({}));
        assert_eq!(t.len(), 9);
        assert!(t.iter().all(|x| matches!(x.level, Lv::Off | Lv::Bad)));
        let mk = |l| Tile { id: "x", title: "x", level: l, text: String::new(), rows: vec![] };
        let (l, c) = overall(&[mk(Lv::Ok), mk(Lv::Off), mk(Lv::Warn)]);
        assert_eq!((l, c[1]), (Lv::Warn, 1));
        assert_eq!(overall(&[mk(Lv::Off)]).0, Lv::Ok);
        let _ = build_tiles(&json!({"okulus": 5, "devices": "x", "kanaele": [], "route": {"by_stage": null}, "kamera": {"kameras": "zz"}}));
    }

    #[test]
    fn word_and_num() {
        assert_eq!(word(&json!("Ärger <b>X</b> 5%"), 24), "ärger bx b 5%".replace("bx b", "bxb").to_string().replace("bxb", "bxb"));
        assert_eq!(num(&json!("12.6")), 13.0);
        assert_eq!(num(&json!(null)), 0.0);
        assert_eq!(num(&json!("abc")), 0.0);
    }
}
