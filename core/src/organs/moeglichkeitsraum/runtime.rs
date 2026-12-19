//! Bounded pool; an uncooperative provider may occupy two workers, never spawn a third.
use super::{
    build,
    evidence::EvidenceProvider,
    project,
    types::{Config, Mode, MroError, MroRequest, Projection, Reason},
};
use std::{
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
        mpsc::{self, Receiver, SyncSender, TrySendError},
    },
    thread,
    time::{Duration, Instant},
};
struct Job {
    req: MroRequest,
    cfg: Config,
    deadline: Instant,
    cancel: Arc<AtomicBool>,
    out: SyncSender<Result<Projection, MroError>>,
}
pub struct WorkerPool {
    tx: SyncSender<Job>,
    kill: Arc<AtomicBool>,
}
pub struct Ticket {
    rx: Receiver<Result<Projection, MroError>>,
    deadline: Instant,
    cancel: Arc<AtomicBool>,
    kill: Arc<AtomicBool>,
}
impl Drop for Ticket {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Release);
    }
}
impl Ticket {
    pub fn collect(self) -> Result<Projection, MroError> {
        loop {
            if self.kill.load(Ordering::Acquire) {
                return Err(Reason::Kill.into());
            }
            let left = self.deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return Err(Reason::Deadline.into());
            }
            match self.rx.recv_timeout(left.min(Duration::from_millis(5))) {
                Ok(r) => {
                    if self.kill.load(Ordering::Acquire) {
                        return Err(Reason::Kill.into());
                    }
                    if Instant::now() >= self.deadline {
                        return Err(Reason::Deadline.into());
                    }
                    return r;
                }
                Err(mpsc::RecvTimeoutError::Timeout) => {}
                Err(mpsc::RecvTimeoutError::Disconnected) => return Err(Reason::Unavailable.into()),
            }
        }
    }
}
impl WorkerPool {
    #[allow(clippy::needless_pass_by_value)] // the pool owns its shared handle by contract
    pub fn new(provider: Arc<dyn EvidenceProvider>) -> Result<Self, MroError> {
        let (tx, rx) = mpsc::sync_channel::<Job>(8);
        let rx = Arc::new(Mutex::new(rx));
        let kill = Arc::new(AtomicBool::new(false));
        for i in 0..2 {
            let rx = Arc::clone(&rx);
            let kill = Arc::clone(&kill);
            let p = Arc::clone(&provider);
            thread::Builder::new()
                .name(format!("mro-{i}"))
                .spawn(move || {
                    loop {
                        let j = match rx.lock() {
                            Ok(r) => match r.recv() {
                                Ok(j) => j,
                                Err(_) => break,
                            },
                            Err(_) => break,
                        };
                        let result =
                            if kill.load(Ordering::Acquire) || j.cancel.load(Ordering::Acquire) {
                                Err(Reason::Kill.into())
                            } else if Instant::now() >= j.deadline {
                                Err(Reason::Deadline.into())
                            } else {
                                std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                                    p.read(&j.req, j.deadline, &j.cancel)
                                        .and_then(|packet| build(&j.req, &packet, &j.cfg))
                                        .and_then(|f| project(&f, &j.cfg))
                                }))
                                .unwrap_or_else(|_| Err(Reason::Unavailable.into()))
                            };
                        if !j.cancel.load(Ordering::Acquire)
                            && !kill.load(Ordering::Acquire)
                            && Instant::now() < j.deadline
                        {
                            let _ = j.out.try_send(result);
                        }
                    }
                })
                .map_err(|_| MroError::from(Reason::Unavailable))?;
        }
        Ok(Self { tx, kill })
    }
    pub fn kill(&self) {
        self.kill.store(true, Ordering::Release);
    }
    pub fn submit(
        &self,
        req: MroRequest,
        cfg: Config,
        deadline: Instant,
        mode: Mode,
    ) -> Result<Ticket, MroError> {
        if mode == Mode::Off {
            return Err(Reason::Disabled.into());
        }
        if self.kill.load(Ordering::Acquire) {
            return Err(Reason::Kill.into());
        }
        if Instant::now() >= deadline {
            return Err(Reason::Deadline.into());
        }
        super::evidence::validate_request(&req)?;
        if !cfg.valid() {
            return Err(Reason::InvalidConfig.into());
        }
        let (out, rx) = mpsc::sync_channel(1);
        let cancel = Arc::new(AtomicBool::new(false));
        let job = Job { req, cfg, deadline, cancel: Arc::clone(&cancel), out };
        self.tx.try_send(job).map_err(|e| {
            MroError::from(match e {
                TrySendError::Full(_) => Reason::QueueFull,
                TrySendError::Disconnected(_) => Reason::Unavailable,
            })
        })?;
        Ok(Ticket { rx, deadline, cancel, kill: Arc::clone(&self.kill) })
    }
}
impl Drop for WorkerPool {
    fn drop(&mut self) {
        self.kill();
    }
}
