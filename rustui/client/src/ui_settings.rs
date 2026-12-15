//! Settings view: profile, retina devices, voice and Chrome (host bridge), data export, auth mode, connectors, local sessions.
use crate::api::{self, sleep};
use crate::ui::{ctx, enc, reset_all, Ctx};
use leptos::prelude::*;
use leptos::task::spawn_local;
use serde_json::{json, Value};

fn s(v: &Value, k: &str) -> String {
    v.get(k).map(|x| x.as_str().map(|s| s.to_string()).unwrap_or_else(|| x.to_string())).unwrap_or_default()
}

#[component]
pub fn Settings() -> impl IntoView {
    let c = ctx();
    view! {
        <div class="settings">
            <Profile />
            <Devices />
            <Voice />
            <DataCard />
            <AuthCard />
            <section class="card"><h3>"Local data"</h3>
                <div class="rn">"Sessions are stored in this browser only (Machine God keeps its own memory)."</div>
                <button on:click=move |_| reset_all(c)>"Delete all local sessions…"</button></section>
        </div>
    }
}

#[component]
fn Profile() -> impl IntoView {
    let c = ctx();
    let name = RwSignal::new(String::new());
    let lang = RwSignal::new(String::new());
    let bio = RwSignal::new(String::new());
    let birth = RwSignal::new(String::new());
    let occ = RwSignal::new(String::new());
    let other = RwSignal::new(String::new());
    let use_cases = RwSignal::new(Vec::<String>::new());
    let choices = RwSignal::new(Vec::<String>::new());
    let approvals = RwSignal::new(Vec::<(String, String, bool, bool, String)>::new()); // key, label, on, enforced, how
    let msg = RwSignal::new((String::new(), false));
    let fill = move |d: &Value| {
        name.set(s(d, "name"));
        lang.set(s(d, "lang"));
        bio.set(s(d, "bio"));
        birth.set(s(d, "birth_date"));
        occ.set(s(d, "occupation"));
        other.set(s(d, "use_case_other"));
        use_cases.set(d.get("use_cases").and_then(|a| a.as_array()).map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect()).unwrap_or_default());
        if let Some(a) = d.get("use_case_choices").and_then(|a| a.as_array()) {
            choices.set(a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect());
        }
        let on = d.get("approvals").cloned().unwrap_or(Value::Null);
        approvals.set(d.get("approval_info").and_then(|a| a.as_array()).map(|a| a.iter().map(|i| {
            let k = s(i, "key");
            (k.clone(), s(i, "label"), on.get(&k).and_then(|v| v.as_bool()) == Some(true), i.get("enforced").and_then(|v| v.as_bool()) == Some(true), s(i, "how"))
        }).collect()).unwrap_or_default());
    };
    let load = move || {
        if c.tab.get_untracked() != "settings" || c.down() {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/profile", 8000).await;
            if d.ok() {
                fill(&d.json);
            } else if let Some(e) = d.error {
                msg.set((e, true));
            }
        });
    };
    Effect::new(move |_| {
        c.tab.track();
        c.recon.track();
        load();
    });
    let save = move |_| {
        if name.get_untracked().trim().is_empty() {
            msg.set(("name required".into(), true));
            return;
        }
        let mut ap = serde_json::Map::new();
        for (k, _, on, _, _) in approvals.get_untracked() {
            ap.insert(k, json!(on));
        }
        let body = json!({"name": name.get_untracked().trim(), "lang": lang.get_untracked().trim(), "bio": bio.get_untracked(), "birth_date": birth.get_untracked(), "occupation": occ.get_untracked(),
            "use_case_other": other.get_untracked(), "use_cases": use_cases.get_untracked(), "approvals": ap});
        msg.set(("saving…".into(), false));
        spawn_local(async move {
            let r = api::post("/api/profile", &body, 15000).await;
            match r.error {
                Some(e) => msg.set((e, true)),
                None => {
                    fill(&r.json);
                    msg.set(("saved".into(), false));
                }
            }
        });
    };
    let field = |label: &'static str, sig: RwSignal<String>, ty: &'static str, max: i32| view! {
        <div class="fld"><label>{label}</label><input type=ty maxlength=max prop:value=move || sig.get() on:input=move |e| sig.set(event_target_value(&e)) autocomplete="off" /></div> };
    view! {
        <section class="card"><h3>"Profile"</h3>
            <div class="rn">"Stored on this machine only, in profile.json."</div>
            {field("Name", name, "text", 60)}
            {field("Language", lang, "text", 20)}
            {field("Birth date", birth, "date", 10)}
            {field("Occupation", occ, "text", 80)}
            <div class="fld"><label>"About you"</label><textarea rows="3" maxlength="1000" prop:value=move || bio.get() on:input=move |e| bio.set(event_target_value(&e))></textarea>
                <div class="rn">{move || format!("{} / 1000 characters", bio.get().chars().count())}</div></div>
            <div class="fld"><label>"Use cases"</label><div class="chk-grid">
                {move || choices.get().into_iter().map(|u| { let u2 = u.clone(); let u3 = u.clone(); view! {
                    <label class="chk"><input type="checkbox" prop:checked=move || use_cases.get().contains(&u2)
                        on:change=move |e| { let on = event_target_checked(&e); let u = u3.clone(); use_cases.update(|v| { v.retain(|x| *x != u); if on { v.push(u); } }); } /><span>{u}</span></label> } }).collect_view()}</div></div>
            {field("Other", other, "text", 120)}
            <div class="fld"><label>"Approvals (all off until you switch them on)"</label>
                {move || approvals.get().into_iter().map(|(k, label, on, enf, how)| { let k2 = k.clone(); view! {
                    <label class="chk" title=how><input type="checkbox" prop:checked=on on:change=move |e| { let on = event_target_checked(&e); let k = k2.clone(); approvals.update(|v| for x in v.iter_mut() { if x.0 == k { x.2 = on; } }); } />
                        <span>{label}</span><span class="tag">{if enf { "enforced" } else { "recorded only" }}</span></label> } }).collect_view()}
                <div class="rn">"Always asks first: sending messages, deleting data, money, trading."</div></div>
            <button on:click=save>"Save profile"</button>
            <span class=move || if msg.get().1 { "msg err" } else { "msg" }>{move || msg.get().0}</span>
        </section>
    }
}

