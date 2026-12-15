//! Consciousness stream logic (port of the stream tab: categories with counts, text filter, relative time, unread badge).
use std::collections::BTreeMap;

#[derive(Clone, PartialEq, Debug)]
pub struct Item {
    pub id: u64,
    pub ts: f64,
    pub kind: String,
    pub text: String,
    pub category: String,
}

pub const MAX_ITEMS: usize = 1000;

pub fn category(it: &Item) -> &str {
    if it.category.is_empty() {
        "thought"
    } else {
        &it.category
    }
}

pub fn matches(it: &Item, cat: &str, q: &str) -> bool {
    (cat.is_empty() || category(it) == cat) && (q.is_empty() || it.text.to_lowercase().contains(&q.to_lowercase()) || category(it).to_lowercase().contains(&q.to_lowercase()))
}

/// (category, count), most frequent first, ties alphabetical
pub fn counts(items: &[Item]) -> Vec<(String, usize)> {
    let mut m: BTreeMap<String, usize> = BTreeMap::new();
    for it in items {
        *m.entry(category(it).to_string()).or_default() += 1;
    }
    let mut v: Vec<(String, usize)> = m.into_iter().collect();
    v.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    v
}

/// append new items (ids strictly increasing), keep the newest MAX_ITEMS; returns the new `last` id
pub fn ingest(items: &mut Vec<Item>, new: Vec<Item>, last: u64) -> u64 {
    let mut last = last;
    for it in new {
        if it.id > last || items.iter().all(|x| x.id != it.id) {
            last = last.max(it.id);
            items.push(it);
        }
    }
    if items.len() > MAX_ITEMS {
        let cut = items.len() - MAX_ITEMS;
        items.drain(..cut);
    }
    last
}

pub fn ago(now_s: f64, ts: f64) -> String {
    let d = (now_s - ts).max(0.0);
    if d < 60.0 {
        "just now".into()
    } else if d < 3600.0 {
        format!("{} min ago", (d / 60.0) as u64)
    } else if d < 86400.0 {
        format!("{} h ago", (d / 3600.0) as u64)
    } else {
        "older".into()
    }
}

pub fn unread_label(n: usize) -> String {
    if n > 99 {
        "99+".into()
    } else {
        n.to_string()
    }
}

/// does the (long) text need a "Show more" clip
pub fn needs_clip(text: &str) -> bool {
    text.chars().count() > 160 || text.lines().count() > 3
}

#[cfg(test)]
mod tests {
    use super::*;

    fn it(id: u64, cat: &str, text: &str) -> Item {
        Item { id, ts: 100.0, kind: "reflection".into(), text: text.into(), category: cat.into() }
    }

    #[test]
    fn filter_and_counts() {
        let v = vec![it(1, "identity_self", "ich bin"), it(2, "", "etwas"), it(3, "identity_self", "wieder"), it(4, "plan", "Rust Plan")];
        assert_eq!(counts(&v), vec![("identity_self".to_string(), 2), ("plan".to_string(), 1), ("thought".to_string(), 1)]);
        assert!(matches(&v[0], "", "") && matches(&v[0], "identity_self", "ICH") && !matches(&v[0], "plan", ""));
        assert!(matches(&v[1], "thought", "") && !matches(&v[1], "", "xyz"));
        assert_eq!(v.iter().filter(|x| matches(x, "identity_self", "")).count(), 2);
    }

    #[test]
    fn ingest_bounds_and_dedupes() {
        let mut v = Vec::new();
        let last = ingest(&mut v, (1..=1200).map(|i| it(i, "a", "x")).collect(), 0);
        assert_eq!((v.len(), last, v[0].id), (MAX_ITEMS, 1200, 201));
        let last = ingest(&mut v, vec![it(1200, "a", "dup"), it(1201, "a", "new")], last);
        assert_eq!((v.len(), last), (MAX_ITEMS, 1201));
        assert_eq!(v.last().unwrap().text, "new");
    }

    #[test]
    fn time_and_badge() {
        assert_eq!(ago(130.0, 100.0), "just now");
        assert_eq!(ago(100.0 + 600.0, 100.0), "10 min ago");
        assert_eq!(ago(100.0 + 7300.0, 100.0), "2 h ago");
        assert_eq!(ago(50.0, 100.0), "just now", "clock skew never negative");
        assert_eq!((unread_label(5), unread_label(99), unread_label(100)), ("5".into(), "99".into(), "99+".into()));
        assert!(needs_clip(&"x".repeat(161)) && needs_clip("a\nb\nc\nd") && !needs_clip("kurz"));
    }
}
