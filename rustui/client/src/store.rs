//! Session store (port of desk/src/store.js, same JSON format under the same localStorage key `mgdesk.v1`, so the history of the
//! old desk on the same origin carries over). Plain data, no DOM: `Store::from_json` / `to_json` do the persistence.
use crate::chat::{Msg, Role};
use serde_json::{json, Value};

pub const KEY: &str = "mgdesk.v1";
pub const MAX_SESSIONS: usize = 200;
pub const MAX_MESSAGES: usize = 500;
pub const MAX_TEXT: usize = 200_000;

#[derive(Clone, Debug, PartialEq)]
pub struct Session {
    pub id: String,
    pub title: String,
    pub created: f64,
    pub updated: f64,
    pub job: Option<String>,
    pub msgs: Vec<Msg>,
}

#[derive(Clone, Debug, Default)]
pub struct Store {
    pub active: Option<String>,
    pub sessions: Vec<Session>,
    last_ts: f64,
}

fn cut(t: &str) -> String {
    if t.chars().count() > MAX_TEXT {
        t.chars().take(MAX_TEXT).collect()
    } else {
        t.to_string()
    }
}

impl Store {
    /// unique, strictly increasing millisecond timestamp
    pub fn ts(&mut self, now: f64) -> f64 {
        self.last_ts = if now <= self.last_ts { self.last_ts + 1.0 } else { now };
        self.last_ts
    }

    pub fn from_json(raw: &str) -> Store {
        let mut st = Store::default();
        let Ok(v) = serde_json::from_str::<Value>(raw) else { return st };
        if v.get("v").and_then(|x| x.as_i64()) != Some(1) {
            return st;
        }
        let Some(arr) = v.get("sessions").and_then(|x| x.as_array()) else { return st };
        for s in arr {
            let id = s.get("id").and_then(|x| x.as_str()).unwrap_or("").to_string();
            if id.is_empty() {
                continue;
            }
            let msgs = s.get("msgs").and_then(|x| x.as_array()).map(|a| a.iter().map(|m| Msg {
                role: Role::parse(m.get("role").and_then(|x| x.as_str()).unwrap_or("assistant")),
                text: m.get("text").and_then(|x| x.as_str()).unwrap_or("").to_string(),
                ts: m.get("ts").and_then(|x| x.as_f64()).unwrap_or(0.0),
            }).collect()).unwrap_or_default();
            let created = s.get("created").and_then(|x| x.as_f64()).unwrap_or(0.0);
            let updated = s.get("updated").and_then(|x| x.as_f64()).unwrap_or(created);
            st.last_ts = st.last_ts.max(updated);
            st.sessions.push(Session { id, title: s.get("title").and_then(|x| x.as_str()).unwrap_or("New session").to_string(), created, updated, job: None, msgs });
        }
        st.active = v.get("active").and_then(|x| x.as_str()).filter(|a| st.sessions.iter().any(|s| s.id == *a)).map(|s| s.to_string());
        st
    }

    pub fn to_json(&self) -> String {
        let sessions: Vec<Value> = self.sessions.iter().map(|s| json!({
            "id": s.id, "title": s.title, "created": s.created, "updated": s.updated, "job": s.job,
            "msgs": s.msgs.iter().map(|m| json!({"role": m.role.name(), "text": m.text, "ts": m.ts})).collect::<Vec<_>>(),
        })).collect();
        json!({"v": 1, "active": self.active, "sessions": sessions}).to_string()
    }

    pub fn list(&self) -> Vec<&Session> {
        let mut v: Vec<&Session> = self.sessions.iter().collect();
        v.sort_by(|a, b| b.updated.partial_cmp(&a.updated).unwrap_or(std::cmp::Ordering::Equal));
        v
    }

    pub fn get(&self, id: &str) -> Option<&Session> {
        self.sessions.iter().find(|s| s.id == id)
    }

    fn get_mut(&mut self, id: &str) -> Option<&mut Session> {
        self.sessions.iter_mut().find(|s| s.id == id)
    }

    pub fn create(&mut self, now: f64, rnd: u32) -> String {
        let ts = self.ts(now);
        let id = format!("s-{}{:03x}", radix36(ts as u64), rnd & 0xfff);
        self.sessions.push(Session { id: id.clone(), title: "New session".into(), created: ts, updated: ts, job: None, msgs: Vec::new() });
        self.active = Some(id.clone());
        if self.sessions.len() > MAX_SESSIONS {
            let cut = self.sessions.len() - MAX_SESSIONS;
            self.sessions.drain(..cut);
            if self.active.as_deref().map_or(false, |a| self.get(a).is_none()) {
                self.active = self.sessions.last().map(|s| s.id.clone());
            }
        }
        id
    }

