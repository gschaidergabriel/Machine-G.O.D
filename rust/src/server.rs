//! The Desk server: page, flat assets, skin files, proxy to the EntityOS GUI, and the classic view with the BREAKOUT skin injected.
use crate::http::{self, ReadErr, Request, MAX_BODY};
use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{Shutdown, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;

const FORWARD_GET: [&str; 4] = ["/api/", "/static/", "/assets/", "/omni/"];
const HOP: [&str; 10] = ["connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"];
const MAX_CONNS: usize = 512;
const MAX_INJECT: usize = 8 << 20;
pub const SKIN_TAGS: &str = "<link rel=\"stylesheet\" href=\"/skin/classic.css\"><script src=\"/skin/classic.js\" defer></script>";

#[derive(Clone)]
pub struct Cfg {
    pub port: u16,
    pub gui: u16,
    pub page_dir: PathBuf,
}

pub fn content_type(ext: &str) -> Option<&'static str> {
    match ext.to_ascii_lowercase().as_str() {
        "png" => Some("image/png"),
        "webp" => Some("image/webp"),
        "svg" => Some("image/svg+xml"),
        "woff2" => Some("font/woff2"),
        "jpg" => Some("image/jpeg"),
        _ => None,
    }
}

fn skin_type(ext: &str) -> Option<&'static str> {
    match ext {
        "css" => Some("text/css; charset=utf-8"),
        "js" => Some("application/javascript; charset=utf-8"),
        _ => None,
    }
}

/// Insert `tags` before </head> (else before <body, else at the start). Case-insensitive, ASCII only.
pub fn inject_head(html: &[u8], tags: &str) -> Vec<u8> {
    let lower: Vec<u8> = html.iter().map(|b| b.to_ascii_lowercase()).collect();
    let find = |needle: &[u8]| lower.windows(needle.len()).position(|w| w == needle);
    let at = find(b"</head>").or_else(|| find(b"<body")).unwrap_or(0);
    let mut out = Vec::with_capacity(html.len() + tags.len());
    out.extend_from_slice(&html[..at]);
    out.extend_from_slice(tags.as_bytes());
    out.extend_from_slice(&html[at..]);
    out
}

pub fn host_ok(host: &str, port: u16) -> bool {
    host == format!("127.0.0.1:{}", port) || host == format!("localhost:{}", port)
}

fn json_err(w: &mut impl Write, code: u16, msg: &str, head_only: bool, ka: bool) -> io::Result<()> {
    let body = format!("{{\"error\": \"{}\"}}", msg.replace('\\', "\\\\").replace('"', "\\\""));
    http::respond(w, code, "application/json", &[], body.as_bytes(), head_only, ka)
}

fn read_file(dir: &Path, name: &str) -> Option<Vec<u8>> {
    std::fs::read(dir.join(name)).ok()
}

