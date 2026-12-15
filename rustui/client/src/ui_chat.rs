//! Chat view: transcript (markdown, tool cards), streaming hot path, composer, run logic (send, poll, stop, retry, reconnect).
use crate::api::{self, now_ms, sleep};
use crate::chat::{self, Msg, Phase, PollAction, Role};
use crate::conn::Kind;
use crate::md;
use crate::store;
use crate::ui::{ctx, doc, enc, Ctx, LOGO};
use leptos::prelude::*;
use leptos::task::spawn_local;
use serde_json::json;
use wasm_bindgen::JsCast;

const ICON_SEND: &str = r#"<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5"/></svg>"#;
const ICON_STOP: &str = r#"<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.5" y="2.5" width="9" height="9" rx="1.5"/></svg>"#;

fn tr_el() -> Option<web_sys::Element> {
    doc().get_element_by_id("tr")
}

fn near_bottom(slack: i32) -> bool {
    tr_el().map_or(true, |e| e.scroll_height() - e.scroll_top() - e.client_height() < slack)
}

fn to_bottom() {
    if let Some(e) = tr_el() {
        e.set_scroll_top(e.scroll_height());
    }
}

/// the single text node inside the live message: created once, then only appendData (no layout of old content)
fn live_node() -> Option<web_sys::Text> {
    let div = doc().get_element_by_id("live-md")?;
    match div.first_child() {
        Some(n) => n.dyn_into::<web_sys::Text>().ok(),
        None => {
            let t = doc().create_text_node("");
            div.append_child(&t).ok()?;
            Some(t)
        }
    }
}

fn append_live(c: Ctx, t: &str) {
    let stick = near_bottom(80);
    if let Some(n) = live_node() {
        let _ = n.append_data(t);
    }
    c.run.update_value(|r| r.live_text.push_str(t));
    if !c.live_on.get_untracked() {
        c.live_on.set(true);
    }
    if stick && c.run.with_value(|r| r.sid == c.cur.get_untracked()) {
        to_bottom();
    }
}

fn flush_live(c: Ctx) {
    let (t, sid) = c.run.try_update_value(|r| (std::mem::take(&mut r.live_text), r.sid.clone())).unwrap_or_default();
    if let Some(n) = live_node() {
        n.set_data("");
    }
    c.live_on.set(false);
    if !t.trim().is_empty() {
        c.store.update(|s| s.add_msg(&sid, Role::Assistant, &t, now_ms()));
    }
}

fn finish(c: Ctx, err: Option<String>) {
    flush_live(c);
    let sid = c.run.try_update_value(|r| {
        r.job.clear();
        r.waiting = false;
        r.sid.clone()
    }).unwrap_or_default();
    c.store.update(|s| s.set_job(&sid, None, now_ms()));
    c.phase.set(Phase::Idle);
    if let Some(e) = err {
        c.err.set(Some((sid, e)));
    }
    if api::hidden() {
        doc().set_title("✓ Antwort fertig · Machine God");
    }
}