    pub fn set_active(&mut self, id: &str) {
        if self.get(id).is_some() {
            self.active = Some(id.to_string());
        }
    }

    pub fn rename(&mut self, id: &str, title: &str, now: f64) {
        let t = title.trim();
        let n = t.chars().count();
        if n < 1 || n > 80 {
            return;
        }
        let ts = self.ts(now);
        if let Some(s) = self.get_mut(id) {
            s.title = t.to_string();
            s.updated = ts;
        }
    }

    pub fn remove(&mut self, id: &str) {
        let Some(i) = self.sessions.iter().position(|s| s.id == id) else { return };
        self.sessions.remove(i);
        if self.active.as_deref() == Some(id) {
            self.active = self.sessions.last().map(|s| s.id.clone());
        }
    }

    pub fn add_msg(&mut self, id: &str, role: Role, text: &str, now: f64) {
        let ts = self.ts(now);
        let Some(s) = self.get_mut(id) else { return };
        s.msgs.push(Msg { role, text: cut(text), ts });
        s.updated = ts;
        if s.msgs.len() > MAX_MESSAGES {
            let c = s.msgs.len() - MAX_MESSAGES;
            s.msgs.drain(..c);
        }
        if s.title == "New session" && role == Role::User {
            s.title = text.split('\n').next().unwrap_or("").trim().chars().take(40).collect();
            if s.title.is_empty() {
                s.title = "New session".into();
            }
        }
    }

    pub fn set_job(&mut self, id: &str, job: Option<String>, now: f64) {
        let ts = self.ts(now);
        if let Some(s) = self.get_mut(id) {
            s.job = job;
            s.updated = ts;
        }
    }

    pub fn search(&self, q: &str) -> Vec<&Session> {
        let q = q.to_lowercase();
        if q.is_empty() {
            return self.list();
        }
        self.list().into_iter().filter(|s| s.title.to_lowercase().contains(&q) || s.msgs.iter().any(|m| m.text.to_lowercase().contains(&q))).collect()
    }

    pub fn clear_all(&mut self) {
        self.sessions.clear();
        self.active = None;
    }
}

fn radix36(mut n: u64) -> String {
    if n == 0 {
        return "0".into();
    }
    let mut b = Vec::new();
    while n > 0 {
        let d = (n % 36) as u8;
        b.push(if d < 10 { b'0' + d } else { b'a' + d - 10 });
        n /= 36;
    }
    b.reverse();
    String::from_utf8(b).unwrap()
}

/// "now", "5m", "3h", "2d" as in the old sidebar
pub fn ago(now_ms: f64, ts: f64) -> String {
    let s = ((now_ms - ts) / 1000.0).max(0.0);
    if s < 45.0 {
        "now".into()
    } else if s < 3600.0 {
        format!("{}m", (s / 60.0).round() as u64)
    } else if s < 86400.0 {
        format!("{}h", (s / 3600.0).round() as u64)
    } else {
        format!("{}d", (s / 86400.0).round() as u64)
    }
}

