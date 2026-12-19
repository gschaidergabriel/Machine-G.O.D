# RUST-UI: Machine-God-Desk komplett in Rust (Paket F, Phase 1)
UI_RESULT: PHASE2_DONE   (PASS erst nach 24-h-Soak durch die Aufsicht; Phase 1 war PHASE1_DONE)
Stand 11.12.2026 21:40. Besitzer: Agent mgd72-rustui. Altes Desk (bin/mgd-desk, desk/) und guest mgd-gui.py unveraendert = Rueckweg.

## 1. Entscheidung (nach Prototyp-Messung)
**Server: Rust (hyper 1 + tokio, 44 Pakete), Client: Rust -> WASM mit Leptos (echtes DOM), kein egui, kein natives Fenster.**
Messung (headless Chrome 156 mit echter AMD-780M, 1280x800, 20 s Chat-Stream 50 Ticks/s auf 24k Zeichen + 500 Feed-Eintraege, Systemlast 5-8; `rustui/proto/run_matrix.sh`, Rohdaten /var/tmp/mgd-rustui-matrix*.jsonl):

| Variante | fps | p95 Frame | >33 ms | Renderer-CPU | Wasm |
|---|---|---|---|---|---|
| JS naiv (Referenz des Messaufbaus) | 48-49 | 33.4 | 50-58 | 118 % | - |
| Leptos naiv | 50-52 | 33.4 | 37-51 | 115 % | 182 KB |
| JS mit Containment (DOM-Boden) | 60 | 16.8 | 0 | 32 % | - |
| **Leptos mit Containment** | **60** | **16.8** | **0** | **28-30 %** | 182 KB |
| egui-Canvas | 60 | 16.7 | 0 | 37-41 % (+20 % GPU) | 2.6 MB |
| 4x CPU gedrosselt: JS naiv / Leptos naiv | 15 / 15.5 | 83-100 | 307-310 | 111 % | |
| 4x gedrosselt: Leptos Containment / egui | 57.8 / 58.9 | 16.8 | 12 / 6 | 105 % / 103 % | |

Begruendung: Mit richtigem Hot-Path (Text per `appendData` an EINEN Textknoten, `content-visibility:auto` fuer Verlauf, `contain:strict` an Scrollflaechen) ist DOM-Leptos so flott wie egui, mit weniger CPU, 14x kleinerem Wasm, ohne GPU-Abhaengigkeit (egui braucht WebGL), mit nativer Textauswahl, IME, Barrierefreiheit und mit iframes (xterm-Konsole, Omni Brain, OmniSearch, Chrome-Ansicht laufen weiter aus der VM). Naives DOM ist dagegen layout-gebunden (13 s Layout in 20 s). Regel fuer Phase 2: jede neue Komponente hat Containment + append-only Hot-Path, CI-Messung `CHAT-FRAMES-SMOOTH`.
Absturz: wasm-Panic = Trap (panic=abort). Kleiner Bootstrap `boot.js` (einziges JS ausser wasm-bindgen-Glue) startet nach Panic-Flag, ausbleibendem Herzschlag (15 s) oder Ladefehler neu, Sturm-Bremse nach 5 Neustarts/60 s. Gemessen Neustart nach Trap ~1-2 s (Prototyp: 12-17 ms bis Neuladen). Echte Browser-Haenger (Endlosschleife im Hauptthread) kann nur von aussen erkannt werden: Phase 2 (mgd open / Chrome-Fensteraufsicht).
Nicht gewaehlt: natives egui/iced (kein iframe-Einbetten der Gast-Seiten, eigener Fenster-Start, GL-Abhaengigkeit); musl-Target nicht noetig (Server laeuft am Host, glibc).

## 2. Was gebaut ist
- `rustui/server` (1.8 MB Release, RSS ~5 MB): statisch (`/app/*`, `/`), Proxy `/api` `/static` `/assets` `/omni`, Websocket-Tunnel `/ws` (Origin-Pruefung, Origin-Umschreibung fuer den Gast), `/hostapi/{desk,route,chatgpt}` mit Whitelist (Port der Python-Logik), `/healthz`, `/rustui/status` (RSS, Panics, Zaehler), Host-Guard, Body-Limit 4 MiB, schnelles 502, kein Keep-Alive-Pool zur VM, Panic je Anfrage isoliert (500, Server lebt), Panic-Sturm (10/60 s) -> Exit 70 -> systemd, sd_notify READY + Watchdog nur bei bestandenem Selbsttest, SIGTERM-sauber, verweigert Port 8867 (ohne MGD_RUSTUI_ALLOW_PROD_PORT) und Nicht-Loopback. Aufruf gleich wie bin/mgd-desk: `mgd-rustui PORT GUI_PORT PAGE_DIR` => Umschalter = nur anderes Programm/Port.
- `rustui/client` (Leptos, 405 KB wasm): Chat (senden, Streaming, Stop, Retry, Modellwahl, Ausfall ueberlebt), Verbindungsmonitor + Netzleiste, Stream-Tab (Chips, Filter, Badge, Pause), Pixel-nahes dunkles Theme (vorlaeufig). Logik (`conn`, `chat`, `stream`) ist 1:1 Port der JS-Logik und nativ getestet (12 Tests).
- `rustui/mgd-rustui.service` (Vorschlag, Restart=always, WatchdogSec=20, nicht installiert), `rustui/build-client.sh`, `rustui/vendor/` (cargo vendor, 128 MB, fuer Offline-Build: `.cargo/config.toml.offline` nach `.cargo/config.toml` kopieren und `--offline`), `rustui/soak.sh`.
- Tests: `tests/ui_rust_check.py [--cargo] [--live]`, `rustui/tests/browser_check.mjs`, `cargo test --workspace` (9 Server-Integrationstests + 12 Client-Logik-Tests).

## 3. Messwerte (alle am 11.12. gemessen)
- `python3 tests/ui_rust_check.py --live`: **111 Pruefungen, 0 Fehler, UI-RUST-CHECK-PASS**; `--cargo` zuvor: cargo test --workspace gruen (21 Tests).
- Chat-Streaming (30 kB in ~6 s, Fake-VM): 299-301 Frames, p50 16.7, p95 16.7-16.8 ms; gelegentlich 1-3 Frames >50 ms, max 83-116 ms bei Systemlast 6-7 (nicht vom Client verursacht, aber Grenze s. u.).
- Live-Paritaet gegen Python-Desk auf der echten VM-GUI: alle 36 GET-Endpunkte gleicher Status + gleiche Schluessel, Export-DB gleiche ersten 16 Bytes, `/ws` zur echten VM: 101 + Daten. Rust-Server liefert zusaetzlich `/assets /omni /static` (Python-Desk reicht die nicht durch).
- **30-min-Probe-Soak, 2 Laeufe (parallel), beide SOAK-RESULT: PASS** (`rustui/soak.sh`, CSV /var/tmp/mgd-rustui-soak-{fake,live}.csv):
  - fake VM, 13 Chats + 5 VM-Ausfaelle a 20 s: alle 13 Chats fertig, 5/5 Reconnects (max 7.5 s), Server-RSS 5000 -> 5072 kB (+69 kB), FDs 12 -> 11, 0 Panics, 1931 Anfragen, Renderer 362 -> 341 MB, JS-Heap +0.4 MB, DOM-Knoten 227 -> 279.
  - live VM (nur Lesen): Server-RSS 4964 -> 4976 kB (+9 kB), FDs 11 -> 11, 0 Panics, 0 5xx, Renderer 364 -> 329 MB, Heap +0.6 MB.
