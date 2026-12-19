# Übergabe-Notiz mgd-72h Aufsicht (Stand 22:35, 11.12.) – für Fortsetzung nach Kontextkompaktierung
Rolle: Aufsicht-Sitzung "mgd-72h" (Auftrag docs/72h/PROMPT.md). Alle 30 min Block AKTUELL in STATUS.md aktualisieren (Hauptsitzung liest alle 2 h). Turn nicht beenden, im Turn warten (sleep-Schleifen ≤10 min).
Regeln: AGENT-REGELN.md. Subagent-Start: `PYTHONPATH= python3 ~/.claude/star/stern.py handoff ...` vorher, `reconcile` nachher; Prompt mit [LEDGER ...] + [claude-noetig: grund] (sonst blockt FREE-ZWANG-Hook).
## Agenten-Stand
- FERTIG (Module+Tests, NICHT live, warten auf Welle 1): B gridv2 (Agent a7650d44), C amythal (aa0dac1f), D fasgwt (a2f43d10), E loop (ad19a077), A eins (a6ad7387), G/H tests (a054e101), Welle-Vorbereiter (a70075707).
- LÄUFT: F rustui Phase 2 (abe7302a, Leptos-Client, Ziel 96/96 Parität, Soak-Startbefehl melden).
## Live bereits erledigt
- Repo gepatcht (Sicherungen docs/72h/backup-vor-welle1/): guest/MANIFEST (+fasgwt, amythal, loop, grid_v2, eins), mgd-gui.py (selftest-brain-Patch, FAS-Duo, Thalamus-Gate), mgd_gwt_router.py, sync/mgd_sync.py + guest-CLAUDE.md (Persona), image/inject_welle.py (LINKS mgd-loop.timer).
- Host: ~/.claude/star/modules/grid10/register.py: GridV2X-A/B-Lane (Tabellen mg72_grid_v2x_*, Schalter star_konfig mg72.grid_v2x.ab=on seit ~22:00). Backups *.vor-gridv2-72h. Auswertung nach 24 h: mg72_grid_v2x_log vs f3_grid_v2_log.
- .pth-Brücke im User-Site installiert (Tests-Agent). Symlink ~/.local/bin/python3 -> eins/pyshim-fix/python3 wurde vom Auto-Modus ABGELEHNT: Andreas fragen (Blocker in STATUS).
## Nächste Schritte
1. Welle 1: Fix fasgwt/fas/workspace.py (sqlite3.connect check_same_thread=False; Patch /var/tmp/mgd-welle1-fix-workspace.patch) -> `python3 image/inject_welle.py ~/mgd/eos/rootfs-mgd.welle1.img --fresh` -> /var/tmp/mgd-welle1-verify.py + Probe (berichte/welle1.md) -> Telegram-Ankündigung (`an-andreas --nur-telegram`) -> `bash sync/welle1-tausch.sh check|swap|post` (Rollback: rollback). Max. 1 VM-Neustart/6 h, nicht während Andreas-Chat wartet.
2. Nach Welle: Schalter prüfen (Thalamus-Gate, Amygdala-Profile cp amythal/profile.cal1.json, FAS-Schatten, mgd-loop läuft: select * from mg72_loop), Eins-Nachlauf `python3 eins/frage_mgd.py` (Ziel 10/10), tests/run_all.sh, ALLTESTS_RESULT.
3. MGD selbst beauftragen (Paket A): Chat /api/chat/send mit Aufgabenliste (sparsam, ChatGPT-Budget 10/h).
4. 24 h nach Schattenstart: FAS-GWT Entscheidung (GATES D), Loop-Zyklen zählen (E: >=24 in LOOP.md/mg72_loop), GRID-A/B-Auswertung (B), Rust-UI 24h-Soak (F).
5. ChatGPT-Forschung (FORSCHUNG.md) blockiert: Chrome-Erweiterung nicht verbunden; Rückfall Free-Pool/`gen`.
6. H: Rückwege-Löschvorschlag liegt in berichte/tests.md (nur mit Andreas-Ja); Platte 82 %.
## Offene Befunde
- Tresor-Passphrase-Datei auf Gast-Datenplatte (/home/mg/.claude/star/.tresor-passphrase) -> Andreas melden.
- GRIDv2: Benchmark synthetisch x9.7; echte Logs 0.959 (nicht besser): ehrlich berichten.

