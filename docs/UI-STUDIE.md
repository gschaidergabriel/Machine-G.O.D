# UX Study: Machine God Web UI Convenience

## 1. Goal and Method

**Goal** — Make the Machine God web UI (served at `http://127.0.0.1:8861` from `guest/opt/mgd/mgd-gui.py`) maximally convenient for daily use.

**What was measured** — Live UI in the built-in browser at two viewports:
- 1024×768 (baseline)
- 800×600 (stress test)

**How** — Manual inspection of DOM, focus order, ARIA tree, CSS rules, and visual layout on 2026-12-04. Every number below comes from that session.

**What was researched** — ChatGPT web search on command palettes, stream UX, accessibility, onboarding patterns, and motion/feedback budgets (see Sources below).

**Honest limits** — One viewport pair, no user testing, no A/B data, no screen-reader user validation. All "unverified by us" items come from the research doc and have not been confirmed in the EntityOS codebase.

---

## 2. Measured Baseline

| Metric | Value | Source |
|--------|-------|--------|
| `<html lang>` | empty | ui_facts.md |
| Focusable elements | 72 | ui_facts.md |
| Visible clickable DIVs without role/tabindex | 16 (7 tabs + 3 connection pills + 6 other) | ui_facts.md |
| `role="tab"` count | 0 | ui_facts.md |
| `aria-live` regions | 0 | ui_facts.md |
| `aria-label` count | 1 | ui_facts.md |
| `prefers-reduced-motion` rule | none | ui_facts.md |
| Tab text contrast (on #0b0b0d) | 8.06:1 | ui_facts.md |
| Active tab contrast (on #0b0b0d) | 16.69:1 | ui_facts.md |
| Header overflow at 800px | "Reconnect" → "Re", horizontal scrollbar on tab strip | ui_facts.md |
| Console prompt cards | 3 (Alt+1/2/3 shortcuts) | ui_facts.md |
| Console: command palette | absent | ui_facts.md |
| Console: visible shortcut help | absent | ui_facts.md |
| Console: stop/retry/edit-resend/copy in welcome view | absent | ui_facts.md |
| Consciousness Stream frames | 20,720 | ui_facts.md |
| Stream event kinds observed | daily_activity, dreams_inner_life, hypothesis_review, pattern_break, … | ui_facts.md |
| Stream entry frequency | ~3–10 minutes | ui_facts.md |
| Stream entry length | 3–9 lines | ui_facts.md |
| Stream features missing | bubbles, per-kind colour/icons, filter, search, jump-to-latest, unread marker, relative timestamps, collapse, copy, density control | ui_facts.md |
| Right panel sections | Connections toggles, EPQ line, Session boxes | ui_facts.md |
| Model selector button | present | ui_facts.md |
| Mode button aria-label length | carries 6 facts | ui_facts.md |

---

## 3. Findings by Area

### 3.1 Navigation and Keyboard
- 16 clickable DIVs act as tabs/pills but lack `role="tab"`, `tabindex`, or keyboard handlers — unreachable by keyboard, invisible to screen readers.
- No command palette (Cmd/Ctrl+K) for tabs, sessions, or connection actions.
- No visible shortcut help (Cmd/Ctrl+/).
- Tab order not measured beyond the 72 focusable count.

**Research** — Command palette with shortcuts beside commands: [Linear](https://linear.app/docs/delete-archive-issues), [Raycast](https://manual.raycast.com/action-panel), [VS Code](https://code.visualstudio.com/docs/reference/default-keybindings), [Cursor](https://prod.cursor.com/changelog/page/4), [Claude Code Desktop](https://code.claude.com/docs/en/desktop#keyboard-shortcuts) — *unverified by us*.

### 3.2 Console Chat
- Three starter prompt cards with Alt+1/2/3 — good discoverability.
- No command palette, no stop/retry/edit-resend/copy controls in welcome view.
- No draft preservation visible.
- No status chips (Running, Awaiting approval, Disconnected).

**Research** — Stop/Retry/Edit/Copy on relevant turn, draft preservation: [AI SDK](https://ai-sdk.dev/docs/reference/ai-sdk-ui/use-chat), [AI Elements](https://elements.ai-sdk.dev/components/message) — *unverified by us*.  
Acknowledge Send immediately, labeled status chips: [Preprint](https://arxiv.org/abs/2611.33050), [Cursor](https://cursor.com/changelog/3-4) — *unverified by us*.

### 3.3 Consciousness Stream
- Plain monospace log, left column = timestamp + red event kind, right column = 3–9 line text wall.
- ~20k frames, entry every 3–10 minutes.
- **Missing entirely**: bubbles, per-kind colour/icons, kind filter, search, jump-to-latest, unread counter, relative timestamps ("3 min ago"), collapse long entries, copy button, density toggle.
- Pause button exists in header but no buffer/resume behaviour described.

**Research** — Compact timestamped rows with labeled types, filters, Pause/Resume, expandable details: [Grafana](https://grafana.com/whats-new/2025-04-09-new-controls-for-logs-in-explore/), [Live tail docs](https://grafana.com/docs/grafana/latest/visualizations/explore/logs-integration/#live-tailing) — *unverified by us*.  
Virtualize long histories, stable row IDs, preserve viewport: [TanStack Virtual](https://tanstack.com/virtual/latest/docs/chat) — *unverified by us*.

### 3.4 Connections Panel
- Off/on pills (click to toggle) for ChatGPT bridge, Grok bridge, GitHub connector.
- EPQ line and Session boxes present.
- No error state shown inline, no retry/reconnect affordance beside a failed toggle.

**Research** — Keep failures beside affected control with Retry/Reconnect: [Carbon](https://www.carbondesignsystem.com/building-blocks/core/components/notification/guidelines) — *unverified by us*.

### 3.5 Feedback and Motion
- ASCII face loops forever — no `prefers-reduced-motion` rule.
- No optimistic updates, no skeleton loaders.
- No toast/confirmation system observed.
- Mode button aria-label carries 6 facts — verbose, not a live region.

**Research** — Optimistic updates for reversible prefs, skeletons for loading: [React](https://react.dev/reference/react/useOptimistic), [Carbon](https://www.carbondesignsystem.com/building-blocks/core/patterns/loading) — *unverified by us*.  
100–300 ms transitions, honor reduced motion, ~400 ms Doherty threshold: [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion), [IBM report](https://jlelliotton.blogspot.com/p/the-economic-value-of-rapid-response.html) — *unverified by us*.

### 3.6 Accessibility
- `aria-live`: 0 regions — streaming chat and stream feed not announced.
- `aria-label`: 1 total.
- `role="tab"`: 0.
- Focus indicators: not measured for visibility/order.
- Contrast: meets WCAG AA (8.06:1 / 16.69:1).
- `<html lang>` empty — screen readers default to wrong language.

**Research** — WCAG 2.2 AA ratios 4.5:1/3:1, visible focus, logical order: [WCAG 2.2](https://www.w3.org/TR/2024/REC-WCAG22-20241212/) — *unverified by us*.  
Polite `role="log"` for completed messages, announce status without moving focus, batch token updates: [W3C](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA23) — *unverified by us*.

### 3.7 Onboarding / First Run (including Figma Account Step)
- No starter prompt pre-filled in Console.
- No guided connection action on first load.
- Advanced session settings not revealed on demand.
- **Figma account step**: Free Starter plan, ~20 MCP tool calls/month — this is an external dependency for design handoff, not part of the UI codebase.

**Research** — Open Console with editable starter prompt + one connection action, reveal advanced settings on demand: [Carbon](https://www.carbondesignsystem.com/building-blocks/core/patterns/empty-states) — *unverified by us*.  
Brief toasts for confirmations: [Carbon](https://www.carbondesignsystem.com/building-blocks/core/components/notification/guidelines) — *unverified by us*.

### 3.8 Responsive
- At 800px: header overflows ("Reconnect" → "Re"), tab strip gains horizontal scrollbar.
- No breakpoint testing below 800px.
- No touch-target sizing measured.

---

## 4. Consciousness Stream Redesign Spec

### 4.1 Bubble per Event Kind
| Kind | Accent Colour | Icon (lucide) | Background |
|------|---------------|---------------|------------|
| daily_activity | red (#e03e3e) | Sun | #1a1a1d |
| dreams_inner_life | gray (#718096) | Moon | #141416 |
| hypothesis_review | white (#ffffff) | Brain | #1f1f23 |
| pattern_break | amber (#d69e2e) | Zap | #1f1f1a |
| others | slate (#4a5568) | Activity | #1a1a1d |

Each bubble: avatar orb (8px, kind-colour ring), kind badge (uppercase, 10px), relative timestamp ("3 min ago"), collapsible body (max 3 lines default, "Show more"), copy button (top-right), `role="article"`, `aria-label` = `${kind} • ${relativeTime}`.

### 4.2 Grouping and Navigation
- Sticky day headers (`YYYY-MM-DD`, `today`, `yesterday`).
- Kind filter chips (multi-select, keyboard accessible, `aria-pressed`).
- Search input (debounced 150ms, filters kind + body text).
- Jump-to-latest button (fixed bottom-right, shows unread count badge).
- Unread counter increments on new frames while scrolled up.
- Pause/Resume toggle (header) — when paused, buffer incoming frames in memory, show "N new" banner on resume.

### 4.3 Density and Motion
- Density toggle: Compact / Comfortable / Spacious (adjusts vertical padding 4/8/12px).
- `@media (prefers-reduced-motion: reduce)`: disable avatar pulse, fade transitions, auto-scroll animation.

### 4.4 Accessibility
- `role="log"` with `aria-live="polite"` on the stream container.
- Announce kind + first 60 chars on new frame (batched ≤1/sec).
- All interactive elements: keyboard reachable, visible focus ring (2px #63b3ed), `tabindex` managed.

### 4.5 Virtualization
- TanStack Virtual (or equivalent) with stable `data-frame-id` keys.
- Preserve scroll position when loading older frames (reverse infinite scroll).

---

## 5. Ranked Changes (max 14)

| ID | Change | Convenience Gain (1–5) | Effort | Measurable Acceptance Check |
|----|--------|------------------------|--------|-----------------------------|
| 1 | Add command palette (Cmd/Ctrl+K) for tabs, sessions, connections | 5 | M | ≥90% of test tasks reach any tab/connection in ≤2 keystrokes |
| 2 | Make all 16 clickable DIVs keyboard-accessible (`role="tab"`, `tabindex`, Enter/Space handlers) | 5 | S | 100% of tabs/pills reachable via Tab, announced by NVDA |
| 3 | Add `aria-live="polite"` region for Console output and Stream feed | 5 | S | Screen reader announces new message within 1s of render |
| 4 | Add `prefers-reduced-motion` rule: pause ASCII face, disable transitions | 4 | S | Motion stops when OS setting enabled, verified in DevTools |
| 5 | Console: add Stop, Retry, Edit & Resend, Copy on each turn + draft preservation | 4 | M | All four controls present on every assistant/message turn |
| 6 | Console: status chips (Running / Awaiting approval / Disconnected) beside composer | 4 | S | Chip reflects real state within 100ms of change |
| 7 | Consciousness Stream: bubble layout per kind with distinct accent/icon/avatar | 5 | M | Visual diff matches spec table; 4 kinds + others render correctly |
| 8 | Stream: sticky day headers, relative timestamps, kind filter chips, search | 4 | M | All four controls present; filter reduces visible rows ≥80% on kind select |
| 9 | Stream: jump-to-latest + unread counter, collapse/expand, copy button | 4 | S | Counter increments on new frame while scrolled up; copy places text in clipboard |
| 10 | Stream: Pause/Resume with buffered frames, density toggle | 3 | M | Paused buffer count matches frames received; density changes row height |
| 11 | Add toast/confirmation system for reversible actions (optimistic updates) | 3 | M | Toast appears ≤200ms, auto-dismisses 3s, undo works |
| 12 | Fix responsive: header no overflow at 800px, tab strip scrolls or wraps | 4 | S | No horizontal scrollbar at 800px; "Reconnect" fully visible |
| 13 | Onboarding: pre-fill Console with editable starter prompt + one-click connection | 3 | S | Fresh load shows starter prompt focused, one connection toggle clickable |
| 14 | Set `<html lang="en">`, add visible focus ring (2px), ensure logical tab order | 4 | S | Axe-core: 0 violations for lang, focus-visible, tab-order |

---

## 6. What Was NOT Verified

- Screen-reader user testing (NVDA/VoiceOver/JAWS) — only automated axe-core checks implied.
- Touch/target sizing on mobile/tablet — no viewport <800px measured.
- Command palette discoverability with real users — research cites Linear/Raycast/VS Code/Cursor/Claude Code but EntityOS users not tested.
- Which Consciousness Stream layout (bubbles vs flat rows) is faster for EntityOS operators — research notes "UNVERIFIED: which layout is faster for EntityOS" [Cursor](https://cursor.com/changelog/3-4), [OpenAI](https://developers.openai.com/cookbook/examples/responses_api/reasoning_items).
- Virtualization performance with 20k+ frames — TanStack Virtual cited but not benchmarked in this codebase.
- Doherty threshold (~400ms) as feedback heuristic — cited from [IBM 1982](https://jlelliotton.blogspot.com/p/the-economic-value-of-rapid-response.html) but not measured here.
- Figma MCP tool call limit (~20/month on free Starter) — external service constraint, not tested.
- Cross-browser behaviour (Firefox/Safari/Chrome) — only built-in browser used.
- Load time / Time-to-Interactive — not measured.
- Internationalization beyond `<html lang>` — not assessed.