// SPDX-License-Identifier: Apache-2.0

use super::*;
use crate::app::test_support::{output_region, welcome_lifecycle_app};
use crate::ui::welcome_cards::{self, CARDS};
use unicode_width::UnicodeWidthStr;

fn live_text(app: &mut App, width: u16, now: Instant) -> Vec<String> {
    let rows =
        serialize_live_rows_at(app, width, &BTreeSet::new(), now, &LayoutControl::uninterrupted());
    let id = match &app.transcript.messages[0].blocks[0] {
        MessageBlock::Welcome(block) => HistoryOutputId::Block(block.id),
        _ => panic!("welcome"),
    };
    output_region(&rows, &id).1
}

fn geometry_at(width: u16, paused: bool) -> welcome_cards::Geometry {
    let banner = crate::ui::machine_god_banner(width).expect("banner");
    welcome_cards::geometry(banner, width, paused)
}

/// Display column of the first occurrence of `needle` in `row`.
fn column_of(row: &str, needle: &str) -> usize {
    UnicodeWidthStr::width(&row[..row.find(needle).expect("needle")])
}

fn card_top_row(text: &[String]) -> usize {
    text.iter().position(|row| row.contains('\u{256d}')).expect("card top border")
}

#[test]
fn cards_render_within_the_terminal_at_all_banner_widths() {
    let now = Instant::now();
    for width in [80u16, 100, 120, 160] {
        let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
        let text = live_text(&mut app, width, now);
        for row in &text {
            assert!(UnicodeWidthStr::width(row.as_str()) <= usize::from(width), "{width}: {row}");
        }
        for card in &CARDS {
            assert!(text.iter().any(|row| row.contains(card.title)), "{width}: {}", card.title);
        }
        let full = width >= 100;
        for card in &CARDS {
            assert_eq!(
                text.iter().any(|row| row.contains(card.subtitle)),
                full,
                "{width}: subtitle {}",
                card.subtitle
            );
        }
        assert!(text.iter().any(|row| row.contains(welcome_cards::HINT)), "{width}");
        let geometry = geometry_at(width, false);
        assert_eq!(geometry.with_subtitle, full);
        let top = card_top_row(&text);
        let height = usize::from(geometry.cards[0].h);
        assert_eq!(
            text[top..]
                .iter()
                .take_while(|row| row.contains('\u{2502}')
                    || row.contains('\u{256d}')
                    || row.contains('\u{2570}'))
                .count(),
            height,
            "{width}: card rows"
        );
    }
}

#[test]
fn geometry_matches_rendered_positions() {
    let now = Instant::now();
    for width in [80u16, 100, 120, 160] {
        let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
        let text = live_text(&mut app, width, now);
        let geometry = geometry_at(width, false);
        assert_eq!(card_top_row(&text), usize::from(geometry.cards_top), "{width}");
        let top = &text[card_top_row(&text)];
        let mut from = 0;
        for rect in geometry.cards {
            let rest = &top[from..];
            let offset = rest.find('\u{256d}').expect("top-left corner");
            from += offset;
            assert_eq!(UnicodeWidthStr::width(&top[..from]), usize::from(rect.x), "{width}");
            let corner_end = top[from..].find('\u{256e}').expect("top-right corner") + from;
            let drawn = UnicodeWidthStr::width(&top[from..corner_end + '\u{256e}'.len_utf8()]);
            assert_eq!(drawn, usize::from(rect.w), "{width}");
            from = corner_end + '\u{256e}'.len_utf8();
        }
        let hint_row = &text[usize::from(geometry.hint.y)];
        assert_eq!(column_of(hint_row, "Alt+1"), usize::from(geometry.hint.x), "{width}");
        let control_row = &text[usize::from(geometry.control.y)];
        assert_eq!(column_of(control_row, "[ "), usize::from(geometry.control.x), "{width}");
        assert_eq!(
            UnicodeWidthStr::width(control_row.trim_end()),
            usize::from(geometry.control.x + geometry.control.w),
            "{width}"
        );
        // Total width stays within the banner and the row is centred like it.
        let banner = crate::ui::machine_god_banner(width).expect("banner");
        let left = geometry.cards[0].x;
        let right = geometry.cards[2].x + geometry.cards[2].w;
        assert!(right - left <= banner.cols());
        assert!(left.abs_diff(width - right) <= 1, "{width}: centred");
    }
}

#[test]
fn paused_control_reads_play_and_banner_is_frame_zero() {
    let now = Instant::now();
    let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
    let running = live_text(&mut app, 120, now);
    let geometry = geometry_at(120, false);
    assert!(running[usize::from(geometry.control.y)].contains("pause"));
    app.startup.toggle_banner_paused();
    let later = std::time::Duration::from_millis(100 * 7 + 5);
    let paused_a = live_text(&mut app, 120, now);
    let paused_b = live_text(&mut app, 120, now + later);
    let geometry = geometry_at(120, true);
    assert!(paused_a[usize::from(geometry.control.y)].contains("play"));
    assert_eq!(paused_a, paused_b, "paused banner does not move");
    app.startup.toggle_banner_paused();
    let resumed = live_text(&mut app, 120, now + later);
    assert_ne!(resumed, paused_a, "play resumes the loop");
}

#[test]
fn committed_welcome_has_no_cards_hint_or_control() {
    let now = Instant::now();
    let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
    app.push_message_tracked(ChatMessage::new(
        MessageRole::User,
        vec![MessageBlock::Text(TextBlock::from_complete("PROMPT"))],
        None,
    ));
    let text = live_text(&mut app, 120, now);
    assert!(!text.iter().any(|row| row.contains('\u{256d}') || row.contains("Alt+1")));
    assert!(!text.iter().any(|row| row.contains("pause") || row.contains("play")));
    for card in &CARDS {
        assert!(!text.iter().any(|row| row.contains(card.title)), "{}", card.title);
    }
}

#[test]
fn reduced_motion_and_narrow_widths_show_no_interactive_parts() {
    let now = Instant::now();
    let (mut reduced, _) = welcome_lifecycle_app(now, true, Some(true));
    let text = live_text(&mut reduced, 120, now);
    assert!(!text.iter().any(|row| row.contains('\u{256d}') || row.contains("pause")));
    let (mut app, _) = welcome_lifecycle_app(now, true, Some(false));
    let text = live_text(&mut app, 60, now);
    assert!(!text.iter().any(|row| row.contains('\u{256d}') || row.contains("Alt+1")));
}
