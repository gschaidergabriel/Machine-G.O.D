use super::{
    normalize::digest,
    types::{
        Config, ContrastCandidate, ControlMeta, FrameStatus, MroError, PossibilityFrame,
        Projection, Reason,
    },
};
/// Projection includes both directions or nothing. No clipping after pairing.
pub fn project(f: &PossibilityFrame, cfg: &Config) -> Result<Projection, MroError> {
    if !cfg.valid() {
        return Err(Reason::InvalidConfig.into());
    }
    let mut candidates = Vec::new();
    let mut used = 0;
    let complete =
        f.hypotheses.iter().filter(|g| !g.support.is_empty() && !g.counter.is_empty()).count();
    for g in &f.hypotheses {
        if candidates.len() >= cfg.max_candidates {
            break;
        }
        if g.support.is_empty() || g.counter.is_empty() {
            continue;
        }
        // Select a complete pair; later statements stay in the frame for a subsequent turn.
        let mut best = None;
        'pairs: for a in &g.support {
            for b in &g.counter {
                let (Some(ar), Some(br)) = (a.refs.first(), b.refs.first()) else { continue };
                if ar.lineage == br.lineage && a.text == b.text {
                    continue;
                }
                let payload = format!(
                    "[HYPOTHESIS {} {:?}] {}\n[COUNTER {} {:?}/{:?}] {}",
                    ar.id, a.epistemic, a.text, br.id, b.role, b.epistemic, b.text
                );
                let n = payload.chars().count();
                if n <= cfg.max_payload_chars && used + n <= cfg.total_chars {
                    best = Some((payload, ar.id.clone(), br.id.clone(), n));
                    break 'pairs;
                }
            }
        }
        if let Some((payload, a, b, n)) = best {
            used += n;
            candidates.push(ContrastCandidate {
                frame_id: f.frame_id.clone(),
                group_id: g.group_id.clone(),
                epoch: f.epoch,
                scope: f.scope.clone(),
                turn_id: f.turn_id.clone(),
                content_digest: digest(payload.as_bytes()),
                payload,
                support_ids: vec![a],
                counter_ids: vec![b],
                relevance: g.relevance,
            });
        }
    }
    let status =
        if complete > 0 && candidates.is_empty() { FrameStatus::BudgetExcluded } else { f.status };
    let control = ControlMeta {
        frame_id: f.frame_id.clone(),
        status,
        complete_groups: complete,
        incomplete_groups: f.hypotheses.len() - complete,
        offered: candidates.len(),
        omitted: complete - candidates.len(),
        partial_read: f.partial_read,
    };
    Ok(Projection { control, candidates })
}
