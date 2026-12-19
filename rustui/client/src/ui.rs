//! Leptos UI shell (wasm only): sidebar with sessions, main area with views, side panel, connection monitor.
//! Rules that keep it smooth (measured in rustui/proto): the streaming text goes straight into one DOM text node (append-only),
//! history/feed rows use content-visibility, scroll containers use containment.
use crate::api::{self, now_ms, sleep};
use crate::chat::Phase;
use crate::conn::{self, Auth, GuiState, Level, Probe, Summary};
use crate::store::{self, Store};
use crate::{ui_chat, ui_panels, ui_settings, ui_views};
use leptos::prelude::*;
use leptos::task::spawn_local;

pub const LOGO: &str = r##"<svg viewBox="0 0 32 32" width="18" height="18" fill="none" stroke="#ef5359" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M16 3c-6.1 0-10 4-10 9.4 0 3.2 1.4 5.4 3.4 6.8V25h13.2v-5.8c2-1.4 3.4-3.6 3.4-6.8C26 7 22.1 3 16 3z"/><path d="M12 25v3M16 25v3M20 25v3"/><circle cx="12" cy="13" r="2.2" fill="#a72b32" stroke="none"/><circle cx="20" cy="13" r="2.2" fill="#a72b32" stroke="none"/><path d="M16 15.5l-1.5 3h3z" fill="#ef5359" stroke="none"/></svg>"##;

pub fn doc() -> web_sys::Document {
    web_sys::window().unwrap().document().unwrap()
}

pub fn enc(s: &str) -> String {
    js_sys::encode_uri_component(s).as_string().unwrap_or_default()
}

/// one run at a time (like the classic desk per session, simplified): which session, which job, the streamed text so far
#[derive(Default)]
pub struct Run {
    pub job: String,
    pub sid: String,
    pub live_text: String,
    pub last_sent: String,
    pub not_ready: bool,
    pub auto_retried: bool,
    pub t0: f64,
    pub waiting: bool,
}

#[derive(Clone, Copy)]
pub struct Ctx {
    pub store: RwSignal<Store>,
    pub cur: RwSignal<String>,
    pub sum: RwSignal<Summary>,
    pub next_at: RwSignal<f64>,
    pub now: RwSignal<f64>,
    pub recon: RwSignal<u32>,
    pub toast: RwSignal<String>,
    pub tab: RwSignal<&'static str>,
    pub rp: RwSignal<bool>,
    pub rp_tab: RwSignal<&'static str>,
    pub sb: RwSignal<bool>,
    pub unread: RwSignal<usize>,
    pub auth: RwSignal<Option<serde_json::Value>>,
    pub phase: RwSignal<Phase>,
    pub err: RwSignal<Option<(String, String)>>,
    pub run: StoredValue<Run, LocalStorage>,
    pub live_on: RwSignal<bool>,
    pub model: RwSignal<String>,
    pub q: RwSignal<String>,
}

pub fn ctx() -> Ctx {
    expect_context::<Ctx>()
}

impl Ctx {
    pub fn say(&self, t: impl Into<String>) {
        self.toast.set(t.into());
    }
    pub fn down(&self) -> bool {
        matches!(self.sum.get_untracked().key, "deskaus" | "vmaus")
    }
    /// a run is active in some other session (the composer there cannot start a second one)
    pub fn busy_elsewhere(&self) -> bool {
        self.phase.get() != Phase::Idle && self.run.with_value(|r| r.sid != self.cur.get())
    }
    pub fn running_in(&self, sid: &str) -> bool {
        self.phase.get() != Phase::Idle && self.run.with_value(|r| r.sid == sid)
    }
}

/// clipboard write that never leaves an unhandled rejection behind (permission denied, insecure context): on failure a hint is shown
pub fn copy_text(c: Ctx, text: String, ok_msg: &'static str, done: impl FnOnce(bool) + 'static) {
    spawn_local(async move {
        let ok = match web_sys::window() {
            Some(w) => wasm_bindgen_futures::JsFuture::from(w.navigator().clipboard().write_text(&text)).await.is_ok(),
            None => false,
        };
        if ok {
            if !ok_msg.is_empty() {
                c.say(ok_msg);
            }
        } else {
            c.say("Kopieren nicht möglich: bitte den Text markieren und mit Strg+C kopieren");
        }
        done(ok);
    });
}

