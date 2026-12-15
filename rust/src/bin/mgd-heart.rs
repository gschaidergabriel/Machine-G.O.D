//! mgd-heart run   [--state DIR] [--desk-port N] [--gui-port N] [--desk-bin PATH] [--page-dir DIR] [--gates DIR] [--interval-ms N]
//! mgd-heart check [--state DIR] [--max-age S] [--need-gui]      exit 0 only while the beat is fresh and the desk server is up
//! mgd-heart gates [--gates DIR]                                  exit 0 only when no gate of DIR/GATES.md is unmet
use mgd_rs::heart::{check, count_gates, Heart, Opts};
use std::path::PathBuf;
use std::time::Duration;

fn arg(a: &[String], name: &str) -> Option<String> {
    a.iter().position(|x| x == name).and_then(|i| a.get(i + 1)).cloned()
}

fn home() -> PathBuf {
    PathBuf::from(std::env::var("HOME").unwrap_or_else(|_| ".".into()))
}

fn state_dir(a: &[String]) -> PathBuf {
    arg(a, "--state").map(PathBuf::from).unwrap_or_else(|| PathBuf::from(std::env::var("MGD_HOME").unwrap_or_else(|_| home().join("mgd").display().to_string())).join("eos/run/heart"))
}

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let state = state_dir(&a);
    match a.first().map(String::as_str) {
        Some("run") => {
            let o = Opts {
                state,
                desk_port: arg(&a, "--desk-port").and_then(|v| v.parse().ok()).unwrap_or(8874),
                gui_port: arg(&a, "--gui-port").and_then(|v| v.parse().ok()).unwrap_or(8861),
                desk_bin: arg(&a, "--desk-bin").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("mgd-desk")),
                page_dir: arg(&a, "--page-dir").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("desk")),
                gates_dir: arg(&a, "--gates").map(PathBuf::from),
                interval: Duration::from_millis(arg(&a, "--interval-ms").and_then(|v| v.parse().ok()).unwrap_or(5000)),
            };
            eprintln!("mgd-heart: beat every {:?}, desk :{} gui :{} state {}", o.interval, o.desk_port, o.gui_port, o.state.display());
            Heart::new(o).run();
        }
        Some("check") => {
            let max = arg(&a, "--max-age").and_then(|v| v.parse().ok()).unwrap_or(15);
            match check(&state, max, a.iter().any(|x| x == "--need-gui")) {
                Ok(l) => println!("{}", l),
                Err(e) => {
                    println!("{}", e);
                    std::process::exit(1);
                }
            }
        }
        Some("gates") => {
            let d = arg(&a, "--gates").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
            let t = std::fs::read_to_string(d.join("GATES.md")).unwrap_or_default();
            let (met, unmet) = count_gates(&t);
            println!("gates met={} unmet={}", met, unmet);
            if unmet > 0 || met == 0 {
                std::process::exit(1);
            }
        }
        _ => {
            eprintln!("usage: mgd-heart run|check|gates (see source header)");
            std::process::exit(2);
        }
    }
}
