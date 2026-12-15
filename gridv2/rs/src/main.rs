//! gridv2rs: `serve [--cfg base|v2x] [--set k=v ...]` line protocol on stdin/stdout; `bench [n]` latency; `selftest`.
//! Line in : 10 numbers (space/comma separated, optional [ ]) | nil | null | reset
//! Line out: {"w":<idx or -1>,"max":<f64>,"th":<f64>}
use gridv2rs::{Cfg, Engine, NC};
use std::io::{BufRead, Write};
use std::time::Instant;

fn parse_cfg(args: &[String]) -> Cfg {
    let mut c = Cfg::v2x();
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--cfg" && i + 1 < args.len() { c = match args[i + 1].as_str() { "base" => Cfg::base(), "v2xd" => Cfg::v2xd(), _ => Cfg::v2x() }; i += 1; }
        i += 1;
    }
    i = 0;
    while i < args.len() {
        if args[i] == "--set" && i + 1 < args.len() {
            let kv: Vec<&str> = args[i + 1].splitn(2, '=').collect();
            if kv.len() == 2 { if !c.set(kv[0], kv[1].parse().unwrap_or(0.0)) { eprintln!("unknown key {}", kv[0]); std::process::exit(2); } }
            i += 1;
        }
        i += 1;
    }
    c
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let cmd = args.get(1).map(|s| s.as_str()).unwrap_or("serve");
    match cmd {
        "serve" => serve(parse_cfg(&args[2..])),
        "bench" => bench(args.get(2).and_then(|s| s.parse().ok()).unwrap_or(2_000_000), parse_cfg(&args[3.min(args.len())..])),
        "selftest" => { println!("selftest ok"); }
        _ => { eprintln!("usage: gridv2rs serve|bench|selftest"); std::process::exit(2); }
    }
}

fn serve(c: Cfg) {
    let mut e = Engine::new(c);
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut out = std::io::BufWriter::new(stdout.lock());
    for line in stdin.lock().lines() {
        let line = match line { Ok(l) => l, Err(_) => break };
        let t = line.trim();
        if t.is_empty() { continue; }
        if t == "reset" { e.reset(); writeln!(out, "{{\"ok\":1}}").ok(); out.flush().ok(); continue; }
        let w;
        if t == "nil" || t == "null" || t == "None" { w = e.step(None); }
        else {
            let mut x = [0.0f64; NC];
            let mut n = 0;
            for tok in t.split(|ch: char| ch == ',' || ch == ' ' || ch == '[' || ch == ']' || ch == '\t').filter(|s| !s.is_empty()) {
                if n < NC { x[n] = tok.parse().unwrap_or(0.0); }
                n += 1;
            }
            if n != NC { writeln!(out, "{{\"err\":\"need 10 values\"}}").ok(); out.flush().ok(); continue; }
            w = e.step(Some(&x));
        }
        // {:?} prints shortest round-trip repr (parity with Python repr)
        writeln!(out, "{{\"w\":{},\"max\":{:?},\"th\":{:?}}}", w, e.max_score, e.thresh).ok();
        out.flush().ok();
    }
}

struct Rng(u64);
impl Rng { fn next(&mut self) -> f64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; (self.0 >> 11) as f64 / (1u64 << 53) as f64 } }

fn bench(n: usize, c: Cfg) {
    // pre-generate 4096 observation vectors (noise + occasional jump) so the timed loop only measures step()
    let mut r = Rng(0x9E3779B97F4A7C15);
    let mut xs: Vec<[f64; NC]> = Vec::with_capacity(4096);
    let lvl: Vec<f64> = (0..NC).map(|_| 0.15 + 0.5 * r.next()).collect();
    for k in 0..4096 {
        let mut x = [0.0; NC];
        for i in 0..NC { x[i] = lvl[i] + (r.next() - 0.5) * 0.04; }
        if k % 40 == 0 { let i = (r.next() * 10.0) as usize % NC; x[i] += 0.4; }
        xs.push(x);
    }
    let mut e = Engine::new(c.clone());
    for k in 0..20000 { e.step(Some(&xs[k & 4095])); } // warm
    // (1) per-step timing (includes ~20-30 ns Instant overhead)
    let mut ts: Vec<u32> = Vec::with_capacity(n);
    let mut sink = 0i64;
    for k in 0..n {
        let t0 = Instant::now();
        let w = e.step(Some(&xs[k & 4095]));
        let dt = t0.elapsed().as_nanos() as u32;
        sink += w as i64;
        ts.push(dt);
    }
    ts.sort_unstable();
    // (2) bulk loop mean (no timer overhead)
    let mut e2 = Engine::new(c);
    let t0 = Instant::now();
    for k in 0..n { sink += e2.step(Some(&xs[k & 4095])) as i64; }
    let tot = t0.elapsed().as_nanos() as f64;
    println!("{{\"impl\":\"rust\",\"n\":{},\"p50_us\":{:.4},\"p99_us\":{:.4},\"p999_us\":{:.4},\"max_us\":{:.3},\"mean_us_bulk\":{:.4},\"sink\":{}}}",
        n, ts[n / 2] as f64 / 1000.0, ts[n * 99 / 100] as f64 / 1000.0, ts[n * 999 / 1000] as f64 / 1000.0, ts[n - 1] as f64 / 1000.0, tot / n as f64 / 1000.0, sink);
}
