//! Connection logic (port of desk/src/conn.js): human error texts, reconnect back-off, overall state. No DOM, no secrets.

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    Net,
    Timeout,
    Vm,
    Http,
}

/// strip tags and control characters, collapse whitespace, cut to n chars
pub fn clean(s: &str, n: usize) -> String {
    let mut out = String::with_capacity(s.len().min(n + 8));
    let mut in_tag = false;
    for ch in s.chars() {
        match ch {
            '<' => {
                in_tag = true;
                out.push(' ');
            }
            '>' if in_tag => {
                in_tag = false;
            }
            _ if in_tag => {}
            c if c.is_control() => out.push(' '),
            c => out.push(c),
        }
    }
    let joined = out.split_whitespace().collect::<Vec<_>>().join(" ");
    joined.chars().take(n).collect()
}

fn is_init(low: &str) -> bool {
    low.contains("bridge did not complete") || low.contains("initialis") || low.contains("initializ")
}

pub fn human_error(raw: &str, status: u16, kind: Kind) -> String {
    let t = clean(raw, 200);
    let low = t.to_lowercase();
    if kind == Kind::Timeout {
        return "Zeitüberschreitung: Machine God antwortet gerade nicht. Die Seite versucht es weiter.".into();
    }
    if kind == Kind::Net {
        return "Keine Verbindung zum Desk-Server. Er läuft nur, solange Machine God gestartet ist (Terminal: mgd open).".into();
    }
    if is_init(&low) {
        return "Die VM startet noch und ist nicht fertig. Die Seite verbindet sich von selbst.".into();
    }
    if status == 502 || status == 504 || low.contains("not reachable") {
        return "Die VM antwortet nicht (aus oder startet noch). Terminal: mgd up.".into();
    }
    if status == 401 || status == 403 {
        return "Zugriff abgelehnt. Die Sitzung ist abgelaufen oder die Seite kam von einer anderen Adresse: Seite neu laden (Strg+R).".into();
    }
    if status == 404 {
        return "Diese Funktion gibt es in der laufenden VM noch nicht.".into();
    }
    if status == 413 {
        return "Die Nachricht ist zu groß.".into();
    }
    if status == 429 {
        return "Zu viele Anfragen in kurzer Zeit. Kurz warten und nochmal versuchen.".into();
    }
    if status >= 500 {
        let generic = t.to_lowercase().starts_with("http ") && t[5..].chars().all(|c| c.is_ascii_digit());
        return if !t.is_empty() && !generic { format!("Serverfehler (HTTP {status}): {}", t.chars().take(100).collect::<String>()) } else { format!("Serverfehler (HTTP {status}).") };
    }
    if t.is_empty() {
        return if status != 0 { format!("Unbekannter Fehler (HTTP {status}).") } else { "Unbekannter Fehler.".into() };
    }
    t
}

