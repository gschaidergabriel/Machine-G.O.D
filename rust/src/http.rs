//! Minimal HTTP/1.1 for a loopback server: request parsing with hard limits, response writing, percent decoding.
use std::io::{self, BufRead, Read, Write};

pub const MAX_HEAD: usize = 64 * 1024;
pub const MAX_BODY: usize = 4 << 20;
const MAX_HEADERS: usize = 100;

#[derive(Debug, Clone, Default, PartialEq)]
pub struct Request {
    pub method: String,
    pub target: String,
    pub path: String,
    pub query: String,
    pub headers: Vec<(String, String)>, // names lower-cased
    pub body: Vec<u8>,
    pub keep_alive: bool,
}

impl Request {
    pub fn header(&self, name: &str) -> Option<&str> {
        let n = name.to_ascii_lowercase();
        self.headers.iter().find(|(k, _)| *k == n).map(|(_, v)| v.as_str())
    }
}

#[derive(Debug, PartialEq)]
pub enum ReadErr {
    Closed,
    Bad(u16, &'static str),
}

fn read_line<R: BufRead>(r: &mut R, budget: &mut usize) -> Result<Option<String>, ReadErr> {
    let mut buf = Vec::new();
    let n = r.by_ref().take(*budget as u64 + 1).read_until(b'\n', &mut buf).map_err(|_| ReadErr::Closed)?;
    if n == 0 {
        return Ok(None);
    }
    if n > *budget {
        return Err(ReadErr::Bad(431, "header too large"));
    }
    *budget -= n;
    while buf.last() == Some(&b'\n') || buf.last() == Some(&b'\r') {
        buf.pop();
    }
    String::from_utf8(buf).map(Some).map_err(|_| ReadErr::Bad(400, "bad header bytes"))
}

pub fn read_request<R: BufRead>(r: &mut R) -> Result<Request, ReadErr> {
    let mut budget = MAX_HEAD;
    let first = loop {
        match read_line(r, &mut budget)? {
            None => return Err(ReadErr::Closed),
            Some(l) if l.is_empty() => continue, // tolerate a stray CRLF between requests
            Some(l) => break l,
        }
    };
    let mut it = first.split(' ');
    let (method, target, ver) = match (it.next(), it.next(), it.next(), it.next()) {
        (Some(m), Some(t), Some(v), None) => (m, t, v),
        _ => return Err(ReadErr::Bad(400, "bad request line")),
    };
    if !ver.starts_with("HTTP/1.") || !target.starts_with('/') || method.is_empty() || !method.bytes().all(|b| b.is_ascii_uppercase()) {
        return Err(ReadErr::Bad(400, "bad request line"));
    }
    let mut req = Request { method: method.to_string(), target: target.to_string(), keep_alive: ver == "HTTP/1.1", ..Default::default() };
    match target.split_once('?') {
        Some((p, q)) => {
            req.path = p.to_string();
            req.query = q.to_string();
        }
        None => req.path = target.to_string(),
    }
    loop {
        let l = match read_line(r, &mut budget)? {
            None => return Err(ReadErr::Closed),
            Some(l) => l,
        };
        if l.is_empty() {
            break;
        }
        if req.headers.len() >= MAX_HEADERS {
            return Err(ReadErr::Bad(431, "too many headers"));
        }
        let (k, v) = l.split_once(':').ok_or(ReadErr::Bad(400, "bad header"))?;
        if k.is_empty() || k.bytes().any(|b| b == b' ' || b == b'\t') {
            return Err(ReadErr::Bad(400, "bad header name"));
        }
        req.headers.push((k.to_ascii_lowercase(), v.trim().to_string()));
    }
    if let Some(c) = req.header("connection") {
        let c = c.to_ascii_lowercase();
        if c.contains("close") {
            req.keep_alive = false;
        } else if c.contains("keep-alive") {
            req.keep_alive = true;
        }
    }
    if req.header("transfer-encoding").is_some() {
        return Err(ReadErr::Bad(501, "chunked request bodies are not supported"));
    }
    if let Some(cl) = req.header("content-length") {
        let n: usize = cl.parse().map_err(|_| ReadErr::Bad(400, "bad content-length"))?;
        if n > MAX_BODY {
            return Err(ReadErr::Bad(413, "too large"));
        }
        let mut body = vec![0u8; n];
        r.read_exact(&mut body).map_err(|_| ReadErr::Closed)?;
        req.body = body;
    }
    Ok(req)
}

pub fn reason(code: u16) -> &'static str {
    match code {
        200 => "OK",
        204 => "No Content",
        301 => "Moved Permanently",
        302 => "Found",
        304 => "Not Modified",
        400 => "Bad Request",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        413 => "Payload Too Large",
        431 => "Request Header Fields Too Large",
        500 => "Internal Server Error",
        501 => "Not Implemented",
        502 => "Bad Gateway",
        503 => "Service Unavailable",
        _ => "Status",
    }
}