- Absturz: Trap (`?crashtest`), Panic-Flag, stehender Herzschlag (`?stalltest`), Sturm-Bremse: alle 4 Checks gruen. Server: Panic isoliert, Sturm -> Exit 70, Port belegt -> Exit 1.
- Resize 390/480/600/768/900/1024/1280/1440/1920 x 2 Reiter: kein horizontaler Ueberlauf, nichts ausserhalb, Leiste ueberlappt nicht (DOM-Messung, keine Screenshots).
- Offline: 0 Anfragen an fremde Hosts.

## 4. Paritaetsstand: 72 von 96 Zeilen mit gruenem Test (75 %)
Davon 24 UI-Zeilen (U01-U24) alle gruen; 14 UI-Zeilen (U30-U43) OFFEN = Phase 2; Rest API/Server. Zeilen "durchgereicht" ohne eigenen Einzeltest (POST-Wege chat/cancel, model, auth, connector, profile, retina/*, omni/*, gwt/*/tick) sind generisch durch den Proxy gedeckt (S-FORWARD-POST-XMGD), nicht einzeln gegen die VM geprueft, weil sie Zustand aendern.
Ehrlich gesagt: UI-Funktionsparitaet ist ~24 von 38 Zeilen (63 %), der sichtbare Funktionsumfang des alten Desks (Sitzungsliste, Seitenpanel/Systemlage, Markdown, Konsole, OmniSearch, Omni Brain, Chrome, Popup, Voice, Settings, Free-API, Pixel-/Metall-Look) fehlt noch.