/// wait before the next try: ok = normal beat, then 1.5 s doubled up to 15 s
pub fn next_delay(fails: u32, ok_ms: u32) -> u32 {
    if fails < 1 {
        return if ok_ms == 0 { 5000 } else { ok_ms };
    }
    let e = fails.min(10) - 1;
    (1500u64 * (1u64 << e)).min(15000) as u32
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum GuiState {
    Aus,
    Startet,
    Bereit,
}

/// the desk server reports {gui:{tcp,http}}
pub fn gui_state(tcp: Option<bool>, http: u16) -> GuiState {
    match tcp {
        Some(true) if (200..300).contains(&http) => GuiState::Bereit,
        Some(true) => GuiState::Startet,
        _ => GuiState::Aus,
    }
}

#[derive(Clone, Debug, Default)]
pub struct Auth {
    pub effective: String,
    pub omnibrain_ok: Option<bool>,
    pub error: Option<String>,
}

#[derive(Clone, Debug)]
pub struct Probe {
    pub desk: bool,
    pub gui: Option<GuiState>,
    pub auth: Option<Auth>,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Level {
    Ok,
    Warn,
    Bad,
    Off,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Summary {
    pub key: &'static str,
    pub level: Level,
    pub label: &'static str,
    pub hint: &'static str,
    pub cmd: &'static str,
}

fn text(key: &'static str) -> Summary {
    let (level, label, hint, cmd) = match key {
        "deskaus" => (Level::Bad, "Desk-Server aus", "Der Desk-Server antwortet nicht. Im Terminal \"mgd open\" ausführen. Diese Seite verbindet sich danach selbst.", "mgd open"),
        "vmaus" => (Level::Bad, "VM aus", "Im Terminal \"mgd up\" ausführen (Start dauert bis zu 2 Minuten). Diese Seite verbindet sich danach selbst.", "mgd up"),
        "startet" => (Level::Warn, "VM startet", "Die VM fährt hoch (bis zu 2 Minuten). Nichts zu tun, die Seite verbindet sich selbst.", ""),
        "omnigetrennt" => (Level::Warn, "Omni-Brain getrennt", "Antworten schlagen fehl, bis das Omni-Brain wieder erreichbar ist. Die VM selbst läuft.", ""),
        "bereit" => (Level::Ok, "bereit", "", ""),
        _ => (Level::Off, "prüfe…", "", ""),
    };
    Summary { key, level, label, hint, cmd }
}

pub fn summarize(p: Option<&Probe>) -> Summary {
    let key = match p {
        None => "pruefe",
        Some(p) if !p.desk => "deskaus",
        Some(p) => match p.gui {
            Some(GuiState::Aus) => "vmaus",
            Some(GuiState::Startet) => "startet",
            Some(GuiState::Bereit) => match &p.auth {
                Some(a) if a.error.is_none() && a.effective == "omni" && a.omnibrain_ok == Some(false) => "omnigetrennt",
                Some(a) if a.error.as_deref().map_or(false, |e| is_init(&e.to_lowercase())) => "startet",
                _ => "bereit",
            },
            None => "pruefe",
        },
    };
    text(key)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn backoff_sequence() {
        assert_eq!(next_delay(0, 5000), 5000);
        assert_eq!(next_delay(0, 0), 5000);
        let seq: Vec<u32> = (1..=6).map(|f| next_delay(f, 5000)).collect();
        assert_eq!(seq, vec![1500, 3000, 6000, 12000, 15000, 15000]);
        assert_eq!(next_delay(99, 5000), 15000, "no overflow for huge fail counts");
    }

    #[test]
    fn human_errors() {
        assert!(human_error("", 0, Kind::Timeout).starts_with("Zeitüberschreitung"));
        assert!(human_error("", 0, Kind::Net).contains("mgd open"));
        assert!(human_error("Bridge did not complete initialization", 503, Kind::Http).contains("VM startet"));
        assert!(human_error("Machine God GUI not reachable on port 8861", 502, Kind::Http).contains("mgd up"));
        assert!(human_error("", 404, Kind::Http).contains("noch nicht"));
        assert!(human_error("<b>boom</b>\u{7}x", 500, Kind::Http).contains("boom x"));
        assert_eq!(human_error("HTTP 500", 500, Kind::Http), "Serverfehler (HTTP 500).");
        assert_eq!(human_error("", 0, Kind::Http), "Unbekannter Fehler.");
        assert_eq!(human_error("", 418, Kind::Http), "Unbekannter Fehler (HTTP 418).");
        let t = human_error(&"x".repeat(5000), 400, Kind::Http);
        assert!(t.chars().count() <= 200, "never echoes unbounded server text");
    }

    #[test]
    fn states() {
        assert_eq!(gui_state(None, 0), GuiState::Aus);
        assert_eq!(gui_state(Some(false), 200), GuiState::Aus);
        assert_eq!(gui_state(Some(true), 503), GuiState::Startet);
        assert_eq!(gui_state(Some(true), 200), GuiState::Bereit);
        assert_eq!(summarize(None).key, "pruefe");
        let mut p = Probe { desk: false, gui: None, auth: None };
        assert_eq!(summarize(Some(&p)).key, "deskaus");
        p.desk = true;
        p.gui = Some(GuiState::Aus);
        assert_eq!(summarize(Some(&p)).key, "vmaus");
        p.gui = Some(GuiState::Startet);
        assert_eq!(summarize(Some(&p)).key, "startet");
        p.gui = Some(GuiState::Bereit);
        p.auth = Some(Auth { effective: "omni".into(), omnibrain_ok: Some(false), error: None });
        assert_eq!(summarize(Some(&p)).key, "omnigetrennt");
        p.auth = Some(Auth { effective: "omni".into(), omnibrain_ok: Some(true), error: None });
        assert_eq!(summarize(Some(&p)).key, "bereit");
        p.auth = Some(Auth { effective: String::new(), omnibrain_ok: None, error: Some("Bridge did not complete initialization".into()) });
        assert_eq!(summarize(Some(&p)).key, "startet");
        assert_eq!(summarize(Some(&p)).level, Level::Warn);
    }
}
