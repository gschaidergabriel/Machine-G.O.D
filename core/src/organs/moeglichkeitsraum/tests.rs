use super::{evidence::request_hash, feedback::*, metrics::*, normalize::digest, prestage::*, *};
pub(super) fn fixture() -> (MroRequest, RetrievalPacket) {
    let scope =
        Scope { owner_id: "test".into(), machine_id: "sandbox".into(), session_id: "s1".into() };
    let epoch = Epoch { source: 1, graph: 2 };
    let mut req = MroRequest {
        turn_id: "turn-1".into(),
        scope: scope.clone(),
        epoch,
        question: "Does test component reduce errors?".into(),
        request_hash: String::new(),
    };
    req.request_hash = request_hash(&req).unwrap();
    let rel = RelationKey {
        subject_id: "component".into(),
        predicate: "reduces-errors".into(),
        context_scope: "test".into(),
        valid_time: "epoch1".into(),
        proposition_id: "p1".into(),
    };
    let mut evidence = vec![];
    let mut sources = vec![];
    for (id, text, role) in [
        ("s", "Component reduces test errors by 20%.", Role::Supports),
        ("c", "Unabhängiger Test zeigt keine Verbesserung.", Role::Challenges),
    ] {
        sources.push(Source { origin_ref: id.into(), scope: scope.clone(), text: text.into() });
        evidence.push(Evidence {
            evidence_id: id.into(),
            origin_ref: id.into(),
            source_hash: digest(text.as_bytes()),
            span: Span { start: 0, end: text.len() },
            text: text.into(),
            relation: rel.clone(),
            role,
            epistemic: EpistemicClass::Measured,
            lineage: format!("line-{id}"),
            timestamp: 1,
            scope: scope.clone(),
        });
    }
    let p = RetrievalPacket {
        packet_id: "p1".into(),
        scope,
        epoch,
        request_hash: req.request_hash.clone(),
        adapter_version: "fixture-v1".into(),
        read_status: ReadStatus::Complete,
        sources,
        evidence,
        relation_links: vec![RelationLink {
            relation: rel,
            relevance: 0.9,
            evidence_ids: vec!["s".into(), "c".into()],
        }],
    };
    (req, p)
}
fn projection() -> (MroRequest, Projection) {
    let (r, p) = fixture();
    let c = Config::default();
    let f = build(&r, &p, &c).unwrap();
    let pr = project(&f, &c).unwrap();
    (r, pr)
}
#[test]
fn complete_pair() {
    let (_, p) = projection();
    assert_eq!(p.control.status, FrameStatus::Complete);
    assert_eq!(p.candidates.len(), 1);
    assert!(p.candidates[0].payload.contains("COUNTER"));
    assert_eq!(p.candidates[0].support_ids, ["s"]);
}
#[test]
fn empty() {
    let (r, mut p) = fixture();
    p.evidence.clear();
    assert_eq!(build(&r, &p, &Config::default()).unwrap().status, FrameStatus::Empty);
}
#[test]
fn one_sided() {
    let (r, mut p) = fixture();
    p.evidence.pop();
    let f = build(&r, &p, &Config::default()).unwrap();
    assert_eq!(f.status, FrameStatus::OneSided);
    assert!(project(&f, &Config::default()).unwrap().candidates.is_empty());
}
#[test]
fn lexical_distant_counter_survives() {
    let (_, p) = projection();
    assert!(p.candidates[0].payload.contains("Unabhängiger"));
}
#[test]
fn cross_scope() {
    let (r, mut p) = fixture();
    p.scope.owner_id = "other".into();
    assert_eq!(build(&r, &p, &Config::default()).unwrap_err().reason, Reason::Scope);
}
#[test]
fn stale_epoch() {
    let (r, mut p) = fixture();
    p.epoch.graph += 1;
    assert_eq!(build(&r, &p, &Config::default()).unwrap_err().reason, Reason::Epoch);
}
#[test]
fn changed_query() {
    let (mut r, p) = fixture();
    r.question.push('!');
    assert_eq!(build(&r, &p, &Config::default()).unwrap_err().reason, Reason::Request);
}
#[test]
fn fabricated_number() {
    let (r, mut p) = fixture();
    p.evidence[0].text = "Component reduces test errors by 21%.".into();
    let f = build(&r, &p, &Config::default()).unwrap();
    assert_eq!(f.status, FrameStatus::OneSided);
    assert_eq!(f.drops.get("Span"), Some(&1));
}
#[test]
fn invalid_unicode_boundary() {
    let (r, mut p) = fixture();
    p.evidence[1].span.start = 6;
    let f = build(&r, &p, &Config::default()).unwrap();
    assert_eq!(f.status, FrameStatus::OneSided);
}
#[test]
fn source_hash_mismatch() {
    let (r, mut p) = fixture();
    p.sources[0].text.push('x');
    let f = build(&r, &p, &Config::default()).unwrap();
    assert_eq!(f.drops.get("SourceHash"), Some(&1));
}
#[test]
fn unrelated_counter() {
    let (r, mut p) = fixture();
    p.evidence[1].relation.valid_time = "epoch2".into();
    let f = build(&r, &p, &Config::default()).unwrap();
    assert_eq!(f.status, FrameStatus::OneSided);
}
#[test]
fn permutation_invariant() {
    let (r, mut p) = fixture();
    let cfg = Config::default();
    let a = build(&r, &p, &cfg).unwrap();
    p.evidence.reverse();
    p.sources.reverse();
    let b = build(&r, &p, &cfg).unwrap();
    assert_eq!(a.frame_id, b.frame_id);
}
#[test]
fn duplicate_id() {
    let (r, mut p) = fixture();
    p.evidence.push(p.evidence[0].clone());
    assert_eq!(build(&r, &p, &Config::default()).unwrap_err().reason, Reason::DuplicateId);
}
#[test]
fn atomic_budget() {
    let (r, p) = fixture();
    let mut cfg = Config::default();
    cfg.max_payload_chars = 10;
    let f = build(&r, &p, &cfg).unwrap();
    let pr = project(&f, &cfg).unwrap();
    assert!(pr.candidates.is_empty());
    assert_eq!(pr.control.status, FrameStatus::BudgetExcluded);
}
#[test]
fn missing_counter_never_injected() {
    let (r, p) = projection();
    let e = bind_selected(&r, &p, &[], &Config::default()).unwrap();
    assert!(e.groups().is_empty());
    assert_eq!(deterministic(&e).check, Check::Abstain);
}
#[test]
fn selected_only() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    assert!(validate(&e, &deterministic(&e)).is_ok());
    let mut o = deterministic(&e);
    o.counter_refs = vec!["invented".into()];
    assert!(validate(&e, &o).is_err());
}
#[test]
fn winner_swap() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    assert!(
        bind_selected(&r, &p, &[(c.group_id.clone(), "wrong".into())], &Config::default()).is_err()
    );
}
#[test]
fn prestage_deterministic_validates() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    let o = deterministic(&e);
    assert!(validate(&e, &o).is_ok());
    let inst = instruction(&e, &o).unwrap();
    assert!(!inst.is_empty());
}
#[test]
fn prestage_rejects_foreign_group_id() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    let mut o = deterministic(&e);
    o.used_group_ids.push("foreign-group".into());
    assert!(validate(&e, &o).is_err());
    let mut o2 = deterministic(&e);
    o2.hypothesis_refs.push("foreign-evidence".into());
    assert!(validate(&e, &o2).is_err());
}
#[test]
fn prestage_rejects_wrong_digest_or_turn() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    let mut o = deterministic(&e);
    o.broadcast_digest = "wrong-digest".into();
    assert!(validate(&e, &o).is_err());
    let mut o2 = deterministic(&e);
    o2.turn_id = "wrong-turn".into();
    assert!(validate(&e, &o2).is_err());
}
#[test]
fn prestage_never_adds_facts() {
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    let o = deterministic(&e);
    let allowed_s: std::collections::BTreeSet<_> =
        e.groups().iter().flat_map(|g| g.support_ids.iter()).collect();
    let allowed_c: std::collections::BTreeSet<_> =
        e.groups().iter().flat_map(|g| g.counter_ids.iter()).collect();
    for r in &o.hypothesis_refs {
        assert!(allowed_s.contains(r));
    }
    for r in &o.counter_refs {
        assert!(allowed_c.contains(r));
    }
    for g in &o.used_group_ids {
        assert!(e.groups().iter().any(|c| &c.group_id == g));
    }
}
#[test]
fn control_no_content() {
    let (_, p) = projection();
    let j = serde_json::to_string(&p.control).unwrap();
    assert!(!j.contains("Component reduces"));
    assert!(!j.contains("Unabhängiger"));
}
#[test]
fn residual_linear() {
    let r = grf(&[vec![1.]], &[vec![2.]], &[vec![0.]], 1.);
    assert_eq!(r.mass, Measurement::Known(0.));
    assert!(matches!(r.entropy, Measurement::Unknown(_)));
}
#[test]
fn residual_quadratic() {
    let r = grf(&[vec![0.], vec![0.]], &[vec![1.], vec![1.]], &[vec![1.], vec![1.]], 1.);
    assert_eq!(r.residuals, vec![1., 1.]);
    assert_eq!(r.entropy, Measurement::Known(1.));
    assert_eq!(r.normalized, Measurement::Known(1.));
}
#[test]
fn invalid_probability() {
    assert!(matches!(shannon(&[0.3, 0.3]), Measurement::Unknown(_)));
}
#[test]
fn verified_outcome_and_replay() {
    struct V(bool);
    impl IndependentVerifier for V {
        fn verify(&self, _: &OutcomeReceipt) -> bool {
            self.0
        }
    }
    let (r, p) = projection();
    let c = &p.candidates[0];
    let e = bind_selected(
        &r,
        &p,
        &[(c.group_id.clone(), c.content_digest.clone())],
        &Config::default(),
    )
    .unwrap();
    let mut s = LearnState::default();
    let out = OutcomeReceipt {
        receipt_id: "r1".into(),
        turn_id: r.turn_id,
        scope: r.scope,
        epoch: r.epoch,
        broadcast_digest: e.digest().into(),
        group_id: c.group_id.clone(),
        delivered_digest: c.content_digest.clone(),
        verifier: "fixture".into(),
        check_spec: "fixture-test".into(),
        observed_at: 1,
        gain: 1.,
    };
    assert!(apply_verified_outcome(&mut s, &e, &out, &V(false), Mode::Active).is_err());
    assert!(apply_verified_outcome(&mut s, &e, &out, &V(true), Mode::Shadow).is_err());
    assert_eq!(
        apply_verified_outcome(&mut s, &e, &out, &V(true), Mode::Active).unwrap().next,
        0.05
    );
    assert!(apply_verified_outcome(&mut s, &e, &out, &V(true), Mode::Active).is_err());
}
#[test]
fn trigger_replay_and_cooldown() {
    use super::trigger::*;
    let (r, p) = fixture();
    let mut s = TriggerState::default();
    let mut e = Event {
        scope: r.scope,
        epoch: r.epoch,
        relation: p.relation_links[0].relation.clone(),
        kind: EventKind::Contradiction,
        evidence_delta_hash: "a".repeat(64),
    };
    assert!(s.consider(&e, 1, Mode::Shadow, false).is_ok());
    assert!(s.consider(&e, 2, Mode::Shadow, false).is_err());
    e.evidence_delta_hash = "b".repeat(64);
    assert!(s.consider(&e, 2, Mode::Shadow, false).is_err());
    assert!(s.consider(&e, 60001, Mode::Shadow, false).is_ok());
}
#[test]
fn worker_deadline_and_kill() {
    use super::runtime::*;
    use std::{
        sync::{Arc, atomic::AtomicBool},
        time::{Duration, Instant},
    };
    struct P(RetrievalPacket);
    impl super::evidence::EvidenceProvider for P {
        fn read(
            &self,
            _: &MroRequest,
            _: Instant,
            _: &AtomicBool,
        ) -> Result<RetrievalPacket, MroError> {
            Ok(self.0.clone())
        }
    }
    let (r, p) = fixture();
    let pool = WorkerPool::new(Arc::new(P(p))).unwrap();
    assert!(pool.submit(r.clone(), Config::default(), Instant::now(), Mode::Active).is_err());
    let t = pool
        .submit(r, Config::default(), Instant::now() + Duration::from_secs(2), Mode::Active)
        .unwrap();
    pool.kill();
    assert!(t.collect().is_err());
}