pub fn start() {
    std::panic::set_hook(Box::new(|info| {
        let msg = format!("{info}");
        web_sys::console::error_1(&msg.clone().into());
        // the tiny bootstrap (boot.js) sees this and restarts the whole app: a wasm trap cannot restart itself
        if let Some(w) = web_sys::window() {
            let _ = js_sys::Reflect::set(&w, &"__mgd_panic".into(), &msg.into());
        }
    }));
    // test hooks for the crash-recovery checks: ?crashtest=<s> panics once, ?stalltest=<s> stops the heartbeat (never set by the app itself)
    let search = web_sys::window().and_then(|w| w.location().search().ok()).unwrap_or_default();
    let param = |k: &str| search.trim_start_matches('?').split('&').find_map(|kv| kv.strip_prefix(&format!("{k}="))).and_then(|v| v.parse::<f64>().ok());
    if let Some(sec) = param("crashtest") {
        let cb = wasm_bindgen::closure::Closure::once_into_js(|| { if now_ms() > 0.0 { panic!("crashtest requested") } });
        let _ = web_sys::window().unwrap().set_timeout_with_callback_and_timeout_and_arguments_0(wasm_bindgen::JsCast::unchecked_ref(&cb), (sec * 1000.0) as i32);
    }
    if let Some(sec) = param("stalltest") {
        STALL_AT.with(|c| c.set(now_ms() + sec * 1000.0));
    }
    mount_to_body(App);
}

thread_local! {
    static STALL_AT: std::cell::Cell<f64> = const { std::cell::Cell::new(0.0) };
    static SAVE_GEN: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
}

// ------------------------------------------------------------------------------------------------ connection monitor

async fn probe_once(c: Ctx) -> Probe {
    let d = api::get("/hostapi/desk", 4000).await;
    if d.status == 0 || d.json.is_null() {
        return Probe { desk: false, gui: None, auth: None };
    }
    let g = d.json.get("gui");
    let tcp = g.and_then(|g| g.get("tcp")).and_then(|v| v.as_bool());
    let http = g.and_then(|g| g.get("http")).and_then(|v| v.as_u64()).unwrap_or(0) as u16;
    let gui = conn::gui_state(tcp, http);
    let auth = if gui == GuiState::Bereit {
        let a = api::get("/api/auth", 6000).await;
        c.auth.set(if a.ok() { Some(a.json.clone()) } else { None });
        Some(Auth { effective: a.str("effective"), omnibrain_ok: a.json.get("omnibrain_ok").and_then(|v| v.as_bool()), error: a.error.clone() })
    } else {
        None
    };
    Probe { desk: true, gui: Some(gui), auth }
}

fn spawn_monitor(c: Ctx) {
    spawn_local(async move {
        let (mut fails, mut was_down) = (0u32, false);
        loop {
            let p = probe_once(c).await;
            let s = conn::summarize(Some(&p));
            let ready = matches!(s.key, "bereit" | "omnigetrennt");
            if ready && was_down {
                c.recon.update(|n| *n += 1);
                c.say("Verbindung wieder da");
            }
            was_down = !ready;
            c.sum.set(s);
            fails = if ready { 0 } else { fails + 1 };
            let mut d = conn::next_delay(fails, 5000);
            if api::hidden() && d < 20000 {
                d = 20000;
            }
            c.next_at.set(now_ms() + d as f64);
            api::psleep(d).await;
        }
    });
}

fn schedule_save(c: Ctx) {
    let gen = SAVE_GEN.with(|g| {
        g.set(g.get() + 1);
        g.get()
    });
    spawn_local(async move {
        sleep(400).await;
        if SAVE_GEN.with(|g| g.get()) == gen {
            api::ls_set(store::KEY, &c.store.with_untracked(|s| s.to_json()));
        }
    });
}

fn body_class(name: &'static str, on: impl Fn() -> bool + 'static) {
    Effect::new(move |_| {
        let _ = doc().body().unwrap().class_list().toggle_with_force(name, on());
    });
}

// ------------------------------------------------------------------------------------------------ sessions

pub fn new_session(c: Ctx) {
    let empty = c.store.with_untracked(|s| s.get(&c.cur.get_untracked()).map_or(false, |x| x.msgs.is_empty())) && c.phase.get_untracked() == Phase::Idle;
    if empty {
        return;
    }
    let id = c.store.try_update(|s| s.create(now_ms(), (js_sys::Math::random() * 4096.0) as u32)).unwrap_or_default();
    c.cur.set(id);
    c.tab.set("chat");
}

