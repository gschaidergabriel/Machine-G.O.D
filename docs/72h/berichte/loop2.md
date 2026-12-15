# loop2 — Endbericht (2026-12-12)
Funktionale Sprache; synthetische Bench-Strome, PASS = Patch-Vorschlag, kein Live-Beleg.

## Ziel
Overlay-Leseschicht + Organ-Anbindung + 5 Hypothesen mit Code-Mechanismus im Bench.

## Geliefert
- NEU `guest/opt/mgd/mgd_overlay_live.py` (get, 30-s-Cache, Kill-Datei `~/.machine-god/loop/OVERLAY_AUS`, BOUNDS je Schluessel, rollback/disable/enable, override).
- NEU Hilfsmodule `mgd_eea_pc.py`, `mgd_eea_replay.py`, `mgd_epq_allo.py` (kein `mgd_epq*.py` existierte; cdaemon ist nicht mein Besitz -> Patch).
- Angebunden, Standard unveraendert: `mgd_gwt.py` (alpha_up/down, scale_target), `mgd_eea.py` (novel_gain, pc_rate, pc_floor), `mgd_bio_habit.py` (hab_a, hab_tau). Router bewusst nicht (Konstanten zur Importzeit). Backups `*.vor-72h`.
- `loop/mgd_loop_bench.py`: 5 Adapter gwt_live, eea_replay, eea_pc, epq_allo, thal_habit; `mgd_loop.py` SPEC + LIVE_FILES; `loop/hypothesen.json` H15-H19 (Schwelle +3 %, Seeds 0-4, Holdout +1000, Werte vorab festgelegt).
- Tests: `test_mgd_overlay_live.py` 18 neue Tests.
- Patches: `loop2-patches/cdaemon_allo.patch.txt`, `thalamus_habit.patch.txt`, `MANIFEST.add`. LOOP.md: Abschnitt LOOP2 mit Tabelle + Aktivierungsanleitung.

## Messbelege
- `python3 -m pytest -q test_mgd_overlay_live.py` -> 18 passed. Bestand gruen: gwt 50, gwt_router 19, eea 14, eea_math 9, eea_gate 9, eea_bench 5, eea_store 5, bio_habit 7, bio_wiring 6, bio_* alle, cdaemon 25, gwt_hook 10, gwt_immune 20, fasgwt 12, loop 33 PASS standalone (`python3 test_mgd_loop.py`).
- Bench (Seeds 0-4): H15 NULL (0.9672 -> 0.9672); H16 PASS +77.3 % (Holdout +109.3 %); H17 PASS +329 % (Holdout +322.5 %); H18 HARM (acute_response_pre 0.291 -> 0.233 > Toleranz 0.03); H19 PASS +10.0 % (Holdout +4.3 %).
- Basiswerte der neuen Adapter == alte (gwt 0.967222, eea 0.498333); gwt_live bei 0.6 == altes Schatten-gwt 0.972778.
- Probe auf Kopien (`MGD_LOOP_HOME`/DB in tmp): 24 Zyklen, alle live_unchanged=1; Protokoll `loop/probe/protokoll-loop2-24.md`.
- Live im Gast (Bruecke): bis 2026-12-12 00:01 erst 2 Zyklen (H05 NULL, H10 PASS).

## Rueckweg
Backups `*.vor-72h` zurueckkopieren (gwt, eea, bio_habit, mgd_loop, bench, hypothesen.json, LOOP.md); neue Dateien weglassen; zur Laufzeit `mgd_overlay_live.py off`.

## Offene Punkte / Grenzen
- H16/H17 optimistisch (Strom enthaelt genau die Stoerer, die der Mechanismus entfernt); H16 liefert nur ein Fit-Ergebnis (`novel_gain`), das nicht als Overlay-Schluessel `replay_n` live wirkt: Uebernahme = Patch durch die Aufsicht mit dem gefitteten novel_gain.
- H15 mit scale_target 1.0 nie aktiv (Sweep: 0.3 -> 0.986, 0.6 -> 0.973); nicht nachgetunt, ggf. neue Hypothese.
- cdaemon/Thalamus-Anbindung nur als Patch-Text. `test_mgd_improver.py` Fehlschlag auf dem Host (aus Vorbericht) nicht angefasst.
- Overlay wirkt live erst nach `apply` + Welle; Cache 30 s.

## Kurzfassung (3 Zahlen)
1. 18 neue Tests + alle Bestandstests der beruehrten Organe gruen.
2. 5 neue Hypothesen: 3 PASS (H16, H17, H19), 1 NULL (H15), 1 HARM (H18).
3. 24 Probezyklen auf Kopien, 0 Verletzungen der Live-Dateien; im Gast bisher 2 Zyklen.