/// `tool` message text -> (name, short summary) for the tool cards and the activity list
pub fn tool_parts(text: &str) -> (String, String) {
    let (name, args) = match text.split_once(char::is_whitespace) {
        Some((n, a)) => (n.to_string(), a.trim_start().to_string()),
        None => (if text.is_empty() { "tool".to_string() } else { text.to_string() }, String::new()),
    };
    let sum = match serde_json::from_str::<Value>(&args) {
        Ok(Value::Object(o)) => ["command", "file_path", "path", "pattern", "url", "query", "description"].iter().find_map(|k| o.get(*k).and_then(|v| v.as_str()).map(|s| s.to_string()))
            .unwrap_or_else(|| o.iter().map(|(k, v)| format!("{k}={}", v.as_str().map(|s| s.to_string()).unwrap_or_else(|| v.to_string()).chars().take(40).collect::<String>())).collect::<Vec<_>>().join(" ")),
        _ => args.trim_start_matches(|c: char| c == '{' || c == '"' || c == ' ').to_string(),
    };
    (name, sum.split_whitespace().collect::<Vec<_>>().join(" ").chars().take(140).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn create_title_and_order() {
        let mut s = Store::default();
        let a = s.create(1000.0, 1);
        let b = s.create(1000.0, 2);
        assert_ne!(a, b);
        assert_eq!(s.active.as_deref(), Some(b.as_str()));
        s.add_msg(&a, Role::User, "Hallo Welt\nzweite Zeile", 2000.0);
        assert_eq!(s.get(&a).unwrap().title, "Hallo Welt");
        assert_eq!(s.list()[0].id, a, "newest activity first");
        s.add_msg(&a, Role::Assistant, "x", 3000.0);
        assert_eq!(s.get(&a).unwrap().title, "Hallo Welt", "title stays after the first user message");
        let t: String = "x".repeat(100);
        s.add_msg(&b, Role::User, &t, 4000.0);
        assert_eq!(s.get(&b).unwrap().title.len(), 40);
    }

    #[test]
    fn timestamps_strictly_increase() {
        let mut s = Store::default();
        let t: Vec<f64> = (0..5).map(|_| s.ts(500.0)).collect();
        assert!(t.windows(2).all(|w| w[1] > w[0]));
    }

    #[test]
    fn rename_remove_active() {
        let mut s = Store::default();
        let a = s.create(1.0, 1);
        let b = s.create(2.0, 2);
        s.rename(&a, "  Neu  ", 10.0);
        assert_eq!(s.get(&a).unwrap().title, "Neu");
        s.rename(&a, "", 11.0);
        s.rename(&a, &"y".repeat(81), 12.0);
        assert_eq!(s.get(&a).unwrap().title, "Neu");
        s.remove(&b);
        assert_eq!(s.active.as_deref(), Some(a.as_str()));
        s.remove(&a);
        assert!(s.active.is_none() && s.sessions.is_empty());
    }

    #[test]
    fn bounds() {
        let mut s = Store::default();
        let a = s.create(1.0, 1);
        for i in 0..600 {
            s.add_msg(&a, Role::Assistant, &i.to_string(), i as f64);
        }
        assert_eq!(s.get(&a).unwrap().msgs.len(), MAX_MESSAGES);
        assert_eq!(s.get(&a).unwrap().msgs[0].text, "100");
        for i in 0..250 {
            s.create(10_000.0 + i as f64, i);
        }
        assert_eq!(s.sessions.len(), MAX_SESSIONS);
        let big = "z".repeat(MAX_TEXT + 50);
        let id = s.active.clone().unwrap();
        s.add_msg(&id, Role::Assistant, &big, 1e9);
        assert_eq!(s.get(&id).unwrap().msgs.last().unwrap().text.len(), MAX_TEXT);
    }

    #[test]
    fn json_roundtrip_and_old_format() {
        let mut s = Store::default();
        let a = s.create(100.0, 5);
        s.add_msg(&a, Role::User, "frage", 200.0);
        s.add_msg(&a, Role::Tool, "Bash {\"command\":\"ls\"}", 300.0);
        let j = s.to_json();
        let r = Store::from_json(&j);
        assert_eq!(r.sessions, s.sessions.iter().cloned().map(|mut x| { x.job = None; x }).collect::<Vec<_>>());
        assert_eq!(r.active, s.active);
        // exactly what the old desk wrote
        let old = r#"{"v":1,"active":"s-1","sessions":[{"id":"s-1","title":"alt","created":1,"updated":2,"job":"j9","msgs":[{"role":"user","text":"a","ts":1},{"role":"assistant","text":"b","ts":2}]}]}"#;
        let r = Store::from_json(old);
        assert_eq!(r.sessions.len(), 1);
        assert_eq!(r.sessions[0].msgs[1].role, Role::Assistant);
        assert!(r.sessions[0].job.is_none(), "a stale job id is not resumed after a reload");
        for bad in ["", "null", "{}", "[1]", "{\"v\":2,\"sessions\":[]}", "{\"v\":1,\"sessions\":5}", "{\"v\":1,\"sessions\":[{\"id\":\"\"}]}"] {
            assert!(Store::from_json(bad).sessions.is_empty(), "{bad}");
        }
    }

    #[test]
    fn search_and_ago_and_tool() {
        let mut s = Store::default();
        let a = s.create(1.0, 1);
        let b = s.create(2.0, 2);
        s.add_msg(&a, Role::User, "Rust Plan", 10.0);
        s.add_msg(&b, Role::User, "Wetter", 20.0);
        assert_eq!(s.search("plan").len(), 1);
        assert_eq!(s.search("").len(), 2);
        assert_eq!(s.search("nichts").len(), 0);
        assert_eq!((ago(1e6, 1e6 - 10_000.0), ago(1e6, 1e6 - 600_000.0), ago(1e7, 1e7 - 7_200_000.0), ago(1e9, 1e9 - 3e8)), ("now".into(), "10m".into(), "2h".into(), "3d".into()));
        assert_eq!(tool_parts("Bash {\"command\":\"ls -la\"}"), ("Bash".into(), "ls -la".into()));
        assert_eq!(tool_parts("Read {\"file_path\":\"/x\"}").1, "/x");
        assert_eq!(tool_parts("Foo {\"a\":1}").1, "a=1");
        assert_eq!(tool_parts("Grep {\"patt").0, "Grep");
        assert_eq!(tool_parts("").0, "tool");
    }
}