/// Write a complete response. `head_only` sends the headers (with the real Content-Length) and no body.
pub fn respond<W: Write>(w: &mut W, code: u16, ctype: &str, extra: &[(&str, &str)], body: &[u8], head_only: bool, keep_alive: bool) -> io::Result<()> {
    let mut h = format!("HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nX-Content-Type-Options: nosniff\r\n", code, reason(code), ctype, body.len());
    if !extra.iter().any(|(k, _)| k.eq_ignore_ascii_case("cache-control")) {
        h.push_str("Cache-Control: no-store\r\n");
    }
    for (k, v) in extra {
        h.push_str(k);
        h.push_str(": ");
        h.push_str(v);
        h.push_str("\r\n");
    }
    h.push_str(if keep_alive { "Connection: keep-alive\r\n\r\n" } else { "Connection: close\r\n\r\n" });
    w.write_all(h.as_bytes())?;
    if !head_only {
        w.write_all(body)?;
    }
    w.flush()
}

/// %XX decoding; None on a malformed escape or invalid UTF-8.
pub fn percent_decode(s: &str) -> Option<String> {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' {
            let h = b.get(i + 1..i + 3)?;
            let v = u8::from_str_radix(std::str::from_utf8(h).ok()?, 16).ok()?;
            out.push(v);
            i += 3;
        } else {
            out.push(b[i]);
            i += 1;
        }
    }
    String::from_utf8(out).ok()
}

/// Flat file names only: no empty, no hidden, no separators, no NUL, no "..".
pub fn safe_name(name: &str) -> bool {
    !name.is_empty() && !name.starts_with('.') && !name.contains("..") && !name.chars().any(|c| c == '/' || c == '\\' || c == '\0')
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn parse(s: &str) -> Result<Request, ReadErr> {
        read_request(&mut Cursor::new(s.as_bytes().to_vec()))
    }

    #[test]
    fn parses_get_with_query_and_headers() {
        let r = parse("GET /api/x?a=1 HTTP/1.1\r\nHost: 127.0.0.1:8874\r\nX-MGD: 1\r\n\r\n").unwrap();
        assert_eq!((r.method.as_str(), r.path.as_str(), r.query.as_str()), ("GET", "/api/x", "a=1"));
        assert_eq!(r.header("host"), Some("127.0.0.1:8874"));
        assert_eq!(r.header("X-MGD"), Some("1"));
        assert!(r.keep_alive);
    }

    #[test]
    fn reads_post_body_and_close() {
        let r = parse("POST /api/chat/send HTTP/1.1\r\nHost: h\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello").unwrap();
        assert_eq!(r.body, b"hello");
        assert!(!r.keep_alive);
    }

    #[test]
    fn rejects_bad_input() {
        assert_eq!(parse("GET x HTTP/1.1\r\n\r\n"), Err(ReadErr::Bad(400, "bad request line")));
        assert_eq!(parse("GET / HTTP/2\r\n\r\n"), Err(ReadErr::Bad(400, "bad request line")));
        assert_eq!(parse("get / HTTP/1.1\r\n\r\n"), Err(ReadErr::Bad(400, "bad request line")));
        assert_eq!(parse("POST / HTTP/1.1\r\nContent-Length: 99999999\r\n\r\n"), Err(ReadErr::Bad(413, "too large")));
        assert_eq!(parse("POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"), Err(ReadErr::Bad(501, "chunked request bodies are not supported")));
        assert_eq!(parse("GET / HTTP/1.1\r\nBad Name: x\r\n\r\n"), Err(ReadErr::Bad(400, "bad header name")));
        assert_eq!(parse(""), Err(ReadErr::Closed));
        let big = format!("GET / HTTP/1.1\r\nX: {}\r\n\r\n", "a".repeat(MAX_HEAD + 10));
        assert_eq!(parse(&big), Err(ReadErr::Bad(431, "header too large")));
    }

    #[test]
    fn two_pipelined_requests_are_both_read() {
        let mut c = Cursor::new(b"GET /a HTTP/1.1\r\nHost: h\r\n\r\nGET /b HTTP/1.1\r\nHost: h\r\n\r\n".to_vec());
        assert_eq!(read_request(&mut c).unwrap().path, "/a");
        assert_eq!(read_request(&mut c).unwrap().path, "/b");
        assert_eq!(read_request(&mut c), Err(ReadErr::Closed));
    }

    #[test]
    fn percent_and_names() {
        assert_eq!(percent_decode("a%20b").as_deref(), Some("a b"));
        assert_eq!(percent_decode("%2e%2e%2fx").as_deref(), Some("../x"));
        assert_eq!(percent_decode("%zz"), None);
        assert_eq!(percent_decode("%ff"), None);
        for bad in ["", ".hid.png", "../x", "a/b.png", "a\\b.png", "a\0.png", "..", "a..b"] {
            assert!(!safe_name(bad), "{bad:?}");
        }
        assert!(safe_name("icon-chat.png"));
    }

    #[test]
    fn respond_sets_length_and_head_only() {
        let mut v = Vec::new();
        respond(&mut v, 200, "text/plain", &[], b"hello", true, true).unwrap();
        let s = String::from_utf8(v).unwrap();
        assert!(s.contains("Content-Length: 5\r\n") && s.ends_with("\r\n\r\n") && !s.contains("hello"));
        assert!(s.contains("Cache-Control: no-store"));
    }
}
