//! Integration tests: the real server against fake VM-GUI / router / adapter sockets (loopback, random ports).
use mgd_rustui::*;
use std::path::PathBuf;
use std::sync::Arc;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};

async fn free() -> u16 {
    TcpListener::bind("127.0.0.1:0").await.unwrap().local_addr().unwrap().port()
}

/// fake HTTP/1.1 upstream: handler(method, path, headers_text, body) -> (status, body). Connection: close.
async fn fake<F>(h: F) -> u16
where
    F: Fn(String, String, String, Vec<u8>) -> (u16, String) + Send + Sync + 'static,
{
    let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = l.local_addr().unwrap().port();
    let h = Arc::new(h);
    tokio::spawn(async move {
        loop {
            let Ok((mut s, _)) = l.accept().await else { return };
            let h = h.clone();
            tokio::spawn(async move {
                let mut buf = Vec::new();
                let mut tmp = [0u8; 4096];
                let split = loop {
                    let n = s.read(&mut tmp).await.unwrap_or(0);
                    if n == 0 {
                        return;
                    }
                    buf.extend_from_slice(&tmp[..n]);
                    if let Some(p) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                        break p;
                    }
                };
                let head = String::from_utf8_lossy(&buf[..split]).to_string();
                let clen: usize = head.lines().find_map(|l| l.to_ascii_lowercase().strip_prefix("content-length:").map(|v| v.trim().parse().unwrap_or(0))).unwrap_or(0);
                let mut body = buf[split + 4..].to_vec();
                while body.len() < clen {
                    let n = s.read(&mut tmp).await.unwrap_or(0);
                    if n == 0 {
                        break;
                    }
                    body.extend_from_slice(&tmp[..n]);
                }
                let mut it = head.lines().next().unwrap_or("").split(' ');
                let (m, p) = (it.next().unwrap_or("").to_string(), it.next().unwrap_or("").to_string());
                let (code, out) = h(m, p, head.clone(), body);
                let resp = format!("HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{out}", out.len());
                let _ = s.write_all(resp.as_bytes()).await;
            });
        }
    });
    port
}

struct Srv {
    port: u16,
}

async fn start(gui: u16, route: u16, adapter: u16, dir: PathBuf) -> Srv {
    start_b(gui, route, adapter, 1, dir).await
}

async fn start_b(gui: u16, route: u16, adapter: u16, bridge: u16, dir: PathBuf) -> Srv {
    let port = free().await;
    let cfg = Config { port, gui_port: gui, page_dir: dir, route_port: route, adapter_port: adapter, bridge_port: bridge, bind: "127.0.0.1".into() };
    let l = TcpListener::bind(("127.0.0.1", port)).await.unwrap();
    tokio::spawn(serve(make_state(cfg), l));
    Srv { port }
}

async fn req(port: u16, method: &str, path: &str, host: Option<&str>, extra: &str, body: &[u8]) -> (u16, String, Vec<u8>) {
    let mut s = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
    let host = host.map(|h| h.to_string()).unwrap_or_else(|| format!("127.0.0.1:{port}"));
    let r = format!("{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nContent-Length: {}\r\n{extra}\r\n", body.len());
    s.write_all(r.as_bytes()).await.unwrap();
    s.write_all(body).await.unwrap();
    let mut buf = Vec::new();
    let _ = s.read_to_end(&mut buf).await;
    let split = buf.windows(4).position(|w| w == b"\r\n\r\n").unwrap_or(buf.len().saturating_sub(4));
    let head = String::from_utf8_lossy(&buf[..split]).to_string();
    let code: u16 = head.split(' ').nth(1).and_then(|c| c.parse().ok()).unwrap_or(0);
    (code, head, buf[(split + 4).min(buf.len())..].to_vec())
}

fn nodir() -> PathBuf {
    PathBuf::from("/nonexistent-mgd-rustui")
}

