use serde::Serialize;
use sha2::{Digest, Sha256};
use std::fmt::Write;
pub fn digest(s: &[u8]) -> String {
    Sha256::digest(s).iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}
pub fn hash<T: Serialize>(x: &T) -> Result<String, super::MroError> {
    serde_json::to_vec(x).map(|v| digest(&v)).map_err(|_| super::Reason::InvalidId.into())
}
pub fn canonical_text(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}
pub fn valid_id(s: &str) -> bool {
    !s.is_empty()
        && !unsafe_text(s)
        && s.len() <= 160
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_.:/".contains(&b))
}
pub fn unsafe_text(s: &str) -> bool {
    let l = s.to_lowercase();
    l.contains("data:image/")
        || l.contains("bearer ")
        || [
            "sk-", "gsk_", "nvapi-", "ghp_", "xoxb-", "xoxp-", "api_key", "api-key", "apikey",
            "password", "secret", "token=", "token:", "passw",
        ]
        .iter()
        .any(|p| l.contains(p))
        || s.chars().any(|c| c.is_control() && !c.is_whitespace())
}
/// Never trim a source span mid-number/word; an oversize complete quote is excluded.
pub fn excerpt(s: &str, max: usize) -> Option<String> {
    let v = canonical_text(s);
    if v.is_empty() || v.chars().count() > max || unsafe_text(&v) { None } else { Some(v) }
}
