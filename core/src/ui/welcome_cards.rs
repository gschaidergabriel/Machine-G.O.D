// SPDX-License-Identifier: Apache-2.0

//! Quick-action cards and the pause control on the live stacked welcome.
//!
//! `geometry` is the single source of truth for where everything sits,
//! relative to the first row of the welcome block: the renderer draws at these
//! rectangles and the mouse hit-test reads the same ones.

use crate::ui::machine_god_art::Banner;
use crate::ui::theme;
use crate::ui::wrap::display_width;
use ratatui::style::{Color, Modifier, Style};
use ratatui::text::{Line, Span};

pub(crate) const CARD_COUNT: usize = 3;
const CARD_GAP: u16 = 1;
const ICON_WIDTH: usize = 3;
const RED: Color = Color::Rgb(255, 45, 45);
const BORDER: Color = Color::Rgb(110, 110, 110);

pub(crate) const HINT: &str =
    "Alt+1 \u{b7} Alt+2 \u{b7} Alt+3 or click a card to prefill the prompt";
pub(crate) const PAUSE_LABEL: &str = "[ \u{23f8} pause ]";
pub(crate) const PLAY_LABEL: &str = "[ \u{25b6} play ]";

pub(crate) struct Card {
    pub icon: &'static str,
    pub title: &'static str,
    pub subtitle: &'static str,
    pub prompt: &'static str,
}

pub(crate) const CARDS: [Card; CARD_COUNT] = [
    Card {
        icon: "</>",
        title: "Analyze code",
        subtitle: "Structure & relationships",
        prompt: "Analyze the architecture of the current repository and show the most important entry points.",
    },
    Card {
        icon: "[!]",
        title: "Isolate a bug",
        subtitle: "Cause before symptoms",
        prompt: "Help me isolate a bug. First ask for the concrete failure and the relevant logs.",
    },
    Card {
        icon: "{ }",
        title: "Review architecture",
        subtitle: "From design to proof",
        prompt: "Review a system architecture with me: assumptions, interfaces and the smallest verifiable next step.",
    },
];

/// A rectangle in terminal cells, relative to the welcome block's first row.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) struct Rect {
    pub x: u16,
    pub y: u16,
    pub w: u16,
    pub h: u16,
}

