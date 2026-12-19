//! Side panel: Activity (tool calls of the session), Organs (/api/gwt/status), Systemlage (9 tiles), Konsole (classic page in an iframe).
use crate::api::{self, now_ms, sleep};
use crate::lage::{self, Tile};
use crate::store;
use crate::ui::{ctx, Ctx};
use crate::chat::Role;
use leptos::prelude::*;
use leptos::task::spawn_local;
use serde_json::Value;
use std::collections::HashMap;

const TABS: [(&str, &str); 4] = [("act", "Activity"), ("org", "Organs"), ("lage", "Systemlage"), ("con", "Konsole")];

fn visible(c: Ctx, tab: &'static str) -> bool {
    c.rp.get_untracked() && c.rp_tab.get_untracked() == tab && !api::hidden() && !c.down()
}

#[component]
pub fn SidePanel() -> impl IntoView {
    let c = ctx();
    let key = move |e: web_sys::KeyboardEvent| {
        let i = TABS.iter().position(|t| t.0 == c.rp_tab.get_untracked()).unwrap_or(0);
        let n = match e.key().as_str() {
            "ArrowRight" => (i + 1) % TABS.len(),
            "ArrowLeft" => (i + TABS.len() - 1) % TABS.len(),
            "Home" => 0,
            "End" => TABS.len() - 1,
            _ => return,
        };
        e.prevent_default();
        c.rp_tab.set(TABS[n].0);
    };
    view! {
        <aside class="rp" aria-label="Side panel">
            <div class="tabs" role="tablist" aria-label="Side panel" on:keydown=key>
                {TABS.iter().map(|(id, label)| { let id = *id; view! {
                    <button role="tab" class:on=move || c.rp_tab.get() == id aria-selected=move || (c.rp_tab.get() == id).to_string() tabindex=move || if c.rp_tab.get() == id { "0" } else { "-1" }
                        id=format!("t-{id}") on:click=move |_| c.rp_tab.set(id)>{*label}</button> } }).collect_view()}
                <button class="ib rpx" aria-label="Close side panel" on:click=move |_| c.rp.set(false)>"×"</button>
            </div>
            <div class="pane" class:on=move || c.rp_tab.get() == "act" id="p-act" role="tabpanel"><Activity /></div>
            <div class="pane" class:on=move || c.rp_tab.get() == "org" id="p-org" role="tabpanel"><Organs /></div>
            <div class="pane" class:on=move || c.rp_tab.get() == "lage" id="p-lage" role="tabpanel" lang="de"><Lage /></div>
            <div class="pane fr" class:on=move || c.rp_tab.get() == "con" id="p-con" role="tabpanel"><Console /></div>
        </aside>
    }
}

#[component]
fn Activity() -> impl IntoView {
    let c = ctx();
    let tools = move || {
        let sid = c.cur.get();
        c.store.with(|s| s.get(&sid).map(|x| x.msgs.iter().filter(|m| m.role == Role::Tool).rev().map(|m| { let (n, d) = store::tool_parts(&m.text); (n, d, m.ts) }).collect::<Vec<_>>()).unwrap_or_default())
    };
    view! {
        {move || tools().is_empty().then(|| view! { <div class="note">"No tool calls in this session yet."</div> })}
        <For each=tools key={|t: &(String, String, f64)| (t.0.clone(), t.2 as u64)} children=|(n, d, ts)| view! {
            <div class="act"><div class="h"><span class="n">{n}</span><span>{js_sys::Date::new(&wasm_bindgen::JsValue::from_f64(ts)).to_locale_time_string("de-AT").as_string().unwrap_or_default()}</span></div><div class="d">{d}</div></div> } />
    }
}

fn kv_rows(v: &Value, prefix: &str, out: &mut Vec<(bool, String, String)>) {
    if let Some(o) = v.as_object() {
        for (k, x) in o {
            if x.is_object() {
                out.push((true, format!("{prefix}{k}"), String::new()));
                kv_rows(x, "", out);
            } else {
                let s = match x {
                    Value::Array(a) => if a.is_empty() { "[]".to_string() } else { a.iter().map(|i| i.as_str().map(|s| s.to_string()).unwrap_or_else(|| i.to_string())).collect::<Vec<_>>().join(", ") },
                    Value::String(s) => s.clone(),
                    o => o.to_string(),
                };
                out.push((false, k.clone(), s));
            }
        }
    }
}

#[component]
fn Organs() -> impl IntoView {
    let c = ctx();
    let data = RwSignal::new(None::<Value>);
    let err = RwSignal::new(String::new());
    let fetch = move || {
        if !visible(c, "org") {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/gwt/status", 8000).await;
            match &d.error {
                Some(e) => err.set(e.clone()),
                None => {
                    err.set(String::new());
                    data.set(Some(d.json.clone()));
                }
            }
        });
    };
    Effect::new(move |_| {
        c.rp.track();
        c.rp_tab.track();
        c.recon.track();
        fetch();
    });
    spawn_local(async move {
        loop {
            api::psleep(10_000).await;
            fetch();
        }
    });
    view! {
        {move || (!err.get().is_empty()).then(|| view! { <div class="note">{format!("Organ status unavailable: {}", err.get())}</div> })}
        <div class="kv">
            {move || data.get().map(|d| { let mut rows = Vec::new(); kv_rows(&d, "", &mut rows);
                rows.into_iter().map(|(sec, a, b)| if sec { view! { <div class="sec">{a}</div> }.into_any() } else { view! { <div class="k">{a}</div><div class="v">{b}</div> }.into_any() }).collect_view() })}
        </div>
    }
}

