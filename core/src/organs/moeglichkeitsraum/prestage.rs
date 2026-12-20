//! The only content-bearing MRO projection is the selected envelope.
use super::{
    normalize::{digest, hash},
    types::{
        Config, ContrastCandidate, ControlMeta, Epoch, MroError, MroRequest, Projection, Reason,
        Scope, VERSION,
    },
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
#[derive(Clone, Debug, Serialize)]
pub struct BroadcastEnvelope {
    turn_id: String,
    scope: Scope,
    epoch: Epoch,
    digest: String,
    groups: Vec<ContrastCandidate>,
}
impl BroadcastEnvelope {
    pub fn digest(&self) -> &str {
        &self.digest
    }
    pub fn groups(&self) -> &[ContrastCandidate] {
        &self.groups
    }
    pub fn turn_id(&self) -> &str {
        &self.turn_id
    }
    pub fn scope(&self) -> &Scope {
        &self.scope
    }
    pub fn epoch(&self) -> Epoch {
        self.epoch
    }
}
/// `selected` is supplied by the ONE workspace arbiter (not a model output).
pub fn bind_selected(
    req: &MroRequest,
    p: &Projection,
    selected: &[(String, String)],
    cfg: &Config,
) -> Result<BroadcastEnvelope, MroError> {
    super::evidence::validate_request(req)?;
    if !cfg.valid() {
        return Err(Reason::InvalidConfig.into());
    }
    if selected.len() > cfg.max_candidates {
        return Err(Reason::Budget.into());
    }
    let mut groups = Vec::new();
    let mut seen = BTreeSet::new();
    let mut chars = 0;
    for (id, d) in selected {
        if !seen.insert(id) {
            return Err(Reason::DuplicateId.into());
        }
        let c = p
            .candidates
            .iter()
            .find(|c| &c.group_id == id && &c.content_digest == d)
            .ok_or(Reason::NotSelected)?;
        if c.turn_id != req.turn_id
            || c.epoch != req.epoch
            || c.scope != req.scope
            || c.frame_id != p.control.frame_id
        {
            return Err(Reason::Scope.into());
        }
        if c.support_ids.is_empty()
            || c.counter_ids.is_empty()
            || digest(c.payload.as_bytes()) != c.content_digest
        {
            return Err(Reason::Span.into());
        }
        let n = c.payload.chars().count();
        chars += n;
        if n > cfg.max_payload_chars || chars > cfg.total_chars {
            return Err(Reason::Budget.into());
        }
        groups.push(c.clone());
    }
    let digest = hash(&(VERSION, &req.turn_id, &req.scope, req.epoch, &groups))?;
    Ok(BroadcastEnvelope {
        turn_id: req.turn_id.clone(),
        scope: req.scope.clone(),
        epoch: req.epoch,
        digest,
        groups,
    })
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
#[allow(clippy::enum_variant_names)] // wire names stay stable
pub enum Check {
    CompareSources,
    SeekIndependentEvidence,
    CheckTimeScope,
    Abstain,
}
/// Model-free fixed vocabulary. No arbitrary text or claims may leave the prestage.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrestageOutput {
    pub turn_id: String,
    pub broadcast_digest: String,
    pub used_group_ids: Vec<String>,
    pub hypothesis_refs: Vec<String>,
    pub counter_refs: Vec<String>,
    pub check: Check,
}
#[derive(Serialize)]
pub struct PrestageInput<'a> {
    pub turn_id: &'a str,
    pub control_meta: &'a ControlMeta,
    pub broadcast_envelope: &'a BroadcastEnvelope,
}
pub fn deterministic(e: &BroadcastEnvelope) -> PrestageOutput {
    PrestageOutput {
        turn_id: e.turn_id.clone(),
        broadcast_digest: e.digest.clone(),
        used_group_ids: e.groups.iter().map(|c| c.group_id.clone()).collect(),
        hypothesis_refs: e.groups.iter().flat_map(|c| c.support_ids.clone()).collect(),
        counter_refs: e.groups.iter().flat_map(|c| c.counter_ids.clone()).collect(),
        check: if e.groups.is_empty() { Check::Abstain } else { Check::CompareSources },
    }
}
pub fn validate(e: &BroadcastEnvelope, o: &PrestageOutput) -> Result<(), MroError> {
    if o.turn_id != e.turn_id || o.broadcast_digest != e.digest {
        return Err(Reason::Request.into());
    }
    let mut allowed_s = BTreeSet::new();
    let mut allowed_c = BTreeSet::new();
    let mut seen = BTreeSet::new();
    for id in &o.used_group_ids {
        if !seen.insert(id) {
            return Err(Reason::DuplicateId.into());
        }
        let c = e.groups.iter().find(|c| &c.group_id == id).ok_or(Reason::NotSelected)?;
        allowed_s.extend(c.support_ids.iter());
        allowed_c.extend(c.counter_ids.iter());
    }
    let supplied_s: BTreeSet<_> = o.hypothesis_refs.iter().collect();
    let supplied_c: BTreeSet<_> = o.counter_refs.iter().collect();
    if supplied_s != allowed_s
        || supplied_c != allowed_c
        || o.hypothesis_refs.len() != supplied_s.len()
        || o.counter_refs.len() != supplied_c.len()
    {
        return Err(Reason::Verification.into());
    }
    if o.used_group_ids.is_empty() && o.check != Check::Abstain {
        return Err(Reason::MissingSide.into());
    }
    Ok(())
}
/// Appends ONLY a fixed instruction, not a second copy of winner payload.
pub fn instruction(e: &BroadcastEnvelope, o: &PrestageOutput) -> Result<&'static str, MroError> {
    validate(e, o)?;
    Ok(match o.check {
        Check::CompareSources => {
            "Compare both evidence directions; identify the observation that discriminates them. Neither direction is established truth."
        }
        Check::SeekIndependentEvidence => {
            "Identify the missing independent observation; do not invent evidence or request new privileges."
        }
        Check::CheckTimeScope => {
            "Check whether the evidence refers to the same time and context; preserve uncertainty."
        }
        Check::Abstain => {
            "No discriminating possibility-space instruction; proceed with the ordinary task."
        }
    })
}
