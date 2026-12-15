# Bericht rustui (Paket F, Phase 1) - Etappenberichte

## Etappe 1 (11.12. ~16:55): Bestandsaufnahme + Server-Teil laeuft
- Bestand gelesen: docs/UI-STATUS.md, UI-STUDIE.md, docs/umzug/desk-ui.md, bin/mgd-desk (Python, 8867), desk/src/* (app.js 599 Z., shell.html, store/conn/lage/md), guest/opt/mgd/mgd-gui.py (2516 Z., 8861 in der VM, xterm+pty-Websocket `/ws`).
- Toolchain: cargo 1.89 am Host, crates.io erreichbar (HTTP 200). Targets vorher nur x86_64-unknown-linux-gnu; `wasm32-unknown-unknown` per `rustup target add` nachgeladen (offizielle Rust-Komponente, noetig fuer den WASM-Prototyp). musl NICHT installiert (Server laeuft am Host mit glibc, musl nur noetig falls der pty-Teil spaeter in den Gast soll). wasm-bindgen-cli 0.2.130 nach /var/tmp/mgd-rustui-tools (nicht ~/.cargo).
- Server `rustui/server` (hyper 1 + tokio, 44 Pakete im Lock): `cargo test` 9/9 gruen; Release-Binary 1.8 MB, RSS im Leerlauf 4.7 MB.
- Live-Rauchtest Testport 8868 gegen die echte VM-GUI 8861: /healthz, /hostapi/desk, /api/auth, /api/sessions 200; Websocket-Tunnel /ws?term=mg oeffnet in 9 ms, erste Daten nach 156 ms.

## Etappe 2 (11.12. ~17:30): Architektur-Prototyp gemessen, Client-v0 + Server fertig, Testlauf gruen
- Prototyp-Messung (headless Chrome 156 mit echter AMD-780M-GPU, 1280x800, 20 s Chat-Stream 50 Ticks/s + 500-Eintraege-Feed, Systemlast ~7): siehe RUST-UI.md Abschnitt "Architekturentscheidung". Kurz: naives DOM 48-52 fps / 115 % Kern (layout-bound), DOM mit Containment (Leptos) 60 fps / 28 %, egui-Canvas 60 fps / 37 % + 20 % GPU, Wasm 182 KB (Leptos) vs 2.6 MB (egui). Entscheidung: Rust->WASM mit Leptos (DOM).
- `python3 tests/ui_rust_check.py`: 70 Pruefungen, UI-RUST-CHECK-PASS (Server-HTTP, Websocket-Tunnel, Panic-Isolation, Browser: Boot, Chat-Streaming, Stop, Retry, Reconnect inkl. Lauf ueberlebt Ausfall, Stream-Tab, Resize 390-1920, Absturz-Wiederanlauf, offline).

## Etappe 3 (11.12. 21:40): Soak, Paritaet, Doku
- 30-min-Soak fake + live je PASS (Server-RSS +69 / +9 kB, FDs flach, 0 Panics, 5/5 Reconnects, 13/13 Chats). Details und Tabelle: docs/72h/RUST-UI.md.
- `tests/ui_rust_check.py --live`: 111 Pruefungen gruen; Paritaet 72 von 96 Zeilen. cargo vendor (128 MB), systemd-Unit-Vorschlag, build-client.sh, soak.sh vorhanden.
- egui-Build lief durch (2.6 MB wasm), Messung in RUST-UI.md. Offen: Phase 2 (U30-U43), 24-h-Soak durch Aufsicht.
- Rueckweg: nichts am Altbestand geaendert; rustui/ loeschen genuegt. Port 8868 nur waehrend Tests belegt.

## Etappe 4 (12.12. 02:50): Phase 2 fertig
- 100 von 100 Paritaetszeilen gruen, 177 Pruefungen (ui_rust_check.py --live --cargo), beide 30-min-Soaks PASS (fake +45 kB RSS, 13/13 Chats, 5/5 Reconnects; live -23 kB). Umschalter in bin/mgd (Standard aus, Test ui_rust_switch_check.sh). Details, Tabelle, Grenzen und Start des 24-h-Soaks: docs/72h/RUST-UI.md.

## Etappe 5 (13.12.): Leck-Untersuchung
- 24-h-FAIL war unbegrenzt gerenderter Stream-Verlauf (13 Knoten/Karte, linear, 637 Karten), kein Leck: Regressionstest (81+173 Polling-Zyklen, 3 Reconnects, nach GC) 0 Knoten/0 Listener Differenz. Fix: Stream-Fenster 200, Kachel-Schluessel, Soak-Kriterien. Soaks 30 min fake/live/fake-10x PASS, 183 Pruefungen gruen, Paritaet 102/102. Details und Startbefehl: docs/72h/RUST-UI.md.
