// SPDX-License-Identifier: Apache-2.0

//! Body sensors for the ACC: what the organs may believe about the machine, measured instead of
//! assumed.
//!
//! - `Dienste`: reachability probes. The ACC "body" channel compares "all organs healthy" with
//!   the share of probes that fail. Defaults: omnipool (TCP), unified db (file), workspace dir.
//!   Extra probes: one per line in `<dir>/dienste.txt` (`tcp host:port` or `file /path`).
//! - `Verstoesse`: coherence violations observed in the running session (failed tool calls, failed
//!   turns). This is NOT the Frankenstein quantum reflector, it is the measurable counterpart the
//!   "coherence" channel needs: more violations in the last 5 minutes means lower reality.

use std::collections::VecDeque;
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, PoisonError};
use std::time::Duration;

const CONNECT_TIMEOUT: Duration = Duration::from_millis(150);
const CACHE_S: f64 = 30.0;
const FENSTER_S: f64 = 300.0;
const VERSTOESSE_MAX: usize = 256;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Probe {
    Tcp(String),
    Datei(PathBuf),
}

impl Probe {
    fn pruefen(&self) -> bool {
        match self {
            Self::Tcp(ziel) => ziel.to_socket_addrs().ok().and_then(|mut a| a.next()).is_some_and(
                |addr: SocketAddr| TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT).is_ok(),
            ),
            Self::Datei(p) => p.exists(),
        }
    }
}

pub struct Dienste {
    probes: Vec<Probe>,
    stand: Option<(f64, u32, u32)>,
}

impl Dienste {
    #[must_use]
    pub fn neu(probes: Vec<Probe>) -> Self {
        Self { probes, stand: None }
    }

    /// Defaults plus the optional `<dir>/dienste.txt`.
    #[must_use]
    pub fn standard(dir: &Path) -> Self {
        let db = std::env::var_os("MG_UNIFIED_DB")
            .map(PathBuf::from)
            .or_else(|| dirs::data_local_dir().map(|d| d.join("agentzero").join("unified.db")));
        let mut probes = vec![
            Probe::Tcp(format!("127.0.0.1:{}", crate::omnipool::DEFAULT_PORT)),
            Probe::Datei(dir.to_path_buf()),
        ];
        probes.extend(db.map(Probe::Datei));
        if let Ok(text) = std::fs::read_to_string(dir.join("dienste.txt")) {
            probes.extend(text.lines().filter_map(Self::zeile));
        }
        Self::neu(probes)
    }

    fn zeile(l: &str) -> Option<Probe> {
        let (art, rest) = l.trim().split_once(' ')?;
        let rest = rest.trim();
        match art {
            "tcp" if !rest.is_empty() => Some(Probe::Tcp(rest.to_owned())),
            "file" if !rest.is_empty() => Some(Probe::Datei(PathBuf::from(rest))),
            _ => None,
        }
    }

    /// `(total, down)`, cached for 30 s so a turn never pays the probe latency twice.
    pub fn messen(&mut self, now: f64) -> (u32, u32) {
        if let Some((t, total, down)) = self.stand
            && (0.0..CACHE_S).contains(&(now - t))
        {
            return (total, down);
        }
        let total = u32::try_from(self.probes.len()).unwrap_or(u32::MAX);
        let down =
            u32::try_from(self.probes.iter().filter(|p| !p.pruefen()).count()).unwrap_or(u32::MAX);
        self.stand = Some((now, total, down));
        (total, down)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Verstoss {
    ToolFehler,
    TurnFehler,
}

static VERSTOESSE: Mutex<VecDeque<(f64, Verstoss)>> = Mutex::new(VecDeque::new());

/// Report a coherence violation. Never blocks the caller for long and never fails.
pub fn melden(v: Verstoss, now: f64) {
    let mut q = VERSTOESSE.lock().unwrap_or_else(PoisonError::into_inner);
    q.push_back((now, v));
    while q.len() > VERSTOESSE_MAX {
        q.pop_front();
    }
}

/// Violations within the last 5 minutes.
#[must_use]
pub fn verstoesse_5min(now: f64) -> u32 {
    let q = VERSTOESSE.lock().unwrap_or_else(PoisonError::into_inner);
    u32::try_from(q.iter().filter(|(t, _)| (0.0..FENSTER_S).contains(&(now - t))).count())
        .unwrap_or(u32::MAX)
}

pub fn jetzt() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0.0, |d| d.as_secs_f64())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn open_port_is_up_and_closed_port_is_down() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let up = l.local_addr().unwrap().to_string();
        let closed = {
            let t = TcpListener::bind("127.0.0.1:0").unwrap();
            t.local_addr().unwrap().to_string()
        };
        let mut d = Dienste::neu(vec![
            Probe::Tcp(up),
            Probe::Tcp(closed),
            Probe::Datei(PathBuf::from("/definitely/not/here")),
        ]);
        assert_eq!(d.messen(100.0), (3, 2));
    }

    #[test]
    fn result_is_cached_for_30_seconds_then_remeasured() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap().to_string();
        let mut d = Dienste::neu(vec![Probe::Tcp(addr)]);
        assert_eq!(d.messen(0.0), (1, 0));
        drop(l);
        assert_eq!(d.messen(10.0), (1, 0), "cached");
        assert_eq!(d.messen(40.0), (1, 1), "remeasured after the cache window");
    }

    #[test]
    fn probe_lines_parse_and_garbage_is_ignored() {
        assert_eq!(Dienste::zeile("tcp 127.0.0.1:9"), Some(Probe::Tcp("127.0.0.1:9".into())));
        assert_eq!(Dienste::zeile("file /tmp/x"), Some(Probe::Datei("/tmp/x".into())));
        assert_eq!(Dienste::zeile("udp x"), None);
        assert_eq!(Dienste::zeile("tcp"), None);
        assert_eq!(Dienste::zeile(""), None);
    }

    #[test]
    fn violations_count_only_inside_the_window() {
        let base = 1_000_000.0;
        let before = verstoesse_5min(base);
        melden(Verstoss::ToolFehler, base - 400.0);
        melden(Verstoss::TurnFehler, base - 10.0);
        melden(Verstoss::ToolFehler, base - 5.0);
        assert_eq!(verstoesse_5min(base) - before, 2);
    }
}