/// Handle one request. Returns whether the connection may be reused.
pub fn handle(req: &Request, w: &mut TcpStream, cfg: &Cfg) -> io::Result<bool> {
    let head = req.method == "HEAD";
    let ka = req.keep_alive;
    if req.method != "GET" && req.method != "HEAD" && req.method != "POST" {
        http::respond(w, 405, "text/plain; charset=utf-8", &[("Allow", "GET, HEAD, POST")], b"method not allowed", head, false)?;
        return Ok(false);
    }
    if !host_ok(req.header("host").unwrap_or(""), cfg.port) {
        http::respond(w, 403, "text/plain; charset=utf-8", &[], b"bad host", head, ka)?;
        return Ok(ka);
    }
    let path = req.path.as_str();
    if req.method == "POST" {
        if path.starts_with("/api/") {
            return forward(req, w, cfg.gui, false);
        }
        http::respond(w, 404, "text/plain; charset=utf-8", &[], b"not found", false, ka)?;
        return Ok(ka);
    }
    match path {
        "/" | "/index.html" => {
            match read_file(&cfg.page_dir, "index.html") {
                Some(b) => {
                    let body = replace_bytes(&b, b"<!--GUI_PORT-->", cfg.gui.to_string().as_bytes());
                    http::respond(w, 200, "text/html; charset=utf-8", &[("Content-Security-Policy", "frame-ancestors 'none'")], &body, head, ka)?;
                }
                None => {
                    let m = format!("Machine God Desk page missing in {}", cfg.page_dir.display());
                    http::respond(w, 503, "text/plain; charset=utf-8", &[], m.as_bytes(), head, ka)?;
                }
            }
            Ok(ka)
        }
        "/healthz" => {
            http::respond(w, 200, "text/plain; charset=utf-8", &[], b"ok", head, ka)?;
            Ok(ka)
        }
        "/classic/" | "/classic" => forward(req, w, cfg.gui, true),
        _ if path.starts_with("/ui-assets/") => {
            let dir = cfg.page_dir.join("assets");
            let name = http::percent_decode(&path["/ui-assets/".len()..]);
            let hit = name.as_deref().filter(|n| http::safe_name(n)).and_then(|n| {
                let ext = Path::new(n).extension()?.to_str()?;
                Some((content_type(ext)?, read_file(&dir, n)?))
            });
            match hit {
                Some((ct, body)) => http::respond(w, 200, ct, &[("Cache-Control", "public, max-age=3600")], &body, head, ka)?,
                None => http::respond(w, 404, "text/plain; charset=utf-8", &[], b"not found", head, ka)?,
            }
            Ok(ka)
        }
        _ if path.starts_with("/skin/") => {
            let dir = cfg.page_dir.join("skin");
            let name = http::percent_decode(&path["/skin/".len()..]);
            let hit = name.as_deref().filter(|n| http::safe_name(n)).and_then(|n| {
                let ext = Path::new(n).extension()?.to_str()?;
                Some((skin_type(ext)?, read_file(&dir, n)?))
            });
            match hit {
                Some((ct, body)) => http::respond(w, 200, ct, &[], &body, head, ka)?,
                None => http::respond(w, 404, "text/plain; charset=utf-8", &[], b"not found", head, ka)?,
            }
            Ok(ka)
        }
        _ if FORWARD_GET.iter().any(|p| path.starts_with(p)) => forward(req, w, cfg.gui, false),
        _ => {
            http::respond(w, 404, "text/plain; charset=utf-8", &[], b"not found", head, ka)?;
            Ok(ka)
        }
    }
}

fn replace_bytes(hay: &[u8], from: &[u8], to: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(hay.len());
    let mut i = 0;
    while i < hay.len() {
        if hay[i..].starts_with(from) {
            out.extend_from_slice(to);
            i += from.len();
        } else {
            out.push(hay[i]);
            i += 1;
        }
    }
    out
}

struct UpHead {
    code: u16,
    headers: Vec<(String, String)>, // original-case names
}

fn read_up_head<R: BufRead>(r: &mut R) -> io::Result<UpHead> {
    let mut line = String::new();
    r.read_line(&mut line)?;
    let code = line.split_whitespace().nth(1).and_then(|c| c.parse::<u16>().ok()).ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "bad upstream status"))?;
    let mut headers = Vec::new();
    let mut total = 0usize;
    loop {
        let mut l = String::new();
        let n = r.read_line(&mut l)?;
        total += n;
        if n == 0 || total > http::MAX_HEAD {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "bad upstream head"));
        }
        let l = l.trim_end_matches(['\r', '\n']);
        if l.is_empty() {
            break;
        }
        if let Some((k, v)) = l.split_once(':') {
            headers.push((k.trim().to_string(), v.trim().to_string()));
        }
    }
    Ok(UpHead { code, headers })
}

fn uph<'a>(h: &'a UpHead, name: &str) -> Option<&'a str> {
    h.headers.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.as_str())
}