async fn run_poll(c: Ctx, job: String) {
    let (mut after, mut fails, mut net_fails, mut down) = (0i64, 0u32, 0u32, 0.0f64);
    let sid = c.run.with_value(|r| r.sid.clone());
    loop {
        if c.run.with_value(|r| r.job != job) {
            return; // replaced or stopped
        }
        let d = api::get(&format!("/api/chat/poll?job={}&after={after}", enc(&job)), 20000).await;
        if c.run.with_value(|r| r.job != job) {
            return;
        }
        if let Some(h) = d.error.clone() {
            let kind = d.kind;
            if matches!(kind, Kind::Net | Kind::Timeout | Kind::Vm) {
                if down == 0.0 {
                    down = now_ms();
                }
                net_fails += 1;
                c.run.update_value(|r| r.waiting = true);
                if c.phase.get_untracked() != Phase::Stopping {
                    c.phase.set(Phase::Reconnecting);
                }
            } else {
                fails += 1;
            }
            match chat::on_poll_error(kind, d.status, &d.raw, &h, net_fails, down, now_ms(), fails) {
                PollAction::Finish(m) => return finish(c, m),
                PollAction::Retry(ms) => {
                    sleep(ms).await;
                    continue;
                }
            }
        }
        (fails, net_fails, down) = (0, 0, 0.0);
        c.run.update_value(|r| r.waiting = false);
        if c.phase.get_untracked() == Phase::Reconnecting {
            c.phase.set(Phase::Working);
        }
        if let Some(evs) = d.json.get("events").and_then(|v| v.as_array()) {
            for e in evs {
                let kind = e.get("kind").and_then(|v| v.as_str()).unwrap_or("");
                let mut text = e.get("text").and_then(|v| v.as_str()).unwrap_or("").to_string();
                if chat::startup_hiccup(&text) {
                    text = "Die Maschine ist noch nicht ganz bereit (Startphase oder hohe Last). Ich versuche es gleich automatisch noch einmal.".into();
                    c.run.update_value(|r| r.not_ready = true);
                }
                match kind {
                    "text" => append_live(c, &text),
                    "tool" => {
                        flush_live(c);
                        c.store.update(|s| s.add_msg(&sid, Role::Tool, &text, now_ms()));
                    }
                    "result" => {
                        flush_live(c);
                        let new = c.store.with_untracked(|s| s.get(&sid).map_or(true, |x| chat::result_is_new(x.msgs.last(), &text)));
                        if new {
                            c.store.update(|s| s.add_msg(&sid, Role::Assistant, &text, now_ms()));
                        }
                    }
                    _ => {}
                }
            }
        }
        if let Some(n) = d.json.get("next").and_then(|v| v.as_i64()) {
            after = n;
        }
        let state = d.str("state");
        let done = d.json.get("done").and_then(|v| v.as_bool()).unwrap_or(false);
        if chat::run_over(done, &state) {
            if state == "cancelled" {
                flush_live(c);
                c.store.update(|s| s.add_msg(&sid, Role::Error, "Run stopped.", now_ms()));
            }
            finish(c, chat::end_message(&state, &d.str("detail")));
            let (nr, again) = c.run.with_value(|r| (r.not_ready, r.auto_retried));
            if nr && !again {
                c.run.update_value(|r| {
                    r.auto_retried = true;
                    r.not_ready = false;
                });
                spawn_local(async move {
                    sleep(12_000).await;
                    let t = c.run.with_value(|r| r.last_sent.clone());
                    if c.phase.get_untracked() == Phase::Idle && !t.is_empty() {
                        post_send(c, sid, t);
                    }
                });
            } else if !nr {
                c.run.update_value(|r| r.auto_retried = false);
            }
            return;
        }
        sleep(600).await;
    }
}

fn post_send(c: Ctx, sid: String, text: String) {
    if c.phase.get_untracked() != Phase::Idle {
        return;
    }
    c.phase.set(Phase::Sending);
    c.run.update_value(|r| {
        r.sid = sid.clone();
        r.t0 = now_ms();
        r.waiting = false;
    });
    to_bottom();
    spawn_local(async move {
        let d = api::post("/api/chat/send", &json!({"text": text, "conv": sid}), 30000).await;
        let job = d.str("job");
        if d.error.is_some() || job.is_empty() {
            c.err.set(Some((sid, d.error.clone().unwrap_or_else(|| "Der Server hat keine Job-Nummer geliefert.".into()))));
            c.phase.set(Phase::Idle);
            return;
        }
        c.run.update_value(|r| r.job = job.clone());
        c.store.update(|s| s.set_job(&sid, Some(job.clone()), now_ms()));
        c.phase.set(Phase::Working);
        run_poll(c, job).await;
    });
}

pub fn send_text(c: Ctx, text: String) {
    let text = text.trim().to_string();
    if text.is_empty() {
        return;
    }
    if c.phase.get_untracked() != Phase::Idle {
        c.say("A run is active. Stop it first.");
        return;
    }
    let sid = c.cur.get_untracked();
    c.err.set(None);
    c.run.update_value(|r| r.last_sent = text.clone());
    c.store.update(|s| s.add_msg(&sid, Role::User, &text, now_ms()));
    c.tab.set("chat");
    post_send(c, sid, text);
}