#[component]
fn Devices() -> impl IntoView {
    let c = ctx();
    let devs = RwSignal::new(Vec::<Value>::new());
    let msg = RwSignal::new((String::new(), false));
    let token = RwSignal::new(String::new());
    let newname = RwSignal::new(String::new());
    let modality = RwSignal::new("video".to_string());
    let reload = RwSignal::new(0u32);
    Effect::new(move |_| {
        c.tab.track();
        c.recon.track();
        reload.track();
        if c.tab.get_untracked() != "settings" || c.down() {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/retina/devices", 8000).await;
            match d.error {
                Some(e) => msg.set((e, true)),
                None => devs.set(d.json.get("devices").and_then(|a| a.as_array()).cloned().unwrap_or_default()),
            }
        });
    });
    let toggle = move |id: String, approved: bool| {
        spawn_local(async move {
            let r = api::post("/api/retina/device", &json!({"id": id, "approved": !approved}), 10000).await;
            if let Some(e) = r.error {
                msg.set((e, true));
            }
            reload.update(|n| *n += 1);
        });
    };
    let add = move |_| {
        let name = newname.get_untracked().trim().to_string();
        if name.is_empty() {
            msg.set(("name required".into(), true));
            return;
        }
        let m = modality.get_untracked();
        spawn_local(async move {
            let r = api::post("/api/retina/register", &json!({"name": name, "modality": m}), 10000).await;
            match r.error {
                Some(e) => msg.set((e, true)),
                None => {
                    newname.set(String::new());
                    msg.set(("device added. new devices start blocked".into(), false));
                    token.set(format!("token for {name} (copy it now, it is not shown again): {}", r.str("token")));
                    reload.update(|n| *n += 1);
                }
            }
        });
    };
    view! {
        <section class="card"><h3>"Retina devices"</h3>
            <div class="rn">"Approve which devices may feed the Retina. Text only, never images. Click a line to approve or block it."</div>
            {["video", "audio", "other"].into_iter().map(|m| view! {
                <div class="dev-group">{m.to_uppercase()}</div>
                {move || { let l: Vec<Value> = devs.get().into_iter().filter(|x| { let mm = s(x, "modality"); (if mm.is_empty() { "other".to_string() } else { mm }) == m }).collect();
                    if l.is_empty() { view! { <div class="rn">"no devices"</div> }.into_any() } else {
                        l.into_iter().map(|d| { let id = s(&d, "id"); let ap = d.get("approved").and_then(|v| v.as_bool()).unwrap_or(false);
                            view! { <div class=if ap { "dev-line on" } else { "dev-line" } role="button" tabindex="0" on:click=move |_| toggle(id.clone(), ap)>
                                <span class="dev-cb">{if ap { "[x]" } else { "[ ]" }}</span><span class="dev-name">{s(&d, "name")}</span><span class="dev-meta">{format!("{}  {}", s(&d, "kind"), s(&d, "id"))}</span></div> } }).collect_view().into_any() } }}
            }).collect_view()}
            <div class="dev-form"><input placeholder="name" maxlength="40" prop:value=move || newname.get() on:input=move |e| newname.set(event_target_value(&e)) />
                <select on:change=move |e| modality.set(event_target_value(&e))><option value="video">"video"</option><option value="audio">"audio"</option></select>
                <button on:click=add>"Add device"</button></div>
            <span class=move || if msg.get().1 { "msg err" } else { "msg" }>{move || msg.get().0}</span>
            {move || (!token.get().is_empty()).then(|| view! { <div class="dev-token">{token.get()}</div> })}
        </section>
    }
}