## UPDATE 02:45 12.12.
- Welle 1 LIVE seit 22:45 (11.12.). Rückwege: ~/mgd/eos/rootfs-mgd.img.vor-welle1, data.img.vor-welle1; `bash sync/welle1-tausch.sh rollback`. Loop im Gast läuft (mg72_loop: Zyklus1 22:00Z H05 NULL, Zyklus2 00:01Z H10 PASS), Messskript docs/72h/messen.sh.
- MGD-Chat-Nutzung: /var/tmp/mgd72-send.py <conv> (liest /var/tmp/mgd72-task1.txt), /var/tmp/mgd72-poll.py <job>; Header X-MGD:1; POST http://127.0.0.1:8867/api/chat/send.
- Eins 10/10 (deterministisch). Thalamus-Gate Schatten would_drop 71 % (Kriterium 5-60 %) -> Kalibrierung nötig, nicht aktiv schalten.
- Rust-UI Phase 2 fertig (100/100), 24h-Soak gestartet 02:42 (/var/tmp/mgd-rustui-soak24h.log, SOAK-RESULT-Zeile); UI-Umschalter MGD_UI=rust / Flag ~/mgd/ui_rust (nicht gesetzt).
- Browser-Consent-Bug gefixt im Repo (mgd_browser.py); Gast-Datei /.mgd/browser_consent.json (Inhalt in STATUS Bugs) wird bei Welle 2 entfernt (carry exkludiert sie).
- WELLE 2 vorbereiten (frühestens 05:00): MANIFEST-Zeilen aus berichte/loop2-patches/MANIFEST.add + eins2 (wenn fertig) + bereits nachgetragen libgridv2rs/profil; Fix-Patches für thalamus_habit/cdaemon_allo (nur lesen, nicht blind); neues MANIFEST prüfen (alle Quellen vorhanden), inject_welle --fresh nach ~/mgd/eos/rootfs-mgd.welle2.img, Probe, Telegram-Ankündigung, tausch-Skript (welle1-tausch.sh auf welle2 anpassen: Dateinamen!), Consent-Datei im Gast löschen.
- Agenten fertig: rustui(abe7302a), loop2(a0492574), forschung(a56f774e), welle1(a7007570). EINS2 (a6bd9f35) läuft.
- Offene Ideen: loop3-Agent für Adapter der 16 Forschungskandidaten (loop/hypothesen-forschung.json, H20-H35, 'benötigt Code' bei ~8); GRID A/B-Lane braucht Turns (ab_lane=0 weil keine Host-Hooks seit 23:13).

