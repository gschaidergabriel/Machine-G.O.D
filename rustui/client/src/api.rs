//! fetch wrapper (wasm only): never panics, never throws; every failure becomes an `Api` with a kind and a human text.
use crate::conn::{human_error, Kind};
use serde_json::Value;
use wasm_bindgen::prelude::*;
use wasm_bindgen_futures::JsFuture;

pub struct Api {
    pub status: u16,
    pub kind: Kind,
    pub json: Value,
    pub raw: String,
    pub error: Option<String>,
}

impl Api {
    /// the answer as lage/desk logic wants it: the JSON object plus error/kind/status when the call failed
    pub fn as_value(&self) -> Value {
        let mut v = if self.json.is_object() { self.json.clone() } else { serde_json::json!({}) };
        if let (Some(e), Some(o)) = (&self.error, v.as_object_mut()) {
            o.insert("error".into(), Value::String(e.clone()));
            o.insert("raw".into(), Value::String(self.raw.clone()));
            o.insert("status".into(), serde_json::json!(self.status));
            o.insert("kind".into(), Value::String(match self.kind { Kind::Net => "net", Kind::Timeout => "timeout", Kind::Vm => "vm", Kind::Http => "http" }.into()));
        }
        v
    }
    pub fn ok(&self) -> bool {
        self.error.is_none()
    }
    pub fn str(&self, k: &str) -> String {
        self.json.get(k).and_then(|v| v.as_str()).unwrap_or("").to_string()
    }
}

pub fn now_ms() -> f64 {
    js_sys::Date::now()
}

pub async fn sleep(ms: u32) {
    let p = js_sys::Promise::new(&mut |res, _| {
        if let Some(w) = web_sys::window() {
            let _ = w.set_timeout_with_callback_and_timeout_and_arguments_0(&res, ms as i32);
        }
    });
    let _ = JsFuture::from(p).await;
}

/// polling sleep: `localStorage mgdrust.poll_scale=N` makes every poll loop N times faster (accelerated leak tests; unset = production timing)
pub async fn psleep(ms: u32) {
    let scale: u32 = ls_get("mgdrust.poll_scale").and_then(|v| v.parse().ok()).unwrap_or(1).clamp(1, 100);
    sleep((ms / scale).max(20)).await;
}

pub fn hidden() -> bool {
    web_sys::window().and_then(|w| w.document()).map_or(false, |d| d.visibility_state() == web_sys::VisibilityState::Hidden)
}

pub async fn get(path: &str, timeout_ms: u32) -> Api {
    call(path, None, timeout_ms).await
}

pub async fn post(path: &str, body: &Value, timeout_ms: u32) -> Api {
    call(path, Some(body.to_string()), timeout_ms).await
}

async fn call(path: &str, body: Option<String>, timeout_ms: u32) -> Api {
    let fail = |kind: Kind, raw: &str| Api { status: 0, kind, json: Value::Null, raw: raw.into(), error: Some(human_error(raw, 0, kind)) };
    let Some(win) = web_sys::window() else { return fail(Kind::Net, "no window") };
    let Ok(ctrl) = web_sys::AbortController::new() else { return fail(Kind::Net, "no abort") };
    let init = web_sys::RequestInit::new();
    init.set_method(if body.is_some() { "POST" } else { "GET" });
    init.set_signal(Some(&ctrl.signal()));
    if let Some(b) = &body {
        let h = web_sys::Headers::new().unwrap();
        let _ = h.set("Content-Type", "application/json");
        let _ = h.set("X-MGD", "1");
        init.set_headers(&h);
        init.set_body(&JsValue::from_str(b));
    }
    let c2 = ctrl.clone();
    let timed_out = std::rc::Rc::new(std::cell::Cell::new(false));
    let t2 = timed_out.clone();
    let cb = Closure::once_into_js(move || {
        t2.set(true);
        c2.abort();
    });
    let timer = win.set_timeout_with_callback_and_timeout_and_arguments_0(cb.unchecked_ref(), timeout_ms as i32).ok();
    let resp = JsFuture::from(win.fetch_with_str_and_init(path, &init)).await;
    let resp: web_sys::Response = match resp {
        Ok(r) => r.unchecked_into(),
        Err(_) => {
            if let Some(t) = timer {
                win.clear_timeout_with_handle(t);
            }
            return if timed_out.get() { fail(Kind::Timeout, "timeout") } else { fail(Kind::Net, "network") };
        }
    };
    let status = resp.status();
    let text = match resp.text() {
        Ok(p) => JsFuture::from(p).await.ok().and_then(|v| v.as_string()).unwrap_or_default(),
        Err(_) => String::new(),
    };
    if let Some(t) = timer {
        win.clear_timeout_with_handle(t);
    }
    let json: Value = serde_json::from_str(&text).unwrap_or(Value::Null);
    let in_body = json.get("error").and_then(|e| e.as_str()).map(|s| s.to_string());
    let kind = if matches!(status, 502 | 503 | 504) || in_body.as_deref().map_or(false, |e| e.to_lowercase().contains("initiali")) { Kind::Vm } else { Kind::Http };
    let error = if status >= 400 || in_body.is_some() { Some(human_error(in_body.as_deref().unwrap_or(&text), status, kind)) } else { None };
    Api { status, kind, json, raw: in_body.unwrap_or(text), error }
}

pub fn ls_get(k: &str) -> Option<String> {
    web_sys::window()?.local_storage().ok()??.get_item(k).ok()?
}

pub fn ls_set(k: &str, v: &str) {
    if let Some(Some(s)) = web_sys::window().and_then(|w| w.local_storage().ok()) {
        let _ = s.set_item(k, v);
    }
}