async fn bridge_post(c: Ctx, path: &str, body: Value) -> Option<Value> {
    let r = api::post(&format!("/bridge{path}"), &body, 10000).await;
    if r.status == 501 {
        c.say("Live voice backend is not installed yet");
        return None;
    }
    if let Some(e) = r.error {
        c.say(e);
        return None;
    }
    Some(r.json)
}

#[component]
fn Voice() -> impl IntoView {
    let c = ctx();
    let st = RwSignal::new((false, false)); // blocked, popup_speak
    let reload = RwSignal::new(0u32);
    Effect::new(move |_| {
        c.tab.track();
        reload.track();
        if c.tab.get_untracked() != "settings" {
            return;
        }
        spawn_local(async move {
            let d = api::get("/bridge/voice/state", 6000).await;
            if d.ok() {
                st.set((d.json.get("blocked").and_then(|v| v.as_bool()).unwrap_or(false), d.json.get("popup_speak").and_then(|v| v.as_bool()).unwrap_or(false)));
            }
        });
    });
    let set = move |which: &'static str, on: bool| {
        spawn_local(async move {
            bridge_post(c, &format!("/voice/{which}"), json!({"on": on})).await;
            reload.update(|n| *n += 1);
        });
    };
    let live = move |_| {
        if st.get_untracked().0 {
            c.say("Live voice is blocked");
            return;
        }
        spawn_local(async move {
            if let Some(j) = bridge_post(c, "/voice/live", json!({})).await {
                if let Some(u) = j.get("url").and_then(|u| u.as_str()) {
                    if web_sys::window().unwrap().open_with_url_and_target_and_features(u, "mgd_voice", "width=520,height=680").ok().flatten().is_none() {
                        c.say("Popup blocked: allow popups for this page");
                    }
                }
            }
        });
    };
    view! {
        <section class="card"><h3>"Voice, sound, Chrome"</h3>
            <label class="chk"><input type="checkbox" prop:checked=move || st.get().0 on:change=move |e| set("block", event_target_checked(&e)) /><span>"Block live voice (owner switch: while on, the microphone never starts and nothing is spoken)"</span></label>
            <label class="chk"><input type="checkbox" prop:checked=move || st.get().1 on:change=move |e| set("popup-speak", event_target_checked(&e)) /><span>"Speak directly when a popup appears (off by default; ignored while voice is blocked)"</span></label>
            <div class="rrow"><button on:click=live>"Live voice"</button>
                <button on:click=move |_| { spawn_local(async move { if bridge_post(c, "/chrome/open", json!({})).await.is_some() { c.say("Chrome window opened"); } }); }>"My Chrome"</button></div>
        </section>
    }
}

