//! MRO/v1: bounded, read-only, contrastive evidence projection.
//! No model, network, DB writer, effect authority or truth promotion.
pub mod build;
pub mod evidence;
pub mod feedback;
pub mod host;
pub mod metrics;
pub mod normalize;
pub mod prestage;
pub mod project;
pub mod runtime;
pub mod trigger;
pub mod types;
pub use build::build;
pub use project::project;
pub use types::*;
#[cfg(test)]
#[allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::many_single_char_names,
    clippy::similar_names,
    clippy::field_reassign_with_default
)]
mod tests;

pub mod mg_adapter;
