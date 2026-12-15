# ABSCHLUSS mgd-72h (Stand 15.12.2026 00:50, Aufsicht-Sitzung mgd-72h)
Zeitraum: Start 11.12. 17:00; Fenster formal bis 14.12. ~16:45; effektive Arbeitszeit kleiner (Nutzungslimits: 11.12. 17:30-21:30, 12.12. 23:00-02:30, 13.12. 11:57-15:30, Wochenlimit 13.12.-14.12.). Quellen: STATUS.md (Journal), berichte/*.md, GRIDV2.md, FAS-GWT.md, AMYGDALA-THALAMUS.md, LOOP.md, RUST-UI.md, EINS-WERDEN.md, ALLTESTS.md, FORSCHUNG.md. Regel: "fertig" nur mit Messbeleg; Scheitern und NULL/HARM stehen mit drin.

## Kurzfassung ehrlich (Definition fertig, PROMPT.md Abschnitt 6)
| # | Kriterium | Stand | Beleg |
|---|---|---|---|
| 1 | MGD-Beobachtung, 0 offene hohe Bugs, MGD treibt selbst voran | TEILWEISE | 10+ Wurzelbugs behoben (unten); MGD hat im Chat Loop-Auswertung + 3 Hypothesen selbst geliefert, sein Loop schlägt seit 14.12. eigene Kandidaten (P002-P008) vor; offen: pcbridge-gate, syncthing-status(root), Tresorwert |
| 2 | EINS-WERDEN Differenzliste leer | NICHT ERREICHT | 8-10/10 gleich (schwankt), Hintergrund-Zeile 9/10, Persona/Hooks/Memory geschlossen; Rest: Sprachregel vom billigen Modell nicht stabil, Router Stufe 2 = NEIN |
| 3 | GRIDv2 >= +200 %, p99 µs, active | TEILWEISE | synthetisch PASS (x9.7), Rust p99 0.12 µs; ECHTE Daten: nicht bestätigt (PASS_REAL_CONFIRMATORY_PENDING), Modus bleibt shadow |
| 4 | Amygdala, Thalamus, EPQ, ACC, GWT, FAS-GWT verdrahtet, active wo besser | TEILWEISE | Amygdala+Thalamus-Gate AKTIV (Thalamus seit 12.12. 10:55, 2370 Signale, 50 % wiederholt verworfen, 0 Fehler); FAS im Schatten, NICHT aktiv |
| 5 | FAS: 24 h Schatten + 4-Bedingungen, einziger GWT falls besser | NICHT ERREICHT (begründet) | Live 36 h: FAS schlechter als alter GWT (Flutung, Flackern 0.635, Lift 0.95); FAS2-Entprellung: Flutung 44 -> 6.9/100, aber Lift 1.01 (NULL); NO-GO, DECIDED_KEEP_OLD |
| 6 | Rust-UI Standard, Soak >= 24 h, 0 Panics | NICHT ERREICHT | Paritätsliste 102/102, 183 Checks 0 Fehler, 30-min-Soaks PASS; 24-h-Soak #1 FAIL (Stream-Tab ohne DOM-Grenze, behoben); Soak #2 startete nie (mem-guard-Abbruch, nicht bemerkt = mein Fehler); Soak #3 läuft seit 15.12. 00:36 (Ende 16.12. 00:36, Log /var/tmp/mgd-rustui-soak24h-3.log); altes Desk bleibt Standard |
| 7 | 2-h-Loop >= 48 h, Protokoll | ERREICHT | 39 Zyklen im Gast von 11.12. 23:00 bis 14.12. 23:05 (LOOP.md LIVE-PROTOKOLL): 9 PASS / 14 NULL / 16 HARM |
| 8 | Alle Tests grün | TEILWEISE | 978+ Pytests grün (Stand Welle 1), tests/run_all.sh (KEEP_VM) nach Welle 3 grün bis auf 7 bewusst übersprungene intrusive Tests (SKIP_LIVE); frank3_status 9 FAIL -> 2 |

## Pakete (Ziel | Messwert vorher -> nachher | Beleg | Rückweg | offen / Grenzen)
### A Beobachten + Eins-Werden
- Eins-Fragen gleich 5/10 -> 8-10/10; "Läuft im Hintergrund:" 0/10 -> 9/10 (eins/frage_mgd.py + bewerte.py, deterministisch; Welle 2). Wurzelbugs: Brücken-Authorizer verweigerte `PRAGMA query_only` (878 Fehler, Raum tot) -> Client erzwingt lokal (Test); Brücken-Client ohne set_progress_handler u.a. (frank3_status 9 FAIL) -> kompatible Methoden (Test 24 passed); Python-Shim im Desktop-PATH -> .pth + Symlink (Andreas-Freigabe); Browser-Consent selbstgeschrieben -> im Gast nie gültig (Test); FAS-Thread-Fehler vor Tausch gefunden; t_gwt-Testannahme (Home-Flag); eigener Fehler: run_all stoppte VM 5 min -> KEEP_VM Standard. Rückweg: Backups *.vor-72h. Offen: Sprachregel nicht erzwingbar, Router Stufe 2 NEIN (Zähler 0, Desktop überschreibt ANTHROPIC_BASE_URL), Tresor-Passphrase-Datei im Gast gemeldet.
### B GRIDv2 (GRIDV2.md, GRIDV2b, GRIDV2c)
- Synthetisch: Score x9.74 (Holdout x9.58), Recall A .66 -> .99; Rust p50 0.080 µs / p99 0.12 µs (Python 7.4/14.4 µs, ctypes 0.51/1.09), Parity 270000 Schritte x3 Varianten 0 Abweichung. ECHT (5001 Zeilen, 124 Onsets = 79 unabhängige Cluster): v2x schlechter als Basis (S 6.4 vs 8.5); v2xd (ret_win=4) besser (Holdout S 26 vs 7; Bootstrap S-Verhältnis x2.68, P(>1)=0.956, CI [0.81,44], Holm-p 0.178 = NULL; McNemar 6:0, Holm 0.156 = NULL; Injektion x3.64 [2.25,7.66] WIN). Stresstests 45x40: Recall 32 WIN/0 HARM, Fehlalarme 2 WIN/35 HARM (lange Pulse); zeitbasierte Variante schlechter. Etappen-Ergebnis: GRIDV2_RESULT: PASS_REAL_CONFIRMATORY_PENDING; Regel für Aktivierung (>=150 Cluster, >=7 Tage, >=30 Mehrzeilen-Pulse) vorab registriert. Live-A/B-Lane: 145 Zeilen -> INSUFFICIENT_DATA. Modus shadow (nichts geschaltet). Rückweg: Lane aus (star_konfig mg72.grid_v2x.ab), umschalten.py rollback, Backups *.vor-gridv2-72h.
### C Amygdala + Thalamus (AMYGDALA-THALAMUS.md)
- Parity gegen Rust-Originalorgane 0/41892; Signal-FPR .25 -> .042 (cal1); Lexikon-Scan 611 -> 98 µs (6.3x); Thalamus cal2: Verlust geschützter Zustandswechsel 2 -> 0, Alarm-Recall 1.0, Parity 0.0, p99 7.3 µs; live aktiv seit 12.12. ~10:55: 2370 Signale, 1193 verworfen (wertgleiche Wiederholungen), errors 0. Grenze: kleine Stichprobe (4 echte Alarme); Aktiv-Kriterium 3a' wurde von THAL2 nach der Messung umformuliert (post hoc). Rückweg: Flag ~/.machine-god/thalamus/AKTIV / profile.json löschen, MGD_AMYTHAL=0.
### D FAS-GWT (FAS-GWT.md)
- C1-C21 grün (ECA_ALL_OK), Gast-Modul + Adapter + Selbstmodell-Entwurf; Replay (v1) Lift 2.81 nur 6 Treffer; Live nach 35.7 h: FAS_RESULT: DECIDED_KEEP_OLD (siehe Tabelle oben). FAS2 (mg72_gwt_vergleich2, Entprellung, GRID-Frames) liegt als Patch (Schalter AUS), nächste Hypothese H3 braucht >= 72 h Live-Daten mit sev/sig-Logging. Rückweg: MGD_FASGWT_MODE=off.
### E Selbstverbesserungsloop (LOOP.md)
- mgd-loop.timer im Gast seit 11.12. 23:00, 39 Zyklen, Register 38 Hypothesen (14 Start + LOOP2 5 + LOOP3 13 + LOOP4 6 + MGD-eigene P002-P008), 46 geprüfte Quellen (FORSCHUNG.md) + ChatGPT-Forschung (3 Antworten). Probe auf Kopien: LOOP2 3 PASS/1 NULL/1 HARM; LOOP3 2 PASS/5 NULL/5 HARM (+1 unbestätigt); LOOP4 3 PASS (H36 prio. Replay +7 %, H38 BCM +40 %, H41 Dishabituation +13 %)/2 NULL/1 HARM (H37 CLS: Relearn-Wächter). Live im Gast 9/14/16. Wichtig: alle Bench-Ströme synthetisch -> Gewinne sind Vorschläge; nichts per `apply` übernommen; kein Organ außer GWT/EEA/habit liest den Overlay. Rückweg: systemctl disable mgd-loop.timer, mgd_overlay_live off.
### F Rust-UI (RUST-UI.md)
- Server hyper (1.8 MB, RSS 5 MB), Client Leptos/WASM, Parität 102/102, p95 16.8 ms; Soak #1 FAIL erklärt (Stream-Tab unbegrenzt, 637 Karten -> Fenster 200), Regressionstest LEAK; Soak #3 läuft. Rückweg: altes Desk (desk/, bin/mgd-desk) unverändert; Umschalter ~/mgd/ui_rust nicht gesetzt.
### G Tests (ALLTESTS.md)
- Baseline 8 rot -> 0 echte rote; Ursachen: veraltete Soll (128 Selbsttests), DB-Cutover (Vollkopie voll), Testannahmen (Gate/Home-Flag). run_all läuft nur mit KEEP_VM (7 intrusive SKIP_LIVE: brauchen eigene Scratch-VM). Rust-Tests: je Paket cargo test grün laut Berichte.
### H Cutover-Nacharbeit
- Brücke für alle Sitzungen (.pth + Symlink), gw_wettbewerb wächst (786772), Mirror-Intervall 30 min -> 2 h (Lauf dauert 12-18 min, Timeouts), frank3_status 9 -> 2 FAIL (Rest: syncthing-status root, Regressionswächter-Prüfer), Selbsttests ohne Vollkopie (162 s -> 2 s), Platte 82 %. NICHT getan (Freigabe nötig): pcbridge-gate-Drop-in, entityos-syncthing-status (root), Löschung der ~6 GB Wellen-Testartefakte + alter Rückwege.

## Wellen im Gast (je Rückweg .vor-welleN)
Welle 1 11.12. 22:43, Welle 2 12.12. 04:41, Welle 3 12.12. 10:47 (VM je ~1-3 min aus, vorher Telegram). Welle 4 (Loop-Register 38, FAS2-Entprellung AUS, grid ret_time_s) ist als Image-Kopie NICHT fertig (Agent vom Wochenlimit abgebrochen): nicht getauscht.

## Ehrliche Grenzen
- Fast alle Gewinne kommen aus synthetischen Strömen; echte Daten stützen GRIDv2 (v2xd) nur als Hinweis, FAS nicht, Loop-Hypothesen noch gar nicht.
- ChatGPT-Forschung erst ab 13.12. 15:35 möglich (Erweiterung vorher getrennt); Work-Modus nicht benutzt; Antworten nur als Vorschläge.
- EINS-WERDEN hängt am billigen Omnipool-Modell (Schwankung); echte Gleichheit bräuchte Modellwahl/Erzwingung.
- Zeitverlust durch Nutzungslimits (4 Unterbrechungen), eigene Fehler: run_all stoppte die VM (5 min), Soak #2 nicht gestartet (mem-guard-Abbruch übersehen).
- Host-Speicherdruck (Neustart 13.12. 13:00, Swap) machte die DB-Brücke zeitweise langsam.

## Offene Punkte (Andreas / nächste Sitzung)
1. Rust-UI-24h-Soak #3 auswerten (16.12. 00:36), dann UI_RESULT PASS/FAIL setzen; Umschalten nur mit Ja.
2. GRIDv2: A/B-Lane sammeln lassen (Regel c3), dann `python3 gridv2/ab_auswerten.py`; Hauptlane erst bei bestätigtem Gewinn.
3. FAS: H3 (nur informativ mit GRID + ohne Veto-Persistenz) erst mit >= 72 h Live-Daten und eingeschalteter Entprellung.
4. Welle 4 bauen/tauschen (Loop-Register 38) falls gewünscht.
5. Freigaben: Platte (Wellen-Testartefakte ~6 GB, mgd-db-trial 4.2 GB, mgd-cutover-Reste), pcbridge-gate-Drop-in, entityos-syncthing-status (root, schreibt noch in die alte Host-DB), Schwärzung Tresorwert in rt_fts_content.