/// Proxy to the GUI. `classic` = GET of the GUI root with the skin injected into the HTML.
fn forward(req: &Request, w: &mut TcpStream, gui: u16, classic: bool) -> io::Result<bool> {
    let ka = req.keep_alive;
    let head = req.method == "HEAD";
    let addr = SocketAddr::from(([127, 0, 0, 1], gui));
    let mut up = match TcpStream::connect_timeout(&addr, Duration::from_secs(3)) {
        Ok(s) => s,
        Err(e) => {
            json_err(w, 502, &format!("Machine God GUI not reachable on port {}: {:?}", gui, e.kind()), head, ka)?;
            return Ok(ka);
        }
    };
    up.set_read_timeout(Some(Duration::from_secs(60))).ok();
    up.set_write_timeout(Some(Duration::from_secs(30))).ok();
    let target = if classic {
        if req.query.is_empty() { "/".to_string() } else { format!("/?{}", req.query) }
    } else {
        req.target.clone()
    };
    let mut h = format!("{} {} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\nAccept-Encoding: identity\r\n", req.method, target, gui);
    for (k, v) in &req.headers {
        if !HOP.contains(&k.as_str()) && k != "accept-encoding" {
            h.push_str(&format!("{}: {}\r\n", k, v));
        }
    }
    if req.method == "POST" || !req.body.is_empty() {
        h.push_str(&format!("Content-Length: {}\r\n", req.body.len()));
    }
    h.push_str("\r\n");
    if up.write_all(h.as_bytes()).and_then(|_| up.write_all(&req.body)).is_err() {
        json_err(w, 502, "Machine God GUI closed the connection", head, ka)?;
        return Ok(ka);
    }
    let mut r = BufReader::new(up);
    let uh = match read_up_head(&mut r) {
        Ok(h) => h,
        Err(_) => {
            json_err(w, 502, "Machine God GUI sent no valid answer", head, ka)?;
            return Ok(ka);
        }
    };
    let is_html = uph(&uh, "content-type").map(|c| c.to_ascii_lowercase().starts_with("text/html")).unwrap_or(false);
    let no_body = head || uh.code == 204 || uh.code == 304 || (100..200).contains(&uh.code);
    let chunked = uph(&uh, "transfer-encoding").map(|v| v.to_ascii_lowercase().contains("chunked")).unwrap_or(false);
    let clen: Option<usize> = uph(&uh, "content-length").and_then(|v| v.parse().ok());

    let mut out = format!("HTTP/1.1 {} {}\r\n", uh.code, http::reason(uh.code));
    for (k, v) in &uh.headers {
        let lk = k.to_ascii_lowercase();
        if HOP.contains(&lk.as_str()) || lk == "server" || lk == "date" || lk == "content-encoding" {
            continue;
        }
        out.push_str(&format!("{}: {}\r\n", k, v));
    }

    if classic && uh.code == 200 && is_html && !head {
        let mut body = Vec::new();
        let lim = (clen.unwrap_or(MAX_INJECT)).min(MAX_INJECT) as u64;
        r.by_ref().take(lim).read_to_end(&mut body).ok();
        let body = inject_head(&body, SKIN_TAGS);
        out.push_str(&format!("Cache-Control: no-store\r\nContent-Length: {}\r\nConnection: {}\r\n\r\n", body.len(), if ka { "keep-alive" } else { "close" }));
        w.write_all(out.as_bytes())?;
        w.write_all(&body)?;
        w.flush()?;
        return Ok(ka);
    }
    if no_body {
        match clen {
            Some(n) if !(uh.code == 204 || uh.code == 304) => out.push_str(&format!("Content-Length: {}\r\n", n)),
            _ => {}
        }
        out.push_str(&format!("Connection: {}\r\n\r\n", if ka { "keep-alive" } else { "close" }));
        w.write_all(out.as_bytes())?;
        w.flush()?;
        return Ok(ka);
    }
    if chunked {
        out.push_str("Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"); // relayed verbatim, so the framing stays valid
        w.write_all(out.as_bytes())?;
        io::copy(&mut r, w).ok();
        w.flush()?;
        return Ok(false);
    }
    if let Some(n) = clen {
        out.push_str(&format!("Content-Length: {}\r\nConnection: {}\r\n\r\n", n, if ka { "keep-alive" } else { "close" }));
        w.write_all(out.as_bytes())?;
        let copied = io::copy(&mut r.by_ref().take(n as u64), w)?;
        w.flush()?;
        return Ok(ka && copied == n as u64);
    }
    out.push_str("Connection: close\r\n\r\n");
    w.write_all(out.as_bytes())?;
    io::copy(&mut r, w).ok();
    w.flush()?;
    Ok(false)
}