| ID | Bereich | Funktion / Endpunkt | Testfall | Stand |
|---|---|---|---|---|
| U01 | Shell | Start/Boot, Statuspille 'bereit' | U-BOOT | erfuellt (Test nicht in diesem Lauf) |
| U02 | Shell | Reiter mit Tastatur (Pfeile/Home/End, aria) | U-KEYS-TABS | erfuellt (Test nicht in diesem Lauf) |
| U03 | Shell | A11y: lang, role=log, Skip-Link, Labels | U-A11Y | erfuellt (Test nicht in diesem Lauf) |
| U04 | Verbindung | VM aus/Desk aus/VM startet + Netzleiste + Befehl 'mgd up' | RECON-VM-AUS | erfuellt (Test nicht in diesem Lauf) |
| U05 | Verbindung | Countdown naechster Versuch, Backoff 1.5-15 s | RECON-COUNTDOWN | erfuellt (Test nicht in diesem Lauf) |
| U06 | Verbindung | Auto-Reconnect ohne Reload + Toast | RECON-BACK | erfuellt (Test nicht in diesem Lauf) |
| U07 | Verbindung | Zustand 'VM startet' (503 Bridge init) | RECON-VM-STARTET | erfuellt (Test nicht in diesem Lauf) |
| U08 | Chat | Senden, Streaming live (Hot-Path), Statuschip | CHAT-STREAM-LIVE | erfuellt (Test nicht in diesem Lauf) |
| U09 | Chat | Result-Dedupe, Transkript | CHAT-RESULT-DEDUPE | erfuellt (Test nicht in diesem Lauf) |
| U10 | Chat | Fluessigkeit beim Streaming (p95<=34 ms) | CHAT-FRAMES-SMOOTH | erfuellt (Test nicht in diesem Lauf) |
| U11 | Chat | Stop/Abbrechen | CHAT-STOP | erfuellt (Test nicht in diesem Lauf) |
| U12 | Chat | Fehlerbanner + Retry ohne Doppelnachricht | CHAT-RETRY-ONCE | erfuellt (Test nicht in diesem Lauf) |
| U13 | Chat | Lauf ueberlebt VM-Ausfall | RECON-RUN-SURVIVES | erfuellt (Test nicht in diesem Lauf) |
| U14 | Chat | Modellwahl (/api/models, /api/model) | U-MODELS | erfuellt (Test nicht in diesem Lauf) |
| U15 | Chat | ArrowUp holt letzte Nachricht | CHAT-ARROWUP-RECALL | erfuellt (Test nicht in diesem Lauf) |
| U16 | Stream | Eintraege, Kategorie-Chips mit Zaehlern | STREAM-CHIPS-COUNTS | erfuellt (Test nicht in diesem Lauf) |
| U17 | Stream | Chip-/Textfilter, 'N of M' | STREAM-CHIP-FILTER | erfuellt (Test nicht in diesem Lauf) |
| U18 | Stream | Ungelesen-Badge am Reiter | STREAM-UNREAD-BADGE | erfuellt (Test nicht in diesem Lauf) |
| U19 | Stream | Pause/Resume | STREAM-PAUSE | erfuellt (Test nicht in diesem Lauf) |
| U20 | Stream | Show more, relative Zeit | STREAM-SHOW-MORE | erfuellt (Test nicht in diesem Lauf) |
| U21 | Layout | Resize 390-1920 ohne Ueberlauf/Ueberlappung | RESIZE-390-1920 | erfuellt (Test nicht in diesem Lauf) |
| U22 | Stabilitaet | wasm-Trap -> Selbstneustart | CRASH-WASM-TRAP-RESTART | erfuellt (Test nicht in diesem Lauf) |
| U23 | Stabilitaet | Herzschlag-Wachhund, Sturm-Bremse | CRASH-STALLED-WATCHDOG | erfuellt (Test nicht in diesem Lauf) |
| U24 | Offline | Keine externen Requests (kein CDN) | OFFLINE-NO-CDN | erfuellt (Test nicht in diesem Lauf) |
| U30 | Client | Sitzungsliste links (neu/umbenennen/loeschen/suchen, localStorage-Store) | - | OFFEN (Phase 2) |
| U31 | Client | Seitenpanel Activity/Organs/Systemlage (9 Kacheln)/Konsole | - | OFFEN (Phase 2) |
| U32 | Client | Markdown-Rendering der Antworten, Tool-Karten | - | OFFEN (Phase 2) |
| U33 | Client | Konsole: xterm/pty-Terminal (Websocket /ws) im Client | - | OFFEN (Phase 2) |
| U34 | Client | OmniSearch-Tab | - | OFFEN (Phase 2) |
| U35 | Client | Omni-Brain-Tab (/omni iframe) | - | OFFEN (Phase 2) |
| U36 | Client | Chrome-Ansicht + 'My Chrome'-Knopf (Bridge 8865) | - | OFFEN (Phase 2) |
| U37 | Client | Popup (mgd_popup, Bridge) | - | OFFEN (Phase 2) |
| U38 | Client | Voice-Schalter (Bridge 8865 /voice/*) | - | OFFEN (Phase 2) |
| U39 | Client | Settings (Profil, Retina-Geraete, DB-Export, Voice, Sounds) | - | OFFEN (Phase 2) |
| U40 | Client | Free-API-Tab (/api/omni/roles) | - | OFFEN (Phase 2) |
| U41 | Client | Pixel-/Metall-Look (pixel.css, metal.css, Pixelfont) | - | OFFEN (Phase 2) |
| U42 | Client | Modus-/Auth-Anzeige, Konnektoren-Schalter | - | OFFEN (Phase 2) |
| U43 | Client | Tastenkuerzel Ctrl+N/K/B/J, Alt+1..4 | - | OFFEN (Phase 2) |
| A01 | API | GET /healthz, /hostapi/desk, /hostapi/route, /hostapi/chatgpt (Whitelist) | S-HOSTAPI-STARTING | erfuellt (Test nicht in diesem Lauf) |
| A02 | API | Host-Guard (Rebinding) | S-HOST-GUARD | erfuellt (Test nicht in diesem Lauf) |
| A03 | API | GET /api/* Weiterleitung inkl. Query | S-FORWARD-GET | erfuellt (Test nicht in diesem Lauf) |
| A04 | API | POST /api/* mit X-MGD, Body-Limit 4 MiB | S-FORWARD-POST-XMGD | erfuellt (Test nicht in diesem Lauf) |
| A05 | API | /static/*, /assets/*, /omni/* (GET) | A-GET-static-xterm.js | durchgereicht (Proxy), Beleg: A-GET-static-xterm.js |
| A06 | API | Websocket /ws (pty-Bruecke) Tunnel + Origin-Pruefung | S-WS-TUNNEL | erfuellt (Test nicht in diesem Lauf) |
| A07 | API | VM aus -> schnelles 502 | S-VM-DOWN-FAST-502 | erfuellt (Test nicht in diesem Lauf) |
| A08 | API | Panic je Anfrage isoliert, Sturm -> Exit 70 | S-PANIC-ISOLATED | erfuellt (Test nicht in diesem Lauf) |
| A09 | API | Port-8867-Sperre, nur Loopback | S-REFUSES-PROD-PORT | erfuellt (Test nicht in diesem Lauf) |
| A-auth | API | GET /api/auth | A-GET-api-auth | durchgereicht (Proxy), Beleg: A-GET-api-auth |
| A-models | API | GET /api/models | A-GET-api-models | durchgereicht (Proxy), Beleg: A-GET-api-models |
| A-connectors | API | GET /api/connectors | A-GET-api-connectors | durchgereicht (Proxy), Beleg: A-GET-api-connectors |
| A-sessions | API | GET /api/sessions | A-GET-api-sessions | durchgereicht (Proxy), Beleg: A-GET-api-sessions |
| A-cdaemon | API | GET /api/cdaemon | A-GET-api-cdaemon | durchgereicht (Proxy), Beleg: A-GET-api-cdaemon |
| A-cdaemon-stream | API | GET /api/cdaemon/stream | A-GET-api-cdaemon-stream | durchgereicht (Proxy), Beleg: A-GET-api-cdaemon-stream |
| A-cdaemon-eea | API | GET /api/cdaemon/eea | A-GET-api-cdaemon-eea | durchgereicht (Proxy), Beleg: A-GET-api-cdaemon-eea |
| A-epq | API | GET /api/epq | A-GET-api-epq | durchgereicht (Proxy), Beleg: A-GET-api-epq |
| A-brain | API | GET /api/brain | A-GET-api-brain | durchgereicht (Proxy), Beleg: A-GET-api-brain |
| A-profile | API | GET /api/profile | A-GET-api-profile | durchgereicht (Proxy), Beleg: A-GET-api-profile |
| A-retina-devices | API | GET /api/retina/devices | A-GET-api-retina-devices | durchgereicht (Proxy), Beleg: A-GET-api-retina-devices |
| A-export-info | API | GET /api/export/info | A-GET-api-export-info | durchgereicht (Proxy), Beleg: A-GET-api-export-info |
| A-gwt-status | API | GET /api/gwt/status | A-GET-api-gwt-status | durchgereicht (Proxy), Beleg: A-GET-api-gwt-status |
| A-gwt-okulus | API | GET /api/gwt/okulus | A-GET-api-gwt-okulus | durchgereicht (Proxy), Beleg: A-GET-api-gwt-okulus |
| A-gwt-okulus-log | API | GET /api/gwt/okulus-log | A-GET-api-gwt-okulus-log | durchgereicht (Proxy), Beleg: A-GET-api-gwt-okulus-log |
| A-gwt-vorfilter | API | GET /api/gwt/vorfilter | A-GET-api-gwt-vorfilter | durchgereicht (Proxy), Beleg: A-GET-api-gwt-vorfilter |
| A-gwt-vorstufe | API | GET /api/gwt/vorstufe | A-GET-api-gwt-vorstufe | durchgereicht (Proxy), Beleg: A-GET-api-gwt-vorstufe |
| A-gwt-collectors | API | GET /api/gwt/collectors | A-GET-api-gwt-collectors | durchgereicht (Proxy), Beleg: A-GET-api-gwt-collectors |
| A-gwt-immune | API | GET /api/gwt/immune | A-GET-api-gwt-immune | durchgereicht (Proxy), Beleg: A-GET-api-gwt-immune |
| A-gwt-inbox | API | GET /api/gwt/inbox | A-GET-api-gwt-inbox | durchgereicht (Proxy), Beleg: A-GET-api-gwt-inbox |
| A-gwt-why | API | GET /api/gwt/why | A-GET-api-gwt-why | durchgereicht (Proxy), Beleg: A-GET-api-gwt-why |
| A-gwt-calibration | API | GET /api/gwt/calibration | A-GET-api-gwt-calibration | durchgereicht (Proxy), Beleg: A-GET-api-gwt-calibration |
| A-amygdala | API | GET /api/amygdala | A-GET-api-amygdala | durchgereicht (Proxy), Beleg: A-GET-api-amygdala |
| A-acc | API | GET /api/acc | A-GET-api-acc | durchgereicht (Proxy), Beleg: A-GET-api-acc |
| A-kanaele | API | GET /api/kanaele | A-GET-api-kanaele | durchgereicht (Proxy), Beleg: A-GET-api-kanaele |
| A-inhalt | API | GET /api/inhalt | A-GET-api-inhalt | durchgereicht (Proxy), Beleg: A-GET-api-inhalt |
| A-omni-roles | API | GET /api/omni/roles | A-GET-api-omni-roles | durchgereicht (Proxy), Beleg: A-GET-api-omni-roles |
| A-chatgpt-route | API | GET /api/chatgpt/route | A-GET-api-chatgpt-route | durchgereicht (Proxy), Beleg: A-GET-api-chatgpt-route |
| A-kamera-status | API | GET /api/kamera/status | A-GET-api-kamera-status | durchgereicht (Proxy), Beleg: A-GET-api-kamera-status |
| A-config | API | GET /api/config | A-GET-api-config | durchgereicht (Proxy), Beleg: A-GET-api-config |
| A-immune | API | GET /api/immune | A-GET-api-immune | durchgereicht (Proxy), Beleg: A-GET-api-immune |
| A-pool | API | GET /api/pool | A-GET-api-pool | durchgereicht (Proxy), Beleg: A-GET-api-pool |
| A-status-check | API | GET /api/status/check | A-GET-api-status-check | durchgereicht (Proxy), Beleg: A-GET-api-status-check |
| A-search | API | GET /api/search | A-GET-api-search | durchgereicht (Proxy), Beleg: A-GET-api-search |
| A-chat-status | API | GET /api/chat/status | A-GET-api-chat-status | durchgereicht (Proxy), Beleg: A-GET-api-chat-status |
| A-export-unified.db | API | GET /api/export/unified.db | A-GET-api-export-unified.db | durchgereicht (Proxy), Beleg: A-GET-api-export-unified.db |
| A-health | API | GET /health | A-GET-health | durchgereicht (Proxy), Beleg: A-GET-health |
| A-ws-live | API | Websocket gegen echte VM | A-WS-live-pty | durchgereicht (Proxy), Beleg: A-WS-live-pty |
| P-chat-send | API | POST/GET /api/chat/send | S-FORWARD-POST-XMGD | durchgereicht (Proxy), Beleg: S-FORWARD-POST-XMGD |
| P-chat-cancel | API | POST/GET /api/chat/cancel | - | durchgereicht (Proxy), Beleg: - |
| P-chat-poll | API | POST/GET /api/chat/poll | - | durchgereicht (Proxy), Beleg: - |
| P-model | API | POST/GET /api/model | - | durchgereicht (Proxy), Beleg: - |
| P-auth | API | POST/GET /api/auth | - | durchgereicht (Proxy), Beleg: - |
| P-connector | API | POST/GET /api/connector | - | durchgereicht (Proxy), Beleg: - |
| P-profile | API | POST/GET /api/profile | - | durchgereicht (Proxy), Beleg: - |
| P-retina-device | API | POST/GET /api/retina/device | - | durchgereicht (Proxy), Beleg: - |
| P-retina-register | API | POST/GET /api/retina/register | - | durchgereicht (Proxy), Beleg: - |
| P-omni-respawn|probe|rescan | API | POST/GET /api/omni/respawn|probe|rescan | - | durchgereicht (Proxy), Beleg: - |
| P-gwt-*-tick | API | POST/GET /api/gwt/*/tick | - | durchgereicht (Proxy), Beleg: - |

## 5. Restplan (Phase 2) und Grenzen
1. Sitzungsliste + Store (U30), Markdown-Renderer (U32, Port von md.js + Tests), Systemlage-Kacheln (U31), Tastenkuerzel (U43), Auth/Konnektoren (U42).
2. Seiten aus der VM als iframe ueber den Single-Port: Konsole/xterm `/ws` (U33), OmniSearch, Omni Brain `/omni/` (U34/U35). Spaeter optional Terminal in Rust (vt100 + DOM).
3. Host-Bridge 8865 durchreichen (U36-U38): Server-Route `/bridge/*` mit festem Pfadsatz + X-MGD durch den Server (nicht durch die Seite).
4. Settings, Free-API, Look (U39-U41: pixel.css/metal.css/Pixelfont uebernehmen, Reduced-Motion).
5. Umschalter: `mgd open` waehlt per Flag (z.B. `~/mgd/ui_rust`) Programm `mgd-rustui` statt `bin/mgd-desk` auf 8867; Unit installieren erst auf Freigabe.
6. 24-h-Soak (`rustui/soak.sh --minutes 1440 --live`) durch die Aufsicht, danach UI_RESULT: PASS.
Grenzen: Test-Browser ist headless Chrome mit GPU, nicht das echte App-Fenster; Frame-Ausreisser (1-3 von 300 >50 ms) bei Systemlast ~6 beobachtet, kein Harter-Garantie-Beleg; Hauptthread-Dauerhaenger nur von aussen erkennbar; `/api/selftest` dauert 12-15 s und kann bei Gast-Last das 60-s-Limit reissen (dann 502, gleiche Obergrenze wie Python-Desk), daher nicht im Paritaetstest. Echter Chat gegen die VM wurde NICHT gesendet (Fake-VM statt Lauf mit Kosten/Last). Nicht ausgefuehrt: kein VM-Neustart, kein sudo, kein push, Port 8867 unberuehrt.


# PHASE 2 (12.12.2026): Stand
Ergebnis: **100 von 100 Paritaetszeilen mit gruenem Test** (`python3 tests/ui_rust_check.py --live --cargo`: 177 Pruefungen, 0 Fehler, UI-RUST-CHECK-PASS; zuvor 96 Zeilen in Phase 1 = 72 gruen). Zusatzzeilen: A-classic, A-bridge, U44 Umschalter, U45 Fenstertechnik.

## Bloecke
1. **Sitzungen, Markdown, Systemlage**: `client/src/{store,md,lage}.rs` sind 1:1-Portierungen von store.js/md.js/lage.js samt Testfaellen (cargo test: 34 Client-Tests). Sitzungsliste (neu, wechseln, suchen, umbenennen, loeschen, Pfeiltasten), Speicherformat und Schluessel `mgdesk.v1` wie im alten Desk (Verlauf bleibt am selben Ursprung erhalten), Tool-Karten, Code-Block mit Copy, Systemlage mit 9 Kacheln, nie Rohtext.
2. **Konsole/OmniSearch/Omni Brain**: Server-Route `/classic` liefert die Klassik-Seite der VM ueber den Single-Port (xterm + `/ws`-Tunnel bleiben VM-seitig), `/assets`, `/omni/`, `/static` werden durchgereicht. Gegen die echte VM gemessen: Konsole mit xterm und 7 Reitern (inkl. CHROME), OmniSearch, Omni Brain laden ohne JS-Fehler.
3. **Bridge 8865**: Die Klassik-Seite spricht die Bridge mit `location.hostname:8865`; der Server schreibt das auf `location.host/bridge` um und leitet nur eine feste Allowlist weiter (GET voice/state; POST voice/block|popup-speak|live, chrome/open) mit X-MGD-Pflicht und Origin-Pruefung (die Bridge vertraut nur dem GUI-Origin, den der Server dann selbst setzt). Alles andere 404 (view/input, call, popup, search).
4. **Settings, Free API, Optik**: native Ansichten (Profil mit Freigaben, Retina-Geraete, Voice/Chrome, DB-Export, Auth-Modus, Konnektoren; Free-API-Pool mit Respawn/Probe/Rescan). CSS aus shell.html uebernommen (Tokens/Radien per Test gemessen), alle Assets offline (kein Fremdhost, `OFFLINE-NO-CDN`); Pixel-/Metall-Look der Klassik-Seiten kommt unveraendert ueber `/assets`.
5. **Umschalter**: `bin/mgd` (Backup `bin/mgd.vor-72h`): `MGD_UI=rust` oder Flagdatei `~/mgd/ui_rust` startet `rustui/bin/mgd-rustui` statt `bin/mgd-desk` auf demselben Port; ohne Flag exakt wie vorher, `MGD_UI=classic` gewinnt. Gepruft ohne Port 8867 (`tests/ui_rust_switch_check.sh`, Testport 8869). NICHT umgeschaltet. Rueckweg: Flagdatei loeschen.
Dazu: Chat nutzt den Store, je ein Lauf zugleich (in anderen Sitzungen ist Senden gesperrt, Lauf-Punkt in der Liste), Escape stoppt, Ctrl+N/K/B/J, Alt+1-4/L, Zwischenablage-Fehler ohne unbehandelte Ausnahme, Transkript auf die neuesten 80 Nachrichten begrenzt (DOM-Grenze, "Show earlier").

## Messwerte Phase 2
- Chat-Streaming (Fake-VM, 30 kB): p50 16.7 ms, p95 16.8 ms, max 49.9 ms, 0 Frames > 100 ms (Containment/Append-only unveraendert).
- Resize 390-1920: 9 Breiten x 4 Ansichten + Seitenpanel ohne Ueberlauf (1-px-Ueberlauf des geschlossenen Seitenpanels gefunden und behoben).
- Gegen die echte VM (Live-Probe): Pille bereit, 42 Modelle, Systemlage 9 Kacheln (1 Fehler = Kanaele-Befund der VM, 1 Achtung), Organs 39 Felder, Stream 152 Eintraege, Settings 6 Karten/3 Geraete, Free API 23/23 Keys, keine JS-Fehler.
- **30-min-Soak, neuer Client, 2 Laeufe, beide PASS**: fake: Server-RSS +45 kB, FDs 11 -> 11, 0 Panics, 13/13 Chats, 5/5 Ausfaelle erholt (max 7.5 s), DOM ausserhalb Transkript +0, Renderer +11.7 MB, JS-Heap +0.6 MB; live (nur Lesen): RSS -23 kB, 0 Panics, 0 5xx, Renderer +3.3 MB, DOM +79. (Ein frueherer fake-Lauf scheiterte am DOM-Kriterium: das Transkript wuchs unbegrenzt; Fenstertechnik behebt es, Kriterium misst nun ausserhalb des Transkripts.)
- Wasm 1.2 MB (vorher 405 KB, Phase 1 nur Prototyp); kein wasm-opt installiert.

## Paritaetstabelle (aus dem letzten Gesamtlauf)
| ID | Bereich | Funktion / Endpunkt | Testfall | Stand |
|---|---|---|---|---|
| U01 | Shell | Start/Boot, Statuspille 'bereit' | U-BOOT | ERFUELLT (1 Test gruen) |
| U02 | Shell | Reiter mit Tastatur (Pfeile/Home/End, aria) | U-KEYS-TABS | ERFUELLT (1 Test gruen) |
| U03 | Shell | A11y: lang, role=log, Skip-Link, Labels | U-A11Y | ERFUELLT (1 Test gruen) |
| U04 | Verbindung | VM aus/Desk aus/VM startet + Netzleiste + Befehl 'mgd up' | RECON-VM-AUS | ERFUELLT (1 Test gruen) |
| U05 | Verbindung | Countdown naechster Versuch, Backoff 1.5-15 s | RECON-COUNTDOWN | ERFUELLT (1 Test gruen) |
| U06 | Verbindung | Auto-Reconnect ohne Reload + Toast | RECON-BACK | ERFUELLT (1 Test gruen) |
| U07 | Verbindung | Zustand 'VM startet' (503 Bridge init) | RECON-VM-STARTET | ERFUELLT (1 Test gruen) |
| U08 | Chat | Senden, Streaming live (Hot-Path), Statuschip | CHAT-STREAM-LIVE | ERFUELLT (1 Test gruen) |
| U09 | Chat | Result-Dedupe, Transkript | CHAT-RESULT-DEDUPE | ERFUELLT (1 Test gruen) |
| U10 | Chat | Fluessigkeit beim Streaming (p95<=34 ms) | CHAT-FRAMES-SMOOTH | ERFUELLT (1 Test gruen) |
| U11 | Chat | Stop/Abbrechen | CHAT-STOP | ERFUELLT (1 Test gruen) |
| U12 | Chat | Fehlerbanner + Retry ohne Doppelnachricht | CHAT-RETRY-ONCE | ERFUELLT (1 Test gruen) |
| U13 | Chat | Lauf ueberlebt VM-Ausfall | RECON-RUN-SURVIVES | ERFUELLT (1 Test gruen) |
| U14 | Chat | Modellwahl (/api/models, /api/model) | U-MODELS | ERFUELLT (1 Test gruen) |
| U15 | Chat | ArrowUp holt letzte Nachricht | CHAT-ARROWUP-RECALL | ERFUELLT (1 Test gruen) |
| U16 | Stream | Eintraege, Kategorie-Chips mit Zaehlern | STREAM-CHIPS-COUNTS | ERFUELLT (1 Test gruen) |
| U17 | Stream | Chip-/Textfilter, 'N of M' | STREAM-CHIP-FILTER | ERFUELLT (1 Test gruen) |
| U18 | Stream | Ungelesen-Badge am Reiter | STREAM-UNREAD-BADGE | ERFUELLT (1 Test gruen) |
| U19 | Stream | Pause/Resume | STREAM-PAUSE | ERFUELLT (1 Test gruen) |
| U20 | Stream | Show more, relative Zeit | STREAM-SHOW-MORE | ERFUELLT (1 Test gruen) |
| U21 | Layout | Resize 390-1920 ohne Ueberlauf/Ueberlappung | RESIZE-390-1920 | ERFUELLT (1 Test gruen) |
| U22 | Stabilitaet | wasm-Trap -> Selbstneustart | CRASH-WASM-TRAP-RESTART | ERFUELLT (1 Test gruen) |
| U23 | Stabilitaet | Herzschlag-Wachhund, Sturm-Bremse | CRASH-STALLED-WATCHDOG | ERFUELLT (1 Test gruen) |
| U24 | Offline | Keine externen Requests (kein CDN) | OFFLINE-NO-CDN | ERFUELLT (1 Test gruen) |
| U30 | Client | Sitzungsliste links (neu/umbenennen/loeschen/suchen, localStorage-Store) | SESS-NEW-CTRL-N, SESS-SWITCH, SESS-SEARCH, SESS-RENAME, SESS-DELETE, SESS-PERSIST, SESS-STORE-FORMAT, SESS-KEYS | ERFUELLT (8 Tests gruen) |
| U31 | Client | Seitenpanel Activity/Organs/Systemlage (9 Kacheln)/Konsole | PANEL-ACTIVITY, PANEL-ORGANS-KV, LAGE-9-TILES, LAGE-LEVELS, LAGE-NO-RAW-TEXT, PANEL-CONSOLE-IFRAME | ERFUELLT (6 Tests gruen) |
| U32 | Client | Markdown-Rendering der Antworten, Tool-Karten | MD-HEADING, MD-INLINE, MD-LIST, MD-CODEBLOCK, MD-LINK, MD-NO-XSS, MD-COPY-BUTTON, MD-TOOL-CARD, MD-TOOL-TOGGLE | ERFUELLT (9 Tests gruen) |
| U33 | Client | Konsole: xterm/pty-Terminal der VM (Klassik-Seite im Seitenpanel, /ws-Tunnel, Single-Port) | PANEL-CONSOLE-SAME-ORIGIN, S-WS-TUNNEL, A-WS-live-pty | ERFUELLT (3 Tests gruen) |
| U34 | Client | OmniSearch-Tab | FRAME-OMNISEARCH | ERFUELLT (1 Test gruen) |
| U35 | Client | Omni-Brain-Tab (/omni iframe) | FRAME-OMNIBRAIN | ERFUELLT (1 Test gruen) |
| U36 | Client | Chrome-Ansicht + "My Chrome"-Knopf (Host-Bridge ueber /bridge, Allowlist) | BRIDGE-CHROME-OPEN, PANEL-CONSOLE-BRIDGE-REWRITTEN | ERFUELLT (2 Tests gruen) |
| U37 | Client | Popup (mgd_popup.py, Seite der Host-Bridge, kein Desk-Code): unveraendert, Test popup_check.py | T-POPUP-CHECK | ERFUELLT (1 Test gruen) |
| U38 | Client | Voice-Schalter (Bridge 8865 /voice/*) | BRIDGE-VOICE-BLOCK, BRIDGE-STATE-READ | ERFUELLT (2 Tests gruen) |
| U39 | Client | Settings (Profil, Retina-Geraete, DB-Export, Voice, Sounds) | SETTINGS-PROFILE-LOAD, SETTINGS-PROFILE-SAVE, SETTINGS-DEVICES, SETTINGS-DEVICE-ADD, SETTINGS-DB-EXPORT | ERFUELLT (5 Tests gruen) |
| U40 | Client | Free-API-Tab (/api/omni/roles) | FREEAPI-CARDS, FREEAPI-ACTIONS | ERFUELLT (2 Tests gruen) |
| U41 | Client | Desk-Optik (shell.html-CSS 1:1 uebernommen, Tokens/Radien gemessen), Pixel-/Metall-Look der Klassik-Seiten ueber /assets, alles offline | LOOK-DESK-THEME, A-GET-assets-pixel.css, OFFLINE-NO-CDN | ERFUELLT (3 Tests gruen) |
| U42 | Client | Modus-/Auth-Anzeige, Konnektoren-Schalter | SETTINGS-AUTH-CONNECTORS | ERFUELLT (1 Test gruen) |
| U43 | Client | Tastenkuerzel Ctrl+N/K/B/J, Alt+1..4 | SHORT-CTRL-B, SHORT-CTRL-K, SHORT-ESC-STOPS, SHORT-ALT-L, PANEL-TOGGLE-CTRL-J, PANEL-ALT-2-ORGANS, SESS-NEW-CTRL-N | ERFUELLT (7 Tests gruen) |
| A01 | API | GET /healthz, /hostapi/desk, /hostapi/route, /hostapi/chatgpt (Whitelist) | S-HOSTAPI-STARTING | ERFUELLT (1 Test gruen) |
| A02 | API | Host-Guard (Rebinding) | S-HOST-GUARD | ERFUELLT (1 Test gruen) |
| A03 | API | GET /api/* Weiterleitung inkl. Query | S-FORWARD-GET | ERFUELLT (1 Test gruen) |
| A04 | API | POST /api/* mit X-MGD, Body-Limit 4 MiB | S-FORWARD-POST-XMGD | ERFUELLT (1 Test gruen) |
| A05 | API | /static/*, /assets/*, /omni/* (GET) | A-GET-static-xterm.js | ERFUELLT (1 Test gruen) |
| A06 | API | Websocket /ws (pty-Bruecke) Tunnel + Origin-Pruefung | S-WS-TUNNEL | ERFUELLT (1 Test gruen) |
| A07 | API | VM aus -> schnelles 502 | S-VM-DOWN-FAST-502 | ERFUELLT (1 Test gruen) |
| A08 | API | Panic je Anfrage isoliert, Sturm -> Exit 70 | S-PANIC-ISOLATED | ERFUELLT (1 Test gruen) |
| A09 | API | Port-8867-Sperre, nur Loopback | S-REFUSES-PROD-PORT | ERFUELLT (1 Test gruen) |
| A-auth | API | GET /api/auth | A-GET-api-auth | ERFUELLT (1 Test gruen) |
| A-models | API | GET /api/models | A-GET-api-models | ERFUELLT (1 Test gruen) |
| A-connectors | API | GET /api/connectors | A-GET-api-connectors | ERFUELLT (1 Test gruen) |
| A-sessions | API | GET /api/sessions | A-GET-api-sessions | ERFUELLT (1 Test gruen) |
| A-cdaemon | API | GET /api/cdaemon | A-GET-api-cdaemon | ERFUELLT (1 Test gruen) |
| A-cdaemon-stream | API | GET /api/cdaemon/stream | A-GET-api-cdaemon-stream | ERFUELLT (1 Test gruen) |
| A-cdaemon-eea | API | GET /api/cdaemon/eea | A-GET-api-cdaemon-eea | ERFUELLT (1 Test gruen) |
| A-epq | API | GET /api/epq | A-GET-api-epq | ERFUELLT (1 Test gruen) |
| A-brain | API | GET /api/brain | A-GET-api-brain | ERFUELLT (1 Test gruen) |
| A-profile | API | GET /api/profile | A-GET-api-profile | ERFUELLT (1 Test gruen) |
| A-retina-devices | API | GET /api/retina/devices | A-GET-api-retina-devices | ERFUELLT (1 Test gruen) |
| A-export-info | API | GET /api/export/info | A-GET-api-export-info | ERFUELLT (1 Test gruen) |
| A-gwt-status | API | GET /api/gwt/status | A-GET-api-gwt-status | ERFUELLT (1 Test gruen) |
| A-gwt-okulus | API | GET /api/gwt/okulus | A-GET-api-gwt-okulus | ERFUELLT (1 Test gruen) |
| A-gwt-okulus-log | API | GET /api/gwt/okulus-log | A-GET-api-gwt-okulus-log | ERFUELLT (1 Test gruen) |
| A-gwt-vorfilter | API | GET /api/gwt/vorfilter | A-GET-api-gwt-vorfilter | ERFUELLT (1 Test gruen) |
| A-gwt-vorstufe | API | GET /api/gwt/vorstufe | A-GET-api-gwt-vorstufe | ERFUELLT (1 Test gruen) |
| A-gwt-collectors | API | GET /api/gwt/collectors | A-GET-api-gwt-collectors | ERFUELLT (1 Test gruen) |
| A-gwt-immune | API | GET /api/gwt/immune | A-GET-api-gwt-immune | ERFUELLT (1 Test gruen) |
| A-gwt-inbox | API | GET /api/gwt/inbox | A-GET-api-gwt-inbox | ERFUELLT (1 Test gruen) |
| A-gwt-why | API | GET /api/gwt/why | A-GET-api-gwt-why | ERFUELLT (1 Test gruen) |
| A-gwt-calibration | API | GET /api/gwt/calibration | A-GET-api-gwt-calibration | ERFUELLT (1 Test gruen) |
| A-amygdala | API | GET /api/amygdala | A-GET-api-amygdala | ERFUELLT (1 Test gruen) |
| A-acc | API | GET /api/acc | A-GET-api-acc | ERFUELLT (1 Test gruen) |
| A-kanaele | API | GET /api/kanaele | A-GET-api-kanaele | ERFUELLT (1 Test gruen) |
| A-inhalt | API | GET /api/inhalt | A-GET-api-inhalt | ERFUELLT (1 Test gruen) |
| A-omni-roles | API | GET /api/omni/roles | A-GET-api-omni-roles | ERFUELLT (1 Test gruen) |
| A-chatgpt-route | API | GET /api/chatgpt/route | A-GET-api-chatgpt-route | ERFUELLT (1 Test gruen) |
| A-kamera-status | API | GET /api/kamera/status | A-GET-api-kamera-status | ERFUELLT (1 Test gruen) |
| A-config | API | GET /api/config | A-GET-api-config | ERFUELLT (1 Test gruen) |
| A-immune | API | GET /api/immune | A-GET-api-immune | ERFUELLT (1 Test gruen) |
| A-pool | API | GET /api/pool | A-GET-api-pool | ERFUELLT (1 Test gruen) |
| A-status-check | API | GET /api/status/check | A-GET-api-status-check | ERFUELLT (1 Test gruen) |
| A-search | API | GET /api/search | A-GET-api-search | ERFUELLT (1 Test gruen) |
| A-chat-status | API | GET /api/chat/status | A-GET-api-chat-status | ERFUELLT (1 Test gruen) |
| A-export-unified.db | API | GET /api/export/unified.db | A-GET-api-export-unified.db | ERFUELLT (1 Test gruen) |
| A-health | API | GET /health | A-GET-health | ERFUELLT (1 Test gruen) |
| A-ws-live | API | Websocket gegen echte VM | A-WS-live-pty | ERFUELLT (1 Test gruen) |
| P-chat-send | API | POST/GET /api/chat/send | S-FORWARD-POST-XMGD, CHAT-STREAM-LIVE | ERFUELLT (2 Tests gruen) |
| P-chat-cancel | API | POST/GET /api/chat/cancel | CHAT-STOP | ERFUELLT (1 Test gruen) |
| P-chat-poll | API | POST/GET /api/chat/poll | CHAT-DONE, RECON-RUN-SURVIVES | ERFUELLT (2 Tests gruen) |
| P-model | API | POST/GET /api/model | U-MODEL-SET | ERFUELLT (1 Test gruen) |
| P-auth | API | POST/GET /api/auth | SETTINGS-AUTH-CONNECTORS | ERFUELLT (1 Test gruen) |
| P-connector | API | POST/GET /api/connector | SETTINGS-AUTH-CONNECTORS | ERFUELLT (1 Test gruen) |
| P-profile | API | POST/GET /api/profile | SETTINGS-PROFILE-SAVE | ERFUELLT (1 Test gruen) |
| P-retina-device | API | POST/GET /api/retina/device | SETTINGS-DEVICES | ERFUELLT (1 Test gruen) |
| P-retina-register | API | POST/GET /api/retina/register | SETTINGS-DEVICE-ADD | ERFUELLT (1 Test gruen) |
| P-omni-respawn|probe|rescan | API | POST/GET /api/omni/respawn|probe|rescan | FREEAPI-ACTIONS | ERFUELLT (1 Test gruen) |
| P-gwt-*-tick | API | POST/GET /api/gwt/*/tick | S-FORWARD-POST-XMGD | ERFUELLT (1 Test gruen) |
| A-classic | API | GET /classic (Klassik-Seite der VM ueber den Single-Port, Bridge-Adresse umgeschrieben) | A-GET-classic, S-HOST-GUARD | ERFUELLT (2 Tests gruen) |
| A-bridge | API | /bridge/voice/state|block|popup-speak|live, /bridge/chrome/open (Allowlist, X-MGD, Origin-Pruefung) | BRIDGE-VOICE-BLOCK, BRIDGE-CHROME-OPEN, BRIDGE-STATE-READ | ERFUELLT (3 Tests gruen) |
| U44 | Betrieb | Umschalter bin/mgd: MGD_UI=rust oder Flagdatei ~/mgd/ui_rust startet mgd-rustui statt bin/mgd-desk auf demselben Port; ohne Flag unveraendert; classic gewinnt | T-SWITCH | ERFUELLT (1 Test gruen) |
| U45 | Stabilitaet | Lange Sitzungen: DOM auf die neuesten 80 Nachrichten begrenzt, 'Show earlier messages'; Store bis 500 | CHAT-WINDOWING | ERFUELLT (1 Test gruen) |


## Grenzen / offen
- Der Klassik-Konsolen-Inhalt (xterm im iframe) ist VM-Code: seine Stabilitaet liegt nicht im Rust-Client; echtes pty ueber den Tunnel nur per Handshake + Daten geprueft (`A-WS-live-pty`).
- Phone-Bridge-Unterseite der Klassik-Settings ist nur in der Klassik-Seite (Konsole) erreichbar, nicht nativ.
- Nur ein Lauf gleichzeitig (altes Desk erlaubte je Sitzung einen). Laufwiederaufnahme nach Seiten-Reload gibt es nicht (Job-ID wird verworfen).
- Echter Chat gegen die VM wurde nicht gesendet; Hauptthread-Dauerhaenger nur von aussen erkennbar.
- Port 8867, Systemd-Unit, VM unberuehrt. Rueckweg alles: `rustui/` loeschen, `bin/mgd.vor-72h` zurueckkopieren.

## Start des 24-h-Soaks (durch die Aufsicht, nicht von mir gestartet)
`cd ~/entityos-mgd && nohup rustui/soak.sh --minutes 1440 --live --out /var/tmp/mgd-rustui-soak24h > /var/tmp/mgd-rustui-soak24h.log 2>&1 &`
Ergebnis: Zeile `SOAK-RESULT: PASS|FAIL` im Log, CSV `/var/tmp/mgd-rustui-soak24h-live.csv`. Danach UI_RESULT: PASS setzen und den Umschalter (`touch ~/mgd/ui_rust`, `mgd down && mgd up` bzw. `mgd open`) auf Freigabe aktivieren.


# Leck-Untersuchung nach dem 24-h-Soak (13.12.2026)
Befund des 24-h-Soaks (live): SOAK-RESULT FAIL, JS-Heap +20.3 MB, DOM-Knoten ausserhalb des Transkripts +3474, Listener 4280, Renderer-RSS aber -12.6 MB.

**Ursache (gemessen, kein Leck):** Der Stream-Tab hat unbegrenzt Gedanken-Karten gerendert (bis 1000 im Store). Aus den 2880 Soak-Proben (`/var/tmp/mgd-rustui-soak24h-live-page.json`): Karten 0 -> 637, Knoten ausserhalb Transkript = 12.99 x Karten (lineare Regression, max. Abweichung 189 Knoten), Heap 0.044 MB je Karte, Listener ca. 6.7 je Karte. Verbindungsleiste, Systemlage-Kacheln, Sitzungsliste und Reconnect tragen nichts bei (Transkript 23 Knoten konstant). Das Wachstum war also Inhaltszuwachs ohne Obergrenze im DOM, nicht verlorene Knoten.

**Beleg per Gegenprobe (Regressionstest `LEAK-*`, Gruppe LEAK in `rustui/tests/browser_check.mjs`):** Polling 10x beschleunigt (`localStorage mgdrust.poll_scale`), Systemlage-Panel + Stream-Tab offen, Fake-VM mit staendig wechselnden Systemlage-Werten (kacheln werden neu gebaut), dazu 3 VM-Aus/Ein-Zyklen. Gemessen nach `HeapProfiler.collectGarbage`: 81 Systemlage- und 173 Stream-Zyklen (`LEAK-CYCLES-RAN`) -> Knoten 850 -> 850, Listener 73 -> 73, Heap 0.99 -> 1.21 MB (Grenze 1.5 MB). Also kein Dispose-/Closure-/Interval-Leck in Effects, window-Handlern (nur einmal beim Start angemeldet), Intervals oder Reconnect.

**Behoben:**
1. Stream-Tab rendert nur die neuesten 200 Gedanken (Knopf "Show earlier thoughts (n)", +200), Store weiter bis 1000: DOM, Listener und Heap sind nach oben begrenzt (Test `STREAM-WINDOWING`).
2. Systemlage-Kacheln: der Schluessel der `For`-Liste enthielt die Zahlenzeilen nicht, geaenderte Werte wurden nicht neu gezeichnet (veraltete Zahlen). Schluessel enthaelt jetzt die Zeilen.
3. Soak-Kriterium praezisiert: Knoten ausserhalb der beiden begrenzten Listen (Transkript, Stream) duerfen nicht wachsen (<= 400), Stream <= 200 Karten, Heap/Renderer werden nach dem Aufwaermviertel (Fenster gefuellt) verglichen. Der Fake-Soak fuettert jetzt ca. alle 1.7 s einen Gedanken (Fenster und Store-Grenze 1000 werden in der Laufzeit erreicht) und kann mit `SOAK_POLL_SCALE=10` das Polling 10x beschleunigen.

**Messwerte nach dem Fix (alle 30 min):**
- fake, 1x Polling: PASS, Server-RSS -124 kB, FDs 11, 0 Panics, 13/13 Chats, 5/5 Reconnects, JS-Heap +0.2 MB, Knoten ausserhalb +0, Karten 200.
- live (nur Lesen): PASS, RSS -137 kB, 0 5xx, JS-Heap +0.6 MB, Knoten ausserhalb +0, Karten 200.
- fake, **10x Polling** (16515 Anfragen, entspricht ca. 5 h Produktions-Polling): PASS, RSS -157 kB, JS-Heap +2.7 MB, Knoten ausserhalb +0, Karten 200, Listener 584, 5/5 Reconnects. Beobachtung: Renderer-RSS +43.5 MB (Grenze 60) bei flachem JS-Heap, also Chrome-Allokator, nicht Rust/DOM; im 24-h-Lauf davor -12.6 MB.
- Gesamtlauf `python3 tests/ui_rust_check.py --live --cargo`: **183 Pruefungen, 0 Fehler, Paritaet 102 von 102** (neue Zeilen U46 Stream-Fenster, U47 Leck-Regression), Chat-Streaming p95 16.8 ms.

**Neuer Client:** `rustui/build-client.sh` gebaut (dist aktuell, Server-Binary unveraendert in `rustui/bin/mgd-rustui`).

**Startbefehl fuer den naechsten 24-h-Soak (von mir NICHT gestartet):**
`cd ~/entityos-mgd && nohup rustui/soak.sh --minutes 1440 --live --out /var/tmp/mgd-rustui-soak24h-2 > /var/tmp/mgd-rustui-soak24h-2.log 2>&1 &`
Erwartung: Karten <= 200, Knoten ausserhalb flach, Heap flach nach dem Aufwaermen. UI_RESULT bleibt PHASE2_DONE bis dieser Lauf PASS meldet.