pub fn select(c: Ctx, id: String) {
    c.store.update(|s| s.set_active(&id));
    c.cur.set(id);
    c.tab.set("chat");
    if web_sys::window().and_then(|w| w.inner_width().ok()).and_then(|v| v.as_f64()).map_or(false, |w| w <= 900.0) {
        c.sb.set(false);
    }
}

fn remove_session(c: Ctx, id: String) {
    let title = c.store.with_untracked(|s| s.get(&id).map(|x| x.title.clone())).unwrap_or_default();
    if !web_sys::window().unwrap().confirm_with_message(&format!("Delete \"{title}\"?")).unwrap_or(false) {
        return;
    }
    if c.run.with_value(|r| r.sid == id) && c.phase.get_untracked() != Phase::Idle {
        c.say("Dieser Lauf ist noch aktiv: erst stoppen.");
        return;
    }
    c.store.update(|s| s.remove(&id));
    if c.cur.get_untracked() == id {
        let next = c.store.with_untracked(|s| s.active.clone());
        let next = match next {
            Some(n) => n,
            None => c.store.try_update(|s| s.create(now_ms(), 7)).unwrap_or_default(),
        };
        c.cur.set(next);
    }
}

pub fn reset_all(c: Ctx) {
    if !web_sys::window().unwrap().confirm_with_message("Delete all sessions stored in this browser? (Machine God keeps its own memory.)").unwrap_or(false) {
        return;
    }
    if c.phase.get_untracked() != Phase::Idle {
        c.say("Erst den laufenden Lauf stoppen.");
        return;
    }
    c.store.update(|s| s.clear_all());
    let id = c.store.try_update(|s| s.create(now_ms(), 1)).unwrap_or_default();
    c.cur.set(id);
}

