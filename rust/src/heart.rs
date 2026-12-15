//! Heartbeat + supervisor. Every tick: probe the GUI and the desk server, (re)start the desk server when it is dead, count the unmet
//! gates of a GATES.md ledger, and write one atomic beat file. `check` turns the beat file into an exit code.
use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub fn now_secs() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// Status code of `GET path` on 127.0.0.1:port (Host header set to the loopback name the desk server demands). None = unreachable.
pub fn http_status(port: u16, path: &str, timeout: Duration) -> Option<u16> {
    let mut s = TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), timeout).ok()?;
    s.set_read_timeout(Some(timeout)).ok()?;
    s.set_write_timeout(Some(timeout)).ok()?;
    write!(s, "GET {} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n", path, port).ok()?;
    // read the whole (small) answer: a client that hangs up early makes the Python GUI print a traceback per probe
    let mut buf = Vec::new();
    s.take(65536).read_to_end(&mut buf).ok().filter(|_| !buf.is_empty())?;
    let head = String::from_utf8_lossy(&buf[..buf.len().min(64)]).into_owned();
    head.split_whitespace().nth(1)?.parse().ok()
}

/// (met, unmet) from the checkboxes of a gate ledger.
pub fn count_gates(text: &str) -> (usize, usize) {
    let (mut met, mut unmet) = (0, 0);
    for l in text.lines() {
        let l = l.trim_start();
        if l.starts_with("- [x]") || l.starts_with("- [X]") {
            met += 1;
        } else if l.starts_with("- [ ]") {
            unmet += 1;
        }
    }
    (met, unmet)
}

pub fn json_str(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

#[derive(Debug, Clone, Default)]
pub struct Beat {
    pub ts: u64,
    pub seq: u64,
    pub pid: u32,
    pub gui_ok: bool,
    pub desk_ok: bool,
    pub desk_pid: u32,
    pub desk_restarts: u32,
    pub adopted: bool,
    pub gates_dir: String,
    pub gates_met: usize,
    pub gates_unmet: usize,
}

impl Beat {
    pub fn to_json(&self) -> String {
        format!(
            "{{\"ts\":{},\"seq\":{},\"pid\":{},\"gui\":{{\"ok\":{}}},\"desk\":{{\"ok\":{},\"pid\":{},\"restarts\":{},\"adopted\":{}}},\"gates\":{{\"dir\":{},\"met\":{},\"unmet\":{}}}}}\n",
            self.ts, self.seq, self.pid, self.gui_ok, self.desk_ok, self.desk_pid, self.desk_restarts, self.adopted, json_str(&self.gates_dir), self.gates_met, self.gates_unmet
        )
    }
}

/// Pull `"key":<number|bool>` out of our own beat JSON (flat scan, good enough for a file we wrote ourselves).
pub fn json_field<'a>(j: &'a str, key: &str) -> Option<&'a str> {
    let pat = format!("\"{}\":", key);
    let i = j.find(&pat)? + pat.len();
    let rest = &j[i..];
    let end = rest.find(|c| c == ',' || c == '}').unwrap_or(rest.len());
    Some(rest[..end].trim())
}

pub fn atomic_write(path: &Path, content: &str) -> std::io::Result<()> {
    if let Some(d) = path.parent() {
        fs::create_dir_all(d)?;
    }
    let tmp = path.with_extension("tmp");
    fs::write(&tmp, content)?;
    fs::rename(&tmp, path)
}

pub struct Opts {
    pub state: PathBuf,
    pub desk_port: u16,
    pub gui_port: u16,
    pub desk_bin: PathBuf,
    pub page_dir: PathBuf,
    pub gates_dir: Option<PathBuf>,
    pub interval: Duration,
}

pub struct Heart {
    o: Opts,
    child: Option<Child>,
    seq: u64,
    restarts: u32,
    bad_ticks: u32,
    backoff: u64,
    next_spawn: u64,
    healthy_since: u64,
}

impl Heart {
    pub fn new(o: Opts) -> Heart {
        Heart { o, child: None, seq: 0, restarts: 0, bad_ticks: 0, backoff: 1, next_spawn: 0, healthy_since: 0 }
    }

    fn spawn_desk(&mut self) {
        let _ = fs::create_dir_all(&self.o.state);
        let log = fs::OpenOptions::new().create(true).append(true).open(self.o.state.join("desk.log"));
        let (out, err) = match log {
            Ok(f) => match f.try_clone() {
                Ok(g) => (Stdio::from(f), Stdio::from(g)),
                Err(_) => (Stdio::null(), Stdio::null()),
            },
            Err(_) => (Stdio::null(), Stdio::null()),
        };
        let r = Command::new(&self.o.desk_bin)
            .arg(self.o.desk_port.to_string())
            .arg(self.o.gui_port.to_string())
            .arg(&self.o.page_dir)
            .stdin(Stdio::null())
            .stdout(out)
            .stderr(err)
            .spawn();
        match r {
            Ok(c) => {
                self.child = Some(c);
                self.restarts += 1;
            }
            Err(e) => eprintln!("mgd-heart: cannot start {}: {}", self.o.desk_bin.display(), e),
        }
    }

