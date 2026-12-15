//! Machine God Rust-UI server (Paket F, Phase 1).
//!
//! Replaces `bin/mgd-desk` (Python): serves the client files, forwards `/api`, `/static`, `/assets`, `/omni` and the
//! websocket `/ws` (pty bridge of the VM GUI) to the VM GUI port, and answers the read-only `/hostapi/*` extras with the
//! same whitelists as the Python desk. Loopback only, no Python/Node at run time.
//!
//! Stability design:
//! * every request runs in its own tokio task: a panic becomes a 500 for that request, never a dead server
//! * a panic storm (>= 10 in 60 s) ends the process with exit code 70, systemd (Restart=always) starts it again
//! * the systemd watchdog is only fed while a loopback self-check of `/healthz` works (hung runtime = restart)
//! * Host header guard (DNS rebinding) and Origin guard on the websocket tunnel (cross-site websocket hijack)
//! * upstream (VM) down = fast JSON 502, never a hanging request; connect errors are retried twice (nothing was sent)

use bytes::Bytes;
use http_body_util::{combinators::BoxBody, BodyExt, Empty, Full, Limited};
use hyper::body::Incoming;
use hyper::header::{HeaderName, HeaderValue};
use hyper::server::conn::http1 as server_http1;
use hyper::service::service_fn;
use hyper::{HeaderMap, Method, Request, Response, StatusCode};
use hyper_util::client::legacy::{connect::HttpConnector, Client};
use hyper_util::rt::{TokioExecutor, TokioIo};
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::convert::Infallible;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::Semaphore;

pub type BodyErr = Box<dyn std::error::Error + Send + Sync>;
pub type Body = BoxBody<Bytes, BodyErr>;
pub type Resp = Response<Body>;

pub const MAX_BODY: usize = 4 << 20;
const MAX_CONNS: usize = 512;
const MAX_TUNNELS: usize = 32;
const STORM_N: usize = 10;
const STORM_WINDOW: Duration = Duration::from_secs(60);

#[derive(Clone, Debug)]
pub struct Config {
    pub port: u16,
    pub gui_port: u16,
    pub page_dir: PathBuf,
    pub route_port: u16,
    pub adapter_port: u16,
    pub bridge_port: u16,
    pub bind: String,
}

impl Config {
    pub fn hosts(&self) -> [String; 2] {
        [format!("127.0.0.1:{}", self.port), format!("localhost:{}", self.port)]
    }
}

#[derive(Default)]
pub struct Stats {
    pub requests: AtomicU64,
    pub errors_5xx: AtomicU64,
    pub upstream_fail: AtomicU64,
    pub handler_panics: AtomicU64,
    pub conns: AtomicUsize,
    pub tunnels: AtomicUsize,
    pub tunnels_total: AtomicU64,
    pub slow_requests: AtomicU64,
}

pub struct State {
    pub cfg: Config,
    pub client: Client<HttpConnector, Full<Bytes>>,
    pub stats: Stats,
    pub started: Instant,
}

// ---------------------------------------------------------------------------------------------------- logging + panics

pub fn log(level: &str, msg: &str) {
    let t = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    eprintln!("{t} {level} {msg}");
}

static PANICS: AtomicU64 = AtomicU64::new(0);
static PANIC_TIMES: OnceLock<Mutex<VecDeque<Instant>>> = OnceLock::new();

pub fn panic_count() -> u64 {
    PANICS.load(Relaxed)
}

/// Count and log every panic; a storm ends the process (systemd restarts it) instead of limping on.
pub fn install_panic_hook() {
    PANIC_TIMES.get_or_init(|| Mutex::new(VecDeque::new()));
    std::panic::set_hook(Box::new(|info| {
        PANICS.fetch_add(1, Relaxed);
        log("PANIC", &format!("{info}"));
        if let Some(m) = PANIC_TIMES.get() {
            if let Ok(mut q) = m.lock() {
                let now = Instant::now();
                q.push_back(now);
                while q.front().map_or(false, |t| now.duration_since(*t) > STORM_WINDOW) {
                    q.pop_front();
                }
                if q.len() >= STORM_N {
                    log("FATAL", "panic storm, exiting for a clean restart");
                    std::process::exit(70);
                }
            }
        }
    }));
}