#[component]
fn Sidebar() -> impl IntoView {
    let c = ctx();
    let tick = Memo::new(move |_| (c.now.get() / 30000.0) as u64);
    let rows = move || {
        let q = c.q.get();
        c.store.with(|s| s.search(&q).into_iter().map(|x| (x.id.clone(), x.title.clone(), x.updated)).collect::<Vec<_>>())
    };
    let menu = RwSignal::new(false);
    view! {
        <aside class="sb" aria-label="Sessions">
            <div class="sb-top"><span class="lg-s" aria-hidden="true" inner_html=LOGO></span><span class="t">"Machine God"</span><span class="v">"rust"</span></div>
            <button class="btn-new" aria-label="New session" on:click=move |_| new_session(c)>"+ New session"<kbd>"Ctrl N"</kbd></button>
            <div class="search"><input type="search" placeholder="Search sessions (Ctrl K)" aria-label="Search sessions" autocomplete="off" id="q" prop:value=move || c.q.get() on:input=move |e| c.q.set(event_target_value(&e)) /></div>
            <div class="sess" role="list">
                {move || rows().is_empty().then(|| view! { <div class="empty-list">{if c.q.get().is_empty() { "No sessions yet." } else { "No session matches." }}</div> })}
                <For each=rows key=|r: &(String, String, f64)| (r.0.clone(), r.1.clone(), r.2 as u64) children=move |(id, title, updated)| {
                    let (id1, id2, id3, id4) = (id.clone(), id.clone(), id.clone(), id.clone());
                    let (id5, title2) = (id.clone(), title.clone());
                    view! {
                        <div class="si" role="listitem" tabindex="0" class:on={let id = id1.clone(); move || c.cur.get() == id}
                            on:click=move |_| select(c, id2.clone())
                            on:keydown=move |e: web_sys::KeyboardEvent| {
                                if e.target() != e.current_target() { return; }
                                match e.key().as_str() {
                                    "Enter" | " " => { e.prevent_default(); select(c, id3.clone()); }
                                    "Delete" => { e.prevent_default(); remove_session(c, id3.clone()); }
                                    k @ ("ArrowDown" | "ArrowUp") => {
                                        e.prevent_default();
                                        if let Some(el) = e.current_target().and_then(|t| wasm_bindgen::JsCast::dyn_into::<web_sys::Element>(t).ok()) {
                                            let n = if k == "ArrowDown" { el.next_element_sibling() } else { el.previous_element_sibling() };
                                            if let Some(n) = n.and_then(|n| wasm_bindgen::JsCast::dyn_into::<web_sys::HtmlElement>(n).ok()) { let _ = n.focus(); }
                                        }
                                    }
                                    _ => {}
                                }
                            }>
                            {let id = id4.clone(); move || c.running_in(&id).then(|| view! { <span class="dot"></span> })}
                            <span class="tt">{title}</span>
                            <span class="tm">{move || { tick.get(); store::ago(now_ms(), updated) }}</span>
                            <span class="acts">
                                <button class="ib" aria-label="Rename" title="Rename" on:click=move |e| { e.stop_propagation();
                                    if let Ok(Some(t)) = web_sys::window().unwrap().prompt_with_message_and_default("Rename session", &title2) { let id = id5.clone(); c.store.update(|s| s.rename(&id, &t, now_ms())); } }>"✎"</button>
                                <button class="ib" aria-label="Delete" title="Delete" on:click={let id = id.clone(); move |e| { e.stop_propagation(); remove_session(c, id.clone()); }}>"🗑"</button>
                            </span>
                        </div>
                    }
                } />
            </div>
            <div class="sb-bot">
                <span class=move || format!("st {}", match c.sum.get().level { Level::Ok => "ok", Level::Warn => "warn", Level::Bad => "bad", Level::Off => "" })></span>
                <span class="lab">{move || {
                    let s = c.sum.get();
                    if !matches!(s.key, "bereit" | "omnigetrennt" | "pruefe") { return s.label.to_string(); }
                    match c.auth.get() {
                        None => "connecting…".to_string(),
                        Some(a) => {
                            let omni = a.get("effective").and_then(|e| e.as_str()) == Some("omni");
                            let ok = !omni || a.get("omnibrain_ok").and_then(|v| v.as_bool()) != Some(false);
                            let m = c.model.get();
                            format!("{}{}", if omni { format!("Omni Brain {}", if ok { "ok" } else { "down" }) } else { "Subscription".to_string() }, if m.is_empty() { String::new() } else { format!(" · {m}") })
                        }
                    }
                }}</span>
                <button class="ib" id="bGear" aria-label="Settings menu" aria-haspopup="menu" title="Menu" on:click=move |e| { e.stop_propagation(); menu.update(|m| *m = !*m); }>"⚙"</button>
            </div>
            <div class="pop" class:show=move || menu.get() role="menu">
                <a href="/classic" target="_blank" rel="noopener">"Open classic console"</a>
                <button on:click=move |_| { menu.set(false); reset_all(c); }>"Delete all local sessions…"</button>
            </div>
        </aside>
    }
}

// ------------------------------------------------------------------------------------------------ shell

const VIEWS: [(&str, &str); 6] = [("chat", "Chat"), ("stream", "Consciousness Stream"), ("search", "OmniSearch"), ("omni", "Omni Brain"), ("roles", "Free API"), ("settings", "Settings")];

