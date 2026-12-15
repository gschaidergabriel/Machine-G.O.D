//! mgd-rustui PORT GUI_PORT PAGE_DIR   (same positional arguments as bin/mgd-desk, so a flag can switch between them)
//! Environment: MGD_ROUTE_PORT (8798), MGD_CHATGPT_PORT (18871), MGD_RUSTUI_BIND (127.0.0.1)
use mgd_rustui::*;
use std::path::PathBuf;
use std::time::Duration;

fn main() {
    install_panic_hook();
    let a: Vec<String> = std::env::args().collect();
    let num = |i: usize, d: u16| a.get(i).and_then(|v| v.parse().ok()).unwrap_or(d);
    let env_num = |k: &str, d: u16| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let cfg = Config {
        port: num(1, 8868),
        gui_port: num(2, 8861),
        page_dir: a.get(3).map(PathBuf::from).unwrap_or_else(|| PathBuf::from("rustui/dist")),
        route_port: env_num("MGD_ROUTE_PORT", 8798),
        adapter_port: env_num("MGD_CHATGPT_PORT", 18871),
        bridge_port: env_num("MGD_BRIDGE_PORT", 8865),
        bind: std::env::var("MGD_RUSTUI_BIND").unwrap_or_else(|_| "127.0.0.1".into()),
    };
    if cfg.bind != "127.0.0.1" && cfg.bind != "::1" {
        eprintln!("refusing non-loopback bind {}", cfg.bind);
        std::process::exit(2);
    }
    if cfg.port == 8867 && std::env::var("MGD_RUSTUI_ALLOW_PROD_PORT").is_err() {
        eprintln!("port 8867 is the production desk port; set MGD_RUSTUI_ALLOW_PROD_PORT=1 for the cut-over");
        std::process::exit(2);
    }
    let rt = tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build().expect("runtime");
    rt.block_on(async move {
        let listener = match tokio::net::TcpListener::bind((cfg.bind.as_str(), cfg.port)).await {
            Ok(l) => l,
            Err(e) => {
                log("FATAL", &format!("bind {}:{}: {e}", cfg.bind, cfg.port));
                std::process::exit(1);
            }
        };
        log("INFO", &format!("mgd-rustui {} on {}:{} -> GUI {} pages {}", env!("CARGO_PKG_VERSION"), cfg.bind, cfg.port, cfg.gui_port, cfg.page_dir.display()));
        let st = make_state(cfg.clone());
        tokio::spawn(watchdog(cfg.port));
        sd_notify("READY=1");
        tokio::select! {
            _ = serve(st, listener) => {}
            _ = shutdown_signal() => {
                log("INFO", "signal, shutting down");
                tokio::time::sleep(Duration::from_millis(300)).await;
            }
        }
    });
}

async fn shutdown_signal() {
    use tokio::signal::unix::{signal, SignalKind};
    let mut term = signal(SignalKind::terminate()).expect("sigterm");
    let mut int = signal(SignalKind::interrupt()).expect("sigint");
    tokio::select! { _ = term.recv() => {}, _ = int.recv() => {} }
}
