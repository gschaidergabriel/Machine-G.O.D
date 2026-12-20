use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const VERSION: &str = "MRO/v1";
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    #[default]
    Off,
    Shadow,
    Active,
}
impl Mode {
    pub fn parse(s: &str) -> Self {
        match s {
            "active" => Self::Active,
            "shadow" => Self::Shadow,
            _ => Self::Off,
        }
    }
}
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(clippy::struct_field_names)] // wire names stay stable (they are hashed)
pub struct Scope {
    pub owner_id: String,
    pub machine_id: String,
    pub session_id: String,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Epoch {
    pub source: u64,
    pub graph: u64,
}
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RelationKey {
    pub subject_id: String,
    pub predicate: String,
    pub context_scope: String,
    pub valid_time: String,
    pub proposition_id: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MroRequest {
    pub turn_id: String,
    pub scope: Scope,
    pub epoch: Epoch,
    pub question: String,
    pub request_hash: String,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Supports,
    Challenges,
    Supersedes,
    Unknown,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EpistemicClass {
    Unknown,
    Hypothesis,
    Reported,
    Measured,
    Verified,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Span {
    pub start: usize,
    pub end: usize,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(clippy::struct_field_names)] // wire names stay stable (they are hashed)
pub struct Evidence {
    pub evidence_id: String,
    pub origin_ref: String,
    pub source_hash: String,
    pub span: Span,
    pub text: String,
    pub relation: RelationKey,
    pub role: Role,
    pub epistemic: EpistemicClass,
    pub lineage: String,
    pub timestamp: u64,
    pub scope: Scope,
}
/// Source document is already authorized and redacted by the caller's retrieval boundary.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub origin_ref: String,
    pub scope: Scope,
    pub text: String,
}
/// Relation binding must come from a trusted retrieval adapter, not the model or an inbox.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RelationLink {
    pub relation: RelationKey,
    pub relevance: f64,
    pub evidence_ids: Vec<String>,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ReadStatus {
    Complete,
    Partial,
    Unavailable,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RetrievalPacket {
    pub packet_id: String,
    pub scope: Scope,
    pub epoch: Epoch,
    pub request_hash: String,
    pub adapter_version: String,
    pub read_status: ReadStatus,
    pub sources: Vec<Source>,
    pub evidence: Vec<Evidence>,
    pub relation_links: Vec<RelationLink>,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Side {
    Support,
    Counter,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FrameStatus {
    Complete,
    OneSided,
    Empty,
    TimedOut,
    Stale,
    Unavailable,
    Invalid,
    BudgetExcluded,
    Disabled,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    InvalidId,
    Scope,
    Epoch,
    Request,
    SourceHash,
    Span,
    MissingSource,
    DuplicateId,
    Relation,
    UnknownRole,
    NonFinite,
    Unrelated,
    Duplicate,
    SideCap,
    GroupCap,
    Budget,
    Deadline,
    Unavailable,
    UnsafeText,
    Disabled,
    MissingSide,
    Kill,
    QueueFull,
    InvalidConfig,
    Replay,
    Verification,
    NotSelected,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "status", content = "value", rename_all = "snake_case")]
pub enum Measurement<T> {
    Known(T),
    Unknown(Reason),
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EvidenceRef {
    pub id: String,
    pub origin_ref: String,
    pub source_hash: String,
    pub span: Span,
    pub lineage: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Statement {
    pub text: String,
    pub role: Role,
    pub epistemic: EpistemicClass,
    pub refs: Vec<EvidenceRef>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Hypothesis {
    pub group_id: String,
    pub relation: RelationKey,
    pub support: Vec<Statement>,
    pub counter: Vec<Statement>,
    pub relevance: f64,
    pub missing_sides: Vec<Side>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PossibilityFrame {
    pub frame_id: String,
    pub turn_id: String,
    pub scope: Scope,
    pub epoch: Epoch,
    pub request_hash: String,
    pub packet_id: String,
    pub status: FrameStatus,
    pub hypotheses: Vec<Hypothesis>,
    pub drops: BTreeMap<ReasonKey, usize>,
    pub partial_read: bool,
}
/// String keys keep JSON map serialization stable.
pub type ReasonKey = String;
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ControlMeta {
    pub frame_id: String,
    pub status: FrameStatus,
    pub complete_groups: usize,
    pub incomplete_groups: usize,
    pub offered: usize,
    pub omitted: usize,
    pub partial_read: bool,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ContrastCandidate {
    pub frame_id: String,
    pub group_id: String,
    pub epoch: Epoch,
    pub scope: Scope,
    pub turn_id: String,
    pub payload: String,
    pub content_digest: String,
    pub support_ids: Vec<String>,
    pub counter_ids: Vec<String>,
    pub relevance: f64,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Projection {
    pub control: ControlMeta,
    pub candidates: Vec<ContrastCandidate>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    pub max_packet_bytes: usize,
    pub max_groups: usize,
    pub max_per_side: usize,
    pub max_refs_group: usize,
    pub max_excerpt_chars: usize,
    pub max_candidates: usize,
    pub max_payload_chars: usize,
    pub total_chars: usize,
    pub max_input_evidence: usize,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            max_packet_bytes: 65536,
            max_groups: 12,
            max_per_side: 6,
            max_refs_group: 24,
            max_excerpt_chars: 220,
            max_candidates: 2,
            max_payload_chars: 600,
            total_chars: 1200,
            max_input_evidence: 128,
        }
    }
}
impl Config {
    pub fn valid(&self) -> bool {
        let d = Self::default();
        self.max_packet_bytes > 0
            && self.max_packet_bytes <= d.max_packet_bytes
            && self.max_groups > 0
            && self.max_groups <= d.max_groups
            && self.max_per_side > 0
            && self.max_per_side <= d.max_per_side
            && self.max_refs_group >= 2
            && self.max_refs_group <= d.max_refs_group
            && self.max_excerpt_chars > 0
            && self.max_excerpt_chars <= d.max_excerpt_chars
            && self.max_candidates > 0
            && self.max_candidates <= d.max_candidates
            && self.max_payload_chars > 0
            && self.max_payload_chars <= d.max_payload_chars
            && self.total_chars > 0
            && self.total_chars <= d.total_chars
            && self.max_input_evidence > 0
            && self.max_input_evidence <= d.max_input_evidence
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct MroError {
    pub reason: Reason,
}
impl From<Reason> for MroError {
    fn from(reason: Reason) -> Self {
        Self { reason }
    }
}
