# WhatsApp Web: what works, what broke, how to check (domain skill, measured 2026-12-04)

Idea taken from the Browser Harness project (MIT): keep site knowledge in a file next to the code and let a self-test tell
when the site changed. Everything below was measured on the live page; run `mgd wa-selftest` to re-check it.

## Rules that keep it safe and stable
- One WhatsApp tab only. Send and read through CDP (`mgd_wasend.py`), never by screen coordinates. A second tab breaks every send;
  the watcher closes extra tabs (`dedupe_tabs_whatsapp`).
- "WhatsApp is open in another window": the watcher clicks `Use here` (own Chrome profile only). A QR code, a terms dialog
  (Meta AI business chats) or "phone not connected" is for the owner: the watcher warns once with a popup, never scans or accepts.
- Verify every send: a NEW row with the same words, composer empty, header still the right chat. Never resend on doubt.
- Pace like a person: random 2-4 s beat before an automatic reply, long paragraphs typed in chunks with short pauses,
  one send at a time (lock), reply limits per chat and hour.

## DOM facts (selectors the code depends on)
- Chat list: `#pane-side span[title]` = chat name (self chat shows the phone number and "(You)"); rows `#pane-side [role=row]`;
  unread badge has `aria-label="N unread messages"`.
- Open chat: `#main`; header `#main header` innerText. A one-letter first line is the avatar initial, not the name.
- Composer: `#main footer [contenteditable=true]`. Insert text with `Input.insertText`, line break = shift+Enter (modifiers 8),
  send = Enter once.
- Message rows: `#main [data-id]` with a child `[data-pre-plain-text]` = "[hh:mm, dd/mm/yyyy] Sender: ". Text in `.selectable-text`.
- `innerText` drops emoji (they are `<img alt>`), joins paragraphs wrongly and a long message is folded to "... Read more":
  use the text walker (`TEXT_JS`) and compare after removing `* _ ~ \`` markers; accept a folded start of 60+ characters.
- Business chats with Meta AI show a terms dialog on the first send: only the owner accepts it.

## Calibration
- `mgd wa-selftest` prints which selectors still work on the live page; the watcher runs it every 15 minutes and warns once
  per broken set (state in `~/mgd/wachat/state.json` key `selftest`, `mgd wa-status` shows the page state).
- When a check fails: look at the page with the read-only helpers, fix the selector in `mgd_wasend.py`, add a test, re-run.
