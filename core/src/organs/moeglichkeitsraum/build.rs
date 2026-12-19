use super::{
    evidence::{valid_relation, validate_evidence, validate_packet},
    normalize::{canonical_text, excerpt, hash, unsafe_text},
    types::{
        Config, EpistemicClass, Evidence, EvidenceRef, FrameStatus, Hypothesis, MroError,
        MroRequest, PossibilityFrame, ReadStatus, Reason, RelationKey, RetrievalPacket, Role, Side,
        Statement, VERSION,
    },
};
use std::collections::{BTreeMap, BTreeSet};
fn drop_count(d: &mut BTreeMap<String, usize>, r: Reason) {
    *d.entry(format!("{r:?}")).or_default() += 1;
}
fn is_counter(r: Role) -> bool {
    matches!(r, Role::Challenges | Role::Supersedes)
}
/// Retains only exact source-bound statements, grouped by typed proposition and time.
pub fn build(
    req: &MroRequest,
    p: &RetrievalPacket,
    cfg: &Config,
) -> Result<PossibilityFrame, MroError> {
    validate_packet(req, p, cfg)?;
    let mut drops = BTreeMap::new();
    let mut sources = BTreeMap::new();
    for s in &p.sources {
        if sources.insert(s.origin_ref.as_str(), s).is_some() {
            return Err(Reason::DuplicateId.into());
        }
    }
    let mut links = BTreeMap::new();
    for l in &p.relation_links {
        if !valid_relation(&l.relation)
            || !l.relevance.is_finite()
            || !(0.0..=1.0).contains(&l.relevance)
        {
            return Err(Reason::Relation.into());
        }
        if links.insert(&l.relation, l).is_some() {
            return Err(Reason::DuplicateId.into());
        }
    }
    let mut seen = BTreeSet::new();
    let mut groups: BTreeMap<RelationKey, Vec<&Evidence>> = BTreeMap::new();
    for e in &p.evidence {
        if !seen.insert(e.evidence_id.as_str()) {
            return Err(Reason::DuplicateId.into());
        }
        let Some(s) = sources.get(e.origin_ref.as_str()) else {
            drop_count(&mut drops, Reason::MissingSource);
            continue;
        };
        if let Err(r) = validate_evidence(e, s, req) {
            drop_count(&mut drops, r);
            continue;
        }
        let Some(l) = links.get(&e.relation) else {
            drop_count(&mut drops, Reason::Unrelated);
            continue;
        };
        if l.relevance <= 0.0 || !l.evidence_ids.contains(&e.evidence_id) {
            drop_count(&mut drops, Reason::Unrelated);
            continue;
        }
        if e.role == Role::Unknown || e.epistemic == EpistemicClass::Unknown {
            drop_count(&mut drops, Reason::UnknownRole);
            continue;
        }
        if excerpt(&e.text, cfg.max_excerpt_chars).is_none() {
            drop_count(
                &mut drops,
                if unsafe_text(&e.text) { Reason::UnsafeText } else { Reason::Budget },
            );
            continue;
        }
        groups.entry(e.relation.clone()).or_default().push(e);
    }
    let mut hypotheses = Vec::new();
    for (relation, mut es) in groups {
        let relevance = links.get(&relation).map_or(0.0, |l| l.relevance);
        let group_id = hash(&(VERSION, &req.scope, &relation))?;
        es.sort_by(|a, b| {
            b.epistemic
                .cmp(&a.epistemic)
                .then(b.timestamp.cmp(&a.timestamp))
                .then(a.evidence_id.cmp(&b.evidence_id))
        });
        let mut support: Vec<Statement> = Vec::new();
        let mut counter: Vec<Statement> = Vec::new();
        // Reserve reference capacity independently on each side before filling optional items.
        let side_ref_cap = cfg.max_refs_group / 2;
        for e in es {
            let side = if is_counter(e.role) { &mut counter } else { &mut support };
            let text = canonical_text(&e.text);
            let nrefs = side.iter().map(|s| s.refs.len()).sum::<usize>();
            if nrefs >= side_ref_cap {
                drop_count(&mut drops, Reason::SideCap);
                continue;
            }
            let er = EvidenceRef {
                id: e.evidence_id.clone(),
                origin_ref: e.origin_ref.clone(),
                source_hash: e.source_hash.clone(),
                span: e.span.clone(),
                lineage: e.lineage.clone(),
            };
            if let Some(s) = side.iter_mut().find(|s| s.text == text && s.role == e.role) {
                s.refs.push(er);
                drop_count(&mut drops, Reason::Duplicate);
                continue;
            }
            if side.len() >= cfg.max_per_side {
                drop_count(&mut drops, Reason::SideCap);
                continue;
            }
            side.push(Statement { text, role: e.role, epistemic: e.epistemic, refs: vec![er] });
        }
        let ambiguous: BTreeSet<String> = support
            .iter()
            .filter(|a| counter.iter().any(|b| a.text == b.text))
            .map(|a| a.text.clone())
            .collect();
        if !ambiguous.is_empty() {
            let before = support.len() + counter.len();
            support.retain(|s| !ambiguous.contains(&s.text));
            counter.retain(|s| !ambiguous.contains(&s.text));
            *drops.entry("AmbiguousPolarity".into()).or_default() +=
                before - support.len() - counter.len();
        }
        let mut missing_sides = Vec::new();
        if support.is_empty() {
            missing_sides.push(Side::Support);
        }
        if counter.is_empty() {
            missing_sides.push(Side::Counter);
        }
        hypotheses.push(Hypothesis {
            group_id,
            relation,
            support,
            counter,
            relevance,
            missing_sides,
        });
    }
    hypotheses.sort_by(|a, b| {
        a.missing_sides
            .len()
            .cmp(&b.missing_sides.len())
            .then(b.relevance.total_cmp(&a.relevance))
            .then(a.group_id.cmp(&b.group_id))
    });
    if hypotheses.len() > cfg.max_groups {
        let n = hypotheses.len() - cfg.max_groups;
        *drops.entry("GroupCap".into()).or_default() += n;
        hypotheses.truncate(cfg.max_groups);
    }
    let status = if hypotheses.is_empty() {
        FrameStatus::Empty
    } else if hypotheses.iter().any(|g| g.missing_sides.is_empty()) {
        FrameStatus::Complete
    } else {
        FrameStatus::OneSided
    };
    let frame_id = hash(&(VERSION, &req.request_hash, &p.packet_id, &hypotheses, p.read_status))?;
    Ok(PossibilityFrame {
        frame_id,
        turn_id: req.turn_id.clone(),
        scope: req.scope.clone(),
        epoch: req.epoch,
        request_hash: req.request_hash.clone(),
        packet_id: p.packet_id.clone(),
        status,
        hypotheses,
        drops,
        partial_read: p.read_status == ReadStatus::Partial,
    })
}
