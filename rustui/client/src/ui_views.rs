//! Main-area views besides chat: Consciousness Stream, iframes (OmniSearch, Omni Brain), Free API.
use crate::api::{self, sleep};
use crate::stream::{self, Item};
use crate::ui::{ctx, Ctx};
use leptos::prelude::*;
use leptos::task::spawn_local;
use serde_json::{json, Value};

/// unread badge on the Stream tab: while another tab is open, ask every 30 s how many thoughts are newer than the last seen one
pub fn spawn_unread(c: Ctx) {
    spawn_local(async move {
        loop {
            if c.tab.get_untracked() != "stream" && !c.down() {
                let seen: u64 = api::ls_get("mg.stream.seen").and_then(|s| s.parse().ok()).unwrap_or(0);
                let d = api::get(&format!("/api/cdaemon/stream?kind=reflection&after={seen}&limit={}", if seen == 0 { 1 } else { 200 }), 8000).await;
                if d.ok() {
                    if seen == 0 {
                        if let Some(l) = d.json.get("last").and_then(|v| v.as_u64()) {
                            api::ls_set("mg.stream.seen", &l.to_string());
                        }
                    } else {
                        c.unread.set(d.json.get("items").and_then(|v| v.as_array()).map_or(0, |a| a.len()));
                    }
                }
            }
            api::psleep(api::ls_get("mgdrust.unread_ms").and_then(|v| v.parse().ok()).unwrap_or(30_000)).await;
        }
    });
}

fn parse_items(v: &Value) -> Vec<Item> {
    v.get("items").and_then(|a| a.as_array()).map(|a| a.iter().filter_map(|x| Some(Item {
        id: x.get("id")?.as_u64()?,
        ts: x.get("ts").and_then(|t| t.as_f64()).unwrap_or(0.0),
        kind: x.get("kind").and_then(|t| t.as_str()).unwrap_or("").to_string(),
        text: x.get("text").and_then(|t| t.as_str()).unwrap_or("").to_string(),
        category: x.get("category").and_then(|t| t.as_str()).unwrap_or("").to_string(),
    })).collect()).unwrap_or_default()
}