#[tokio::test]
async fn health_host_guard_and_missing_page() {
    let s = start(1, 1, 1, nodir()).await;
    assert_eq!(req(s.port, "GET", "/healthz", None, "", b"").await.0, 200);
    assert_eq!(req(s.port, "GET", "/healthz", Some("evil.example:80"), "", b"").await.0, 403, "DNS rebinding guard");
    let (c, _, b) = req(s.port, "GET", "/", None, "", b"").await;
    assert_eq!(c, 503);
    assert!(String::from_utf8_lossy(&b).contains("location.reload"), "missing page = HTML that retries, never empty");
}

#[tokio::test]
async fn hostapi_whitelists_and_502() {
    let route = fake(|_, p, _, _| {
        assert_eq!(p, "/route/stats");
        (200, r#"{"totals":{"n":3,"saved_usd_est":0.1,"secret_extra":"NOPE"},"by_stage":{"omnipool":{"served":2,"prompt":"GEHEIM"}},"breakers":{"codex":{"open":true,"reopens_in_s":30}},"chain":["omnipool","codex"],"by_route":{"x":1}}"#.into())
    })
    .await;
    let adapter = fake(|_, _, _, _| (200, r#"{"ok":true,"transport":"chain","token_required":true,"token":"SECRET-TOKEN","last_error":"boom","budget_left":{"hour":18,"day":90},"ways":{"codex":{"alive":true,"ok":4,"last":"x"}}}"#.into())).await;
    let s = start(1, route, adapter, nodir()).await;
    let (c, _, b) = req(s.port, "GET", "/hostapi/route", None, "", b"").await;
    let t = String::from_utf8_lossy(&b).to_string();
    assert_eq!(c, 200);
    assert!(t.contains("\"served\":2") && t.contains("\"open\":true") && t.contains("omnipool"));
    assert!(!t.contains("NOPE") && !t.contains("GEHEIM") && !t.contains("by_route"), "{t}");
    let (c, _, b) = req(s.port, "GET", "/hostapi/chatgpt", None, "", b"").await;
    let t = String::from_utf8_lossy(&b).to_string();
    assert_eq!(c, 200);
    assert!(t.contains("\"hour\":18") && !t.contains("SECRET") && !t.contains("token") && !t.contains("boom") && !t.contains("\"last\""), "{t}");
    assert_eq!(req(s.port, "POST", "/hostapi/route", None, "", b"").await.0, 404);
    // upstreams gone
    let dead = free().await;
    let s2 = start(dead, dead, dead, nodir()).await;
    assert_eq!(req(s2.port, "GET", "/hostapi/route", None, "", b"").await.0, 502);
    assert_eq!(req(s2.port, "GET", "/hostapi/chatgpt", None, "", b"").await.0, 502);
    let (c, _, b) = req(s2.port, "GET", "/hostapi/desk", None, "", b"").await;
    assert_eq!(c, 200);
    assert!(String::from_utf8_lossy(&b).contains("\"tcp\":false"));
}

#[tokio::test]
async fn hostapi_desk_states() {
    let gui = fake(|_, p, _, _| if p == "/api/auth" { (503, r#"{"error":"Bridge did not complete initialization"}"#.into()) } else { (404, "{}".into()) }).await;
    let s = start(gui, 1, 1, nodir()).await;
    let (_, _, b) = req(s.port, "GET", "/hostapi/desk", None, "", b"").await;
    let t = String::from_utf8_lossy(&b).to_string();
    assert!(t.contains("\"tcp\":true") && t.contains("\"http\":503"), "VM starting: {t}");
}

#[tokio::test]
async fn forward_get_post_headers_and_errors() {
    let gui = fake(|m, p, head, body| {
        let low = head.to_ascii_lowercase();
        let ok_host = low.contains("host: 127.0.0.1:") && !low.contains("evil");
        (200, format!(r#"{{"m":"{m}","p":"{p}","xmgd":{},"hostok":{ok_host},"len":{}}}"#, low.contains("x-mgd: 1"), body.len()))
    })
    .await;
    let s = start(gui, 1, 1, nodir()).await;
    let (c, _, b) = req(s.port, "GET", "/api/models?x=1", None, "", b"").await;
    assert_eq!(c, 200);
    let t = String::from_utf8_lossy(&b).to_string();
    assert!(t.contains("/api/models?x=1") && t.contains("\"hostok\":true"), "{t}");
    let (c, _, b) = req(s.port, "POST", "/api/chat/send", None, "X-MGD: 1\r\n", br#"{"text":"hi"}"#).await;
    let t = String::from_utf8_lossy(&b).to_string();
    assert_eq!(c, 200);
    assert!(t.contains("\"m\":\"POST\"") && t.contains("\"xmgd\":true") && t.contains("\"len\":13"), "{t}");
    // not forwarded: unknown prefix, POST outside /api
    assert_eq!(req(s.port, "GET", "/etc/passwd", None, "", b"").await.0, 404);
    assert_eq!(req(s.port, "POST", "/static/x", None, "", b"").await.0, 404);
    // 413
    let big = vec![b'a'; MAX_BODY + 10];
    assert_eq!(req(s.port, "POST", "/api/chat/send", None, "", &big).await.0, 413);
    // upstream gone -> fast 502 JSON
    let dead = free().await;
    let s2 = start(dead, 1, 1, nodir()).await;
    let t0 = std::time::Instant::now();
    let (c, _, b) = req(s2.port, "GET", "/api/models", None, "", b"").await;
    assert_eq!(c, 502);
    assert!(String::from_utf8_lossy(&b).contains("not reachable"));
    assert!(t0.elapsed().as_secs() < 3, "502 must be fast");
}

#[tokio::test]
async fn static_files_and_traversal() {
    let d = std::env::temp_dir().join(format!("mgd-rustui-test-{}", std::process::id()));
    std::fs::create_dir_all(d.join("sub")).unwrap();
    std::fs::write(d.join("index.html"), "<meta name=p content=<!--GUI_PORT-->>").unwrap();
    std::fs::write(d.join("a.wasm"), b"\0asm").unwrap();
    std::fs::write(d.join("sub/b.js"), "1").unwrap();
    let s = start(8861, 1, 1, d.clone()).await;
    let (c, h, b) = req(s.port, "GET", "/", None, "", b"").await;
    assert_eq!(c, 200);
    assert!(String::from_utf8_lossy(&b).contains("content=8861") && h.contains("frame-ancestors"));
    let (c, h, _) = req(s.port, "GET", "/app/a.wasm", None, "", b"").await;
    assert!(c == 200 && h.to_ascii_lowercase().contains("application/wasm"));
    assert_eq!(req(s.port, "GET", "/app/sub/b.js", None, "", b"").await.0, 200);
    for bad in ["/app/../index.html", "/app/%2e%2e/index.html", "/app//etc/passwd", "/app/sub/../../x", "/app/"] {
        let c = req(s.port, "GET", bad, None, "", b"").await.0;
        assert!(c == 404, "{bad} -> {c}");
    }
    std::fs::remove_dir_all(d).ok();
}

#[tokio::test]
async fn handler_panic_is_isolated() {
    std::env::set_var("MGD_RUSTUI_TEST_ENDPOINTS", "1");
    let s = start(1, 1, 1, nodir()).await;
    let (c, _, b) = req(s.port, "GET", "/rustui/panic-test", None, "", b"").await;
    assert_eq!(c, 500);
    assert!(String::from_utf8_lossy(&b).contains("isolated"));
    for _ in 0..3 {
        assert_eq!(req(s.port, "GET", "/healthz", None, "", b"").await.0, 200, "server must survive a handler panic");
    }
    let (_, _, b) = req(s.port, "GET", "/rustui/status", None, "", b"").await;
    assert!(String::from_utf8_lossy(&b).contains("\"handler_panics\":1"));
}

/// fake guest websocket: answers 101 and echoes bytes; records whether Origin/Host were rewritten to its own address.
async fn fake_ws() -> (u16, Arc<std::sync::Mutex<String>>) {
    let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = l.local_addr().unwrap().port();
    let seen = Arc::new(std::sync::Mutex::new(String::new()));
    let seen2 = seen.clone();
    tokio::spawn(async move {
        loop {
            let Ok((mut s, _)) = l.accept().await else { return };
            let seen = seen2.clone();
            tokio::spawn(async move {
                let mut buf = Vec::new();
                let mut tmp = [0u8; 4096];
                while !buf.windows(4).any(|w| w == b"\r\n\r\n") {
                    let n = s.read(&mut tmp).await.unwrap_or(0);
                    if n == 0 {
                        return;
                    }
                    buf.extend_from_slice(&tmp[..n]);
                }
                *seen.lock().unwrap() = String::from_utf8_lossy(&buf).to_string();
                let _ = s.write_all(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: abc=\r\n\r\n").await;
                loop {
                    let n = s.read(&mut tmp).await.unwrap_or(0);
                    if n == 0 {
                        return;
                    }
                    if s.write_all(&tmp[..n]).await.is_err() {
                        return;
                    }
                }
            });
        }
    });
    (port, seen)
}

#[tokio::test]
async fn websocket_tunnel_echo_and_origin_guard() {
    let (gui, seen) = fake_ws().await;
    let s = start(gui, 1, 1, nodir()).await;
    let hs = |origin: &str| {
        format!("GET /ws?term=mg HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n{origin}\r\n", s.port)
    };
    let mut c = TcpStream::connect(("127.0.0.1", s.port)).await.unwrap();
    c.write_all(hs(&format!("Origin: http://127.0.0.1:{}\r\n", s.port)).as_bytes()).await.unwrap();
    let mut buf = vec![0u8; 1024];
    let mut got = Vec::new();
    while !got.windows(4).any(|w| w == b"\r\n\r\n") {
        let n = c.read(&mut buf).await.unwrap();
        assert!(n > 0, "tunnel closed before 101");
        got.extend_from_slice(&buf[..n]);
    }
    let head = String::from_utf8_lossy(&got).to_string();
    assert!(head.starts_with("HTTP/1.1 101"), "{head}");
    assert!(head.to_ascii_lowercase().contains("sec-websocket-accept: abc="));
    c.write_all(b"\x81\x05hello").await.unwrap();
    let mut echo = vec![0u8; 7];
    tokio::time::timeout(std::time::Duration::from_secs(3), c.read_exact(&mut echo)).await.unwrap().unwrap();
    assert_eq!(&echo, b"\x81\x05hello");
    let up = seen.lock().unwrap().to_ascii_lowercase();
    assert!(up.contains(&format!("host: 127.0.0.1:{gui}")) && up.contains(&format!("origin: http://127.0.0.1:{gui}")), "{up}");
    assert!(up.contains("sec-websocket-key: dghlihnhbxbszsbub25jzq=="));
    // cross-site websocket hijack attempt
    let mut e = TcpStream::connect(("127.0.0.1", s.port)).await.unwrap();
    e.write_all(hs("Origin: https://evil.example\r\n").as_bytes()).await.unwrap();
    let mut out = Vec::new();
    let _ = e.read_to_end(&mut out).await;
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 403"));
    // not a websocket request
    let (c2, _, _) = req(s.port, "GET", "/ws", None, "", b"").await;
    assert_eq!(c2, 400);
}

#[tokio::test]
async fn websocket_upstream_down_is_502() {
    let dead = free().await;
    let s = start(dead, 1, 1, nodir()).await;
    let mut c = TcpStream::connect(("127.0.0.1", s.port)).await.unwrap();
    c.write_all(format!("GET /ws?term=mg HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: x\r\n\r\n", s.port).as_bytes()).await.unwrap();
    let mut out = Vec::new();
    let _ = c.read_to_end(&mut out).await;
    assert!(String::from_utf8_lossy(&out).starts_with("HTTP/1.1 502"));
}

#[test]
fn pick_whitelist_unit() {
    let v: serde_json::Value = serde_json::from_str(r#"{"ok":true,"mode":"abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz","token":"x","budget_left":{"hour":1,"zzz":2},"ways":"notadict"}"#).unwrap();
    let o = pick(&v, &adapter_spec());
    assert_eq!(o["ok"], true);
    assert_eq!(o["mode"].as_str().unwrap().len(), 40);
    assert!(o.get("token").is_none() && o["budget_left"].get("zzz").is_none() && o.get("ways").is_none());
}

#[tokio::test]
async fn classic_page_is_rewritten_and_bridge_is_allowlisted() {
    let gui = fake(|_, p, _, _| if p == "/" { (200, r#"<script>const BRG=location.protocol+"//"+location.hostname+":8865";const u=location.protocol+"//"+location.hostname+":8865/chrome/open"</script>"#.into()) } else { (404, "{}".into()) }).await;
    let seen = Arc::new(std::sync::Mutex::new(Vec::<String>::new()));
    let seen2 = seen.clone();
    let bridge = fake(move |m, p, head, _| {
        seen2.lock().unwrap().push(format!("{m} {p} {}", head.to_ascii_lowercase().replace("\r\n", " | ")));
        (200, r#"{"blocked":false}"#.into())
    })
    .await;
    let s = start_b(gui, 1, 1, bridge, nodir()).await;
    let (c, _, b) = req(s.port, "GET", "/classic", None, "", b"").await;
    let t = String::from_utf8_lossy(&b).to_string();
    assert_eq!(c, 200);
    assert!(t.contains("location.host+\"/bridge\"") && t.contains("location.host+\"/bridge/chrome/open\"") && !t.contains(":8865"), "{t}");
    // GET state: forwarded with the GUI's own Origin and X-MGD added by the server
    let (c, _, b) = req(s.port, "GET", "/bridge/voice/state", None, "", b"").await;
    assert!(c == 200 && String::from_utf8_lossy(&b).contains("blocked"));
    {
        let v = seen.lock().unwrap();
        assert!(v[0].contains(&format!("origin: http://127.0.0.1:{gui}")) && v[0].contains("x-mgd: 1"), "{}", v[0]);
    }
    // POST needs X-MGD from the page
    assert_eq!(req(s.port, "POST", "/bridge/voice/block", None, "", b"{}").await.0, 404);
    assert_eq!(req(s.port, "POST", "/bridge/voice/block", None, "X-MGD: 1\r\n", br#"{"on":true}"#).await.0, 200);
    // foreign origin and unknown paths are refused, the bridge never sees them
    let before = seen.lock().unwrap().len();
    assert_eq!(req(s.port, "POST", "/bridge/chrome/open", None, "X-MGD: 1\r\nOrigin: https://evil.example\r\n", b"{}").await.0, 404);
    assert_eq!(req(s.port, "POST", "/bridge/call", None, "X-MGD: 1\r\n", b"{}").await.0, 404);
    assert_eq!(req(s.port, "GET", "/bridge/view/input", None, "", b"").await.0, 404);
    assert_eq!(req(s.port, "GET", "/bridge/popup/a1", None, "", b"").await.0, 404);
    assert_eq!(seen.lock().unwrap().len(), before);
    // bridge gone -> 502 JSON
    let s2 = start_b(gui, 1, 1, free().await, nodir()).await;
    assert_eq!(req(s2.port, "GET", "/bridge/voice/state", None, "", b"").await.0, 502);
}