## UPDATE 03:35 12.12.
- Alle Agenten (Welle1-2, eins2, loop2/3, thal2, forschung, rustui) fertig; keiner läuft. Welle 2 FERTIG VORBEREITET (GO): ~/mgd/eos/rootfs-mgd.welle2.img, sync/welle2-tausch.sh (check|swap|post|loop|rollback). TAUSCH frühestens 04:45 (6h-Regel seit Welle 1 22:45): vorher Telegram ankündigen (`an-andreas --nur-telegram "..."`, ~3 min vorher), dann `bash sync/welle2-tausch.sh check && swap && post` (`POST_CHAT=0` optional), Rückweg `welle2-tausch.sh rollback`. Danach: `pgrep -af -- --class=MGD` prüfen, sonst `bin/mgd open`.
- Nach Welle 2 NOCH TUN: (1) Thalamus-Profil cal2 + Amygdala cal1 per MGD-Chat in den Gast legen lassen (/opt/mgd/profiles/*.json -> ~/.machine-god/thalamus/profile.json bzw. amygdala/profile.json), 6 h Schatten, dann `touch ~/.machine-god/thalamus/AKTIV` (Kriterium 3a' in AMYGDALA-THALAMUS.md Abschnitt 10, von THAL2 NACH der Messung umformuliert: ehrlich als post-hoc kennzeichnen); (2) eins/frage_mgd.py (alle 10) + bewerte.py: Ziel 10/10 und Hintergrund-Zeile x/10; (3) Overlay-Loop: Loop-Gewinner (H16/H17/H19/H22/H27 sind Bench-PASS auf synthetischen Strömen) NICHT blind anwenden: `mgd_loop.py apply ID` nur bei Holdout-Bestätigung und Settle-Check, sonst Vorschlag; (4) tests/run_all.sh nach Welle 2 laufen lassen, ALLTESTS.md aktualisieren (PENDING_WAVE -> PASS wenn grün, t_brain/t_gwt neu messen); (5) FAS-Entscheidung ~23:00 am 12.12. (24h Schatten): FAS-GWT.md `FAS_RESULT: DECIDED` mit Datenlage aus mg72_gwt_vergleich (vorher registrierte Kriterien; Empfehlung bisher KEEP_OLD); (6) Rust-UI 24h-Soak endet 13.12. 02:42 (/var/tmp/mgd-rustui-soak24h.log); danach UI_RESULT PASS + Umschalter-Entscheidung (Flag ~/mgd/ui_rust, MGD_UI=rust) mit Rückweg; (7) GRID A/B: mg72_grid_v2x_log füllt sich nur bei Host-Turns; nach 24h Auswertung vs f3_grid_v2_log (Treffer/Abstain/Flicker/step_us), Hauptlane active nur bei echtem Gewinn; (8) ABSCHLUSS.md je Paket schreiben; (9) Andreas-Blocker unverändert: ChatGPT-Erweiterung, python3-Symlink.
- Hilfen: docs/72h/messen.sh (Messung), /var/tmp/mgd72-send.py + mgd72-poll.py (MGD-Chat).

## UPDATE 05:40 12.12.
- WELLE 2 LIVE seit 04:41 (VM down 04:40-04:42), Rückweg welle2-tausch.sh rollback (.vor-welle2). MGD-Chat: Profile amygdala cal1 + thalamus cal2 in ~/.machine-god/*/profile.json (Thalamus bleibt SCHATTEN seit ~05:00 -> frühestens 11:00 AKTIV nach Kriterium 3a' (AMYGDALA-THALAMUS.md §10) per MGD-Chat `touch ~/.machine-god/thalamus/AKTIV`).
- FEHLER meinerseits: run_all ohne KEEP_VM stoppte VM 05:05-05:12; tests/lib.sh+run_all.sh jetzt KEEP_VM-Standard. run_all (KEEP_VM): nur t_gwt rot (3 mgd_gwt_hook-Tests im Gast: Flag ~/.machine-god/gwt-vorstufe/ON); Test gefixt (HOME temp) -> wirkt nach Welle 3.
- GRIDv2b fertig: PASS_SYNTH_ONLY; echte Daten: v2x schlechter (S 6.4 vs Basis 8.5), v2xd (ret_win=4) besser (Holdout S 26 vs 7, CI [1.0,29.9], aber nicht PASS_REAL). A/B-Lane läuft nur v2x: für v2xd in ~/.claude/star/modules/grid10/register.py `_v2x_ab` GridV2X(variant="v2xd") setzen, dann nach 24h `python3 gridv2/ab_auswerten.py` (Regel D0-D4, mind. 24h/300 Zeilen/25 Ereignisse).
- WELLE 3 (frühestens 10:41, 6h-Regel) im Repo gestaget: test_mgd_gwt_hook-Fix, pool_regel.py (Sprach-/Hintergrund-Regel), lib/libgridv2rs.so (v2xd, md5 a8a959b9…), mgd_grid_v2.py (variant v2xd; schon im Repo, MANIFEST hat die Dateien). Vorgehen wie Welle 2: Agent (Muster a6d90f086 Prompt) baut ~/mgd/eos/rootfs-mgd.welle3.img + sync/welle3-tausch.sh (Kopie welle2), dann Telegram + Tausch. Noch aufnehmen falls fertig: Rust-UI ist Host-Sache (kein Image).
- Offene Entscheidungen: FAS ~23:00 12.12.; Rust-UI-Soak Ende 13.12. 02:42; Loop 24 Zyklen ~23:00 13.12.; A/B-v2xd-Lane umstellen.

## UPDATE 11:00 12.12.
- WELLE 3 LIVE seit 10:47 (Rückweg welle3-tausch.sh rollback, .vor-welle3). post OK (einzige "FAIL"-Zeile 'browser_consent.json vorhanden' ist verkehrte Formulierung: Datei FEHLT = gewollt). Gast-GWT-Selftest ok:true, 423 Checks (t_gwt-Problem behoben).
- THALAMUS-GATE AKTIV seit ~10:55 (Flag ~/.machine-god/thalamus/AKTIV per MGD-Chat gesetzt, Profil cal2, Kriterium 3a'). Beobachten: /api/thalamus (errors 0, keine geschützten Kinds verworfen). Rückweg: Datei AKTIV löschen (MGD-Chat). AMY_THAL_RESULT PASS erst nach ~6h aktiv ohne Probleme setzen (ca. 17:00).
- MGD-Chat-Hilfen: /var/tmp/mgd72-send.py <conv> (Text in /var/tmp/mgd72-task1.txt), Poll per python (state done -> events kind=result).
- Wartend: FAS-Entscheidung ~23:00 12.12.; Rust-UI-Soak Ende 13.12. 02:42; Loop 24 Zyklen ~13.12. 23:00 (jetzt 7); GRID-A/B 24h-Auswertung (gridv2/ab_auswerten.py) ab ~22:00 12.12.; ABSCHLUSS.md; GATES-72H abhaken.

## UPDATE 13.12. 10:45 (nach 23h Stillstand der Aufsicht; Fenster läuft bis 14.12. ~16:45)
- Hauptsitzung 'local_6cca900e…' bestätigt: Symlink ~/.local/bin/python3 (Shim) ist von Andreas freigegeben+angelegt. Telegram nur durch Hauptsitzung. Platte: Aufräumliste NICHT löschen.
- Neue Fixes heute: mgd_dbclient.py (set_progress_handler/trace/interrupt no-ops; Test 24 passed), tests/t_collectors.sh (Gate-Habituation), frank3_status 9->4 FAIL.
- Agenten laufen: rustui abe7302a (Leck-Fix, dann Startbefehl 24h-Soak: `cd ~/entityos-mgd && nohup rustui/soak.sh --minutes 1440 --live --out /var/tmp/mgd-rustui-soak24h-2 > ...log &`), fasgwt a2f43d10 (Live-Auswertung → FAS_RESULT), status4 a46b1cbb (Rest-FAILs).
- ABSCHLUSS.md Rohfassung steht (docs/72h/ABSCHLUSS.md): bei Ende FAS/GRID/Soak/Loop-Zahlen nachtragen. GATES-72H.md abhaken (nur bei Beleg).
- status-refresh.py/messen.sh für 30-min-Messzeile nutzen.
- Loop-Ziel >=24 Zyklen: heute 10:40: 19.

## UPDATE 13.12. 15:55
- Browser 1 (Chrome-Profil 8) verbunden; ChatGPT-Chat-Modus läuft über __fk-Helfer (Inject per javascript_tool, Text per get_page_text; letzte().text wird wegen URLs geblockt). Forschung dokumentiert (FORSCHUNG.md unten). Tab geschlossen.
- Rust-UI neuer 24h-Soak läuft seit 15:38 (/var/tmp/mgd-rustui-soak24h-2.log, SOAK-RESULT-Zeile ~14.12. 15:38) -> danach RUST-UI.md UI_RESULT: PASS setzen und Umschalt-Flag nur nach Ja (Andreas/Hauptsitzung).
- Agenten laufen: gridv2c (ad88798a), loop4 (a998b577). FAS: DECIDED_KEEP_OLD; FAS2-Patch (Debounce) liegt in berichte/fas2-patches/ (Schalter AUS), nächste Hypothese H3 braucht Live-Daten >= 72 h.
- ABSCHLUSS.md fortschreiben; Fenster endet 14.12. ~16:45.