#[component]
pub fn Stream() -> impl IntoView {
    let c = ctx();
    let items = RwSignal::new(Vec::<Item>::new());
    let cat = RwSignal::new(String::new());
    let q = RwSignal::new(String::new());
    let paused = RwSignal::new(false);
    let last = StoredValue::new(0u64);
    let gen = StoredValue::new(0u32);
    let head = RwSignal::new(String::new());
    let active = move || c.tab.get() == "stream";
    Effect::new(move |_| {
        if !active() {
            return;
        }
        let g = gen.try_update_value(|g| { *g += 1; *g }).unwrap_or(0);
        spawn_local(async move {
            loop {
                if gen.get_value() != g || c.tab.get_untracked() != "stream" {
                    return;
                }
                if !paused.get_untracked() && !c.down() {
                    let d = api::get(&format!("/api/cdaemon/stream?kind=reflection&after={}&limit=200", last.get_value()), 8000).await;
                    if d.ok() {
                        let new = parse_items(&d.json);
                        let l = d.json.get("last").and_then(|v| v.as_u64()).unwrap_or(0).max(last.get_value());
                        let nl = items.try_update(|v| stream::ingest(v, new, last.get_value())).unwrap_or(l);
                        last.set_value(nl.max(l));
                        api::ls_set("mg.stream.seen", &last.get_value().to_string());
                        c.unread.set(0);
                    }
                    let h = api::get("/api/cdaemon", 6000).await;
                    if h.ok() {
                        let f = |k: &str| h.json.get(k).map(|v| v.to_string().trim_matches('"').to_string()).unwrap_or_default();
                        head.set(format!("frames {}   focus {}   mood {}   llm calls {}", f("frames"), f("focus"), f("mood"), f("llm_calls")));
                    }
                }
                api::psleep(3000).await;
            }
        });
    });
    // bounded DOM: only the newest `limit` matching thoughts are rendered ("Show earlier" adds 200); the store keeps up to MAX_ITEMS
    let limit = RwSignal::new(200usize);
    let matching = move || {
        let (cc, qq) = (cat.get(), q.get());
        items.with(|v| v.iter().filter(|i| stream::matches(i, &cc, &qq)).count())
    };
    let visible = move || {
        let (cc, qq, lim) = (cat.get(), q.get(), limit.get());
        let all: Vec<Item> = items.with(|v| v.iter().filter(|i| stream::matches(i, &cc, &qq)).cloned().collect());
        let skip = all.len().saturating_sub(lim);
        all.into_iter().skip(skip).collect::<Vec<_>>()
    };
    view! {
        <div class="stream">
            <div class="shead">
                <button on:click=move |_| paused.update(|p| *p = !*p)>{move || if paused.get() { "Resume" } else { "Pause" }}</button>
                <span class="mode">{move || head.get()}</span>
                <input type="search" placeholder="filter thoughts..." aria-label="filter thoughts" autocomplete="off" on:input=move |e| q.set(event_target_value(&e)) />
                <span class="mode" role="status">{move || format!("{} of {} shown", matching(), items.with(|v| v.len()))}</span>
            </div>
            <div class="chips2" role="toolbar" aria-label="thought categories">
                <button class="chip2" aria-pressed=move || cat.get().is_empty().to_string() on:click=move |_| cat.set(String::new())>{move || format!("all {}", items.with(|v| v.len()))}</button>
                {move || stream::counts(&items.get()).into_iter().map(|(k, n)| { let k2 = k.clone(); let k3 = k.clone(); view! {
                    <button class="chip2" aria-pressed=move || (cat.get() == k2).to_string() on:click=move |_| cat.set(k3.clone())>{format!("{} {n}", k.replace('_', " "))}</button> } }).collect_view()}
            </div>
            <div class="slog" role="log" aria-live="polite" aria-label="Consciousness stream">
                {move || items.with(|v| v.is_empty()).then(|| view! { <div class="note">"no thoughts yet: the daemon thinks one thought every three minutes"</div> })}
                {move || (!items.with(|v| v.is_empty()) && matching() == 0).then(|| view! { <div class="note">"no thought matches this filter"</div> })}
                {move || (matching() > limit.get()).then(|| view! { <button class="earlier" on:click=move |_| limit.update(|l| *l += 200)>{format!("Show earlier thoughts ({})", matching() - limit.get())}</button> })}
                <For each=visible key={|i: &Item| i.id} children={move |it: Item| {
                    let clip = RwSignal::new(true);
                    let needs = stream::needs_clip(&it.text);
                    let text = it.text.clone();
                    let t2 = it.text.clone();
                    let ts = it.ts;
                    let label = stream::category(&it).replace('_', " ");
                    view! {
                        <div class="bub" role="article">
                            <div class="bh"><span class="av2"></span><span class="kind">{label}</span><span class="time">{move || stream::ago(c.now.get() / 1000.0, ts)}</span>
                                <button aria-label="copy this thought" on:click=move |_| crate::ui::copy_text(c, t2.clone(), "", |_| {})>"copy"</button></div>
                            <div class="body" class:clip=move || needs && clip.get()>{text}</div>
                            {needs.then(|| view! { <button class="more" on:click=move |_| clip.update(|c| *c = !*c)>{move || if clip.get() { "Show more" } else { "Show less" }}</button> })}
                        </div>
                    }
                }} />
            </div>
        </div>
    }
}

/// guest page in an iframe (same origin through the single port); loaded on first visit, reloaded after a reconnect
#[component]
pub fn Frame(tab: &'static str, src: &'static str, title: &'static str) -> impl IntoView {
    let c = ctx();
    let seen = RwSignal::new(false);
    Effect::new(move |_| {
        if c.tab.get() == tab {
            seen.set(true);
        }
    });
    view! {
        {move || seen.get().then(|| view! { <iframe title=title src=move || format!("{src}?r={}", c.recon.get())></iframe> })}
    }
}

// ------------------------------------------------------------------------------------------------ Free API

async fn roles_act(c: Ctx, path: String, what: String, reload: RwSignal<u32>) {
    let d = api::post(&path, &json!({}), 30000).await;
    c.say(match d.error { Some(e) => format!("{what}: {e}"), None => format!("{what}: ok") });
    reload.update(|n| *n += 1);
}