impl Rect {
    pub(crate) const fn contains(self, col: u16, row: u16) -> bool {
        col >= self.x && col < self.x + self.w && row >= self.y && row < self.y + self.h
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Geometry {
    pub cards: [Rect; CARD_COUNT],
    /// Cards carry a subtitle row (four rows high) instead of title only (three).
    pub with_subtitle: bool,
    pub hint: Rect,
    pub control: Rect,
    /// First row of the cards, i.e. rows before them in the stacked layout.
    pub cards_top: u16,
    /// Rows the cards block adds: cards, hint line, one blank row.
    pub block_rows: u16,
}

fn text_width(text: &str) -> u16 {
    u16::try_from(display_width(text)).unwrap_or(u16::MAX)
}

/// Pure layout of the interactive parts for a banner at terminal `width`.
pub(crate) fn geometry(banner: &Banner, width: u16, paused: bool) -> Geometry {
    let cols = banner.cols().min(width);
    let rows = banner.rows();
    let banner_pad = width.saturating_sub(banner.cols()) / 2;

    let card_w = cols.saturating_sub(CARD_GAP * 2) / 3;
    let used = card_w * 3 + CARD_GAP * 2;
    let x0 = width.saturating_sub(used) / 2;
    let inner = usize::from(card_w.saturating_sub(2));
    let widest_title =
        CARDS.iter().map(|card| ICON_WIDTH + 2 + display_width(card.title)).max().unwrap_or(0);
    let widest_subtitle = CARDS.iter().map(|card| display_width(card.subtitle)).max().unwrap_or(0);
    let with_subtitle = inner >= 4 + widest_title.max(widest_subtitle);
    let height: u16 = if with_subtitle { 4 } else { 3 };

    // banner rows, control row (the blank under the banner), headline, tagline, blank.
    let cards_top = rows + 4;
    let mut cards = [Rect::default(); CARD_COUNT];
    for (index, rect) in cards.iter_mut().enumerate() {
        let index = u16::try_from(index).unwrap_or(0);
        *rect = Rect { x: x0 + index * (card_w + CARD_GAP), y: cards_top, w: card_w, h: height };
    }

    let hint_w = text_width(HINT).min(width);
    let hint = Rect { x: width.saturating_sub(hint_w) / 2, y: cards_top + height, w: hint_w, h: 1 };

    let label = if paused { PLAY_LABEL } else { PAUSE_LABEL };
    let control_w = text_width(label).min(width);
    let control = Rect {
        x: (banner_pad + banner.cols()).saturating_sub(control_w),
        y: rows,
        w: control_w,
        h: 1,
    };

    Geometry { cards, with_subtitle, hint, control, cards_top, block_rows: height + 2 }
}

/// Which card contains the welcome-relative cell, if any.
pub(crate) fn card_at(geometry: &Geometry, col: u16, row: u16) -> Option<usize> {
    geometry.cards.iter().position(|rect| rect.contains(col, row))
}

fn truncate(text: &str, max: usize) -> String {
    if display_width(text) <= max {
        return text.to_owned();
    }
    let mut out = String::new();
    let mut used = 0;
    for ch in text.chars() {
        let w = unicode_width::UnicodeWidthChar::width(ch).unwrap_or(0);
        if used + w + 1 > max {
            break;
        }
        out.push(ch);
        used += w;
    }
    if max > 0 {
        out.push('\u{2026}');
    }
    out
}

fn border_row(left: char, right: char, w: usize, out: &mut Vec<Span<'static>>) {
    let fill = "\u{2500}".repeat(w.saturating_sub(2));
    out.push(Span::styled(format!("{left}{fill}{right}"), Style::default().fg(BORDER)));
}

/// Spans filling one card row between its side borders.
fn body_row(inner: usize, parts: Vec<(String, Style)>, out: &mut Vec<Span<'static>>) {
    let border = Style::default().fg(BORDER);
    out.push(Span::styled("\u{2502}", border));
    let mut used = 0;
    for (text, style) in parts {
        used += display_width(&text);
        out.push(Span::styled(text, style));
    }
    out.push(Span::raw(" ".repeat(inner.saturating_sub(used))));
    out.push(Span::styled("\u{2502}", border));
}

/// One card's spans for card-relative row `row`.
fn card_row(card: &Card, rect: Rect, with_subtitle: bool, row: u16) -> Vec<Span<'static>> {
    let w = usize::from(rect.w);
    let inner = w.saturating_sub(2);
    let pad = if with_subtitle { 2 } else { 1 };
    let sep = if with_subtitle { 2 } else { 1 };
    let mut spans = Vec::new();
    let last = rect.h.saturating_sub(1);
    if row == 0 {
        border_row('\u{256d}', '\u{256e}', w, &mut spans);
    } else if row == last {
        border_row('\u{2570}', '\u{256f}', w, &mut spans);
    } else if row == 1 {
        let title = truncate(card.title, inner.saturating_sub(pad + ICON_WIDTH + sep));
        body_row(
            inner,
            vec![
                (" ".repeat(pad), Style::default()),
                (card.icon.to_owned(), Style::default().fg(RED)),
                (" ".repeat(sep), Style::default()),
                (title, Style::default().fg(Color::White).add_modifier(Modifier::BOLD)),
            ],
            &mut spans,
        );
    } else {
        let subtitle = truncate(card.subtitle, inner.saturating_sub(pad));
        body_row(
            inner,
            vec![(" ".repeat(pad), Style::default()), (subtitle, Style::default().fg(theme::DIM))],
            &mut spans,
        );
    }
    spans
}

/// The rows of the cards block (cards, hint, trailing blank), left-padded to
/// the geometry's rectangles. Row 0 is `geometry.cards_top`.
pub(crate) fn block_lines(geometry: &Geometry) -> Vec<Line<'static>> {
    let height = geometry.cards[0].h;
    let mut lines = Vec::new();
    for row in 0..height {
        let mut spans: Vec<Span<'static>> = Vec::new();
        let mut col = 0u16;
        for (card, rect) in CARDS.iter().zip(geometry.cards) {
            let gap = rect.x.saturating_sub(col);
            if gap > 0 {
                spans.push(Span::raw(" ".repeat(usize::from(gap))));
            }
            spans.extend(card_row(card, rect, geometry.with_subtitle, row));
            col = rect.x + rect.w;
        }
        lines.push(Line::from(spans));
    }
    let hint = Span::styled(HINT, Style::default().fg(theme::DIM));
    lines.push(Line::from(vec![Span::raw(" ".repeat(usize::from(geometry.hint.x))), hint]));
    lines.push(Line::default());
    lines
}

/// The pause/play control placed on the row under the banner.
pub(crate) fn control_line(geometry: &Geometry, paused: bool) -> Line<'static> {
    let dim = Style::default().fg(theme::DIM);
    let label = if paused { "\u{25b6} play" } else { "\u{23f8} pause" };
    Line::from(vec![
        Span::raw(" ".repeat(usize::from(geometry.control.x))),
        Span::styled("[ ", dim),
        Span::styled(label, Style::default().fg(Color::White)),
        Span::styled(" ]", dim),
    ])
}
