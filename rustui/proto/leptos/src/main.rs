//! Prototype A: Rust -> WASM, Leptos CSR (real DOM). Workload = streaming chat + live feed, same as the egui and plain-JS variants.
use leptos::prelude::*;
use wasm_bindgen::prelude::*;

const WORDS: [&str; 16] = ["alpha", "beta", "gamma", "denke", "Messung", "Omnipool", "Router", "stream", "token", "Rust", "fertig", "gemessen", "Pixel", "Metall", "Konsole", "Gedaechtnis"];

fn param(name: &str, d: f64) -> f64 {
    let s = web_sys::window().unwrap().location().search().unwrap_or_default();
    s.trim_start_matches('?').split('&').filter_map(|kv| kv.split_once('=')).find(|(k, _)| *k == name).and_then(|(_, v)| v.parse().ok()).unwrap_or(d)
}

fn opt() -> bool {
    param("opt", 0.0) == 1.0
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

#[component]
fn App() -> impl IntoView {
    let mut seed = 7u32;
    let old: Vec<(usize, String)> = (0..200).map(|i| (i, words(&mut seed, 45))).collect();
    let feed0: Vec<(usize, String)> = (0..500).map(|i| (i, words(&mut seed, 30))).collect();
    let text = RwSignal::new(String::new());
    let feed = RwSignal::new(feed0);
    let tps = param("tps", 50.0);
    let per = param("per", 4.0) as usize;
    let win = web_sys::window().unwrap();
    let o = opt();
    let tnode = web_sys::window().unwrap().document().unwrap().create_text_node("");
    let tn2 = tnode.clone();
    let cb = Closure::<dyn FnMut()>::new(move || {
        let mut sd = (js_sys::Date::now() as u32) ^ 0x9e37;
        let w = words(&mut sd, per);
        if o {
            tn2.append_data(&w);
            if let Some(el) = web_sys::window().unwrap().document().unwrap().get_element_by_id("chat") {
                el.set_scroll_top(el.scroll_height());
            }
        } else {
            text.update(|t| t.push_str(&w));
        }
    });
    win.set_interval_with_callback_and_timeout_and_arguments_0(cb.as_ref().unchecked_ref(), (1000.0 / tps) as i32).unwrap();
    cb.forget();
    let cb2 = Closure::<dyn FnMut()>::new(move || {
        let mut sd = js_sys::Date::now() as u32;
        feed.update(|f| {
            let n = f.last().map(|x| x.0 + 1).unwrap_or(0);
            f.push((n, words(&mut sd, 30)));
            if f.len() > 800 {
                f.remove(0);
            }
        });
    });
    win.set_interval_with_callback_and_timeout_and_arguments_0(cb2.as_ref().unchecked_ref(), 1000).unwrap();
    cb2.forget();
    let cur = NodeRef::<leptos::html::Div>::new();
    if o {
        Effect::new(move |_| {
            if let Some(el) = cur.get() {
                let _ = el.append_child(&tnode);
            }
        });
    }
    // the streaming message sticks to the bottom like the real chat
    Effect::new(move |_| {
        if o {
            return;
        }
        text.track();
        if let Some(el) = web_sys::window().unwrap().document().unwrap().get_element_by_id("chat") {
            el.set_scroll_top(el.scroll_height());
        }
    });
    view! {
        <div style="display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);height:100vh;font:14px system-ui;background:#0b0b0d;color:#ececf0">
            <div id="chat" style=if o { "overflow:auto;padding:8px;contain:strict" } else { "overflow:auto;padding:8px" }>
                {old.into_iter().map(|(i, t)| view! { <div class="m" style=move || if o { "margin:6px 0;padding:8px;border:1px solid #28282e;border-radius:10px;content-visibility:auto;contain-intrinsic-size:auto 90px" } else { "margin:6px 0;padding:8px;border:1px solid #28282e;border-radius:10px" }>{format!("#{i} ")}{t}</div> }).collect_view()}
                <div class="m" node_ref=cur style="margin:6px 0;padding:8px;border:1px solid #a72b32;border-radius:10px;white-space:pre-wrap;contain:layout paint">{move || text.get()}</div>
            </div>
            <div style=if o { "overflow:auto;padding:8px;border-left:1px solid #28282e;contain:strict" } else { "overflow:auto;padding:8px;border-left:1px solid #28282e" }>
                <For each=move || feed.get() key=|e| e.0 children=move |e| view! { <div style=if o { "margin:4px 0;font:12px monospace;content-visibility:auto;contain-intrinsic-size:auto 40px" } else { "margin:4px 0;font:12px monospace" }>{e.1}</div> } />
            </div>
        </div>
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
    mount_to_body(App);
}
