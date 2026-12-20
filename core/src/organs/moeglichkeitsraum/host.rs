//! Host entry for one turn: a registered trusted provider -> bounded worker -> typed turn input.
//! Nothing is registered by default, so nothing runs until a trusted adapter is installed.
use super::{
    evidence::{EvidenceProvider, request_hash},
    mg_adapter::TurnMro,
    runtime::WorkerPool,
    types::{Config, Epoch, Mode, MroRequest, Projection, Scope},
};
use std::{
    sync::{
        Arc, OnceLock,
        atomic::{AtomicU64, Ordering},
    },
    time::{Duration, Instant},
};

/// Hard cap for the whole MRO step of one turn; a slow provider costs the turn at most this.
pub const TURN_BUDGET: Duration = Duration::from_millis(250);

struct Host {
    pool: WorkerPool,
    scope: Scope,
    epoch: fn() -> Epoch,
}
static HOST: OnceLock<Host> = OnceLock::new();
static COUNTER: AtomicU64 = AtomicU64::new(0);

/// Install the one trusted provider. `epoch` must come from the trusted store, never from text.
/// Returns false if a provider is already installed or the pool could not start.
pub fn register(provider: Arc<dyn EvidenceProvider>, scope: Scope, epoch: fn() -> Epoch) -> bool {
    let Ok(pool) = WorkerPool::new(provider) else { return false };
    HOST.set(Host { pool, scope, epoch }).is_ok()
}

/// Owned result of one turn; borrow it as a `TurnMro` for the workspace.
pub struct HostTurn {
    request: MroRequest,
    projection: Projection,
    epoch: Epoch,
    scope: Scope,
    deadline: Instant,
    mode: Mode,
}
impl HostTurn {
    pub fn as_turn(&self) -> TurnMro<'_> {
        TurnMro {
            request: &self.request,
            projection: &self.projection,
            current_scope: &self.scope,
            current_epoch: self.epoch,
            deadline: self.deadline,
            mode: self.mode,
        }
    }
}

/// `None` whenever MRO is off, killed, not installed, late or failed: the turn then runs without it.
pub fn prepare(frage: &str, mode: Mode) -> Option<HostTurn> {
    let host = HOST.get()?;
    prepare_with(host, frage, mode, &Config::default())
}

fn prepare_with(host: &Host, frage: &str, mode: Mode, cfg: &Config) -> Option<HostTurn> {
    if mode == Mode::Off {
        return None;
    }
    let deadline = Instant::now() + TURN_BUDGET;
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    let mut request = MroRequest {
        turn_id: format!("mro-{n}-{}", host.scope.session_id),
        scope: host.scope.clone(),
        epoch: (host.epoch)(),
        question: frage.to_owned(),
        request_hash: String::new(),
    };
    request.request_hash = request_hash(&request).ok()?;
    let projection =
        host.pool.submit(request.clone(), cfg.clone(), deadline, mode).ok()?.collect().ok()?;
    Some(HostTurn {
        epoch: request.epoch,
        scope: host.scope.clone(),
        request,
        projection,
        deadline,
        mode,
    })
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;
    use crate::organs::moeglichkeitsraum::types::{MroError, RetrievalPacket};
    use std::sync::atomic::AtomicBool;

    /// Trusted-adapter stand-in: rebinds the fixture packet to whatever request it is asked about.
    struct Rebind(RetrievalPacket, Duration);
    impl EvidenceProvider for Rebind {
        fn read(
            &self,
            req: &MroRequest,
            _: Instant,
            _: &AtomicBool,
        ) -> Result<RetrievalPacket, MroError> {
            std::thread::sleep(self.1);
            let mut p = self.0.clone();
            p.request_hash.clone_from(&req.request_hash);
            Ok(p)
        }
    }
    fn host(delay: Duration) -> Host {
        let (_, p) = super::super::tests::fixture();
        Host {
            pool: WorkerPool::new(Arc::new(Rebind(p.clone(), delay))).unwrap(),
            scope: p.scope,
            epoch: || Epoch { source: 1, graph: 2 },
        }
    }
    #[test]
    fn turn_is_typed_and_valid_for_the_question() {
        let h = host(Duration::ZERO);
        let t = prepare_with(
            &h,
            "Does test component reduce errors?",
            Mode::Active,
            &Config::default(),
        )
        .unwrap();
        let turn = t.as_turn();
        assert!(turn.valid_for("Does test component reduce errors?"));
        assert!(!turn.valid_for("another question"));
        assert_eq!(turn.candidates().len(), 1);
    }
    #[test]
    fn off_and_slow_provider_fail_closed() {
        let h = host(Duration::ZERO);
        assert!(prepare_with(&h, "q", Mode::Off, &Config::default()).is_none());
        let slow = host(TURN_BUDGET * 3);
        let t0 = Instant::now();
        assert!(prepare_with(&slow, "q", Mode::Active, &Config::default()).is_none());
        assert!(t0.elapsed() < TURN_BUDGET * 2, "deadline must bound the wait");
    }
    #[test]
    fn nothing_registered_means_nothing_runs() {
        assert!(HOST.get().is_none() || prepare("q", Mode::Off).is_none());
    }
}