#[component]
pub fn FreeApi() -> impl IntoView {
    let c = ctx();
    let data = RwSignal::new(None::<Value>);
    let route = RwSignal::new(None::<Value>);
    let err = RwSignal::new(String::new());
    let reload = RwSignal::new(0u32);
    let load = move || {
        if c.tab.get_untracked() != "roles" || c.down() || api::hidden() {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/omni/roles", 15000).await;
            match &d.error {
                Some(e) => err.set(format!("roles unavailable: {e}")),
                None => {
                    err.set(String::new());
                    data.set(Some(d.json.clone()));
                }
            }
            let g = api::get("/api/chatgpt/route", 15000).await;
            route.set(if g.ok() { Some(g.json.clone()) } else { None });
        });
    };
    Effect::new(move |_| {
        c.tab.track();
        reload.track();
        c.recon.track();
        load();
    });
    spawn_local(async move {
        loop {
            api::psleep(15_000).await;
            load();
        }
    });
    let s = |v: &Value, k: &str| v.get(k).map(|x| x.as_str().map(|s| s.to_string()).unwrap_or_else(|| x.to_string())).unwrap_or_default();
    view! {
        <div class="settings">
            {move || (!err.get().is_empty()).then(|| view! { <div class="note">{err.get()}</div> })}
            {move || data.get().map(|d| {
                let p = d.get("pool").cloned().unwrap_or(Value::Null);
                let pool_line = if p.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
                    format!("{}/{} keys ok, {} models known, {} probed{}{}", s(&p, "keys_ok"), s(&p, "keys"), s(&p, "models"), s(&p, "probed"), if p.get("off").and_then(|v| v.as_bool()) == Some(true) { ", PAUSED" } else { "" }, if p.get("scanning").and_then(|v| v.as_bool()) == Some(true) { ", scanning" } else { "" })
                } else { format!("omnipool unreachable {}", s(&p, "error")) };
                let roles = d.get("roles").and_then(|r| r.as_array()).cloned().unwrap_or_default();
                view! {
                    <section class="card"><h3>"Free API pool"</h3><div class="rm">{pool_line}</div>
                        <button on:click=move |_| { spawn_local(roles_act(c, "/api/omni/rescan".into(), "rescan".into(), reload)); }>"Rescan pool"</button></section>
                    {roles.into_iter().map(|r| {
                        let id = s(&r, "id");
                        let cur = r.get("current").cloned().unwrap_or(Value::Null);
                        let cur_line = if cur.is_object() { format!("{} / {}   p={}  ~{} s", s(&cur, "provider"), s(&cur, "model"), cur.get("p").and_then(|v| v.as_f64()).map_or("?".to_string(), |v| format!("{v:.2}")), cur.get("lat").and_then(|v| v.as_f64()).map_or("?".to_string(), |v| format!("{v:.1}"))) } else { "no model available right now".to_string() };
                        let pr = r.get("probe").cloned().unwrap_or(Value::Null);
                        let probe = if pr.is_object() {
                            let ok = pr.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
                            (ok, format!("{} {}  {} ms  {}", if ok { "works:" } else { "FAILED:" }, s(&pr, "model"), s(&pr, "ms"), if ok { format!("reply {}", s(&pr, "reply")) } else { s(&pr, "error") }))
                        } else { (false, "not probed yet".to_string()) };
                        let alts = r.get("alternatives").and_then(|a| a.as_array()).map(|a| a.iter().map(|x| s(x, "model")).collect::<Vec<_>>().join(", ")).unwrap_or_default();
                        let banned = r.get("banned").and_then(|a| a.as_array()).map(|a| a.iter().map(|x| format!("{} ({} min)", s(x, "model"), (x.get("left_s").and_then(|v| v.as_f64()).unwrap_or(0.0) / 60.0).round())).collect::<Vec<_>>().join(", ")).unwrap_or_default();
                        let (i1, i2) = (id.clone(), id.clone());
                        view! {
                            <section class="card"><h3>{format!("{}  [{}]", s(&r, "label"), s(&r, "klasse"))}</h3><div class="rn">{s(&r, "note")}</div><div class="rm">{cur_line}</div>
                                <div class=if probe.0 { "rok" } else { "rn" }>{probe.1}</div>
                                <div class="rrow">
                                    <button on:click=move |_| { spawn_local(roles_act(c, format!("/api/omni/respawn?role={}", i1), format!("respawn {}", i1), reload)); }>"Respawn"</button>
                                    <button on:click=move |_| { spawn_local(roles_act(c, format!("/api/omni/probe?role={}", i2), format!("probe {}", i2), reload)); }>"Probe now"</button>
                                </div>
                                {(!alts.is_empty()).then(|| view! { <div class="rn">{format!("next in line: {alts}")}</div> })}
                                {(!banned.is_empty()).then(|| view! { <div class="rn">{format!("resting: {banned}")}</div> })}
                            </section>
                        }
                    }).collect_view()}
                }
            })}
            {move || route.get().map(|g| {
                let label = g.get("role").map(|r| s(r, "label")).unwrap_or_default();
                let note = g.get("role").map(|r| s(r, "note")).unwrap_or_default();
                let offered = g.get("offered").and_then(|v| v.as_bool()).unwrap_or(false);
                let bl = g.get("budget_left").cloned().unwrap_or(Value::Null);
                let cn = g.get("counts").cloned().unwrap_or(Value::Null);
                let line = if offered { format!("offered by the omnipool as {} ({}), left {}/h {}/day, ok {}, failed {}, blocked {}", s(&g, "model"), s(&g, "mode"), s(&bl, "hour"), s(&bl, "day"), s(&cn, "ok"), s(&cn, "failed"), s(&cn, "blocked")) } else { "not offered by the omnipool right now (host adapter off, no runner, or not registered)".to_string() };
                view! { <section class="card"><h3>{label}</h3><div class="rn">{note}</div><div class=if offered { "rok" } else { "rn" }>{line}</div></section> }
            })}
        </div>
    }
}
