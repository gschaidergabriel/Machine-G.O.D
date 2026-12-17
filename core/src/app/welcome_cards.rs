// SPDX-License-Identifier: Apache-2.0

//! Input handling for the live welcome: quick-action cards and the pause
//! control. Keys: Alt+1..Alt+3 prefill a card prompt, Alt+P toggles the banner.
//! Mouse: a left click inside a card or on the control. The rectangles come
//! from `ui::welcome_cards::geometry`, the same function the renderer uses.

use super::{App, FocusOwner, SurfaceMode};
use crate::ui::welcome_cards::{self, CARDS, Geometry};
use crossterm::event::{KeyCode, KeyEvent, KeyModifiers, MouseButton, MouseEvent, MouseEventKind};
use std::time::Instant;

/// The welcome is live and the user may act on it: chat view, no popup or
/// autocomplete, nothing pending that owns focus.
fn live_width(app: &App, now: Instant) -> Option<u16> {
    if app.surface_mode != SurfaceMode::Chat
        || app.focus_owner() != FocusOwner::Input
        || app.active_autocomplete_kind().is_some()
    {
        return None;
    }
    crate::ui::interactive_welcome_width(app, now)
}

/// Whether mouse reporting should be on: exactly while the interactive
/// welcome (cards and pause control) is shown in the chat view.
pub(crate) fn mouse_capture_wanted(app: &App, width: u16, now: Instant) -> bool {
    app.surface_mode == SurfaceMode::Chat
        && app
            .transcript
            .messages
            .first()
            .and_then(crate::ui::welcome_block)
            .is_some_and(|block| crate::ui::welcome_interactive(app, block, width, now).is_some())
}

fn banner_geometry(app: &App, width: u16) -> Option<Geometry> {
    let banner = crate::ui::machine_god_banner(width)?;
    Some(welcome_cards::geometry(banner, width, app.startup.banner_paused()))
}

/// Puts card `index`'s prompt into an empty composer, cursor at the end.
/// Returns whether the composer changed.
fn prefill(app: &mut App, index: usize) -> bool {
    let Some(card) = CARDS.get(index) else { return false };
    if !app.composer_access().can_edit() || !app.input.is_empty() || !app.input.images().is_empty()
    {
        return false;
    }
    app.input.set_text(card.prompt);
    true
}

fn toggle_pause(app: &mut App) -> bool {
    app.startup.toggle_banner_paused();
    true
}

/// Alt+1..3 and Alt+P while the welcome is live. `None` = not ours.
pub(crate) fn handle_key(app: &mut App, key: KeyEvent, now: Instant) -> Option<bool> {
    if key.modifiers != KeyModifiers::ALT {
        return None;
    }
    let KeyCode::Char(ch) = key.code else { return None };
    let action = match ch {
        '1'..='3' => Some(usize::from(u8::try_from(ch).unwrap_or(b'1') - b'1')),
        'p' | 'P' => None,
        _ => return None,
    };
    live_width(app, now)?;
    Some(match action {
        Some(index) => prefill(app, index),
        None => toggle_pause(app),
    })
}

/// Left click on a card or the control. `None` = not ours.
pub(crate) fn handle_mouse(app: &mut App, mouse: MouseEvent, now: Instant) -> Option<bool> {
    if mouse.kind != MouseEventKind::Down(MouseButton::Left)
        || app.chat_render.viewport.is_reading()
    {
        return None;
    }
    let width = live_width(app, now)?;
    let geometry = banner_geometry(app, width)?;
    let region = app.chat_render.live_region;
    // Welcome row 0 is live row 0 while the welcome is the whole transcript.
    let row = mouse
        .row
        .checked_sub(region.live_top)
        .filter(|row| *row < region.live_height)?
        .saturating_add(region.hidden_rows_above);
    if geometry.control.contains(mouse.column, row) {
        return Some(toggle_pause(app));
    }
    let index = welcome_cards::card_at(&geometry, mouse.column, row)?;
    Some(prefill(app, index))
}

#[cfg(test)]
pub(crate) mod testing {
    use super::*;

    pub(crate) fn geometry_for(app: &App, width: u16) -> Geometry {
        banner_geometry(app, width).expect("geometry")
    }

