//! mgd-desk PORT GUI_PORT PAGE_DIR : serve the Machine God Desk on 127.0.0.1:PORT, forward /api/, /static/, /assets/, /omni/ to the GUI on GUI_PORT, show the GUI root at /classic/ with the skin injected.
use mgd_rs::server::{run, Cfg};
use std::path::PathBuf;

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let port = a.get(1).and_then(|s| s.parse().ok()).unwrap_or(8874u16);
    let gui = a.get(2).and_then(|s| s.parse().ok()).unwrap_or(8861u16);
    let page_dir = a.get(3).map(PathBuf::from).unwrap_or_else(|| PathBuf::from("desk"));
    let page_dir = std::fs::canonicalize(&page_dir).unwrap_or(page_dir);
    eprintln!("mgd-desk: 127.0.0.1:{} -> gui {} page {}", port, gui, page_dir.display());
    if let Err(e) = run(Cfg { port, gui, page_dir }) {
        eprintln!("mgd-desk: cannot serve on 127.0.0.1:{}: {}", port, e);
        std::process::exit(1);
    }
}
