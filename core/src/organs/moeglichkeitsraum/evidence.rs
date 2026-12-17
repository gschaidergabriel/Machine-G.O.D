use super::{
    normalize::{digest, hash, valid_id},
    types::{
        Config, Evidence, MroError, MroRequest, ReadStatus, Reason, RelationKey, RetrievalPacket,
        Source, VERSION,
    },
};
use std::time::Instant;
pub trait EvidenceProvider: Send + Sync + 'static {
    /// Read-only. Caller must honor the deadline and cancellation; provider receives no effect handles.
    fn read(
        &self,
        req: &MroRequest,
        deadline: Instant,
        cancelled: &std::sync::atomic::AtomicBool,
    ) -> Result<RetrievalPacket, MroError>;
}
pub fn request_hash(req: &MroRequest) -> Result<String, MroError> {
    hash(&(VERSION, &req.turn_id, &req.scope, req.epoch, &req.question))
}
pub fn validate_request(req: &MroRequest) -> Result<(), MroError> {
    if ![&req.turn_id, &req.scope.owner_id, &req.scope.machine_id, &req.scope.session_id]
        .iter()
        .all(|s| valid_id(s))
        || req.question.trim().is_empty()
        || req.question.len() > 4096
    {
        return Err(Reason::InvalidId.into());
    }
    if request_hash(req)? != req.request_hash {
        return Err(Reason::Request.into());
    }
    Ok(())
}
pub fn validate_packet(
    req: &MroRequest,
    p: &RetrievalPacket,
    cfg: &Config,
) -> Result<(), MroError> {
    validate_request(req)?;
    if !cfg.valid() {
        return Err(Reason::InvalidConfig.into());
    }
    if p.scope != req.scope {
        return Err(Reason::Scope.into());
    }
    if p.epoch != req.epoch {
        return Err(Reason::Epoch.into());
    }
    if p.request_hash != req.request_hash {
        return Err(Reason::Request.into());
    }
    if !valid_id(&p.packet_id) || !valid_id(&p.adapter_version) {
        return Err(Reason::InvalidId.into());
    }
    if p.read_status == ReadStatus::Unavailable {
        return Err(Reason::Unavailable.into());
    }
    if p.evidence.len() > cfg.max_input_evidence
        || p.sources.len() > cfg.max_input_evidence
        || p.relation_links.len() > cfg.max_input_evidence
    {
        return Err(Reason::Budget.into());
    }
    if serde_json::to_vec(p).map_err(|_| MroError::from(Reason::InvalidId))?.len()
        > cfg.max_packet_bytes
    {
        return Err(Reason::Budget.into());
    }
    Ok(())
}
pub fn valid_relation(r: &RelationKey) -> bool {
    [&r.subject_id, &r.predicate, &r.context_scope, &r.valid_time, &r.proposition_id]
        .iter()
        .all(|s| valid_id(s))
}
pub fn validate_evidence(e: &Evidence, s: &Source, req: &MroRequest) -> Result<(), Reason> {
    if e.scope != req.scope || s.scope != req.scope {
        return Err(Reason::Scope);
    }
    if !valid_id(&e.evidence_id)
        || !valid_id(&e.origin_ref)
        || !valid_id(&e.lineage)
        || !valid_relation(&e.relation)
    {
        return Err(Reason::InvalidId);
    }
    if s.origin_ref != e.origin_ref || digest(s.text.as_bytes()) != e.source_hash {
        return Err(Reason::SourceHash);
    }
    if e.span.start >= e.span.end || s.text.get(e.span.start..e.span.end) != Some(e.text.as_str()) {
        return Err(Reason::Span);
    }
    Ok(())
}

/// Concrete read-only provider for authorized, immutable retrieval snapshots and replay.
/// The host owns acquisition and the trust decision; this provider cannot query an external system.
pub struct SnapshotProvider {
    packet: RetrievalPacket,
}
impl SnapshotProvider {
    pub fn new(packet: RetrievalPacket) -> Self {
        Self { packet }
    }
}
impl EvidenceProvider for SnapshotProvider {
    fn read(
        &self,
        req: &MroRequest,
        deadline: Instant,
        cancelled: &std::sync::atomic::AtomicBool,
    ) -> Result<RetrievalPacket, MroError> {
        if cancelled.load(std::sync::atomic::Ordering::Acquire) {
            return Err(Reason::Kill.into());
        }
        if Instant::now() >= deadline {
            return Err(Reason::Deadline.into());
        }
        validate_packet(req, &self.packet, &Config::default())?;
        Ok(self.packet.clone())
    }
}