#[component]
fn App() -> impl IntoView {
    let store = Store::from_json(&api::ls_get(store::KEY).unwrap_or_default());
    let mut store = store;
    if store.active.is_none() {
        let id = match store.list().first() {
            Some(s) => s.id.clone(),
            None => store.create(now_ms(), 3),
        };
        store.set_active(&id);
    }
    let cur0 = store.active.clone().unwrap_or_default();
    let c = Ctx {
        store: RwSignal::new(store),
        cur: RwSignal::new(cur0),
        sum: RwSignal::new(conn::summarize(None)),
        next_at: RwSignal::new(0.0),
        now: RwSignal::new(now_ms()),
        recon: RwSignal::new(0),
        toast: RwSignal::new(String::new()),
        tab: RwSignal::new("chat"),
        rp: RwSignal::new(false),
        rp_tab: RwSignal::new("act"),
        sb: RwSignal::new(true),
        unread: RwSignal::new(0),
        auth: RwSignal::new(None),
        phase: RwSignal::new(Phase::Idle),
        err: RwSignal::new(None),
        run: StoredValue::new_local(Run::default()),
        live_on: RwSignal::new(false),
        model: RwSignal::new(String::new()),
        q: RwSignal::new(String::new()),
    };
    provide_context(c);
    if web_sys::window().and_then(|w| w.inner_width().ok()).and_then(|v| v.as_f64()).map_or(false, |w| w <= 900.0) {
        c.sb.set(false);
    }
    Effect::new(move |prev: Option<()>| {
        c.store.track();
        if prev.is_some() {
            schedule_save(c);
        }
    });
    body_class("rp-open", move || c.rp.get());
    body_class("sb-closed", move || !c.sb.get());
    spawn_monitor(c);
    spawn_local(async move {
        loop {
            sleep(1000).await;
            c.now.set(now_ms());
            // heartbeat for the bootstrap watchdog (boot.js restarts the app when this stops)
            let stall = STALL_AT.with(|s| s.get());
            if stall > 0.0 && now_ms() > stall {
                continue;
            }
            if let Some(w) = web_sys::window() {
                let _ = js_sys::Reflect::set(&w, &"__mgd_beat".into(), &js_sys::Date::now().into());
            }
        }
    });
    ui_views::spawn_unread(c);
    Effect::new(move |_| {
        let t = c.toast.get();
        if !t.is_empty() {
            spawn_local(async move {
                sleep(3500).await;
                if c.toast.get_untracked() == t {
                    c.toast.set(String::new());
                }
            });
        }
    });
    // global keys: Ctrl+N new session, Ctrl+K search, Ctrl+B sidebar, Ctrl+J side panel, Alt+1..4 side panel tabs, Alt+L Systemlage, Esc closes/stops
    let key = move |e: web_sys::KeyboardEvent| {
        let k = e.key().to_lowercase();
        let ctrl = e.ctrl_key() || e.meta_key();
        if k == "escape" {
            if c.phase.get_untracked() == Phase::Working {
                ui_chat::stop_run(c);
            } else if c.rp.get_untracked() && web_sys::window().and_then(|w| w.inner_width().ok()).and_then(|v| v.as_f64()).map_or(false, |w| w <= 1100.0) {
                c.rp.set(false);
            }
            return;
        }
        if e.alt_key() && !ctrl {
            let t = match e.key().as_str() { "1" => Some("act"), "2" => Some("org"), "3" => Some("lage"), "4" => Some("con"), _ if k == "l" => Some("lage"), _ => None };
            if let Some(t) = t {
                e.prevent_default();
                c.rp.set(true);
                c.rp_tab.set(t);
            }
            return;
        }
        if !ctrl {
            return;
        }
        match k.as_str() {
            "n" => { e.prevent_default(); new_session(c); }
            "k" => { e.prevent_default(); c.sb.set(true); if let Some(i) = doc().get_element_by_id("q").and_then(|i| wasm_bindgen::JsCast::dyn_into::<web_sys::HtmlElement>(i).ok()) { let _ = i.focus(); } }
            "b" => { e.prevent_default(); c.sb.update(|v| *v = !*v); }
            "j" => { e.prevent_default(); c.rp.update(|v| *v = !*v); }
            _ => {}
        }
    };
    window_event_listener(leptos::ev::keydown, key);
    window_event_listener(leptos::ev::click, move |_| {});
    let tab_key = move |e: web_sys::KeyboardEvent| {
        let i = VIEWS.iter().position(|t| t.0 == c.tab.get_untracked()).unwrap_or(0);
        let n = match e.key().as_str() {
            "ArrowRight" => (i + 1) % VIEWS.len(),
            "ArrowLeft" => (i + VIEWS.len() - 1) % VIEWS.len(),
            "Home" => 0,
            "End" => VIEWS.len() - 1,
            _ => return,
        };
        e.prevent_default();
        c.tab.set(VIEWS[n].0);
    };
    let title = move || c.store.with(|s| s.get(&c.cur.get()).map(|x| x.title.clone()).unwrap_or_default());
    view! {
        <a class="skip" href="#inp">"Zur Eingabe springen"</a>
        <div class="app" on:click=move |_| {}>
            <Sidebar />
            <main class="ct">
                <div class="bar">
                    <button class="ib" aria-label="Toggle sidebar (Ctrl B)" title="Sidebar (Ctrl B)" on:click=move |_| c.sb.update(|v| *v = !*v)>"☰"</button>
                    <span class="ttl" tabindex="0" role="button" title="Click to rename" on:click=move |_| {
                        let id = c.cur.get_untracked();
                        let t0 = c.store.with_untracked(|s| s.get(&id).map(|x| x.title.clone())).unwrap_or_default();
                        if let Ok(Some(t)) = web_sys::window().unwrap().prompt_with_message_and_default("Rename session", &t0) { c.store.update(|s| s.rename(&id, &t, now_ms())); }
                    }>{title}</span>
                    <span class=move || format!("chip{}", match c.phase.get() { Phase::Idle => "", Phase::Reconnecting | Phase::Stopping => " work busy", _ => " work" }) role="status">
                        {move || match c.phase.get() { Phase::Idle => "bereit", Phase::Sending => "sende…", Phase::Working => "arbeitet", Phase::Reconnecting => "verbinde neu…", Phase::Stopping => "stoppe…" }}
                    </span>
                    <button class=move || format!("conn {}", match c.sum.get().level { Level::Ok => "ok", Level::Warn => "warn", Level::Bad => "bad", Level::Off => "" })
                        aria-label="Verbindungsstatus, öffnet die Systemlage" title="Verbindung (öffnet Systemlage, Alt+L)" on:click=move |_| { c.rp.set(true); c.rp_tab.set("lage"); }>
                        <i></i><span>{move || c.sum.get().label}</span>
                    </button>
                    <span class="sp"></span>
                    <button class="ib" aria-label="Toggle side panel (Ctrl J)" title="Side panel (Ctrl J)" on:click=move |_| c.rp.update(|v| *v = !*v)>"▥"</button>
                </div>
                <div class="mtabs" role="tablist" aria-label="Bereiche" on:keydown=tab_key>
                    {VIEWS.iter().map(|(id, label)| {
                        let id = *id;
                        view! {
                            <button role="tab" class="mtab" class:on=move || c.tab.get() == id aria-selected=move || (c.tab.get() == id).to_string()
                                tabindex=move || if c.tab.get() == id { "0" } else { "-1" } on:click=move |_| c.tab.set(id)>
                                {*label}
                                {move || (id == "stream" && c.unread.get() > 0).then(|| view! { <i class="ub" aria-label="ungelesene Gedanken">{crate::stream::unread_label(c.unread.get())}</i> })}
                            </button>
                        }
                    }).collect_view()}
                </div>
                <NetBar />
                <div class="views">
                    <section class="view" class:on=move || c.tab.get() == "chat" role="tabpanel"><ui_chat::Chat /></section>
                    <section class="view" class:on=move || c.tab.get() == "stream" role="tabpanel"><ui_views::Stream /></section>
                    <section class="view fr" class:on=move || c.tab.get() == "search" role="tabpanel"><ui_views::Frame tab="search" src="/assets/omnisearch.html" title="OmniSearch" /></section>
                    <section class="view fr" class:on=move || c.tab.get() == "omni" role="tabpanel"><ui_views::Frame tab="omni" src="/omni/" title="Omni Brain" /></section>
                    <section class="view" class:on=move || c.tab.get() == "roles" role="tabpanel"><ui_views::FreeApi /></section>
                    <section class="view" class:on=move || c.tab.get() == "settings" role="tabpanel"><ui_settings::Settings /></section>
                </div>
            </main>
            <ui_panels::SidePanel />
        </div>
        <div class="ov" on:click=move |_| c.sb.set(false)></div>
        <div class="toast" role="status" aria-live="polite" class:show=move || !c.toast.get().is_empty()>{move || c.toast.get()}</div>
    }
}

#[component]
fn NetBar() -> impl IntoView {
    let c = ctx();
    let how = RwSignal::new(false);
    view! {
        <div class="netbar" role="status" aria-live="polite" class:show=move || matches!(c.sum.get().level, Level::Bad | Level::Warn)>
            <div class="row">
                <span class="tx">{move || { let s = c.sum.get(); format!("{}. {}", s.label, s.hint) }}</span>
                <span class="nx">{move || { let s = ((c.next_at.get() - c.now.get()) / 1000.0).ceil().max(0.0) as u64; format!("nächster Versuch in {s} s") }}</span>
                {move || (!c.sum.get().cmd.is_empty()).then(|| view! { <button aria-expanded=move || how.get().to_string() on:click=move |_| how.update(|h| *h = !*h)>"VM starten"</button> })}
            </div>
            <div class="howto" class:show=move || how.get() && !c.sum.get().cmd.is_empty()>
                "Im Terminal (Strg+Alt+T) eingeben und Enter drücken: "
                <code>{move || c.sum.get().cmd}</code>
                " "
                <button on:click=move |_| copy_text(c, c.sum.get_untracked().cmd.to_string(), "Befehl kopiert", |_| {})>"Befehl kopieren"</button>
            </div>
        </div>
    }
}
