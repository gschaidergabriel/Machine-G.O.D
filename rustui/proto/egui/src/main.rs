//! Prototype B: Rust -> WASM, egui/eframe on a canvas (immediate mode). Same workload as the Leptos and plain-JS variants.
use eframe::egui;
use wasm_bindgen::prelude::*;

const WORDS: [&str; 16] = ["alpha", "beta", "gamma", "denke", "Messung", "Omnipool", "Router", "stream", "token", "Rust", "fertig", "gemessen", "Pixel", "Metall", "Konsole", "Gedaechtnis"];

fn param(name: &str, d: f64) -> f64 {
    let s = web_sys::window().unwrap().location().search().unwrap_or_default();
    s.trim_start_matches('?').split('&').filter_map(|kv| kv.split_once('=')).find(|(k, _)| *k == name).and_then(|(_, v)| v.parse().ok()).unwrap_or(d)
}
fn words(seed: &mut u32, n: usize) -> String {
    let mut s = String::new();
    for _ in 0..n {
        *seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        s.push_str(WORDS[(*seed >> 24) as usize % WORDS.len()]);
        s.push(' ');
    }
    s
}

struct App {
    old: Vec<String>,
    feed: Vec<String>,
    text: String,
    seed: u32,
    last_tick: f64,
    last_feed: f64,
    tps: f64,
    per: usize,
}
impl App {
    fn new() -> Self {
        let mut seed = 7u32;
        let old = (0..200).map(|i| format!("#{i} {}", words(&mut seed, 45))).collect();
        let feed = (0..500).map(|_| words(&mut seed, 30)).collect();
        Self { old, feed, text: String::new(), seed, last_tick: 0.0, last_feed: 0.0, tps: param("tps", 50.0), per: param("per", 4.0) as usize }
    }
}
impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _f: &mut eframe::Frame) {
        let now = js_sys::Date::now();
        while now - self.last_tick >= 1000.0 / self.tps {
            self.last_tick = if self.last_tick == 0.0 { now } else { self.last_tick + 1000.0 / self.tps };
            let w = words(&mut self.seed, self.per);
            self.text.push_str(&w);
            if now - self.last_tick > 2000.0 { self.last_tick = now; }
        }
        if now - self.last_feed >= 1000.0 {
            self.last_feed = now;
            let w = words(&mut self.seed, 30);
            self.feed.push(w);
            if self.feed.len() > 800 { self.feed.remove(0); }
        }
        egui::SidePanel::right("feed").default_width(320.0).show(ctx, |ui| {
            egui::ScrollArea::vertical().id_salt("f").show(ui, |ui| {
                for e in &self.feed {
                    ui.add(egui::Label::new(egui::RichText::new(e).monospace().size(12.0)).wrap());
                }
            });
        });
        egui::CentralPanel::default().show(ctx, |ui| {
            egui::ScrollArea::vertical().id_salt("c").stick_to_bottom(true).show(ui, |ui| {
                for m in &self.old {
                    egui::Frame::group(ui.style()).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        ui.label(m);
                    });
                }
                egui::Frame::group(ui.style()).show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.label(&self.text);
                });
            });
        });
        ctx.request_repaint(); // streaming: keep animating, like the live chat would
    }
}

fn main() {
    std::panic::set_hook(Box::new(|info| {
        let msg = format!("{info}");
        web_sys::console::error_1(&msg.clone().into());
        let _ = js_sys::Reflect::set(&web_sys::window().unwrap(), &"__mgd_panic".into(), &msg.into());
    }));
    let crash = param("crash", 0.0);
    if crash > 0.0 {
        let cb = Closure::<dyn FnMut()>::new(|| panic!("simulated crash"));
        web_sys::window().unwrap().set_timeout_with_callback_and_timeout_and_arguments_0(cb.as_ref().unchecked_ref(), (crash * 1000.0) as i32).unwrap();
        cb.forget();
    }
    let canvas = web_sys::window().unwrap().document().unwrap().get_element_by_id("c").unwrap().dyn_into::<web_sys::HtmlCanvasElement>().unwrap();
    wasm_bindgen_futures::spawn_local(async move {
        let r = eframe::WebRunner::new().start(canvas, eframe::WebOptions::default(), Box::new(|_cc| Ok(Box::new(App::new())))).await;
        if let Err(e) = r {
            web_sys::console::error_1(&e);
        }
    });
}