async fn fetch_lage(c: Ctx, tiles: RwSignal<Vec<Tile>>, at: RwSignal<f64>, busy: StoredValue<bool, LocalStorage>, skip: StoredValue<HashMap<String, f64>, LocalStorage>, last: StoredValue<HashMap<String, Value>, LocalStorage>) {
    if busy.get_value() {
        return;
    }
    busy.set_value(true);
    let mut data = serde_json::Map::new();
    for (k, path) in lage::SOURCES.iter().chain(lage::HOST_SOURCES.iter()) {
        let now = now_ms();
        let cached = last.with_value(|l| l.get(*k).cloned());
        if skip.with_value(|s| s.get(*k).copied().unwrap_or(0.0)) > now {
            if let Some(v) = cached {
                data.insert((*k).to_string(), v);
                continue;
            }
        }
        let r = api::get(path, 8000).await;
        let v = r.as_value();
        let st = r.status;
        if r.error.is_some() && (st == 404 || (path.starts_with("/hostapi/") && (st == 502 || st == 503))) {
            skip.update_value(|s| { s.insert((*k).to_string(), now + 60_000.0); });
        } else {
            skip.update_value(|s| { s.remove(*k); });
        }
        last.update_value(|l| { l.insert((*k).to_string(), v.clone()); });
        data.insert((*k).to_string(), v);
    }
    busy.set_value(false);
    tiles.set(lage::build_tiles(&Value::Object(data)));
    at.set(now_ms());
    let _ = c;
}

#[component]
fn Lage() -> impl IntoView {
    let c = ctx();
    let tiles = RwSignal::new(Vec::<Tile>::new());
    let at = RwSignal::new(0.0f64);
    let busy = StoredValue::new_local(false);
    let skip = StoredValue::new_local(HashMap::<String, f64>::new());
    let last = StoredValue::new_local(HashMap::<String, Value>::new());
    let go = move |force: bool| {
        if !force && !visible(c, "lage") {
            return;
        }
        if force && c.down() {
            return;
        }
        spawn_local(async move { fetch_lage(c, tiles, at, busy, skip, last).await });
    };
    Effect::new(move |_| {
        c.rp.track();
        c.rp_tab.track();
        c.recon.track();
        go(false);
    });
    spawn_local(async move {
        loop {
            api::psleep(7000).await;
            go(false);
        }
    });
    let overview = move || {
        let t = tiles.get();
        if t.is_empty() {
            return ("Systemlage lädt…".to_string(), "");
        }
        let (_, n) = lage::overall(&t);
        let mut s = if n[3] > 0 { format!("{} Fehler, {} Achtung", n[3], n[2]) } else if n[2] > 0 { format!("{} Achtung", n[2]) } else { "Alles in Ordnung".to_string() };
        if n[1] > 0 {
            s.push_str(&format!(" · {} ohne Daten", n[1]));
        }
        (s, if n[3] > 0 { "var(--red)" } else if n[2] > 0 { "var(--warn)" } else { "var(--ok)" })
    };
    view! {
        <div class="lhead">
            <span class="ov" style:color=move || overview().1>{move || overview().0}</span><span class="sp"></span>
            <span>{move || { c.now.get(); if at.get() > 0.0 { format!("aktualisiert vor {} s", ((now_ms() - at.get()) / 1000.0).round().max(0.0)) } else { String::new() } }}</span>
            <button on:click=move |_| go(true)>"Jetzt prüfen"</button>
        </div>
        <div aria-busy=move || tiles.with(|t| t.is_empty()).to_string()>
            {move || tiles.with(|t| t.is_empty()).then(|| view! { <div class="ld">"Kacheln werden geladen…"</div> })}
            <For each=move || tiles.get() key={|t: &Tile| (t.id, t.level as u8, t.text.clone(), t.rows.iter().map(|r| format!("{}={}", r.0, r.1)).collect::<Vec<_>>().join(";"))} children=move |t: Tile| {
                let lv = t.level;
                view! {
                    <section class=format!("tile lv-{}", lv.css()) aria-labelledby=format!("lh-{}", t.id)>
                        <div class="th"><h3 id=format!("lh-{}", t.id)>{t.title}</h3><span class="bd">{lv.word()}</span></div>
                        <p>{t.text}</p>
                        {(!t.rows.is_empty()).then(|| view! { <details><summary>"Zahlen"</summary><div class="kv">
                            {t.rows.into_iter().map(|(a, b)| view! { <div class="k">{a}</div><div class="v">{b}</div> }).collect_view()}</div></details> })}
                    </section>
                }
            } />
        </div>
    }
}

#[component]
fn Console() -> impl IntoView {
    let c = ctx();
    let seen = RwSignal::new(false);
    Effect::new(move |_| {
        if c.rp.get() && c.rp_tab.get() == "con" {
            seen.set(true);
        }
    });
    view! {
        {move || seen.get().then(|| view! { <iframe title="Classic console" src=move || format!("/classic?r={}", c.recon.get())></iframe> })}
    }
}