// ---------------------------------------------------------------------------------------------------- small helpers

fn full(b: impl Into<Bytes>) -> Body {
    Full::new(b.into()).map_err(|e: Infallible| match e {}).boxed()
}

fn empty() -> Body {
    Empty::<Bytes>::new().map_err(|e: Infallible| match e {}).boxed()
}

fn send(code: u16, body: impl Into<Bytes>, ctype: &str) -> Resp {
    Response::builder()
        .status(code)
        .header("Content-Type", ctype)
        .header("Cache-Control", "no-store")
        .header("X-Content-Type-Options", "nosniff")
        .body(full(body))
        .unwrap()
}

fn json_resp(code: u16, v: &Value) -> Resp {
    send(code, v.to_string(), "application/json")
}

const HOP: [&str; 10] = [
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
];

fn is_hop(name: &str) -> bool {
    HOP.contains(&name.to_ascii_lowercase().as_str())
}

fn rss_kb() -> u64 {
    // /proc/self/statm: size resident ... in pages
    std::fs::read_to_string("/proc/self/statm")
        .ok()
        .and_then(|s| s.split_whitespace().nth(1).and_then(|x| x.parse::<u64>().ok()))
        .map(|p| p * 4)
        .unwrap_or(0)
}

// ---------------------------------------------------------------------------------------------------- whitelist (port of _pick)