fn serve_conn(stream: TcpStream, cfg: &Cfg) {
    stream.set_read_timeout(Some(Duration::from_secs(20))).ok();
    stream.set_write_timeout(Some(Duration::from_secs(60))).ok();
    stream.set_nodelay(true).ok();
    let mut w = match stream.try_clone() {
        Ok(s) => s,
        Err(_) => return,
    };
    let mut r = BufReader::new(stream);
    loop {
        match http::read_request(&mut r) {
            Ok(req) => match handle(&req, &mut w, cfg) {
                Ok(true) => continue,
                _ => break,
            },
            Err(ReadErr::Closed) => break,
            Err(ReadErr::Bad(code, msg)) => {
                http::respond(&mut w, code, "text/plain; charset=utf-8", &[], msg.as_bytes(), false, false).ok();
                break;
            }
        }
    }
    w.shutdown(Shutdown::Both).ok();
}

/// Bind and serve forever. A panic in one connection never takes the server down.
pub fn run(cfg: Cfg) -> io::Result<()> {
    let l = TcpListener::bind(("127.0.0.1", cfg.port))?;
    serve(l, cfg)
}

pub fn serve(l: TcpListener, cfg: Cfg) -> io::Result<()> {
    let cfg = Arc::new(cfg);
    let live = Arc::new(AtomicUsize::new(0));
    for s in l.incoming() {
        let s = match s {
            Ok(s) => s,
            Err(_) => {
                std::thread::sleep(Duration::from_millis(50));
                continue;
            }
        };
        if live.fetch_add(1, Ordering::SeqCst) >= MAX_CONNS {
            live.fetch_sub(1, Ordering::SeqCst);
            let mut s = s;
            http::respond(&mut s, 503, "text/plain; charset=utf-8", &[], b"busy", false, false).ok();
            continue;
        }
        let (cfg, live2) = (cfg.clone(), live.clone());
        let spawned = std::thread::Builder::new().stack_size(512 * 1024).spawn(move || {
            let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| serve_conn(s, &cfg)));
            live2.fetch_sub(1, Ordering::SeqCst);
        });
        if spawned.is_err() {
            live.fetch_sub(1, Ordering::SeqCst);
        }
    }
    Ok(())
}

#[allow(dead_code)]
const _: usize = MAX_BODY;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn injects_before_head_end_case_insensitive() {
        let o = inject_head(b"<html><HEAD><title>x</title></HEAD><body>b</body></html>", "<X/>");
        assert_eq!(String::from_utf8(o).unwrap(), "<html><HEAD><title>x</title><X/></HEAD><body>b</body></html>");
        let o = inject_head(b"<html><body>b</body>", "<X/>");
        assert_eq!(String::from_utf8(o).unwrap(), "<html><X/><body>b</body>");
        assert_eq!(inject_head(b"plain", "<X/>"), b"<X/>plain");
    }

    #[test]
    fn host_guard() {
        assert!(host_ok("127.0.0.1:8874", 8874) && host_ok("localhost:8874", 8874));
        assert!(!host_ok("evil.example:8874", 8874) && !host_ok("127.0.0.1:8875", 8874) && !host_ok("", 8874));
        assert!(!host_ok("127.0.0.1:8874.evil.com", 8874));
    }

    #[test]
    fn replaces_marker() {
        assert_eq!(replace_bytes(b"a<!--GUI_PORT-->b<!--GUI_PORT-->", b"<!--GUI_PORT-->", b"8861"), b"a8861b8861");
        assert_eq!(replace_bytes(b"", b"x", b"y"), b"");
    }

    #[test]
    fn content_types() {
        assert_eq!(content_type("PNG"), Some("image/png"));
        assert_eq!(content_type("txt"), None);
        assert_eq!(skin_type("css"), Some("text/css; charset=utf-8"));
        assert_eq!(skin_type("html"), None);
    }
}
