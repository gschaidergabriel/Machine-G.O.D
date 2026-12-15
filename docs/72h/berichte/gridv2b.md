# gridv2b -- GRIDv2 auf echten Daten (mgd72-gridv2b, 12.12.2026)
Ziel: v2x (synthetisch x9.7) auf den echten Live-Daten pruefen, Live-Metrik einfrieren, Varianten einzeln testen, A/B-Auswertung bauen. Volltext mit allen Zahlen: docs/72h/GRIDV2.md Abschnitt GRIDV2b. Ergebnis: **GRIDV2_RESULT: PASS_SYNTH_ONLY**.

## Kurzfassung (3 Zahlen)
1. Echte Daten, Live-Metrik (Hash 4e16492e0fcbb832): S base 8.51, v2x 6.40 (schlechter, gepaart P(besser)=0.21), v2xd 22.8; Holdout 7.09 / 6.41 / 26.0.
2. Fehlalarme: v2x 17 vs base 2 (alte Metrik 15 vs 4) -> Ursache Doppelalarm am Puls-Ende (2-Schritt-Evidenz nach Rebaseline); v2xd 0 (alte Metrik 3), Recall 0.919 -> 0.976 (+7 von 124).
3. Wirkungs-Labels (Werkzeugaufrufe je Zug): AUC der Signale ~0.5-0.6, P(ntool>=3|Alarm) 0.64 vs 0.53 bei Abstain, fuer alle Engines gleich -> unterscheidet nichts (NULL). A/B-Lane hat erst 1 echte Zeile (INSUFFICIENT_DATA).

## Messwerte / Belege
- Daten: `python3 ~/entityos-mgd/sync/mgd_dbclient.py sql ...` (f3_grid_v2_log 5001 Zeilen, f3_grid_wirkung); Snapshot gridv2/live_snapshot.tsv.
- `cd ~/entityos-mgd/gridv2; python3 live_metric.py hash` -> 4e16492e0fcbb832; `python3 live_report.py` (live_report.txt); `python3 live_sweep.py` (live_sweep.txt, 53 Varianten, v1-Metrik: live_sweep_metricv1.txt).
- v2xd = v2x + Pulsende-Erkennung ret_win=4. Synthetisch (Hash 8ab35aab8bd63105 unveraendert): Test 11-20 R=10.6, Holdout 101-120 R=10.9, C-Rueckschritt keiner; alter Log-Replay 1.162 vs Basis 1.086 (`python3 bench.py log v2xd`).
- Parity Python==Rust: `python3 parity.py bin/gridv2rs-static` -> base/v2x/v2xd je 270000 Schritte 0 Abweichungen; Gast-Modul auf den 5001 echten Zeilen Rust==Python (v2x, v2xd). Tests: `python3 guest/opt/mgd/test_mgd_grid_v2.py` 14 PASS (mit MGD_GRIDV2_LIB=gridv2/bin/libgridv2rs.so auch die Rust-v2xd-Pruefung).
- `python3 gridv2/ab_auswerten.py selftest` PASS (v2x -> KEEP_SHADOW; AB_SELFTEST_LANE=v2xd -> ACTIVATE_CANDIDATE); `python3 gridv2/umschalten.py selftest` PASS.

## Geaendert (Backups *.vor-gridv2b)
gridv2/engines.py (neue Schalter acc_up_only, hold_n_dn, once, ret_win; base bleibt bit-identisch, parity_base 22500 Schritte 0), gridv2/rs/src/{lib,main}.rs, gridv2/bin/{libgridv2rs.so,gridv2rs-static} (neu gebaut mit flock/CARGO_BUILD_JOBS=2, Target-Ordner geloescht), gridv2/parity.py, gridv2/umschalten.py (--engine), guest/opt/mgd/mgd_grid_v2.py (+golden, +test), docs/72h/GRIDV2.md. Neu: live_metric.py, live_sweep.py, live_report.py, ab_auswerten.py, live_snapshot.tsv. Nichts in ~/.claude/star, nichts live geschaltet, keine DB-Schreibzugriffe.

## Rueckweg
Backups *.vor-gridv2b zurueckkopieren; Standard-Verhalten (v2x) wurde nicht geaendert.

## Offene Punkte / Grenzen
- Holdout nicht sauber (Mechanismus wurde an allen Zeilen gefunden; Auswahl selbst nur nach Tune). Metrik wurde zweimal korrigiert (dokumentiert, Hash-Historie). Nur 124 Ereignisse; strict-Modus zeigt nur Gleichstand mit der Basis.
- Neue Lib liegt nur in gridv2/bin; guest/opt/mgd/lib hat die alte 84er-Lib (v2x ok, v2xd dann in Python) -> bei der naechsten Welle kopieren.
- Entscheidung nach 24 h A/B-Daten: `python3 gridv2/ab_auswerten.py` (Regel vorab registriert). Die Lane laeuft nur v2x; v2xd wird darin per Replay mitbewertet. Fuer eine echte v2xd-Lane muesste die Aufsicht `GridV2X(variant="v2xd")` in register.py `_v2x_ab` setzen.
