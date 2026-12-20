// SPDX-License-Identifier: Apache-2.0

//! Broadcast ledger: a PROJECTION of what the workspace decided, never a second source of truth.
//! Each line carries an `event_id` (sha256 of its own body) so the single writer (the UnifiedDB
//! owner) can reference it. Nothing here writes to the unified.db.

use serde::Serialize;
use sha2::{Digest, Sha256};
use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;

#[derive(Clone, Debug, Serialize)]
pub struct Eintrag {
    pub event_id: String,
    pub ts: f64,
    pub turn_id: String,
    pub modus: String,
    pub art: String,
    pub body: serde_json::Value,
}

impl Eintrag {
    #[must_use]
    pub fn neu(ts: f64, turn_id: &str, modus: &str, art: &str, body: serde_json::Value) -> Self {
        let roh = serde_json::json!({ "ts": ts, "turn": turn_id, "art": art, "body": body });
        let d = Sha256::digest(roh.to_string().as_bytes());
        let event_id: String = d.iter().take(8).map(|b| format!("{b:02x}")).collect();
        Self {
            event_id,
            ts,
            turn_id: turn_id.to_owned(),
            modus: modus.to_owned(),
            art: art.to_owned(),
            body,
        }
    }
}

/// Append one line; any I/O error is swallowed (the ledger must never break a turn).
pub fn anhaengen(pfad: &Path, e: &Eintrag) -> bool {
    let Ok(zeile) = serde_json::to_string(e) else { return false };
    if let Some(dir) = pfad.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(pfad)
        .and_then(|mut f| writeln!(f, "{zeile}"))
        .is_ok()
}