pub enum Spec {
    Scalar,
    List,
    Map(Vec<(&'static str, Spec)>),
}

/// Whitelist copy: numbers/bools as they are, strings cut to 40 chars, lists of short words (8 x 20 chars), everything else dropped.
pub fn pick(d: &Value, spec: &[(&'static str, Spec)]) -> Value {
    let mut out = serde_json::Map::new();
    let Some(obj) = d.as_object() else { return Value::Object(out) };
    for (k, sub) in spec {
        let Some(v) = obj.get(*k) else { continue };
        match sub {
            Spec::Map(inner) => {
                if v.is_object() {
                    out.insert((*k).into(), pick(v, inner));
                }
            }
            Spec::List => {
                if let Some(a) = v.as_array() {
                    let items: Vec<Value> = a.iter().take(8).map(|x| Value::String(word20(x))).collect();
                    out.insert((*k).into(), Value::Array(items));
                }
            }
            Spec::Scalar => match v {
                Value::Bool(_) | Value::Number(_) => {
                    out.insert((*k).into(), v.clone());
                }
                Value::String(s) => {
                    out.insert((*k).into(), Value::String(s.chars().take(40).collect()));
                }
                _ => {}
            },
        }
    }
    Value::Object(out)
}

fn word20(x: &Value) -> String {
    let s = match x {
        Value::String(s) => s.clone(),
        other => other.to_string(),
    };
    s.chars().take(20).collect()
}

fn stage() -> Vec<(&'static str, Spec)> {
    ["served", "fail", "skipped", "tin", "tout", "saved_usd_est"].iter().map(|k| (*k, Spec::Scalar)).collect()
}

pub fn route_spec() -> Vec<(&'static str, Spec)> {
    vec![
        ("totals", Spec::Map(["n", "free", "claude", "cache", "escalated", "gate_fail", "saved_usd_est", "since"].iter().map(|k| (*k, Spec::Scalar)).collect())),
        ("by_stage", Spec::Map(["omnipool", "codex", "claude", "smallh"].iter().map(|k| (*k, Spec::Map(stage()))).collect())),
        (
            "breakers",
            Spec::Map(["omnipool", "codex"].iter().map(|k| (*k, Spec::Map(["open", "reopens_in_s", "fails_in_a_row"].iter().map(|x| (*x, Spec::Scalar)).collect()))).collect()),
        ),
        ("chain", Spec::List),
        ("codex_configured", Spec::Scalar),
    ]
}

pub fn adapter_spec() -> Vec<(&'static str, Spec)> {
    let way = || Spec::Map(["alive", "breaker_s", "fallback_used", "ok", "fail", "skipped"].iter().map(|k| (*k, Spec::Scalar)).collect());
    vec![
        ("ok", Spec::Scalar),
        ("off", Spec::Scalar),
        ("transport", Spec::Scalar),
        ("runner_alive", Spec::Scalar),
        ("mode", Spec::Scalar),
        ("primary", Spec::Scalar),
        ("fallback_used", Spec::Scalar),
        ("ways", Spec::Map(vec![("codex", way()), ("spool", way())])),
        ("budget_left", Spec::Map(vec![("hour", Spec::Scalar), ("day", Spec::Scalar)])),
        ("limits", Spec::Map(vec![("per_hour", Spec::Scalar), ("per_day", Spec::Scalar)])),
    ]
}

// ---------------------------------------------------------------------------------------------------- loopback probes

/// GET http://127.0.0.1:port/path -> JSON object or None (any failure). Loopback only, fixed path chosen by the caller.
async fn loopback_json(port: u16, path: &str) -> Option<Value> {
    let fut = async {
        let mut s = TcpStream::connect(("127.0.0.1", port)).await.ok()?;
        let req = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\nAccept: application/json\r\n\r\n");
        s.write_all(req.as_bytes()).await.ok()?;
        let mut buf = Vec::with_capacity(8192);
        let mut chunk = [0u8; 8192];
        while buf.len() < 65536 + 8192 {
            let n = s.read(&mut chunk).await.ok()?;
            if n == 0 {
                break;
            }
            buf.extend_from_slice(&chunk[..n]);
        }
        let split = buf.windows(4).position(|w| w == b"\r\n\r\n")?;
        let head = String::from_utf8_lossy(&buf[..split]).to_string();
        if !head.starts_with("HTTP/1.1 200") && !head.starts_with("HTTP/1.0 200") {
            return None;
        }
        let mut body = buf[split + 4..].to_vec();
        if head.to_ascii_lowercase().contains("transfer-encoding: chunked") {
            body = dechunk(&body)?;
        }
        let v: Value = serde_json::from_slice(&body).ok()?;
        if v.is_object() {
            Some(v)
        } else {
            None
        }
    };
    tokio::time::timeout(Duration::from_millis(2500), fut).await.ok().flatten()
}

fn dechunk(b: &[u8]) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    let mut i = 0;
    loop {
        let eol = b[i..].windows(2).position(|w| w == b"\r\n")? + i;
        let n = usize::from_str_radix(std::str::from_utf8(&b[i..eol]).ok()?.split(';').next()?.trim(), 16).ok()?;
        i = eol + 2;
        if n == 0 {
            return Some(out);
        }
        out.extend_from_slice(b.get(i..i + n)?);
        i += n + 2;
    }
}

async fn gui_probe(st: &State) -> Value {
    let port = st.cfg.gui_port;
    let mut out = json!({"tcp": false, "http": 0});
    let tcp = tokio::time::timeout(Duration::from_secs(1), TcpStream::connect(("127.0.0.1", port))).await;
    if !matches!(tcp, Ok(Ok(_))) {
        return out;
    }
    out["tcp"] = json!(true);
    let fut = async {
        let mut s = TcpStream::connect(("127.0.0.1", port)).await.ok()?;
        let req = format!("GET /api/auth HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
        s.write_all(req.as_bytes()).await.ok()?;
        let mut buf = [0u8; 64];
        let n = s.read(&mut buf).await.ok()?;
        let line = String::from_utf8_lossy(&buf[..n]).to_string();
        line.split_whitespace().nth(1)?.parse::<u16>().ok()
    };
    if let Ok(Some(code)) = tokio::time::timeout(Duration::from_millis(2500), fut).await {
        out["http"] = json!(code);
    }
    out
}

// ---------------------------------------------------------------------------------------------------- static files

fn mime(p: &Path) -> &'static str {
    match p.extension().and_then(|e| e.to_str()).unwrap_or("") {
        "html" => "text/html; charset=utf-8",
        "js" | "mjs" => "application/javascript",
        "wasm" => "application/wasm",
        "css" => "text/css",
        "json" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "ico" => "image/x-icon",
        "ttf" => "font/ttf",
        "woff2" => "font/woff2",
        "txt" => "text/plain; charset=utf-8",
        _ => "application/octet-stream",
    }
}

const FALLBACK: &str = "<!doctype html><meta charset=utf-8><title>Machine God</title><body style='background:#0b0b0d;color:#ececf0;font:16px system-ui;padding:2em'>\
<h2>Machine God Rust-UI: Seite fehlt</h2><p>Die Datei index.html wurde im Seitenordner nicht gefunden (Client noch nicht gebaut?).</p>\
<script>setTimeout(function(){location.reload()},4000)</script>";

async fn page(st: &State, head: bool) -> Resp {
    match tokio::fs::read(st.cfg.page_dir.join("index.html")).await {
        Ok(b) => {
            let s = String::from_utf8_lossy(&b).replace("<!--GUI_PORT-->", &st.cfg.gui_port.to_string());
            let mut r = send(200, if head { String::new() } else { s }, "text/html; charset=utf-8");
            r.headers_mut().insert("Content-Security-Policy", HeaderValue::from_static("frame-ancestors 'none'"));
            r
        }
        Err(_) => send(503, FALLBACK, "text/html; charset=utf-8"),
    }
}

/// /app/<rel> -> page_dir/<rel>; only plain relative components, never outside page_dir.
async fn static_file(st: &State, rel: &str, head: bool) -> Resp {
    let rel = rel.trim_start_matches('/');
    let p = Path::new(rel);
    if rel.is_empty() || p.components().any(|c| !matches!(c, Component::Normal(_))) || rel.contains('\0') || rel.contains('\\') {
        return send(404, "not found", "text/plain; charset=utf-8");
    }
    let full_path = st.cfg.page_dir.join(p);
    match tokio::fs::read(&full_path).await {
        Ok(b) => {
            let mut r = send(200, if head { Vec::new() } else { b }, mime(&full_path));
            r.headers_mut().insert("Cache-Control", HeaderValue::from_static("no-cache"));
            r
        }
        Err(_) => send(404, "not found", "text/plain; charset=utf-8"),
    }
}

// ---------------------------------------------------------------------------------------------------- proxy

fn bad_gateway(st: &State, port: u16, why: &str) -> Resp {
    st.stats.upstream_fail.fetch_add(1, Relaxed);
    json_resp(502, &json!({"error": format!("Machine God GUI not reachable on port {port}: {why}")}))
}

fn forward_headers(src: &HeaderMap, gui: u16) -> HeaderMap {
    let mut h = HeaderMap::new();
    for (k, v) in src.iter() {
        if !is_hop(k.as_str()) {
            h.append(k.clone(), v.clone());
        }
    }
    h.insert("host", HeaderValue::from_str(&format!("127.0.0.1:{gui}")).unwrap());
    h
}

async fn forward(st: &Arc<State>, req: Request<Incoming>) -> Resp {
    forward_to(st, req, None).await
}

async fn forward_to(st: &Arc<State>, req: Request<Incoming>, path_override: Option<&str>) -> Resp {
    let gui = st.cfg.gui_port;
    let (parts, body) = req.into_parts();
    let bytes = match Limited::new(body, MAX_BODY).collect().await {
        Ok(c) => c.to_bytes(),
        Err(_) => return send(413, "too large", "text/plain; charset=utf-8"),
    };
    let uri: hyper::Uri = match format!("http://127.0.0.1:{gui}{}", path_override.unwrap_or_else(|| parts.uri.path_and_query().map(|p| p.as_str()).unwrap_or("/"))).parse() {
        Ok(u) => u,
        Err(_) => return send(400, "bad request", "text/plain; charset=utf-8"),
    };
    let hdrs = forward_headers(&parts.headers, gui);
    let mut last = String::from("error");
    for attempt in 0..3u32 {
        let mut rb = Request::builder().method(parts.method.clone()).uri(uri.clone());
        *rb.headers_mut().unwrap() = hdrs.clone();
        let rq = rb.body(Full::new(bytes.clone())).unwrap();
        match tokio::time::timeout(Duration::from_secs(60), st.client.request(rq)).await {
            Ok(Ok(resp)) => {
                let (rp, rbody) = resp.into_parts();
                let mut out = Response::builder().status(rp.status);
                for (k, v) in rp.headers.iter() {
                    let n = k.as_str();
                    if !is_hop(n) && n != "server" && n != "date" {
                        out = out.header(k, v);
                    }
                }
                let body: Body = rbody.map_err(|e| -> BodyErr { Box::new(e) }).boxed();
                return out.body(body).unwrap_or_else(|_| send(502, "bad upstream", "text/plain"));
            }
            Ok(Err(e)) => {
                last = if e.is_connect() { "ConnectError".into() } else { "UpstreamError".into() };
                if e.is_connect() && attempt < 2 {
                    tokio::time::sleep(Duration::from_millis(150)).await;
                    continue;
                }
                break;
            }
            Err(_) => {
                last = "TimeoutError".into();
                break;
            }
        }
    }
    bad_gateway(st, gui, &last)
}

fn origin_ok(st: &State, headers: &HeaderMap) -> bool {
    match headers.get("origin").and_then(|v| v.to_str().ok()) {
        None => true,
        Some(o) => {
            let rest = o.strip_prefix("http://").or_else(|| o.strip_prefix("https://")).unwrap_or("");
            st.cfg.hosts().iter().any(|h| h == rest)
        }
    }
}

/// /ws -> transparent websocket tunnel to the VM GUI's pty bridge. Handshake headers are forwarded (Origin is rewritten to the
/// upstream's own address because the guest compares Origin with its Host), afterwards bytes are copied both ways.
async fn ws_tunnel(st: &Arc<State>, mut req: Request<Incoming>) -> Resp {
    let gui = st.cfg.gui_port;
    if !origin_ok(st, req.headers()) {
        return json_resp(403, &json!({"error": "origin"}));
    }
    let is_ws = req.headers().get("upgrade").and_then(|v| v.to_str().ok()).map_or(false, |v| v.eq_ignore_ascii_case("websocket"));
    if !is_ws || req.method() != Method::GET {
        return json_resp(400, &json!({"error": "bad websocket request"}));
    }
    if st.stats.tunnels.load(Relaxed) >= MAX_TUNNELS {
        return json_resp(503, &json!({"error": "too many terminals"}));
    }
    let path = req.uri().path_and_query().map(|p| p.as_str().to_string()).unwrap_or_else(|| "/ws".into());
    let up_io = match tokio::time::timeout(Duration::from_secs(3), TcpStream::connect(("127.0.0.1", gui))).await {
        Ok(Ok(s)) => s,
        Ok(Err(_)) => return bad_gateway(st, gui, "ConnectError"),
        Err(_) => return bad_gateway(st, gui, "TimeoutError"),
    };
    let _ = up_io.set_nodelay(true);
    let Ok((mut sender, conn)) = hyper::client::conn::http1::handshake::<_, Empty<Bytes>>(TokioIo::new(up_io)).await else {
        return bad_gateway(st, gui, "HandshakeError");
    };
    tokio::spawn(async move {
        let _ = conn.with_upgrades().await;
    });
    let mut rb = Request::builder().method(Method::GET).uri(path);
    {
        let h = rb.headers_mut().unwrap();
        for (k, v) in req.headers().iter() {
            let n = k.as_str();
            // upgrade + connection must reach the guest for the handshake; host/origin are rewritten
            if n == "host" || n == "origin" || n == "content-length" || n == "transfer-encoding" {
                continue;
            }
            h.append(k.clone(), v.clone());
        }
        h.insert("host", HeaderValue::from_str(&format!("127.0.0.1:{gui}")).unwrap());
        if req.headers().contains_key("origin") {
            h.insert(HeaderName::from_static("origin"), HeaderValue::from_str(&format!("http://127.0.0.1:{gui}")).unwrap());
        }
    }
    let urq = rb.body(Empty::<Bytes>::new()).unwrap();
    let client_upgrade = hyper::upgrade::on(&mut req);
    let mut ures = match tokio::time::timeout(Duration::from_secs(10), sender.send_request(urq)).await {
        Ok(Ok(r)) => r,
        Ok(Err(_)) => return bad_gateway(st, gui, "UpstreamError"),
        Err(_) => return bad_gateway(st, gui, "TimeoutError"),
    };
    if ures.status() != StatusCode::SWITCHING_PROTOCOLS {
        let (p, b) = ures.into_parts();
        let bytes = b.collect().await.map(|c| c.to_bytes()).unwrap_or_default();
        let mut out = Response::builder().status(p.status);
        for (k, v) in p.headers.iter() {
            if !is_hop(k.as_str()) {
                out = out.header(k, v);
            }
        }
        return out.body(full(bytes)).unwrap();
    }
    let up_upgrade = hyper::upgrade::on(&mut ures);
    let mut out = Response::builder().status(StatusCode::SWITCHING_PROTOCOLS);
    for (k, v) in ures.headers().iter() {
        out = out.header(k, v);
    }
    let st2 = st.clone();
    st.stats.tunnels.fetch_add(1, Relaxed);
    st.stats.tunnels_total.fetch_add(1, Relaxed);
    tokio::spawn(async move {
        if let (Ok(c), Ok(u)) = (client_upgrade.await, up_upgrade.await) {
            let (mut c, mut u) = (TokioIo::new(c), TokioIo::new(u));
            let _ = tokio::io::copy_bidirectional(&mut c, &mut u).await;
        }
        st2.stats.tunnels.fetch_sub(1, Relaxed);
    });
    out.body(empty()).unwrap()
}

/// /classic -> the guest's own page (console, OmniSearch, Omni Brain, Free API, Stream, Settings) through the single port.
/// Its host-bridge address (`<host>:8865`) is rewritten to `<host>/bridge`, which this server forwards with a fixed allowlist
/// (the bridge only trusts the GUI's own Origin, which a browser page on this port cannot present).
async fn classic(st: &Arc<State>, req: Request<Incoming>) -> Resp {
    let resp = forward_to(st, req, Some("/")).await;
    if resp.status() != StatusCode::OK {
        return resp;
    }
    let (mut parts, body) = resp.into_parts();
    let bytes = match body.collect().await.map(|c| c.to_bytes()) {
        Ok(b) if b.len() <= 4 << 20 => b,
        _ => return send(502, "classic page unavailable or too large", "text/plain; charset=utf-8"),
    };
    let text = String::from_utf8_lossy(&bytes).replace("location.hostname+\":8865", "location.host+\"/bridge");
    parts.headers.remove("content-length");
    parts.headers.insert("cache-control", HeaderValue::from_static("no-store"));
    Response::from_parts(parts, full(text))
}

const BRIDGE_GET: [&str; 1] = ["/voice/state"];
const BRIDGE_POST: [&str; 4] = ["/voice/block", "/voice/popup-speak", "/voice/live", "/chrome/open"];

/// /bridge/<path> -> host bridge (port 8865), allowlisted paths only. POST needs the X-MGD header (a cross-site form cannot set it).
async fn bridge(st: &Arc<State>, req: Request<Incoming>, sub: &str) -> Resp {
    let post = req.method() == Method::POST;
    let allowed = if post { BRIDGE_POST.contains(&sub) } else { BRIDGE_GET.contains(&sub) };
    if !allowed || (post && req.headers().get("x-mgd").and_then(|v| v.to_str().ok()) != Some("1")) || !origin_ok(st, req.headers()) {
        return json_resp(404, &json!({"error": "not found"}));
    }
    let method = req.method().clone();
    let bytes = match Limited::new(req.into_body(), 65536).collect().await {
        Ok(c) => c.to_bytes(),
        Err(_) => return send(413, "too large", "text/plain; charset=utf-8"),
    };
    let port = st.cfg.bridge_port;
    let uri: hyper::Uri = format!("http://127.0.0.1:{port}{sub}").parse().unwrap();
    let rq = Request::builder()
        .method(method)
        .uri(uri)
        .header("host", format!("127.0.0.1:{port}"))
        .header("origin", format!("http://127.0.0.1:{}", st.cfg.gui_port))
        .header("x-mgd", "1")
        .header("content-type", "application/json")
        .body(Full::new(bytes))
        .unwrap();
    match tokio::time::timeout(Duration::from_secs(8), st.client.request(rq)).await {
        Ok(Ok(resp)) => {
            let (p, b) = resp.into_parts();
            let body = match b.collect().await.map(|c| c.to_bytes()) {
                Ok(x) if x.len() <= 262_144 => x,
                _ => return send(502, "bridge answer unavailable or too large", "text/plain; charset=utf-8"),
            };
            let ct = p.headers.get("content-type").and_then(|v| v.to_str().ok()).unwrap_or("application/json").to_string();
            send(p.status.as_u16(), body, &ct)
        }
        _ => json_resp(502, &json!({"error": "host bridge not reachable"})),
    }
}

// ---------------------------------------------------------------------------------------------------- routing

async fn status_json(st: &State) -> Value {
    let s = &st.stats;
    json!({
        "server": "mgd-rustui",
        "version": env!("CARGO_PKG_VERSION"),
        "uptime_s": st.started.elapsed().as_secs(),
        "rss_kb": rss_kb(),
        "requests": s.requests.load(Relaxed),
        "errors_5xx": s.errors_5xx.load(Relaxed),
        "upstream_fail": s.upstream_fail.load(Relaxed),
        "panics": panic_count(),
        "handler_panics": s.handler_panics.load(Relaxed),
        "slow_requests": s.slow_requests.load(Relaxed),
        "connections": s.conns.load(Relaxed),
        "tunnels": s.tunnels.load(Relaxed),
        "tunnels_total": s.tunnels_total.load(Relaxed),
        "gui": gui_probe(st).await,
    })
}

async fn route(st: Arc<State>, req: Request<Incoming>) -> Resp {
    let host_ok = req.headers().get("host").and_then(|v| v.to_str().ok()).map_or(false, |h| st.cfg.hosts().iter().any(|x| x == h));
    if !host_ok {
        return send(403, "bad host", "text/plain; charset=utf-8");
    }
    let path = req.uri().path().to_string();
    let m = req.method().clone();
    let get = m == Method::GET || m == Method::HEAD;
    let head = m == Method::HEAD;
    match path.as_str() {
        "/" | "/index.html" if get => return page(&st, head).await,
        "/healthz" if get => return send(200, "ok", "text/plain; charset=utf-8"),
        "/rustui/status" if get => return json_resp(200, &status_json(&st).await),
        "/rustui/panic-test" if get && std::env::var("MGD_RUSTUI_TEST_ENDPOINTS").is_ok() => panic!("test panic requested"),
        "/hostapi/desk" if get => return json_resp(200, &json!({"desk": true, "gui": gui_probe(&st).await})),
        "/hostapi/route" if get => {
            return match loopback_json(st.cfg.route_port, "/route/stats").await {
                Some(d) => json_resp(200, &pick(&d, &route_spec())),
                None => json_resp(502, &json!({"error": "router not reachable"})),
            }
        }
        "/hostapi/chatgpt" if get => {
            return match loopback_json(st.cfg.adapter_port, "/health").await {
                Some(d) => json_resp(200, &pick(&d, &adapter_spec())),
                None => json_resp(502, &json!({"error": "adapter not reachable"})),
            }
        }
        "/favicon.ico" if get => return send(204, "", "image/x-icon"),
        "/ws" => return ws_tunnel(&st, req).await,
        "/classic" | "/classic/" if get && !head => return classic(&st, req).await,
        _ => {}
    }
    if let Some(sub) = path.strip_prefix("/bridge") {
        if get || m == Method::POST {
            return bridge(&st, req, sub).await;
        }
    }
    if get {
        if let Some(rel) = path.strip_prefix("/app/") {
            return static_file(&st, rel, head).await;
        }
    }
    let fwd_get = path.starts_with("/api/") || path.starts_with("/static/") || path.starts_with("/assets/") || path == "/omni" || path.starts_with("/omni/");
    let fwd_post = path.starts_with("/api/") || path.starts_with("/omni/");
    if (get && fwd_get) || (m == Method::POST && fwd_post) {
        return forward(&st, req).await;
    }
    send(404, "not found", "text/plain; charset=utf-8")
}

async fn handle(st: Arc<State>, req: Request<Incoming>) -> Result<Resp, Infallible> {
    st.stats.requests.fetch_add(1, Relaxed);
    let t0 = Instant::now();
    let desc = format!("{} {}", req.method(), req.uri().path());
    let st2 = st.clone();
    let resp = match tokio::spawn(route(st2, req)).await {
        Ok(r) => r,
        Err(e) => {
            if e.is_panic() {
                st.stats.handler_panics.fetch_add(1, Relaxed);
            }
            json_resp(500, &json!({"error": "internal error, request isolated"}))
        }
    };
    let ms = t0.elapsed().as_millis();
    if resp.status().is_server_error() {
        st.stats.errors_5xx.fetch_add(1, Relaxed);
        if resp.status().as_u16() != 502 && resp.status().as_u16() != 503 {
            log("ERROR", &format!("{desc} -> {}", resp.status()));
        }
    }
    if ms > 2000 && !desc.contains("/ws") && !desc.contains("/api/chat/") {
        st.stats.slow_requests.fetch_add(1, Relaxed);
        log("SLOW", &format!("{desc} {ms} ms"));
    }
    Ok(resp)
}

// ---------------------------------------------------------------------------------------------------- server + watchdog

pub fn make_state(cfg: Config) -> Arc<State> {
    let mut conn = HttpConnector::new();
    conn.set_connect_timeout(Some(Duration::from_secs(3)));
    conn.set_nodelay(true);
    let client = Client::builder(TokioExecutor::new()).pool_max_idle_per_host(0).build(conn); // no keep-alive pool: after a VM restart a pooled connection to the dead guest only produces odd errors
    Arc::new(State { cfg, client, stats: Stats::default(), started: Instant::now() })
}

/// Accept loop. Never returns on its own; individual connection errors are only counted/logged.
pub async fn serve(st: Arc<State>, listener: TcpListener) {
    let sem = Arc::new(Semaphore::new(MAX_CONNS));
    loop {
        let (sock, _) = match listener.accept().await {
            Ok(x) => x,
            Err(e) => {
                log("WARN", &format!("accept: {e}"));
                tokio::time::sleep(Duration::from_millis(50)).await;
                continue;
            }
        };
        let Ok(permit) = sem.clone().try_acquire_owned() else {
            drop(sock);
            continue;
        };
        let _ = sock.set_nodelay(true);
        let st = st.clone();
        st.stats.conns.fetch_add(1, Relaxed);
        tokio::spawn(async move {
            let svc = service_fn({
                let st = st.clone();
                move |req| handle(st.clone(), req)
            });
            let conn = server_http1::Builder::new()
                .header_read_timeout(Duration::from_secs(15))
                .timer(hyper_util::rt::TokioTimer::new())
                .keep_alive(true)
                .serve_connection(TokioIo::new(sock), svc)
                .with_upgrades();
            let _ = conn.await;
            st.stats.conns.fetch_sub(1, Relaxed);
            drop(permit);
        });
    }
}

/// systemd notify without a crate: datagram to $NOTIFY_SOCKET (plain path or @abstract).
pub fn sd_notify(msg: &str) {
    use std::os::unix::net::UnixDatagram;
    let Ok(p) = std::env::var("NOTIFY_SOCKET") else { return };
    let Ok(s) = UnixDatagram::unbound() else { return };
    if let Some(name) = p.strip_prefix('@') {
        use std::os::linux::net::SocketAddrExt;
        if let Ok(a) = std::os::unix::net::SocketAddr::from_abstract_name(name.as_bytes()) {
            let _ = s.send_to_addr(msg.as_bytes(), &a);
        }
    } else {
        let _ = s.send_to(msg.as_bytes(), p);
    }
}

/// Feeds the systemd watchdog only while the server answers its own /healthz (hung runtime or dead accept loop = no ping = restart).
pub async fn watchdog(port: u16) {
    let usec: u64 = std::env::var("WATCHDOG_USEC").ok().and_then(|v| v.parse().ok()).unwrap_or(0);
    if usec == 0 {
        return;
    }
    let period = Duration::from_micros(usec / 2);
    loop {
        tokio::time::sleep(period).await;
        let ok = tokio::time::timeout(Duration::from_secs(3), async {
            let mut s = TcpStream::connect(("127.0.0.1", port)).await.ok()?;
            let req = format!("GET /healthz HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
            s.write_all(req.as_bytes()).await.ok()?;
            let mut b = [0u8; 32];
            let n = s.read(&mut b).await.ok()?;
            if String::from_utf8_lossy(&b[..n]).contains(" 200 ") {
                Some(())
            } else {
                None
            }
        })
        .await
        .ok()
        .flatten()
        .is_some();
        if ok {
            sd_notify("WATCHDOG=1");
        } else {
            log("WARN", "self-check failed, watchdog not fed");
        }
    }
}