    /// One tick: probe, repair, write the beat. Returns the beat that was written.
    pub fn tick(&mut self) -> Beat {
        let t = now_secs();
        self.seq += 1;
        let probe = Duration::from_millis(1500);
        let gui_ok = http_status(self.o.gui_port, "/health", probe) == Some(200);
        let mut desk_ok = http_status(self.o.desk_port, "/healthz", probe) == Some(200);
        if let Some(c) = self.child.as_mut() {
            if let Ok(Some(_)) = c.try_wait() {
                self.child = None; // exited: the next probe decides
            }
        }
        if desk_ok {
            self.bad_ticks = 0;
            if self.healthy_since == 0 {
                self.healthy_since = t;
            }
            if t.saturating_sub(self.healthy_since) > 60 {
                self.backoff = 1;
            }
        } else {
            self.healthy_since = 0;
            self.bad_ticks += 1;
            if self.bad_ticks >= 2 && t >= self.next_spawn {
                if let Some(mut c) = self.child.take() {
                    let _ = c.kill();
                    let _ = c.wait();
                }
                self.spawn_desk();
                self.next_spawn = t + self.backoff;
                self.backoff = (self.backoff * 2).min(30);
                std::thread::sleep(Duration::from_millis(400));
                desk_ok = http_status(self.o.desk_port, "/healthz", probe) == Some(200);
            }
        }
        let (met, unmet) = match &self.o.gates_dir {
            Some(d) => fs::read_to_string(d.join("GATES.md")).map(|s| count_gates(&s)).unwrap_or((0, 0)),
            None => (0, 0),
        };
        let b = Beat {
            ts: t,
            seq: self.seq,
            pid: std::process::id(),
            gui_ok,
            desk_ok,
            desk_pid: self.child.as_ref().map(|c| c.id()).unwrap_or(0),
            desk_restarts: self.restarts,
            adopted: self.child.is_none() && desk_ok,
            gates_dir: self.o.gates_dir.as_ref().map(|d| d.display().to_string()).unwrap_or_default(),
            gates_met: met,
            gates_unmet: unmet,
        };
        let _ = atomic_write(&self.o.state.join("beat.json"), &b.to_json());
        b
    }

    pub fn run(&mut self) -> ! {
        loop {
            self.tick();
            std::thread::sleep(self.o.interval);
        }
    }
}

/// `check`: exit-code view of the beat file. Ok(line) when fresh and the desk is up.
pub fn check(state: &Path, max_age: u64, need_gui: bool) -> Result<String, String> {
    let j = fs::read_to_string(state.join("beat.json")).map_err(|e| format!("HEART_FAIL no beat file: {}", e))?;
    let ts: u64 = json_field(&j, "ts").and_then(|v| v.parse().ok()).ok_or("HEART_FAIL beat unreadable")?;
    let age = now_secs().saturating_sub(ts);
    if age > max_age {
        return Err(format!("HEART_FAIL beat is {}s old (max {})", age, max_age));
    }
    let desk = j.contains("\"desk\":{\"ok\":true");
    let gui = j.contains("\"gui\":{\"ok\":true");
    let unmet = json_field(&j, "unmet").unwrap_or("?");
    if !desk {
        return Err("HEART_FAIL desk server is down".into());
    }
    if need_gui && !gui {
        return Err("HEART_FAIL gui is down".into());
    }
    Ok(format!("HEART_OK age={}s desk=ok gui={} unmet={}", age, if gui { "ok" } else { "down" }, unmet))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts_gates() {
        let t = "# x\n- [ ] G1: a\n  CHECK: x\n- [x] G2: b\n- [X] G3\n  - [ ] G4 nested\n- not a gate\n";
        assert_eq!(count_gates(t), (2, 2));
        assert_eq!(count_gates(""), (0, 0));
    }

    #[test]
    fn json_roundtrip() {
        let b = Beat { ts: 100, seq: 7, pid: 1, gui_ok: true, desk_ok: false, desk_pid: 5, desk_restarts: 2, adopted: false, gates_dir: "a\"b\\c".into(), gates_met: 3, gates_unmet: 4 };
        let j = b.to_json();
        assert_eq!(json_field(&j, "ts"), Some("100"));
        assert_eq!(json_field(&j, "unmet"), Some("4"));
        assert!(j.contains("\"gui\":{\"ok\":true}") && j.contains("\"desk\":{\"ok\":false"));
        assert!(j.contains("a\\\"b\\\\c"));
        assert_eq!(json_str("a\nb\u{1}"), "\"a\\nb\\u0001\"");
    }

    #[test]
    fn check_reads_beat_and_ages() {
        let d = std::env::temp_dir().join(format!("mgd-heart-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        assert!(check(&d, 15, false).unwrap_err().contains("no beat file"));
        let mut b = Beat { ts: now_secs(), desk_ok: true, gui_ok: false, gates_unmet: 2, ..Default::default() };
        atomic_write(&d.join("beat.json"), &b.to_json()).unwrap();
        assert!(check(&d, 15, false).unwrap().starts_with("HEART_OK"));
        assert!(check(&d, 15, true).unwrap_err().contains("gui is down"));
        b.ts = now_secs() - 100;
        atomic_write(&d.join("beat.json"), &b.to_json()).unwrap();
        assert!(check(&d, 15, false).unwrap_err().contains("old"));
        b.ts = now_secs();
        b.desk_ok = false;
        atomic_write(&d.join("beat.json"), &b.to_json()).unwrap();
        assert!(check(&d, 15, false).unwrap_err().contains("desk server is down"));
        let _ = fs::remove_dir_all(&d);
    }
}
