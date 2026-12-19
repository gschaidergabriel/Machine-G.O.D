// SPDX-License-Identifier: Apache-2.0

//! A workspace candidate: the only thing a source produces. No source is a module; anything that
//! can write one JSON line (retina, world, memory, omnipool, goals, attitude, the user) is a source.

use super::gating::Kanal;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

/// `Unknown` means "not measured". It never counts as 0 and never as false (Zero: UNBEKANNT).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum Epistemic {
    Measured,
    #[default]
    Unknown,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Kandidat {
    pub kanal: Kanal,
    pub source: String,
    pub titel: String,
    pub payload: String,
    /// 0..1, how much of the question this covers; filled by the competition if absent.
    #[serde(default)]
    pub relevanz: Option<f64>,
    /// 0..1 raw salience reported by the source (feeds the gate as numeric value).
    #[serde(default)]
    pub salience: f64,
    #[serde(default)]
    pub epistemic: Epistemic,
    /// A real event (threat, user return, reality flag); required for burst/override (deviation B).
    #[serde(default)]
    pub echtes_signal: bool,
    #[serde(default)]
    pub override_grund: Option<String>,
    /// Provenance: where the content came from (path, tool, url, memory id).
    #[serde(default)]
    pub herkunft: String,
}

impl Kandidat {
    /// Stable short id: sha256(kanal|source|payload)[..12], used to cite a block and to learn.
    #[must_use]
    pub fn kennung(&self) -> String {
        let mut h = Sha256::new();
        h.update(self.kanal.name().as_bytes());
        h.update(b"|");
        h.update(self.source.as_bytes());
        h.update(b"|");
        h.update(self.payload.as_bytes());
        let d = h.finalize();
        d.iter().take(6).map(|b| format!("{b:02x}")).collect()
    }

    /// Learning key: what a source in a channel has carried so far (not the single block).
    #[must_use]
    pub fn lernschluessel(&self) -> String {
        format!("{}:{}", self.kanal.name(), self.source)
    }
}

/// 64-bit content hash, never 0 (0 means "never relayed" in the gate).
#[must_use]
pub fn inhalts_hash(text: &str) -> u64 {
    let d = Sha256::digest(text.as_bytes());
    let mut b = [0u8; 8];
    b.copy_from_slice(&d[..8]);
    u64::from_le_bytes(b).max(1)
}

/// Parse a JSONL inbox body; bad lines are skipped and counted, never fatal.
#[must_use]
pub fn aus_jsonl(text: &str) -> (Vec<Kandidat>, usize) {
    let mut ok = Vec::new();
    let mut bad = 0;
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        match serde_json::from_str::<Kandidat>(line) {
            Ok(k) => ok.push(k),
            Err(_) => bad += 1,
        }
    }
    (ok, bad)
}