    /// Screen cell of a welcome-relative rectangle's top-left corner, as the
    /// mouse hit-test maps it.
    pub(crate) fn click_row_for(app: &App, rect: welcome_cards::Rect) -> (u16, u16) {
        let region = app.chat_render.live_region;
        (rect.x, region.live_top + rect.y - region.hidden_rows_above)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::app::test_support::welcome_lifecycle_app;
    use crossterm::event::KeyEventKind;

    const TOP: u16 = 5;

    fn live_app(now: Instant) -> App {
        let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
        app.chat_render.live_region.live_top = TOP;
        app.chat_render.live_region.live_height = 30;
        app
    }

    fn alt(ch: char) -> KeyEvent {
        KeyEvent::new_with_kind(KeyCode::Char(ch), KeyModifiers::ALT, KeyEventKind::Press)
    }

    fn click(col: u16, row: u16) -> MouseEvent {
        MouseEvent {
            kind: MouseEventKind::Down(MouseButton::Left),
            column: col,
            row,
            modifiers: KeyModifiers::NONE,
        }
    }

    fn geometry_of(app: &App) -> Geometry {
        banner_geometry(app, app.chat_render.terminal_size().width).expect("geometry")
    }

    #[test]
    fn alt_digits_prefill_only_an_empty_composer() {
        let now = Instant::now();
        for (index, card) in CARDS.iter().enumerate() {
            let mut app = live_app(now);
            let digit = char::from(b'1' + u8::try_from(index).unwrap());
            assert_eq!(handle_key(&mut app, alt(digit), now), Some(true));
            assert_eq!(app.input.text(), card.prompt);
            let (row, col) = app.input.cursor();
            assert_eq!((row, col), (0, card.prompt.chars().count()), "cursor at the end");
            // Typed text is never destroyed: second press is a no-op.
            let other = char::from(b'1' + u8::try_from((index + 1) % 3).unwrap());
            assert_eq!(handle_key(&mut app, alt(other), now), Some(false));
            assert_eq!(app.input.text(), card.prompt);
        }
        let mut app = live_app(now);
        app.input.set_text("typed");
        assert_eq!(handle_key(&mut app, alt('2'), now), Some(false));
        assert_eq!(app.input.text(), "typed");
    }

    #[test]
    fn keys_are_ignored_when_the_welcome_is_not_live() {
        let now = Instant::now();
        let mut app = live_app(now);
        app.push_message_tracked(crate::app::ChatMessage::new(
            crate::app::MessageRole::User,
            vec![crate::app::MessageBlock::Text(crate::app::TextBlock::from_complete("hi"))],
            None,
        ));
        assert_eq!(handle_key(&mut app, alt('1'), now), None);
        assert_eq!(handle_key(&mut app, alt('p'), now), None);
        assert!(app.input.is_empty());
        let mut app = live_app(now);
        app.surface_mode = SurfaceMode::Fullscreen(crate::app::FullscreenView::Config);
        assert_eq!(handle_key(&mut app, alt('1'), now), None);
        // Plain digits and other modifiers are not ours.
        let mut app = live_app(now);
        let plain = KeyEvent::new(KeyCode::Char('1'), KeyModifiers::NONE);
        assert_eq!(handle_key(&mut app, plain, now), None);
    }

    #[test]
    fn click_inside_card_prefills_that_prompt_and_outside_does_nothing() {
        let now = Instant::now();
        let probe = live_app(now);
        let geometry = geometry_of(&probe);
        for (index, card) in CARDS.iter().enumerate() {
            let rect = geometry.cards[index];
            // all four corners of the rectangle hit; one cell beyond misses
            for (dx, dy) in [(0, 0), (rect.w - 1, 0), (0, rect.h - 1), (rect.w - 1, rect.h - 1)] {
                let mut app = live_app(now);
                let out = handle_mouse(&mut app, click(rect.x + dx, TOP + rect.y + dy), now);
                assert_eq!(out, Some(true), "card {index} corner {dx},{dy}");
                assert_eq!(app.input.text(), card.prompt);
            }
            for (col, row) in [
                (rect.x + rect.w, TOP + rect.y),
                (rect.x, TOP + rect.y + rect.h),
                (rect.x, TOP + rect.y - 1),
            ] {
                let mut app = live_app(now);
                let hit = handle_mouse(&mut app, click(col, row), now);
                assert!(app.input.is_empty(), "outside click must not prefill ({col},{row})");
                assert!(hit != Some(true) || card_at_other(&geometry, col, row - TOP).is_some());
            }
        }
        // A click far away, above the live area and below it.
        for row in [0, TOP - 1, TOP + 30] {
            let mut app = live_app(now);
            assert_eq!(handle_mouse(&mut app, click(10, row), now), None);
            assert!(app.input.is_empty());
        }
        // Non-left buttons and scrolls are not ours.
        let mut app = live_app(now);
        let rect = geometry.cards[0];
        let right = MouseEvent {
            kind: MouseEventKind::Down(MouseButton::Right),
            ..click(rect.x, TOP + rect.y)
        };
        assert_eq!(handle_mouse(&mut app, right, now), None);
    }

    fn card_at_other(geometry: &Geometry, col: u16, row: u16) -> Option<usize> {
        welcome_cards::card_at(geometry, col, row)
    }

    #[test]
    fn click_maps_through_hidden_rows_and_never_destroys_typed_text() {
        let now = Instant::now();
        let mut app = live_app(now);
        app.chat_render.live_region.hidden_rows_above = 3;
        let rect = geometry_of(&app).cards[1];
        // Row 3 of the welcome is scrolled out; the card now sits 3 rows higher.
        assert_eq!(handle_mouse(&mut app, click(rect.x, TOP + rect.y - 3), now), Some(true));
        assert_eq!(app.input.text(), CARDS[1].prompt);
        let mut typed = live_app(now);
        typed.input.set_text("keep me");
        let rect = geometry_of(&typed).cards[0];
        assert_eq!(handle_mouse(&mut typed, click(rect.x, TOP + rect.y), now), Some(false));
        assert_eq!(typed.input.text(), "keep me");
    }

    #[test]
    fn pause_toggles_by_key_and_click_and_stops_frame_requests() {
        let now = Instant::now();
        let mut app = live_app(now);
        assert!(!app.startup.banner_paused());
        assert_eq!(handle_key(&mut app, alt('p'), now), Some(true));
        assert!(app.startup.banner_paused());
        // Paused: the banner draws frame 0 and never asks for another frame.
        for ms in [0, 150, 700, 3100] {
            let t = now + std::time::Duration::from_millis(ms);
            assert_eq!(crate::ui::banner_live_frame_now(&app, t), Some(0));
        }
        let t = now + std::time::Duration::from_millis(700);
        app.startup.note_banner_frame(0);
        assert!(!app.startup.note_banner_frame(
            crate::ui::banner_live_frame_now(&app, t).expect("live while paused")
        ));
        let play = geometry_of(&app).control;
        assert_eq!(handle_mouse(&mut app, click(play.x, TOP + play.y), now), Some(true));
        assert!(!app.startup.banner_paused());
        let running =
            crate::ui::banner_live_frame_now(&app, now + std::time::Duration::from_millis(705));
        assert_ne!(running, Some(0), "play resumes the loop");
        // Clicking beside the control does nothing.
        let control = geometry_of(&app).control;
        assert_eq!(
            handle_mouse(&mut app, click(control.x.saturating_sub(1), TOP + control.y), now),
            None
        );
        assert!(!app.startup.banner_paused());
    }

    #[test]
    fn mouse_capture_is_wanted_only_while_the_interactive_welcome_is_shown() {
        let now = Instant::now();
        let app = live_app(now);
        assert!(mouse_capture_wanted(&app, 120, now));
        assert!(mouse_capture_wanted(&app, 80, now));
        // Below the banner threshold the cards are not shown.
        assert!(!mouse_capture_wanted(&app, 79, now));
        assert!(!mouse_capture_wanted(&app, 60, now));
        // Motion disabled: no cards, no capture.
        let (reduced, _) = welcome_lifecycle_app(now, true, Some(true));
        assert!(!mouse_capture_wanted(&reduced, 120, now));
        // Committed after the first transcript content.
        let mut committed = live_app(now);
        committed.push_message_tracked(crate::app::ChatMessage::new(
            crate::app::MessageRole::User,
            vec![crate::app::MessageBlock::Text(crate::app::TextBlock::from_complete("hi"))],
            None,
        ));
        assert!(!mouse_capture_wanted(&committed, 120, now));
        // Not in a fullscreen view.
        let mut full = live_app(now);
        full.surface_mode = SurfaceMode::Fullscreen(crate::app::FullscreenView::Config);
        assert!(!mouse_capture_wanted(&full, 120, now));
    }

    #[test]
    fn wheel_scroll_still_reaches_the_viewport_while_capture_is_on() {
        let now = Instant::now();
        let mut app = live_app(now);
        let scroll = MouseEvent {
            kind: MouseEventKind::ScrollDown,
            column: 10,
            row: TOP + 2,
            modifiers: KeyModifiers::NONE,
        };
        // The card handler leaves scroll events alone, so the scroll branch gets them.
        assert_eq!(handle_mouse(&mut app, scroll, now), None);
    }
}
