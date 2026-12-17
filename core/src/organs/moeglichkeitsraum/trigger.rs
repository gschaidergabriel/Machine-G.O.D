//! Shadow-only internal event eligibility; never schedules or executes an action.
use super::{
    normalize::{hash, valid_id},
    types::{Epoch, Mode, MroError, Reason, RelationKey, Scope},
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EventKind {
    EvidenceDelta,
    Contradiction,
    FailedPrediction,
    InternalMeasurement,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Event {
    pub scope: Scope,
    pub relation: RelationKey,
    pub epoch: Epoch,
    pub kind: EventKind,
    pub evidence_delta_hash: String,
}
#[derive(Default)]
pub struct TriggerState {
    seen: BTreeSet<String>,
    last: BTreeMap<String, u64>,
    recent: BTreeMap<Scope, VecDeque<u64>>,
}
impl TriggerState {
    /// `now_ms` must be monotonic, same boot. No timer-generated thought.
    pub fn consider(
        &mut self,
        event: &Event,
        now_ms: u64,
        mode: Mode,
        killed: bool,
    ) -> Result<String, MroError> {
        if killed {
            return Err(Reason::Kill.into());
        }
        if mode != Mode::Shadow {
            return Err(Reason::Disabled.into());
        }
        if !super::evidence::valid_relation(&event.relation)
            || !valid_id(&event.evidence_delta_hash)
            || event.evidence_delta_hash.len() != 64
            || !event.evidence_delta_hash.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err(Reason::Relation.into());
        }
        let id = hash(event)?;
        let key = hash(&(&event.scope, &event.relation))?;
        if self.seen.contains(&id) {
            return Err(Reason::Replay.into());
        }
        if self.last.get(&key).is_some_and(|t| now_ms.saturating_sub(*t) < 60_000) {
            return Err(Reason::Budget.into());
        }
        if self.seen.len() >= 4096
            || (!self.recent.contains_key(&event.scope) && self.recent.len() >= 64)
        {
            return Err(Reason::Budget.into());
        }
        let q = self.recent.entry(event.scope.clone()).or_default();
        while q.front().is_some_and(|t| now_ms.saturating_sub(*t) >= 3_600_000) {
            q.pop_front();
        }
        if q.len() >= 3 {
            return Err(Reason::Budget.into());
        }
        q.push_back(now_ms);
        self.last.insert(key, now_ms);
        self.seen.insert(id.clone());
        Ok(id)
    }
}
