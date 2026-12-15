#[cfg(target_arch = "wasm32")]
fn main() {
    mgd_rustui_client::ui::start();
}
#[cfg(not(target_arch = "wasm32"))]
fn main() {
    eprintln!("mgd-rustui-client is a wasm32 binary: build with rustui/build-client.sh");
}