pub fn stop_run(c: Ctx) {
    let job = c.run.with_value(|r| r.job.clone());
    if job.is_empty() || c.phase.get_untracked() == Phase::Stopping {
        return;
    }
    c.phase.set(Phase::Stopping);
    spawn_local(async move {
        let d = api::post("/api/chat/cancel", &json!({"job": job}), 15000).await;
        if let Some(e) = d.error {
            c.say(e);
            if c.phase.get_untracked() == Phase::Stopping {
                c.phase.set(Phase::Working);
            }
        }
    });
}

fn msg_view(sid: String, idx: usize, m: Msg) -> impl IntoView {
    match m.role {
        Role::User => view! { <div class="msg user"><div class="b">{m.text}</div></div> }.into_any(),
        Role::Assistant => view! { <div class="msg asst"><div class="av" inner_html=LOGO></div><div class="md" inner_html=md::render(&m.text)></div></div> }.into_any(),
        Role::Error => view! { <div class="banner" role="alert"><span class="tx">{m.text}</span></div> }.into_any(),
        Role::Tool => {
            let (name, sum) = store::tool_parts(&m.text);
            let open = RwSignal::new(false);
            let args = m.text.split_once(char::is_whitespace).map(|x| x.1.trim_start().to_string()).unwrap_or_default();
            let _ = (sid, idx);
            view! {
                <div class="tool" class:open=move || open.get()>
                    <button aria-expanded=move || open.get().to_string() on:click=move |_| open.update(|o| *o = !*o)>
                        <span class="chev">"›"</span><span class="nm">{name}</span><span class="sm">{sum}</span>
                    </button>
                    <pre>{args}</pre>
                </div>
            }.into_any()
        }
    }
}

