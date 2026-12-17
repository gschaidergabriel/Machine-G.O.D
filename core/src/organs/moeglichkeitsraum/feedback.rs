//! Explicit verified outcomes only. Caller is responsible for an independent verifier.
use super::{
    normalize::hash,
    prestage::BroadcastEnvelope,
    types::{Epoch, Mode, MroError, Reason, Scope},
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OutcomeReceipt {
    pub receipt_id: String,
    pub turn_id: String,
    pub scope: Scope,
    pub epoch: Epoch,
    pub broadcast_digest: String,
    pub group_id: String,
    pub delivered_digest: String,
    pub verifier: String,
    pub check_spec: String,
    pub observed_at: u64,
    pub gain: f64,
}
pub trait IndependentVerifier {
    fn verify(&self, r: &OutcomeReceipt) -> bool;
}
#[derive(Default, Clone, Debug, Serialize, Deserialize)]
pub struct LearnState {
    weights: BTreeMap<String, f64>,
    seen: BTreeSet<String>,
    pub epoch: Option<Epoch>,
    pub scope: Option<Scope>,
}
#[derive(Debug, Serialize)]
pub struct Delta {
    pub previous: f64,
    pub next: f64,
    pub key: String,
}
impl LearnState {
    pub fn prior(&self, key: &str) -> Option<f64> {
        self.weights.get(key).copied()
    }
}
/// Optional offline update. No citation-based reward, no runtime parameter or privilege updates.
pub fn apply_verified_outcome(
    state: &mut LearnState,
    envelope: &BroadcastEnvelope,
    r: &OutcomeReceipt,
    verifier: &dyn IndependentVerifier,
    mode: Mode,
) -> Result<Delta, MroError> {
    if mode != Mode::Active {
        return Err(Reason::Disabled.into());
    }
    if r.scope != *envelope.scope()
        || r.epoch != envelope.epoch()
        || r.turn_id != envelope.turn_id()
        || r.broadcast_digest != envelope.digest()
    {
        return Err(Reason::Scope.into());
    }
    if state.scope.as_ref().is_some_and(|s| s != &r.scope)
        || state.epoch.is_some_and(|e| e != r.epoch)
    {
        return Err(Reason::Epoch.into());
    }
    if !r.gain.is_finite()
        || !(-1.0..=1.0).contains(&r.gain)
        || r.verifier.is_empty()
        || r.check_spec.is_empty()
        || r.receipt_id.is_empty()
    {
        return Err(Reason::Verification.into());
    }
    let g = envelope
        .groups()
        .iter()
        .find(|c| c.group_id == r.group_id && c.content_digest == r.delivered_digest)
        .ok_or(Reason::NotSelected)?;
    // Replay binding excludes arbitrary receipt IDs.
    let key = hash(&(&r.scope, &g.group_id))?;
    let replay = hash(&(&r.scope, r.epoch, &r.turn_id, &r.group_id, &r.delivered_digest))?;
    if state.seen.contains(&replay) {
        return Err(Reason::Replay.into());
    }
    if state.seen.len() >= 4096
        || (!state.weights.contains_key(&key) && state.weights.len() >= 1024)
    {
        return Err(Reason::Budget.into());
    }
    if !verifier.verify(r) {
        return Err(Reason::Verification.into());
    }
    let old = state.weights.get(&key).copied().unwrap_or(0.0);
    if !old.is_finite() || !(-1.0..=1.0).contains(&old) {
        return Err(Reason::Verification.into());
    }
    let next = (0.99 * old + 0.05 * r.gain).clamp(-1.0, 1.0);
    state.weights.insert(key.clone(), next);
    state.seen.insert(replay);
    state.scope = Some(r.scope.clone());
    state.epoch = Some(r.epoch);
    Ok(Delta { previous: old, next, key })
}
