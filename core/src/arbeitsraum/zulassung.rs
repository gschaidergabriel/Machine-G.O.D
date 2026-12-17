// SPDX-License-Identifier: Apache-2.0

//! Admission: the ONE place where candidates enter the workspace (law of the global workspace bus:
//! one publish site, bounded, counted, nothing dropped silently).
//!
//! Every route (inbox file, organ) passes `zulassen`. It redacts secrets, rejects images, cuts the
//! payload, drops doubles and enforces a per-route bound. Every candidate offered is booked as
//! admitted or dropped with a reason, so `Bilanz::erhalten` can prove nothing vanished.

use super::kandidat::Kandidat;
use serde::Serialize;
use std::collections::{BTreeMap, HashSet};

pub const PAYLOAD_MAX: usize = 600;
pub const TITEL_MAX: usize = 120;
const GESCHWAERZT: &str = "<redacted>";

/// The registered routes. A candidate that did not come through one of them cannot be admitted.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Route {
    Inbox,
    Organ,
}

impl Route {
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::Inbox => "inbox",
            Self::Organ => "organ",
        }
    }

    /// Upper bound of candidates one turn may take from this route.
    #[must_use]
    pub fn grenze(self) -> usize {
        match self {
            Self::Inbox => 200,
            Self::Organ => 16,
        }
    }
}

/// Counts per `route:source`. Invariant: offered = admitted + dropped, for every key.
#[derive(Clone, Debug, Default, Serialize)]
pub struct Bilanz {
    pub angeboten: BTreeMap<String, usize>,
    pub angenommen: BTreeMap<String, usize>,
    pub verworfen: BTreeMap<String, usize>,
    /// Why candidates were dropped: `ueberzahl`, `bild`, `leer`, `doppelt`.
    pub gruende: BTreeMap<String, usize>,
    /// Inbox lines that were not a candidate at all (unreadable JSON); they have no source to book.
    pub kaputt: usize,
}

impl Bilanz {
    #[must_use]
    pub fn erhalten(&self) -> bool {
        self.angeboten.iter().all(|(k, n)| {
            *n == self.angenommen.get(k).copied().unwrap_or(0)
                + self.verworfen.get(k).copied().unwrap_or(0)
        })
    }

    fn buchen(map: &mut BTreeMap<String, usize>, schluessel: &str) {
        *map.entry(schluessel.to_owned()).or_default() += 1;
    }

    fn verwerfen(&mut self, schluessel: &str, grund: &str) {
        Self::buchen(&mut self.verworfen, schluessel);
        Self::buchen(&mut self.gruende, grund);
    }
}

fn kuerzen(s: &str, n: usize) -> String {
    s.chars().take(n).collect()
}

fn ist_geheimnis(wort: &str) -> bool {
    let w = wort.trim_matches(|c: char| !c.is_alphanumeric() && c != '-' && c != '_');
    ["sk-", "gsk_", "nvapi-", "ghp_", "xoxb-", "xoxp-"]
        .iter()
        .any(|p| w.starts_with(p) && w.len() > 12)
}

fn ist_schluesselname(links: &str) -> bool {
    let l = links.to_lowercase();
    ["api_key", "api-key", "apikey", "token", "secret", "passw"].iter().any(|n| l.contains(n))
}

/// Replace credentials by `<redacted>`: well-known key prefixes, `Bearer x`, `name=value`,
/// `name: value` for key-like names.
#[must_use]
pub fn schwaerzen(text: &str) -> String {
    text.lines()
        .map(|zeile| {
            let mut aus: Vec<String> = Vec::new();
            let mut naechstes = false;
            for wort in zeile.split(' ') {
                if naechstes && !wort.is_empty() {
                    aus.push(GESCHWAERZT.to_owned());
                    naechstes = false;
                    continue;
                }
                let vorher_bearer = aus.last().is_some_and(|w| w.eq_ignore_ascii_case("bearer"));
                if vorher_bearer || ist_geheimnis(wort) {
                    aus.push(GESCHWAERZT.to_owned());
                } else if let Some((links, rechts)) = wort.split_once(['=', ':'])
                    && ist_schluesselname(links)
                {
                    let trenner = &wort[links.len()..=links.len()];
                    if rechts.is_empty() {
                        naechstes = true;
                        aus.push(wort.to_owned());
                    } else {
                        aus.push(format!("{links}{trenner}{GESCHWAERZT}"));
                    }
                } else if ist_schluesselname(wort) && wort.ends_with([':', '=']) {
                    naechstes = true;
                    aus.push(wort.to_owned());
                } else {
                    aus.push(wort.to_owned());
                }
            }
            aus.join(" ")
        })
        .collect::<Vec<_>>()
        .join("\n")
}

fn quelle(source: &str) -> String {
    kuerzen(source.split(':').next().unwrap_or(source), 40).to_lowercase()
}

/// Admit what a route offers. `gesehen` holds the ids already admitted this turn (shared across
/// routes, so a double is dropped no matter which route brought it).
pub fn zulassen<S: std::hash::BuildHasher>(
    route: Route,
    angebot: Vec<Kandidat>,
    gesehen: &mut HashSet<String, S>,
    bilanz: &mut Bilanz,
) -> Vec<Kandidat> {
    let mut angenommen = Vec::new();
    for (i, mut k) in angebot.into_iter().enumerate() {
        let schluessel = format!("{}:{}", route.name(), quelle(&k.source));
        Bilanz::buchen(&mut bilanz.angeboten, &schluessel);
        if i >= route.grenze() {
            bilanz.verwerfen(&schluessel, "ueberzahl");
            continue;
        }
        // MRO is a typed organ ingress only. No namespace spoofing via the file inbox.
        let mro = crate::organs::moeglichkeitsraum::mg_adapter::is_mro(&k.source);
        if mro
            && (route != Route::Organ
                || k.payload.chars().count() > PAYLOAD_MAX
                || schwaerzen(&k.payload) != k.payload
                || k.echtes_signal
                || k.override_grund.is_some())
        {
            bilanz.verwerfen(&schluessel, "mro_invalid_atomic_payload");
            continue;
        }
        if !k.salience.is_finite() || k.relevanz.is_some_and(|r| !r.is_finite()) {
            bilanz.verwerfen(&schluessel, "non_finite");
            continue;
        }
        if k.payload.contains("data:image/") {
            bilanz.verwerfen(&schluessel, "bild");
            continue;
        }
        k.payload = kuerzen(&schwaerzen(&k.payload), PAYLOAD_MAX);
        k.titel = kuerzen(&schwaerzen(&k.titel), TITEL_MAX);
        if k.payload.trim().is_empty() {
            bilanz.verwerfen(&schluessel, "leer");
            continue;
        }
        if !gesehen.insert(k.kennung()) {
            bilanz.verwerfen(&schluessel, "doppelt");
            continue;
        }
        Bilanz::buchen(&mut bilanz.angenommen, &schluessel);
        angenommen.push(k);
    }
    angenommen
}