#[component]
pub fn Chat() -> impl IntoView {
    let c = ctx();
    let input = NodeRef::<leptos::html::Textarea>::new();
    let groups = RwSignal::new(Vec::<(String, Vec<String>)>::new());
    let models_ok = RwSignal::new(false);
    let jump = RwSignal::new(false);
    let load_models = move || {
        spawn_local(async move {
            let d = api::get("/api/models", 8000).await;
            if d.error.is_some() {
                return;
            }
            let g: Vec<(String, Vec<String>)> = d.json.get("groups").and_then(|v| v.as_array()).map(|a| {
                a.iter().map(|g| {
                    let name = g.get("group").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    let ms = g.get("models").and_then(|v| v.as_array()).map(|m| m.iter().filter(|x| x.get("usable").and_then(|u| u.as_bool()) != Some(false)).filter_map(|x| x.get("id").and_then(|i| i.as_str()).map(|s| s.to_string())).collect()).unwrap_or_default();
                    (name, ms)
                }).collect()
            }).unwrap_or_default();
            groups.set(g);
            c.model.set(d.str("current"));
            models_ok.set(true);
        });
    };
    load_models();
    Effect::new(move |prev: Option<u32>| {
        let n = c.recon.get();
        if prev.is_some() {
            load_models();
        }
        n
    });
    let set_model = move |v: String| {
        spawn_local(async move {
            let d = api::post(&format!("/api/model?set={}", enc(&v)), &json!({}), 10000).await;
            match d.error {
                Some(e) => c.say(e),
                None => {
                    c.model.set(v.clone());
                    c.say(format!("Model: {v}"));
                }
            }
        });
    };
    let draft = RwSignal::new(String::new());
    let here = move || c.running_in(&c.cur.get());
    let on_send = move || match c.phase.get_untracked() {
        _ if c.busy_elsewhere() => c.say("A run is active in another session. Stop it first."),
        Phase::Idle => {
            let t = draft.get_untracked();
            if !t.trim().is_empty() {
                draft.set(String::new());
                if let Some(i) = input.get_untracked() {
                    i.set_value("");
                    let _ = i.style(("height", "auto"));
                }
                send_text(c, t);
            }
        }
        Phase::Sending | Phase::Stopping => {}
        _ => stop_run(c),
    };
    // only the newest `limit` messages are in the DOM (the store keeps up to 500): bounded node count in long sessions, "Show earlier" adds 80 more
    let limit = RwSignal::new(80usize);
    Effect::new(move |_| {
        c.cur.track();
        limit.set(80);
    });
    let total = move || c.store.with(|s| s.get(&c.cur.get()).map_or(0, |x| x.msgs.len()));
    let msgs = move || {
        let sid = c.cur.get();
        let lim = limit.get();
        c.store.with(|s| s.get(&sid).map(|x| { let skip = x.msgs.len().saturating_sub(lim); x.msgs.iter().cloned().enumerate().skip(skip).map(|(i, m)| (sid.clone(), i, m)).collect::<Vec<_>>() }).unwrap_or_default())
    };
    // follow the stream unless the reader scrolled up
    Effect::new(move |_| {
        let n = c.store.with(|s| s.get(&c.cur.get()).map_or(0, |x| x.msgs.len()));
        let _ = n;
        if !jump.get_untracked() {
            request_scroll();
        }
    });
    Effect::new(move |_| {
        c.cur.track();
        jump.set(false);
        request_scroll();
    });
    let empty = move || c.store.with(|s| s.get(&c.cur.get()).map_or(true, |x| x.msgs.is_empty())) && !c.running_in(&c.cur.get()) && c.err.get().is_none();
    let elapsed = move || {
        c.now.get();
        let (t0, waiting) = c.run.with_value(|r| (r.t0, r.waiting));
        let s = ((now_ms() - t0) / 1000.0).round() as i64;
        format!("{s} s{}", if waiting { " · Verbindung unterbrochen, versuche es weiter…" } else if s > 45 { " · dauert gerade länger (VM unter Last). Du kannst weiterarbeiten, die Antwort erscheint hier." } else { "" })
    };
    view! {
        <div class="chatv">
            <div class="tr" id="tr" role="log" aria-live="polite" aria-label="Unterhaltung" on:scroll=move |_| jump.set(!near_bottom(80))
                on:click=move |e: web_sys::MouseEvent| {
                    // copy buttons of rendered code blocks
                    if let Some(t) = e.target().and_then(|t| t.dyn_into::<web_sys::Element>().ok()) {
                        if let Ok(Some(b)) = t.closest("button[data-copy]") {
                            if let Some(code) = b.closest(".code").ok().flatten().and_then(|c| c.query_selector("code").ok().flatten()) {
                                let b2 = b.clone();
                                crate::ui::copy_text(c, code.text_content().unwrap_or_default(), "", move |ok| {
                                    b2.set_text_content(Some(if ok { "Copied" } else { "Copy failed" }));
                                    spawn_local(async move { sleep(1400).await; b2.set_text_content(Some("Copy")); });
                                });
                            }
                        }
                    }
                }>
                <div class="col" id="col">
                    {move || empty().then(|| view! {
                        <div class="hero"><div class="lg" inner_html=LOGO></div><h1>"What should Machine God work on?"</h1>
                            <div class="chips">
                                {["Explain what this machine is doing right now", "Find large files in my home folder", "Summarize the project in the current folder", "Write a script that backs up my documents"].iter().map(|t| { let t = *t; view! { <button on:click=move |_| send_text(c, t.to_string())>{t}</button> } }).collect_view()}
                            </div></div>
                    })}
                    {move || (total() > limit.get()).then(|| view! { <button class="earlier" on:click=move |_| limit.update(|l| *l += 80)>{format!("Show earlier messages ({})", total() - limit.get())}</button> })}
                    <For each=msgs key={|(sid, i, m): &(String, usize, Msg)| (sid.clone(), *i, m.text.len(), m.role.name())} children={move |(sid, i, m): (String, usize, Msg)| msg_view(sid, i, m)} />
                    <div class="msg asst live" class:hidden=move || !(c.live_on.get() && c.run.with_value(|r| r.sid == c.cur.get()))>
                        <div class="av" inner_html=LOGO></div><div class="md" id="live-md"></div>
                    </div>
                    {move || c.err.get().filter(|(sid, _)| *sid == c.cur.get()).map(|(_, e)| view! {
                        <div class="banner" role="alert"><span class="tx">{e}</span>
                            <button on:click=move |_| { let t = c.run.with_value(|r| r.last_sent.clone()); let sid = c.cur.get_untracked(); c.err.set(None); post_send(c, sid, t); }>"Retry"</button>
                            <button class="x" aria-label="Fehlermeldung schließen" title="Schließen" on:click=move |_| c.err.set(None)>"×"</button></div>
                    })}
                    {move || (c.running_in(&c.cur.get()) && !c.live_on.get()).then(|| view! { <div class="working"><span class="spin"></span><span>{if c.phase.get() == Phase::Stopping { "Stopping…" } else { "Working…" }}</span><span>{elapsed}</span></div> })}
                </div>
            </div>
            <button class="jump" class:show=move || jump.get() on:click=move |_| { to_bottom(); jump.set(false); }>"Jump to latest ↓"</button>
            <div class="cmp"><div class="box">
                <textarea id="inp" node_ref=input rows="1" aria-label="Message" placeholder="Ask Machine God to do something…  (Enter to send, Shift+Enter for a new line)"
                    on:keydown=move |e: web_sys::KeyboardEvent| {
                        if e.key() == "Enter" && !e.shift_key() && !e.is_composing() { e.prevent_default(); on_send(); }
                        else if e.key() == "ArrowUp" && draft.get_untracked().is_empty() { let t = c.run.with_value(|r| r.last_sent.clone()); if !t.is_empty() { e.prevent_default(); draft.set(t.clone()); if let Some(i) = input.get_untracked() { i.set_value(&t); } } }
                    }
                    on:input=move |e| { draft.set(event_target_value(&e)); if let Some(i) = input.get_untracked() { let _ = i.style(("height", "auto")); let _ = i.style(("height", format!("{}px", i.scroll_height().min(240)))); } }></textarea>
                <div class="tools">
                    <select aria-label="Model" title="Model" disabled=move || !models_ok.get() on:change=move |e| set_model(event_target_value(&e))>
                        {move || if !models_ok.get() { view! { <option>"Modelle laden…"</option> }.into_any() } else {
                            let cur = c.model.get_untracked();
                            groups.get().into_iter().map(|(g, ms)| view! { <optgroup label=g>{ms.into_iter().map(|m| { let sel = m == cur; view! { <option value=m.clone() selected=sel>{m.clone()}</option> } }).collect_view()}</optgroup> }).collect_view().into_any() }}
                    </select>
                    <span class="sp"></span>
                    <span class="hint">{move || if c.auth.get().map_or(false, |a| a.get("effective").and_then(|e| e.as_str()) == Some("omni") && a.get("omnibrain_ok").and_then(|v| v.as_bool()) == Some(false)) { "Omni-Brain getrennt: Antworten schlagen fehl" } else { "" }}</span>
                    <button class="send" class:stop=move || here() && matches!(c.phase.get(), Phase::Working | Phase::Reconnecting) class:wait=move || here() && matches!(c.phase.get(), Phase::Sending | Phase::Stopping)
                        disabled=move || c.busy_elsewhere() || (here() && matches!(c.phase.get(), Phase::Sending | Phase::Stopping)) || (c.phase.get() == Phase::Idle && draft.get().trim().is_empty())
                        on:click=move |_| on_send()
                        aria-label=move || if c.busy_elsewhere() { "Send (a run is active in another session)" } else { match c.phase.get() { Phase::Idle => "Send", Phase::Sending => "Sending", Phase::Stopping => "Stopping", _ => "Stop" } }
                        inner_html=move || if c.busy_elsewhere() { ICON_SEND.to_string() } else { match c.phase.get() { Phase::Idle => ICON_SEND.to_string(), Phase::Sending | Phase::Stopping => "<span class=\"spin\"></span>".to_string(), _ => ICON_STOP.to_string() } }></button>
                </div>
            </div></div>
        </div>
    }
}

fn request_scroll() {
    if let Some(w) = web_sys::window() {
        let cb = wasm_bindgen::closure::Closure::once_into_js(|| to_bottom());
        let _ = w.request_animation_frame(cb.unchecked_ref());
    }
}