#[component]
fn DataCard() -> impl IntoView {
    let c = ctx();
    let info = RwSignal::new(Value::Null);
    Effect::new(move |_| {
        c.tab.track();
        c.recon.track();
        if c.tab.get_untracked() != "settings" || c.down() {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/export/info", 8000).await;
            info.set(d.as_value());
        });
    });
    view! {
        <section class="card"><h3>"Data"</h3>
            <div>"Database: "<span>{move || s(&info.get(), "path")}</span></div>
            <div>"Size: "<span>{move || { let i = info.get(); if i.get("exists").and_then(|v| v.as_bool()) == Some(true) { format!("{} bytes", s(&i, "bytes")) } else { "not found".to_string() } }}</span></div>
            <a class="btn" href="/api/export/unified.db">"Export unified.db"</a>
            <div class="rn">"The export contains your private memory. Keep the file safe."</div>
        </section>
    }
}

#[component]
fn AuthCard() -> impl IntoView {
    let c = ctx();
    let conns = RwSignal::new(Vec::<(String, Value)>::new());
    let reload = RwSignal::new(0u32);
    Effect::new(move |_| {
        c.tab.track();
        c.recon.track();
        reload.track();
        if c.tab.get_untracked() != "settings" || c.down() {
            return;
        }
        spawn_local(async move {
            let d = api::get("/api/connectors", 10000).await;
            if d.ok() {
                conns.set(d.json.as_object().map(|o| o.iter().map(|(k, v)| (k.clone(), v.clone())).collect()).unwrap_or_default());
            }
        });
    });
    let auth_next = move |_| {
        let mode = c.auth.get_untracked().map(|a| s(&a, "mode")).unwrap_or_default();
        let next = match mode.as_str() { "auto" => "omni", "omni" => "subscription", _ => "auto" };
        spawn_local(async move {
            let r = api::post(&format!("/api/auth?set={next}"), &json!({}), 10000).await;
            c.say(match r.error { Some(e) => e, None => format!("auth mode {} -> {} ({})", r.str("mode"), r.str("effective"), r.str("applies")) });
            let a = api::get("/api/auth", 6000).await;
            if a.ok() {
                c.auth.set(Some(a.json.clone()));
            }
        });
    };
    let flip = move |name: String, on: bool| {
        spawn_local(async move {
            let r = api::post(&format!("/api/connector?name={}&on={}", enc(&name), if on { 0 } else { 1 }), &json!({}), 15000).await;
            if let Some(e) = r.error {
                c.say(e);
            }
            sleep(200).await;
            reload.update(|n| *n += 1);
        });
    };
    view! {
        <section class="card"><h3>"Auth and connectors"</h3>
            <div><button on:click=auth_next title="click to change (auto, omni, subscription)">{move || match c.auth.get() { Some(a) => format!("auth: {}{}", s(&a, "effective"), if s(&a, "mode") == "auto" { " (auto)" } else { "" }), None => "auth: ?".to_string() }}</button></div>
            <div class="rrow">
                {move || conns.get().into_iter().map(|(k, v)| { let on = v.get("on").and_then(|b| b.as_bool()).unwrap_or(false); let k2 = k.clone(); let note = s(&v, "note");
                    view! { <button class=if on { "pill-on" } else { "pill-off" } title=note on:click=move |_| flip(k2.clone(), on)>{format!("{}: {}", s(&v, "label"), if on { "on" } else { "off" })}</button> } }).collect_view()}
            </div>
        </section>
    }
}
