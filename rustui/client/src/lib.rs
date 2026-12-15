//! Machine God Desk client. `conn`, `chat`, `stream`, `md`, `store`, `lage` are plain Rust (tested with `cargo test` on the host);
//! `api` and `ui*` only exist for wasm32.
pub mod chat;
pub mod conn;
pub mod lage;
pub mod md;
pub mod store;
pub mod stream;
#[cfg(target_arch = "wasm32")]
pub mod api;
#[cfg(target_arch = "wasm32")]
pub mod ui;
#[cfg(target_arch = "wasm32")]
mod ui_chat;
#[cfg(target_arch = "wasm32")]
mod ui_panels;
#[cfg(target_arch = "wasm32")]
mod ui_settings;
#[cfg(target_arch = "wasm32")]
mod ui_views;
