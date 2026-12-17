//! Machine God-specific bridge. Only compiled inside the Machine God source tree.
use super::{
    evidence::validate_request,
    normalize::{digest, unsafe_text},
    prestage::{self, BroadcastEnvelope},
    types::{Config, Epoch, Mode, MroError, MroRequest, Projection, Scope},
};
use crate::arbeitsraum::{
    gating::Kanal,
    kandidat::{Epistemic, Kandidat},
    zulassung::{PAYLOAD_MAX, schwaerzen},
};
use std::time::Instant;
/// A host must supply a fresh trusted scope/epoch and monotonic absolute deadline at the turn entry.
/// Do not construct this from model text or an untrusted file. No default provider is installed.
pub struct TurnMro<'a> {
    pub request: &'a MroRequest,
    pub projection: &'a Projection,
    pub current_scope: &'a Scope,
    pub current_epoch: Epoch,
    pub deadline: Instant,
    pub mode: Mode,
}
impl TurnMro<'_> {
    pub fn valid_for(&self, frage: &str) -> bool {
        self.mode != Mode::Off
            && Instant::now() < self.deadline
            && self.request.question == frage
            && self.request.scope == *self.current_scope
            && self.request.epoch == self.current_epoch
            && validate_request(self.request).is_ok()
    }
    pub fn candidates(&self) -> Vec<Kandidat> {
        self.projection
            .candidates
            .iter()
            .take(2)
            .filter_map(|c| {
                if c.scope != self.request.scope
                    || c.epoch != self.request.epoch
                    || c.turn_id != self.request.turn_id
                    || c.frame_id != self.projection.control.frame_id
                    || c.support_ids.is_empty()
                    || c.counter_ids.is_empty()
                    || !c.relevance.is_finite()
                    || !(0.0..=1.0).contains(&c.relevance)
                    || c.payload.chars().count() > PAYLOAD_MAX
                    || unsafe_text(&c.payload)
                    || schwaerzen(&c.payload) != c.payload
                    || digest(c.payload.as_bytes()) != c.content_digest
                {
                    return None;
                }
                Some(Kandidat {
                    kanal: Kanal::Welt,
                    source: format!("moeglichkeitsraum:{}", c.group_id),
                    titel: "Contrastive evidence (not truth)".into(),
                    payload: c.payload.clone(),
                    relevanz: Some(c.relevance),
                    salience: c.relevance.min(0.5),
                    epistemic: Epistemic::Unknown,
                    echtes_signal: false,
                    override_grund: None,
                    herkunft: format!("mro:{}", c.content_digest),
                })
            })
            .collect()
    }
    /// Called only on the actual winners of the existing workspace.
    pub fn envelope(&self, winners: &[&Kandidat]) -> Result<BroadcastEnvelope, MroError> {
        let mut selected = Vec::new();
        for k in winners {
            if let Some(id) = k.source.strip_prefix("moeglichkeitsraum:") {
                selected.push((id.to_owned(), digest(k.payload.as_bytes())));
            }
        }
        prestage::bind_selected(self.request, self.projection, &selected, &Config::default())
    }
}
pub fn is_mro(source: &str) -> bool {
    source == "moeglichkeitsraum" || source.starts_with("moeglichkeitsraum:")
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;
    use crate::arbeitsraum::zulassung::{Bilanz, Route, zulassen};
    use std::{collections::HashSet, time::Duration};
    #[test]
    fn mro_typed_ingress_and_selection() {
        let (r, p) = super::super::tests::fixture();
        let f = super::super::build(&r, &p, &Config::default()).unwrap();
        let projection = super::super::project(&f, &Config::default()).unwrap();
        let turn = TurnMro {
            request: &r,
            projection: &projection,
            current_scope: &r.scope,
            current_epoch: r.epoch,
            deadline: Instant::now() + Duration::from_secs(1),
            mode: Mode::Active,
        };
        assert!(turn.valid_for(&r.question));
        let raw = turn.candidates();
        assert_eq!(raw.len(), 1);
        let mut balance = Bilanz::default();
        let mut seen = HashSet::new();
        assert!(zulassen(Route::Inbox, raw.clone(), &mut seen, &mut balance).is_empty());
        let admitted = zulassen(Route::Organ, raw, &mut seen, &mut balance);
        assert_eq!(admitted.len(), 1);
        assert!(balance.erhalten());
        assert!(turn.envelope(&[]).unwrap().groups().is_empty());
        let e = turn.envelope(&[&admitted[0]]).unwrap();
        assert_eq!(e.groups().len(), 1);
        assert_eq!(e.groups()[0].payload, admitted[0].payload);
    }
}
