//! Chat run logic (port of the poll/finish rules in desk/src/app.js): which poll answers end a run, how connection trouble
//! is retried, how events fold into messages. Pure functions, tested natively.
use crate::conn::{human_error, next_delay, Kind};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Role {
    User,
    Assistant,
    Tool,
    Error,
}

#[derive(Clone, PartialEq, Debug)]
pub struct Msg {
    pub role: Role,
    pub text: String,
    pub ts: f64,
}

impl Msg {
    pub fn new(role: Role, text: impl Into<String>) -> Msg {
        Msg { role, text: text.into(), ts: 0.0 }
    }
}

impl Role {
    pub fn name(self) -> &'static str {
        match self {
            Role::User => "user",
            Role::Assistant => "assistant",
            Role::Tool => "tool",
            Role::Error => "error",
        }
    }
    pub fn parse(s: &str) -> Role {
        match s {
            "user" => Role::User,
            "tool" => Role::Tool,
            "error" => Role::Error,
            _ => Role::Assistant,
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase {
    Idle,
    Sending,
    Working,
    Reconnecting,
    Stopping,
}

pub const MAX_OUTAGE_MS: f64 = 180_000.0;
const GONE: &str = "Der Lauf ist nicht mehr da (die VM wurde vermutlich neu gestartet). Nachricht erneut senden.";

fn unknown_job(raw: &str) -> bool {
    let l = raw.to_lowercase();
    l.contains("unknown job") || l.contains("not found") || l.contains("no such")
}

#[derive(Clone, PartialEq, Debug)]
pub enum PollAction {
    /// run is over (message = error text to show, None = clean end)
    Finish(Option<String>),
    /// ask again after this many ms
    Retry(u32),
}

/// What to do after a poll request failed. `down_since` = ms timestamp of the first failure in this outage (0 = none yet).
pub fn on_poll_error(kind: Kind, status: u16, raw: &str, human: &str, net_fails: u32, down_since: f64, now: f64, fails: u32) -> PollAction {
    if matches!(kind, Kind::Net | Kind::Timeout | Kind::Vm) {
        if unknown_job(raw) {
            return PollAction::Finish(Some(GONE.into()));
        }
        if down_since > 0.0 && now - down_since > MAX_OUTAGE_MS {
            return PollAction::Finish(Some(format!("Die Verbindung war über 3 Minuten weg, der Lauf ging verloren. {human}")));
        }
        return PollAction::Retry(next_delay(net_fails.max(1), 0));
    }
    if status == 404 || unknown_job(if raw.is_empty() { human } else { raw }) {
        return PollAction::Finish(Some(GONE.into()));
    }
    if fails > 8 {
        return PollAction::Finish(Some(format!("Der Lauf ist verloren: {human}")));
    }
    PollAction::Retry(1500)
}

/// poll answer `state`/`done` -> is the run over
pub fn run_over(done: bool, state: &str) -> bool {
    done || matches!(state, "done" | "cancelled" | "error" | "timeout")
}

/// text for the end state (None = nothing to show)
pub fn end_message(state: &str, detail: &str) -> Option<String> {
    match state {
        "error" => Some(if detail.is_empty() { "The run failed.".into() } else { format!("The run failed: {}", human_error(detail, 0, Kind::Http)) }),
        "timeout" => Some("The run hit the time limit (15 min).".into()),
        _ => None,
    }
}

fn squash(s: &str) -> String {
    s.split_whitespace().collect()
}

/// the final `result` event repeats the last text block: show it only when it is new
pub fn result_is_new(last: Option<&Msg>, text: &str) -> bool {
    !matches!(last, Some(m) if m.role == Role::Assistant && squash(&m.text) == squash(text))
}

/// the guest harness' startup hiccup becomes a friendly line (and the caller schedules one automatic retry)
pub fn startup_hiccup(text: &str) -> bool {
    let l = text.to_lowercase();
    l.contains("agent bridge did not initiali") || l.contains("harness exited (code 22)")
}

/// keep the transcript bounded (the real store keeps 500 messages / 200000 chars per message)
pub fn trim(msgs: &mut Vec<Msg>, max: usize) {
    if msgs.len() > max {
        let cut = msgs.len() - max;
        msgs.drain(..cut);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn net_trouble_retries_with_backoff_then_gives_up_after_3_min() {
        let a = on_poll_error(Kind::Net, 0, "", "weg", 1, 1000.0, 2000.0, 0);
        assert_eq!(a, PollAction::Retry(1500));
        let a = on_poll_error(Kind::Vm, 502, "", "weg", 4, 1000.0, 5000.0, 0);
        assert_eq!(a, PollAction::Retry(12000));
        match on_poll_error(Kind::Net, 0, "", "weg", 9, 1000.0, 1000.0 + MAX_OUTAGE_MS + 1.0, 0) {
            PollAction::Finish(Some(t)) => assert!(t.contains("3 Minuten")),
            x => panic!("{x:?}"),
        }
    }

    #[test]
    fn unknown_job_ends_the_run_at_once() {
        for k in [Kind::Net, Kind::Http] {
            match on_poll_error(k, 404, "unknown job", "x", 1, 0.0, 0.0, 0) {
                PollAction::Finish(Some(t)) => assert!(t.contains("nicht mehr da")),
                x => panic!("{x:?}"),
            }
        }
    }

    #[test]
    fn http_errors_retry_eight_times() {
        assert_eq!(on_poll_error(Kind::Http, 500, "boom", "boom", 0, 0.0, 0.0, 3), PollAction::Retry(1500));
        assert!(matches!(on_poll_error(Kind::Http, 500, "boom", "boom", 0, 0.0, 0.0, 9), PollAction::Finish(Some(_))));
    }

    #[test]
    fn end_states() {
        assert!(run_over(true, "") && run_over(false, "cancelled") && run_over(false, "error") && !run_over(false, "running"));
        assert_eq!(end_message("done", ""), None);
        assert!(end_message("error", "kaputt").unwrap().contains("kaputt"));
        assert!(end_message("timeout", "").unwrap().contains("15 min"));
    }

    #[test]
    fn result_dedupe_ignores_whitespace() {
        let last = Msg::new(Role::Assistant, "Hallo  Welt\n");
        assert!(!result_is_new(Some(&last), "Hallo Welt"));
        assert!(result_is_new(Some(&last), "Hallo Mond"));
        assert!(result_is_new(None, "x"));
        let tool = Msg::new(Role::Tool, "Hallo Welt");
        assert!(result_is_new(Some(&tool), "Hallo Welt"));
    }

    #[test]
    fn hiccup_and_trim() {
        assert!(startup_hiccup("Agent bridge did not initialize") && startup_hiccup("harness exited (code 22)") && !startup_hiccup("fine"));
        let mut v: Vec<Msg> = (0..10).map(|i| Msg::new(Role::User, i.to_string())).collect();
        trim(&mut v, 4);
        assert_eq!(v.len(), 4);
        assert_eq!(v[0].text, "6");
    }
}
